import json
import hashlib
import os
import requests
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
from PIL import Image
from io import BytesIO

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "library" / "gallery"
CACHE.mkdir(parents=True, exist_ok=True)

MAX_IMAGE_BYTES = 40 * 1024 * 1024


def directory(model_id, version_id):
    path = CACHE / str(int(model_id)) / str(int(version_id))
    path.mkdir(parents=True, exist_ok=True)

    for name in ("thumbnails", "originals"):
        (path / name).mkdir(exist_ok=True)

    return path


def read(model_id, version_id):
    path = directory(model_id, version_id) / "metadata.json"

    if path.exists():
        return json.loads(path.read_text())

    return []


def save(model_id, version_id, records):
    path = directory(model_id, version_id) / "metadata.json"
    temp = path.with_suffix(".tmp")

    temp.write_text(
        json.dumps(records, indent=2, ensure_ascii=False)
    )

    temp.replace(path)


def image_key(url):
    return hashlib.sha256(url.encode()).hexdigest()[:24]


def allowed_url(url):
    from hf_gallery import image_host

    parsed = urlparse(url)
    host = parsed.hostname or ""

    return image_host(url) or (
        parsed.scheme == "https"
        and (
            host == "civitai.com"
            or host.endswith(".civitai.com")
        )
    )


def download(url):
    from urllib.parse import urljoin

    current = url

    for attempt in range(6):
        if not allowed_url(current):
            raise ValueError(
                "Unrecognized image host: " + current
            )

        with requests.get(
            current,
            stream=True,
            timeout=(10, 30),
            allow_redirects=False,
            headers={
                "User-Agent": "ModelMoth/0.3",
                "Accept": "image/*"
            }
        ) as response:

            if response.is_redirect:
                location = response.headers.get("Location")

                if not location:
                    raise ValueError(
                        "Redirect missing destination"
                    )

                current = urljoin(current, location)
                continue

            response.raise_for_status()

            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if not (content_type.startswith("image/") or content_type.startswith("application/octet-stream")):
                raise ValueError(
                    "Unexpected content type: " + content_type
                )

            content = bytearray()

            for chunk in response.iter_content(65536):
                content.extend(chunk)

                if len(content) > MAX_IMAGE_BYTES:
                    raise ValueError(
                        "Image exceeds size limit"
                    )

        with Image.open(BytesIO(content)) as image:
            image.load()
            return image.convert("RGB")

    raise ValueError("Too many image redirects")



def cache_thumbnail(folder, record):
    target = folder / "thumbnails" / (
        record["key"] + ".jpg"
    )

    if not target.exists():
        image = download(record["url"])
        image.thumbnail((360, 360))

        temp = target.with_suffix(".tmp")
        image.save(temp, format="JPEG", quality=88)
        temp.replace(target)

    return str(target)


def original(model_id, version_id, record):
    folder = directory(model_id, version_id)

    target = folder / "originals" / (
        record["key"] + ".png"
    )

    if not target.exists():
        image = download(record["url"])

        temp = target.with_suffix(".tmp")
        image.save(temp, format="PNG")
        temp.replace(target)

    return str(target)


def normalize(image, source):
    url = image.get("url")

    if not url or not allowed_url(url):
        return None

    if image.get("type", "image") != "image":
        return None

    return {
        "key": image_key(url),
        "id": image.get("id"),
        "url": url,
        "source": source,
        "width": image.get("width"),
        "height": image.get("height"),
        "nsfw": image.get("nsfw"),
        "nsfwLevel": image.get("nsfwLevel"),
        "meta": image.get("meta") or {},
        "favourite": False,
        "thumbnail": "",
        "error": ""
    }


def refresh(model_id, version_id, community=False):
    import loom

    folder = directory(model_id, version_id)
    existing = read(model_id, version_id)

    records = {
        record["key"]: record
        for record in existing
    }

    version = loom.api_get(
        f"/model-versions/{version_id}"
    )

    batches = [
        ("Creator", version.get("images") or [])
    ]

    if community:
        result = loom.api_get(
            f"/images?modelVersionId={version_id}"
            "&limit=40&nsfw=false"
        )

        batches.append(
            ("Community", result.get("items") or [])
        )

    for source, images in batches:
        for image in images:
            record = normalize(image, source)

            if not record:
                continue

            key = record["key"]

            if key in records:
                previous = records[key]

                record["favourite"] = previous.get(
                    "favourite", False
                )

                record["cover"] = previous.get("cover", False)

                if previous.get("source") == "Creator":
                    record["source"] = "Creator"

            records[key] = record

    for record in records.values():
        try:
            record["thumbnail"] = cache_thumbnail(
                folder, record
            )
            record["error"] = ""

        except Exception as exc:
            record["error"] = str(exc)

    result = list(records.values())

    save(model_id, version_id, result)
    export_context()

    return result


def favourite(model_id, version_id, key):
    records = read(model_id, version_id)

    for record in records:
        if record["key"] == key:
            record["favourite"] = not record.get(
                "favourite", False
            )

    save(model_id, version_id, records)
    export_context()

    return records


def export_context():
    entries = []
    markdown = ["# ModelMoth Gallery Reference", ""]

    for path in sorted(CACHE.glob("*/*/metadata.json")):
        model_id = path.parent.parent.name
        version_id = path.parent.name

        records = json.loads(path.read_text())

        entries.append({
            "model_id": int(model_id),
            "version_id": int(version_id),
            "images": records
        })

        markdown.extend([
            f"## Model {model_id}, version {version_id}",
            ""
        ])

        for record in records:
            meta = record.get("meta") or {}

            markdown.extend([
                f"### {record['source']} example",
                f"- Image: {record['url']}",
                f"- Favourite: {record.get('favourite', False)}",
                ""
            ])

            if meta:
                markdown.extend([
                    "```json",
                    json.dumps(
                        meta,
                        indent=2,
                        ensure_ascii=False
                    ),
                    "```",
                    ""
                ])

    (ROOT / "library" / "gallery-context.json").write_text(
        json.dumps(entries, indent=2, ensure_ascii=False)
    )

    (ROOT / "library" / "gallery-context.md").write_text(
        "\n".join(markdown)
    )



# FAVOURITES EXPORT SYNC
_original_export_context = export_context

def export_context():
    _original_export_context()
    import favourites
    favourites.export()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("model_id", type=int)
    parser.add_argument("version_id", type=int)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--community", action="store_true")

    args = parser.parse_args()

    if args.refresh or args.community:
        records = refresh(
            args.model_id,
            args.version_id,
            args.community
        )
    else:
        records = read(
            args.model_id,
            args.version_id
        )

    print(json.dumps(
        records,
        indent=2,
        ensure_ascii=False
    ))
