
"""Hugging Face model-card illustrations."""

import re
import requests
from urllib.parse import urlparse, urljoin, quote
from bs4 import BeautifulSoup

MAX_IMAGES = 40
MAX_CARD_BYTES = 2 * 1024 * 1024

def repository(entry):
    url = str(entry.get("url") or "")
    parsed = urlparse(url)

    if parsed.hostname != "huggingface.co":
        return None

    parts = parsed.path.strip("/").split("/")

    if len(parts) < 2:
        return None

    if not all(
        re.fullmatch(r"[A-Za-z0-9_.-]+", part)
        and part not in (".", "..")
        for part in parts[:2]
    ):
        return None

    return "/".join(parts[:2])

def image_host(url):
    parsed = urlparse(url)
    host = parsed.hostname or ""

    return parsed.scheme == "https" and (
        host == "huggingface.co"
        or host.endswith(".huggingface.co")
        or host == "hf.co"
        or host.endswith(".hf.co")
    )

def card_images(repo):
    base = (
        "https://huggingface.co/"
        + repo + "/resolve/main/"
    )

    with requests.get(
        base + "README.md",
        timeout=(10, 30),
        stream=True
    ) as response:
        response.raise_for_status()

        data = bytearray()

        for chunk in response.iter_content(65536):
            data.extend(chunk)

            if len(data) > MAX_CARD_BYTES:
                raise ValueError("Model card exceeds size limit")

    markdown = data.decode("utf-8", errors="replace")

    soup = BeautifulSoup(markdown, "html.parser")

    candidates = [
        tag.get("src", "")
        for tag in soup.find_all("img")
    ]

    candidates += re.findall(
        r"!\[[^\]]*\]\(\s*<?([^)\s>]+)",
        markdown
    )

    results = []
    seen = set()

    for value in candidates:
        if not value:
            continue

        url = urljoin(base, value)

        url = url.replace("/blob/", "/resolve/", 1)

        if not image_host(url):
            continue

        path = urlparse(url).path.lower()

        if not path.endswith((
            ".png", ".jpg", ".jpeg", ".webp",
            ".gif", ".bmp"
        )):
            continue

        if any(
            token in path
            for token in (
                "badge", "shields.io",
                "favicon", "logo."
            )
        ):
            continue

        if url in seen:
            continue

        seen.add(url)
        results.append(url)

        if len(results) >= MAX_IMAGES:
            break

    return results

def refresh(entry):
    import gallery

    repo = repository(entry)

    if not repo:
        raise ValueError(
            "No Hugging Face repository URL is recorded."
        )

    model_id = entry["model_id"]
    version_id = entry["version_id"]

    folder = gallery.directory(model_id, version_id)

    records = {
        record["key"]: record
        for record in gallery.read(model_id, version_id)
    }

    for url in card_images(repo):
        key = gallery.image_key(url)

        record = records.get(key)

        if record is None:
            record = gallery.normalize(
                {"url": url, "type": "image"},
                "Creator"
            )

        if record is None:
            continue

        record["provider"] = "huggingface"
        record["repository"] = repo

        try:
            record["thumbnail"] = gallery.cache_thumbnail(
                folder, record
            )

            record["error"] = ""

        except Exception as exc:
            record["error"] = str(exc)

        records[key] = record

    result = list(records.values())

    gallery.save(model_id, version_id, result)
    gallery.export_context()

    return result
