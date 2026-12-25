import argparse
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

ROOT = Path(__file__).resolve().parent
LIB = ROOT / "library"
LIB.mkdir(exist_ok=True)
DB = LIB / "loraloom.db"
LORAS = Path(os.environ.get(
    "LORALOOM_MODELS",
    str(Path.home() / "Documents/ComfyUI/models")
)).expanduser()

API = "https://civitai.com/api/v1"
app = FastAPI(title="ModelMoth")


def db():
    con = sqlite3.connect(DB, timeout=60)
    con.row_factory = sqlite3.Row
    return con


with db() as con:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS models (
            id INTEGER PRIMARY KEY,
            name TEXT,
            type TEXT,
            raw TEXT,
            updated TEXT
        );
        CREATE TABLE IF NOT EXISTS local_files (
            path TEXT PRIMARY KEY,
            sha256 TEXT,
            size INTEGER,
            mtime REAL
        );
        CREATE TABLE IF NOT EXISTS notes (
            version_id INTEGER PRIMARY KEY,
            note TEXT DEFAULT '',
            rating INTEGER DEFAULT 0
        );
    """)


def api_get(path):
    headers = {"User-Agent": "ModelMoth/0.1"}
    token = os.environ.get("CIVITAI_API_KEY")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = requests.get(
        API + path, headers=headers, timeout=45
    )
    response.raise_for_status()
    return response.json()


def import_model(url):
    match = re.search(
        r"civitai\.com/models/(\d+)", url
    )
    if match:
        model_id = int(match.group(1))
    elif url.strip().isdigit():
        model_id = int(url.strip())
    else:
        raise ValueError("Expected a Civitai model URL or ID")

    model = api_get(f"/models/{model_id}")

    with db() as con:
        con.execute("""
            INSERT OR REPLACE INTO models
            VALUES (?, ?, ?, ?, ?)
        """, (
            model_id,
            model.get("name", ""),
            model.get("type", ""),
            json.dumps(model, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat()
        ))

    return {
        "id": model_id,
        "name": model.get("name"),
        "versions": len(model.get("modelVersions", []))
    }


from functools import lru_cache

@lru_cache(maxsize=2048)
def clean_html(value):
    return BeautifulSoup(
        value or "", "html.parser"
    ).get_text("\n", strip=True)


def family(base):
    b = base.lower()
    if "pony" in b:
        return "Pony"
    if "illustrious" in b:
        return "Illustrious"
    if "noob" in b:
        return "NoobAI"
    if "flux" in b:
        return "FLUX"
    if "sdxl" in b or "sd xl" in b:
        return "SDXL"
    if "1.5" in b:
        return "SD 1.5"
    if "wan" in b:
        return "Wan"
    return base or "Unknown"


def catalogue(base="", search="", installed=False):
    with db() as con:
        models = con.execute(
            "SELECT * FROM models ORDER BY name"
        ).fetchall()
        files = con.execute(
            "SELECT * FROM local_files"
        ).fetchall()
        notes = {
            r["version_id"]: dict(r)
            for r in con.execute("SELECT * FROM notes")
        }

    hashes = {}
    for f in files:
        hashes.setdefault(
            f["sha256"].lower(), []
        ).append(f["path"])

    result = []

    for row in models:
        m = json.loads(row["raw"])

        for v in m.get("modelVersions", []):
            base_model = v.get("baseModel") or "Unknown"
            local = []
            filenames = []

            for f in v.get("files", []):
                filenames.append(f.get("name", ""))
                sha = (f.get("hashes") or {}).get(
                    "SHA256", ""
                ).lower()
                if sha:
                    local.extend(hashes.get(sha, []))

            examples = []
            for im in v.get("images", []):
                meta = im.get("meta") or {}
                if meta:
                    examples.append({
                        "url": im.get("url"),
                        "metadata": meta
                    })

            vid = v["id"]
            note = notes.get(vid, {})

            entry = {
                "model_id": m["id"],
                "version_id": vid,
                "name": m.get("name", ""),
                "version": v.get("name", ""),
                "type": m.get("type", ""),
                "author": (m.get("creator") or {}).get(
                    "username", ""
                ),
                "base_model": base_model,
                "family": family(base_model),
                "tags": m.get("tags", []),
                "trigger_words": v.get("trainedWords", []),
                "description_html": m.get("description") or "",
                "version_description_html": v.get("description") or "",
                "description": clean_html(
                    m.get("description")
                ),
                "version_description": clean_html(
                    v.get("description")
                ),
                "filenames": filenames,
                "local_files": sorted(set(local)),
                "installed": bool(local),
                "examples": examples,
                "note": note.get("note", ""),
                "rating": note.get("rating", 0),
                "url": (
                    f"https://civitai.com/models/{m['id']}"
                    f"?modelVersionId={vid}"
                )
            }

            if base and base.lower() not in (
                base_model + " " + entry["family"]
            ).lower():
                continue

            if search and search.lower() not in json.dumps(
                entry, ensure_ascii=False
            ).lower():
                continue

            if installed and not local:
                continue

            result.append(entry)

    return sorted(
        result,
        key=lambda e: (
            e["family"], e["name"].lower(), e["version"]
        )
    )


def scan():
    if not LORAS.exists():
        raise FileNotFoundError(str(LORAS))

    with db() as con:
        cached = {
            r["path"]: dict(r)
            for r in con.execute("SELECT * FROM local_files")
        }

    seen = set()
    count = 0
    hashed = 0

    for folder in ("loras", "checkpoints"):
        directory = LORAS / folder
        if not directory.exists():
            continue

        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in (
                ".safetensors", ".ckpt", ".pt"
            ):
                continue

            name = str(path)
            seen.add(name)
            stat = path.stat()
            old = cached.get(name)

            if old and old["size"] == stat.st_size \
                    and old["mtime"] == stat.st_mtime:
                count += 1
                continue

            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(
                    lambda: handle.read(8 * 1024 * 1024), b""
                ):
                    digest.update(chunk)

            with db() as con:
                con.execute("""
                    INSERT OR REPLACE INTO local_files
                    VALUES (?, ?, ?, ?)
                """, (
                    name, digest.hexdigest(),
                    stat.st_size, stat.st_mtime
                ))

            count += 1
            hashed += 1

    with db() as con:
        for path in cached.keys() - seen:
            con.execute(
                "DELETE FROM local_files WHERE path=?", (path,)
            )

    return {
        "files": count,
        "newly_hashed": hashed,
        "matched_versions": len(catalogue(installed=True))
    }


def markdown(entries, compact=False):
    lines = [
        "# ModelMoth Model Catalogue",
        "",
        f"Model versions: {len(entries)}",
        ""
    ]

    for e in entries:
        lines.extend([
            f"## {e['name']} | {e['version']}",
            "",
            f"- Type: {e['type']}",
            f"- Base model: {e['base_model']}",
            f"- Family: {e['family']}",
            f"- Author: {e['author']}",
            f"- Source: {e['url']}",
            f"- Installed: {e['installed']}",
            "- Trigger words: " + (
                ", ".join(e["trigger_words"]) or "Not documented"
            ),
            "- Files: " + ", ".join(e["filenames"]),
            "- Local paths: " + ", ".join(e["local_files"]),
            "- Tags: " + ", ".join(e["tags"]),
            "",
            "### Creator description",
            e["description"] or "Not provided.",
            "",
            "### Version instructions",
            e["version_description"] or "Not provided.",
            ""
        ])

        examples = e["examples"][:3] if compact else e["examples"]

        if examples:
            lines.append("### Example generation metadata")
            for ex in examples:
                lines.extend([
                    "```json",
                    json.dumps(
                        ex["metadata"],
                        indent=2,
                        ensure_ascii=False
                    ),
                    "```"
                ])

        if e["note"]:
            lines.extend(["### Personal notes", e["note"]])

        lines.extend(["", "---", ""])

    return "\n".join(lines)


def export_library():
    entries = catalogue()
    (LIB / "catalogue.json").write_text(
        json.dumps(entries, indent=2, ensure_ascii=False)
    )
    (LIB / "catalogue.md").write_text(markdown(entries))


@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static/index.html").read_text()


@app.get("/api/catalogue")
def get_catalogue(
    base: str = "", search: str = "", installed: bool = False
):
    return catalogue(base, search, installed)


@app.post("/api/import")
def import_urls(payload: dict):
    results = []
    for url in payload.get("urls", []):
        try:
            results.append(import_model(url))
        except Exception as exc:
            results.append({
                "url": url, "error": str(exc)
            })
    export_library()
    return results


@app.post("/api/scan")
def scan_files():
    try:
        result = scan()
        export_library()
        return result
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/notes/{version_id}")
def save_note(version_id: int, payload: dict):
    rating = max(0, min(5, int(payload.get("rating", 0))))
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO notes VALUES (?, ?, ?)",
            (version_id, payload.get("note", ""), rating)
        )
    export_library()
    return {"saved": True}


@app.get("/api/export", response_class=PlainTextResponse)
def export_api(
    base: str = "", search: str = "",
    installed: bool = False, format: str = "md",
    compact: bool = False, version_id: int = 0
):
    entries = catalogue(base, search, installed)
    if version_id:
        entries = [
            e for e in entries
            if e["version_id"] == version_id
        ]
    if format == "json":
        return json.dumps(entries, indent=2, ensure_ascii=False)
    return markdown(entries, compact)


def main():
    parser = argparse.ArgumentParser(prog="modelmoth")
    parser.add_argument(
        "command",
        choices=[
            "serve", "import", "scan", "list",
            "search", "inspect", "export", "refresh"
        ]
    )
    parser.add_argument("query", nargs="*")
    parser.add_argument("--base", default="")
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--format", choices=["md", "json"], default="md")
    parser.add_argument("--group-by", default="base")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--port", type=int, default=8782)
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn
        uvicorn.run(app, host="127.0.0.1", port=args.port)
        return

    if args.command == "import":
        for url in args.query:
            try:
                print(json.dumps(import_model(url)))
            except Exception as exc:
                print(f"Import failed: {url}: {exc}")
        export_library()
        return

    if args.command == "refresh":
        with db() as con:
            ids = [
                r["id"] for r in con.execute("SELECT id FROM models")
            ]
        for mid in ids:
            try:
                print(json.dumps(import_model(str(mid))))
            except Exception as exc:
                print(f"Refresh failed: {mid}: {exc}")
        export_library()
        return

    if args.command == "scan":
        print(json.dumps(scan(), indent=2))
        export_library()
        return

    entries = catalogue(
        args.base, " ".join(args.query), args.installed
    )

    if args.command == "list":
        previous = None
        for e in entries:
            if e["family"] != previous:
                previous = e["family"]
                print(f"\n=== {previous} ===")
            status = "installed" if e["installed"] else "unmatched"
            print(f"{e['name']} | {e['version']} | {status}")
    elif args.format == "json":
        print(json.dumps(entries, indent=2, ensure_ascii=False))
    else:
        print(markdown(entries, args.compact))




# AUTOMATIC CIVITAI DISCOVERY

def discover_local_models(progress=None, retry=False):
    import sqlite3
    import time
    import requests
    from datetime import datetime, timezone

    scan_result = scan()

    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS discovery_cache (
                sha256 TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                model_id INTEGER,
                message TEXT,
                checked_at TEXT
            )
        """)

        files = [
            dict(row) for row in con.execute(
                "SELECT path, sha256 FROM local_files"
            )
        ]

        cached = {
            row["sha256"]: dict(row)
            for row in con.execute(
                "SELECT * FROM discovery_cache"
            )
        }

    known = set()

    with db() as con:
        for row in con.execute("SELECT raw FROM models"):
            raw = json.loads(row["raw"])

            for version in raw.get("modelVersions", []):
                for file in version.get("files", []):
                    digest = (file.get("hashes") or {}).get(
                        "SHA256", ""
                    )
                    if digest:
                        known.add(digest.lower())

    report = {
        "files": len(files),
        "already_known": 0,
        "discovered": 0,
        "unidentified": 0,
        "cached_misses": 0,
        "errors": [],
        "models": [],
        "scan": scan_result
    }

    imported_ids = set()
    processed = set()

    def remember(digest, status, model_id=None, message=""):
        with db() as con:
            con.execute("""
                INSERT OR REPLACE INTO discovery_cache
                (sha256, status, model_id, message, checked_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                digest,
                status,
                model_id,
                message,
                datetime.now(timezone.utc).isoformat()
            ))

    from moth_progress import report as emit_progress, waiting

    for index, file in enumerate(files, 1):
        emit_progress(
            index - 1, len(files),
            "Discovering model metadata",
            force=True,
        )
        digest = (file["sha256"] or "").lower()
        filename = Path(file["path"]).name

        if not digest:
            continue

        if progress:
            progress(index, len(files), filename)

        if digest in processed:
            continue

        processed.add(digest)

        if digest in known:
            report["already_known"] += 1
            continue

        previous = cached.get(digest)

        if (
            not retry
            and previous
            and previous["status"] == "not_found"
        ):
            report["cached_misses"] += 1
            continue

        try:
            version = api_get(
                f"/model-versions/by-hash/{digest}"
            )

            model_id = version.get("modelId")

            if not model_id:
                raise ValueError(
                    "Civitai returned no parent model ID"
                )

            if model_id not in imported_ids:
                result = import_model(str(model_id))
                imported_ids.add(model_id)

                report["models"].append(
                    result.get("name", str(model_id))
                )

            remember(digest, "found", model_id)
            report["discovered"] += 1

            for item in version.get("files", []):
                value = (item.get("hashes") or {}).get(
                    "SHA256", ""
                )
                if value:
                    known.add(value.lower())

        except requests.HTTPError as exc:
            response = exc.response
            status = (
                response.status_code
                if response is not None else None
            )

            if status == 404:
                remember(digest, "not_found")
                report["unidentified"] += 1

            elif status in (401, 403, 429):
                report["errors"].append(
                    f"{filename}: HTTP {status}; "
                    "discovery stopped to avoid repeated failures"
                )
                break

            else:
                report["errors"].append(
                    f"{filename}: {exc}"
                )

        except Exception as exc:
            report["errors"].append(
                f"{filename}: {exc}"
            )

        time.sleep(0.35)

    waiting("Exporting discovery results…")
    export_library()

    return report




# MODELMOTH MULTI-CATEGORY SCANNER

def scan():
    import intake
    import model_types

    paths, defaults = intake.model_paths()
    categories = model_types.scan_categories()

    cache = intake.load_cache()
    seen = set()
    scanned_roots = set()
    count = 0
    hashed = 0
    errors = []

    with db() as con:
        previous = {
            row["path"]: dict(row)
            for row in con.execute(
                "SELECT * FROM local_files"
            )
        }

    for category, extensions in categories.items():
        for folder in paths.get(category, []):
            folder = Path(folder).resolve()

            if not folder.is_dir():
                continue

            scanned_roots.add(folder)

            for path in model_types.candidates(
                folder, extensions
            ):
                name = str(path.resolve())

                if name in seen:
                    continue

                seen.add(name)

                try:
                    stat = path.stat()
                    old = previous.get(name)

                    if (
                        old
                        and old["size"] == stat.st_size
                        and old["mtime"] == stat.st_mtime
                    ):
                        count += 1
                        continue

                    digest = intake.hash_file(path, cache)

                    with db() as con:
                        con.execute(
                            """
                            INSERT OR REPLACE INTO local_files
                            VALUES (?, ?, ?, ?)
                            """,
                            (
                                name, digest,
                                stat.st_size, stat.st_mtime
                            )
                        )

                    count += 1
                    hashed += 1

                except Exception as exc:
                    errors.append(f"{name}: {exc}")

    # Only prune missing files from accessible roots.
    # Never discard records for offline storage.

    with db() as con:
        for name in previous.keys() - seen:
            path = Path(name)

            if any(
                path.is_relative_to(folder)
                for folder in scanned_roots
            ) and not path.exists():
                con.execute(
                    "DELETE FROM local_files WHERE path=?",
                    (name,)
                )

    intake.save_cache(cache)

    return {
        "files": count,
        "newly_hashed": hashed,
        "matched_versions": len(
            catalogue(installed=True)
        ),
        "errors": errors,
        "scanned_roots": sorted(
            str(p) for p in scanned_roots
        )
    }


if __name__ == "__main__":
    main()


# MODELMOTH UNIVERSAL CATALOGUE

_native_import_model = import_model
_native_catalogue = catalogue


def import_model(url):
    from urllib.parse import urlparse
    import providers
    import universal_catalogue

    url = str(url).strip()

    host = urlparse(url).hostname

    if host in {
        "huggingface.co", "www.huggingface.co",
        "github.com", "www.github.com"
    }:
        return universal_catalogue.store(
            providers.lookup(url)
        )

    return _native_import_model(url)


def catalogue(*args, **kwargs):
    import universal_catalogue

    return universal_catalogue.enrich(
        _native_catalogue(*args, **kwargs)
    )


def refresh_catalogued_model(mid):
    if int(mid) >= 0:
        return _native_import_model(str(mid))

    with db() as con:
        row = con.execute(
            "SELECT raw FROM models WHERE id = ?",
            (mid,)
        ).fetchone()

    if not row:
        raise ValueError("Model no longer exists")

    record = json.loads(row["raw"])
    source = record.get("_source_url")

    if not source:
        return {"name": record["name"], "versions": 0}

    return import_model(source)



# MODELMOTH CATALOGUE CONFIGURATION SNAPSHOT

from functools import wraps

_catalogue_without_snapshot = catalogue


@wraps(_catalogue_without_snapshot)
def catalogue(*args, **kwargs):
    import local_inventory

    with local_inventory.configuration_snapshot():
        return _catalogue_without_snapshot(*args, **kwargs)
