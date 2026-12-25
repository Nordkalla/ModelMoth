"""GitHub repository and release metadata."""

import base64
import os
import requests
from urllib.parse import urlparse


def lookup(url):
    parsed = urlparse(url)

    if parsed.hostname not in {
        "github.com", "www.github.com"
    }:
        raise ValueError("Not a GitHub URL")

    parts = [p for p in parsed.path.split("/") if p]

    if len(parts) < 2:
        raise ValueError("Expected a GitHub repository")

    repo = "/".join(parts[:2]).removesuffix(".git")

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ModelMoth"
    }

    token = os.environ.get("GITHUB_TOKEN")

    if token:
        headers["Authorization"] = f"Bearer {token}"

    base = f"https://api.github.com/repos/{repo}"

    def get(suffix="", optional=False):
        response = requests.get(
            base + suffix,
            headers=headers,
            timeout=20
        )

        if optional and response.status_code == 404:
            return {}

        response.raise_for_status()
        return response.json()

    info = get()
    readme = get("/readme", optional=True)

    description = info.get("description") or ""

    if readme.get("encoding") == "base64":
        description = base64.b64decode(
            readme.get("content", "")
        ).decode("utf-8", errors="replace")[:500_000]

    release = get("/releases/latest", optional=True)

    files = []

    for asset in release.get("assets", []):
        digest = asset.get("digest") or ""

        files.append({
            "filename": asset["name"],
            "size": asset.get("size"),
            "url": asset.get("browser_download_url"),
            "sha256": (
                digest.removeprefix("sha256:")
                if digest.startswith("sha256:")
                else None
            )
        })

    return {
        "provider": "github",
        "external_id": repo,
        "name": info.get("name"),
        "author": info.get("owner", {}).get("login"),
        "source_url": info.get("html_url"),
        "description": description,
        "license": (
            info.get("license") or {}
        ).get("spdx_id"),
        "revision": release.get("tag_name"),
        "release_notes": release.get("body"),
        "tags": info.get("topics", []),
        "files": files,
    }
