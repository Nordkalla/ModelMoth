"""Adapter for ModelMoth's existing Civitai integration."""

import intake


def lookup_hash(sha256):
    remote = intake.civitai_lookup(sha256)

    if not remote:
        return None

    return {
        "provider": "civitai",
        "external_id": str(remote["model_id"]),
        "source_url": (
            "https://civitai.com/models/"
            + str(remote["model_id"])
        ),
        "kind": remote.get("type"),
        "base_model": remote.get("base"),
        "sha256": sha256,
        "raw": remote,
    }
