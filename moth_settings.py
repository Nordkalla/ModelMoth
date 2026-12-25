"""Persistent ModelMoth preferences."""

import json
import os
from pathlib import Path

FILE = (
    Path(__file__).resolve().parent
    / "library"
    / "settings.json"
)


def load():
    if not FILE.exists():
        return {}

    return json.loads(FILE.read_text())


def save(settings):
    FILE.parent.mkdir(parents=True, exist_ok=True)

    temporary = FILE.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(settings, indent=2)
    )

    temporary.replace(FILE)


def expand(value):
    return Path(
        os.path.expandvars(value)
    ).expanduser().resolve()


def downloads():
    return expand(
        load().get("downloads") or "~/Downloads"
    )


def categories():
    import model_types

    return sorted({
        spec["category"]
        for spec in model_types.MODEL_TYPES.values()
        if spec.get("category")
    })


def resolve(native, settings=None):
    settings = load() if settings is None else settings

    root = settings.get("models_root", "").strip()

    if root:
        root = expand(root)

        if not root.is_dir():
            raise ValueError(
                f"Model directory unavailable: {root}"
            )

        paths = {}
        defaults = {}

        for category in categories():
            destination = root / category

            aliases = {
                "diffusion_models": "unet",
                "text_encoders": "clip"
            }

            alias = aliases.get(category)

            if (
                alias
                and not destination.exists()
                and (root / alias).is_dir()
            ):
                destination = root / alias

            paths[category] = [destination]
            defaults[category] = destination

    else:
        paths, defaults = native()

    for category, value in settings.get(
        "overrides", {}
    ).items():

        if not value.strip():
            continue

        destination = expand(value)

        defaults[category] = destination

        paths[category] = [
            destination,
            *[
                p for p in paths.get(category, [])
                if p != destination
            ]
        ]

    return paths, defaults
