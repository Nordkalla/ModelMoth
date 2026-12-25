"""Hugging Face model metadata provider."""

from urllib.parse import urlparse, unquote, quote
from huggingface_hub import HfApi, hf_hub_download
from pathlib import Path

api = HfApi()


def parse_url(url):
    parsed = urlparse(url)

    if parsed.hostname not in {
        "huggingface.co", "www.huggingface.co"
    }:
        raise ValueError("Not a Hugging Face URL")

    parts = [
        unquote(p)
        for p in parsed.path.split("/") if p
    ]

    if len(parts) < 2:
        raise ValueError("Expected an owner/model repository")

    if parts[0] in {"datasets", "spaces"}:
        raise ValueError("Expected a model repository")

    repo = "/".join(parts[:2])
    revision = None
    filename = None

    if len(parts) >= 4 and parts[2] in {
        "blob", "resolve", "tree"
    }:
        revision = parts[3]

        if len(parts) > 4:
            filename = "/".join(parts[4:])

    return repo, revision, filename


def lookup(url, include_readme=True):
    repo, revision, filename = parse_url(url)

    info = api.model_info(
        repo,
        revision=revision,
        files_metadata=True
    )

    card = (
        info.card_data.to_dict()
        if info.card_data else {}
    )

    files = []

    for item in info.siblings or []:
        lfs = getattr(item, "lfs", None)

        files.append({
            "filename": item.rfilename,
            "size": getattr(item, "size", None),
            "sha256": getattr(lfs, "sha256", None),
            "url": (
                f"https://huggingface.co/{repo}/resolve/"
                f"{info.sha or revision or 'main'}/"
                f"{quote(item.rfilename, safe='/')}"
            )
        })

    readme = ""

    if include_readme:
        try:
            path = hf_hub_download(
                repo_id=repo,
                filename="README.md",
                revision=info.sha or revision
            )

            with Path(path).open(
                encoding="utf-8", errors="replace"
            ) as handle:
                readme = handle.read(500_000)

        except Exception:
            pass

    return {
        "provider": "huggingface",
        "external_id": repo,
        "revision": info.sha,
        "name": repo.split("/")[-1],
        "author": info.author or repo.split("/")[0],
        "source_url": f"https://huggingface.co/{repo}",
        "selected_filename": filename,
        "description": readme,
        "license": card.get("license"),
        "base_model": card.get("base_model"),
        "pipeline": info.pipeline_tag,
        "library": info.library_name,
        "tags": info.tags or [],
        "downloads": info.downloads,
        "likes": info.likes,
        "files": files,
        "card": card,
    }


def match_file(record, filename, sha256=None):
    files = record.get("files", [])

    if sha256:
        matches = [
            f for f in files
            if f.get("sha256")
            and f["sha256"].lower() == sha256.lower()
        ]

        if matches:
            return {
                "confidence": "Hash verified",
                "files": matches
            }

    matches = [
        f for f in files
        if Path(f["filename"]).name == filename
    ]

    if matches:
        return {
            "confidence": "Filename match only",
            "files": matches
        }

    return {
        "confidence": "Unmatched",
        "files": []
    }
