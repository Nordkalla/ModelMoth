"""Global collection of favourited gallery illustrations."""

import argparse
import json
from pathlib import Path

import gallery
import loom

ROOT = Path(__file__).resolve().parent


def collection(base="", model=""):
    catalogue = {
        (str(e["model_id"]), str(e["version_id"])): e
        for e in loom.catalogue()
    }

    result = []

    for path in sorted(gallery.CACHE.glob("*/*/metadata.json")):
        mid = path.parent.parent.name
        vid = path.parent.name

        entry = catalogue.get((mid, vid), {})

        family = entry.get("family") or "Unknown"
        name = entry.get("name") or f"Model {mid}"

        if base and base.lower() not in family.lower():
            continue

        if model and model.lower() not in name.lower():
            continue

        for image in json.loads(path.read_text()):
            if not image.get("favourite"):
                continue

            result.append({
                "model_id": int(mid),
                "version_id": int(vid),
                "model_name": name,
                "version": entry.get("version", vid),
                "family": family,
                "base_model": entry.get("base_model", "Unknown"),
                "model_url": entry.get(
                    "url", f"https://civitai.com/models/{mid}"
                ),
                "image": image
            })

    return sorted(
        result,
        key=lambda r: (
            r["family"].lower(),
            r["model_name"].lower(),
            r["version"]
        )
    )


def markdown(rows):
    lines = ["# ModelMoth Favourites", ""]

    for row in rows:
        image = row["image"]

        lines.extend([
            f"## {row['model_name']} · {row['version']}",
            "",
            f"- Base architecture: {row['base_model']}",
            f"- Model ID: {row['model_id']}",
            f"- Version ID: {row['version_id']}",
            f"- Source: {image.get('source', 'Unknown')}",
            f"- Image: {image.get('url', '')}",
            f"- Dimensions: {image.get('width')} × {image.get('height')}",
            "",
            "### Generation metadata",
            "",
            "```json",
            json.dumps(
                image.get("meta") or {},
                indent=2,
                ensure_ascii=False
            ),
            "```",
            ""
        ])

    return "\n".join(lines)


def export():
    rows = collection()

    (ROOT / "library" / "favourites.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False)
    )

    (ROOT / "library" / "favourites.md").write_text(
        markdown(rows)
    )

    return rows


def remove(row):
    mid = row["model_id"]
    vid = row["version_id"]
    key = row["image"]["key"]

    records = gallery.read(mid, vid)

    for image in records:
        if image["key"] == key:
            image["favourite"] = False

    gallery.save(mid, vid, records)
    gallery.export_context()
    export()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="")
    parser.add_argument("--model", default="")
    parser.add_argument(
        "--format", choices=["md", "json"], default="md"
    )
    args = parser.parse_args()

    rows = collection(args.base, args.model)

    print(
        json.dumps(rows, indent=2, ensure_ascii=False)
        if args.format == "json"
        else markdown(rows)
    )
