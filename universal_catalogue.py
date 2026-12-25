"""Provider-independent catalogue identities for ModelMoth."""

import json
import html
from pathlib import Path
from datetime import datetime, timezone

import model_types


EXTENSIONS = {
    ".safetensors", ".gguf", ".ckpt", ".pt",
    ".pth", ".bin", ".sft", ".onnx",
    ".pt2", ".pkl"
}


def ensure_schema(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS provider_identities (
            id INTEGER PRIMARY KEY CHECK(id < 0),
            provider TEXT NOT NULL,
            external_key TEXT NOT NULL,
            UNIQUE(provider, external_key)
        )
    """)


def identity(con, provider, key):
    ensure_schema(con)

    row = con.execute("""
        SELECT id FROM provider_identities
        WHERE provider = ? AND external_key = ?
    """, (provider, key)).fetchone()

    if row:
        return row[0]

    value = con.execute("""
        SELECT MIN(id) FROM provider_identities
    """).fetchone()[0]

    new_id = min(value or 0, 0) - 1

    con.execute("""
        INSERT INTO provider_identities
        VALUES (?, ?, ?)
    """, (new_id, provider, key))

    return new_id


def file_kind(filename, record):
    if record.get("provider") == "local":
        return record.get("kind")

    parts = Path(filename).parts

    for kind, spec in model_types.MODEL_TYPES.items():
        if spec["category"] in parts:
            return kind

    if "unet" in parts:
        return "diffusion_model"

    if "clip" in parts:
        return "text_encoder"

    name = filename.lower()

    for token, kind in [
        ("lora", "lora"),
        ("controlnet", "controlnet"),
        ("clip_vision", "vision_encoder"),
        ("vae", "vae"),
        ("qwen_image_edit", "diffusion_model"),
        ("checkpoint", "checkpoint"),
    ]:
        if token in name:
            return kind

    return model_types.normalize(record.get("kind"))


def base_family(record):
    # Preserve explicit family assignments for local models.
    if record.get("provider") == "local":
        return record.get("base_model") or "Unknown"

    hints = " ".join([
        str(record.get("name") or ""),
        str(record.get("base_model") or ""),
        str(record.get("tags") or "")
    ]).lower()

    for token, label in [
        ("qwen-image", "Qwen Image"),
        ("qwen_image", "Qwen Image"),
        ("flux", "FLUX"),
        ("sdxl", "SDXL"),
        ("illustrious", "Illustrious"),
        ("pony", "Pony"),
        ("z-image", "Z-Image"),
        ("stable-diffusion-3", "SD3"),
    ]:
        if token in hints:
            return label

    return "Unknown"


def store(record):
    import loom

    provider = record["provider"]

    if provider == "civitai":
        raise ValueError("Use the native Civitai importer")

    external = record.get("external_id")

    if not external:
        raise ValueError("Provider identity required")

    files = [
        f for f in record.get("files", [])
        if Path(f["filename"]).suffix.lower() in EXTENSIONS
    ]

    selected = record.get("selected_filename")

    if selected:
        files = [
            f for f in files
            if f["filename"] == selected
            or f["filename"].startswith(selected + "/")
        ]

    if not files:
        raise ValueError("No supported model files found")

    groups = {}

    for item in files:
        kind = file_kind(item["filename"], record)
        groups.setdefault(kind or "unknown", []).append(item)

    version_count = 0

    with loom.db() as con:
        con.execute("BEGIN IMMEDIATE")
        ensure_schema(con)

        for kind, items in groups.items():
            label = model_types.MODEL_TYPES.get(
                kind, {}
            ).get("label", "Unclassified")

            mid = identity(
                con, provider,
                f"model:{external}:{kind}"
            )

            old = con.execute(
                "SELECT raw FROM models WHERE id = ?",
                (mid,)
            ).fetchone()

            versions = {}

            if old:
                previous = json.loads(old[0])

                versions = {
                    v["id"]: v
                    for v in previous.get("modelVersions", [])
                }

            for item in items:
                filename = item["filename"]

                vid = identity(
                    con, provider,
                    f"version:{external}:{filename}"
                )

                digest = item.get("sha256")

                versions[vid] = {
                    "id": vid,
                    "name": Path(filename).stem,
                    "baseModel": base_family(record),
                    "trainedWords": [],
                    "description": (
                        "<p>Published file: "
                        + html.escape(filename)
                        + "</p>"
                    ),
                    "images": [],
                    "files": [{
                        "name": filename,
                        "hashes": (
                            {"SHA256": digest}
                            if digest else {}
                        ),
                        "downloadUrl": item.get("url"),
                        "sizeKB": (
                            (item.get("size") or 0) / 1024
                        )
                    }]
                }

                version_count += 1

            description = record.get("description") or ""

            source = record.get("source_url") or ""

            header = (
                f"<p>Source: {html.escape(provider)}</p>"
                f"<p>Repository: {html.escape(external)}</p>"
                f"<p>Licence: "
                f"{html.escape(str(record.get('license') or 'Unknown'))}"
                f"</p>"
                f"<p>{html.escape(source)}</p>"
            )

            model = {
                "id": mid,
                "name": record["name"] + " · " + label,
                "type": label,
                "creator": {
                    "username": record.get("author") or "Unknown"
                },
                "description": (
                    header + "<pre>"
                    + html.escape(description)
                    + "</pre>"
                ),
                "tags": record.get("tags") or [],
                "modelVersions": list(versions.values()),
                "_provider": provider,
                "_source_url": source,
                "_external_id": external,
                "_revision": record.get("revision"),
                "_kind": kind,
                "_license": record.get("license"),
                "_provider_metadata": record
            }

            con.execute("""
                INSERT INTO models
                (id, name, type, raw, updated)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    type = excluded.type,
                    raw = excluded.raw,
                    updated = excluded.updated
            """, (
                mid,
                model["name"],
                label,
                json.dumps(
                    model, ensure_ascii=False, default=str
                ),
                datetime.now(timezone.utc).isoformat()
            ))

    return {
        "name": record["name"],
        "versions": version_count,
        "provider": provider
    }


def enrich(entries):
    import loom

    with loom.db() as con:
        rows = con.execute("""
            SELECT id, raw FROM models WHERE id < 0
        """).fetchall()

    records = {
        row["id"]: json.loads(row["raw"])
        for row in rows
    }

    for entry in entries:
        record = records.get(entry["model_id"])

        if not record:
            entry["provider"] = "civitai"
            continue

        source = record.get("_source_url") or ""

        entry.update({
            "provider": record["_provider"],
            "source_url": source,
            "url": source,
            "external_id": record["_external_id"],
            "license": record.get("_license"),
            "revision": record.get("_revision"),
            "kind": record.get("_kind"),
        })

        entry["workflow_context"] = (
            model_types.workflow_context(
                record.get("_kind")
            )
        )

    return entries


# MODELMOTH LOCAL COMPONENT ENRICHMENT

_provider_enrich = enrich


def enrich(entries):
    from local_inventory import enrich_components
    return enrich_components(_provider_enrich(entries))
