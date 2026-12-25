
"""Cover selection and incremental gallery building."""

from pathlib import Path
import gallery
import hf_gallery
from moth_progress import report

ROOT = Path(__file__).resolve().parent
PLACEHOLDER = ROOT / "assets/gallery-placeholder.svg"


def records(entry):
    return gallery.read(entry["model_id"], entry["version_id"])


def ranked(items):
    return sorted(
        items,
        key=lambda r: (
            not r.get("cover", False),
            not r.get("favourite", False)
        )
    )


def thumbnail(record):
    path = record.get("thumbnail")
    if path and Path(path).is_file():
        return path
    return None


def cover(entry):
    try:
        for record in ranked(records(entry)):
            path = thumbnail(record)
            if path:
                return path
    except Exception:
        pass

    return str(PLACEHOLDER)


def set_cover(entry, key):
    items = records(entry)
    for record in items:
        record["cover"] = record["key"] == key

    gallery.save(
        entry["model_id"], entry["version_id"], items
    )


def build_one(entry):
    mid = entry["model_id"]
    vid = entry["version_id"]
    items = records(entry)
    folder = gallery.directory(mid, vid)

    preferred = ranked(items)

    if preferred and thumbnail(preferred[0]):
        return "Cached"

    if not items:
        repo = hf_gallery.repository(entry)

        if repo:
            images = [
                {"url": url, "type": "image"}
                for url in hf_gallery.card_images(repo)
            ]

        elif (
            entry.get("provider", "civitai") == "civitai"
            and int(mid) > 0 and int(vid) > 0
        ):
            import loom

            version = loom.api_get(
                f"/model-versions/{vid}"
            )
            images = version.get("images") or []

        else:
            return "No remote gallery"

        seen = set()

        for image in images:
            record = gallery.normalize(image, "Creator")
            if record and record["key"] not in seen:
                items.append(record)
                seen.add(record["key"])

    if not items:
        return "No artwork"

    errors = []

    for record in ranked(items):
        try:
            if not thumbnail(record):
                record["thumbnail"] = gallery.cache_thumbnail(
                    folder, record
                )

            record["error"] = ""
            gallery.save(mid, vid, items)
            return "Built"

        except Exception as exc:
            record["error"] = str(exc)
            errors.append(str(exc))

    gallery.save(mid, vid, items)
    raise RuntimeError("; ".join(errors))


def build(entries):
    results = []
    seen = set()
    unique = []

    for entry in entries:
        key = (entry["model_id"], entry["version_id"])
        if key not in seen:
            unique.append(entry)
            seen.add(key)

    total = len(unique)

    for number, entry in enumerate(unique, 1):
        name = entry["name"]

        report(
            number - 1, total,
            f"Building gallery · {name}",
            force=True
        )

        try:
            status = build_one(entry)
            results.append(f"{name}: {status}")

        except Exception as exc:
            results.append(f"{name}: Error: {exc}")

        report(number, total, "Building gallery", force=True)

    return results
