"""Offline metadata provider."""

from pathlib import Path
import classifier


def lookup(path):
    path = Path(path).expanduser()
    result = classifier.classify(path)

    return {
        "provider": "local",
        "external_id": None,
        "name": path.stem,
        "author": None,
        "source_url": None,
        "description": "",
        "license": None,
        "base_model": result.get("family"),
        "kind": result.get("kind"),
        "classification": result,
        "files": [{
            "filename": path.name,
            "size": result.get("size"),
            "path": str(path),
        }]
    }
