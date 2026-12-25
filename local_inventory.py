
"""Local component identification without loading model weights."""

from pathlib import Path
from functools import lru_cache

import classifier
import model_types


def configured_roots():
    import intake

    paths, _ = intake.model_paths()

    categories = {
        spec["category"]: kind
        for kind, spec in model_types.MODEL_TYPES.items()
    }

    categories.update({
        "unet": "diffusion_model",
        "clip": "text_encoder",
    })

    roots = []

    for category, folders in paths.items():
        kind = categories.get(category)

        if kind:
            for folder in folders:
                roots.append((Path(folder).resolve(), kind))

    return sorted(
        roots,
        key=lambda item: len(item[0].parts),
        reverse=True
    )


def inspect_cached(filename, size, mtime, engine=None):
    import inventory_cache

    if engine is None:
        engine = inventory_cache.revision()

    return inventory_cache.inspect(filename, engine)


# Preserve compatibility with existing repair tools.
inspect_cached.cache_clear = lambda: None


def identify(filename, roots, engine=None):
    path = Path(filename).resolve()

    if not path.is_file():
        return None

    folder_kind = None

    for root, kind in roots:
        if path.is_relative_to(root):
            folder_kind = kind
            break

    stat = path.stat()

    try:
        info = inspect_cached(
            str(path),
            stat.st_size,
            stat.st_mtime_ns,
            engine
        )
    except Exception:
        info = {}

    detected = info.get("kind")

    if info.get("complete") is False:
        return {
            "path": str(path),
            "kind": None,
            "complete": False,
            "confidence": "Invalid or incomplete",
        }

    # Configured folders describe the intended loader.
    # Keep structural disagreements visible.
    kind = folder_kind or detected

    return {
        "path": str(path),
        "kind": kind,
        "folder_kind": folder_kind,
        "tensor_kind": detected,
        "complete": info.get("complete"),
        "family_hint": info.get("family", "Unknown"),
        "confidence": (
            "Folder and tensor structure agree"
            if folder_kind and detected == folder_kind
            else "Configured installation category"
            if folder_kind
            else info.get("confidence", "Unknown")
        ),
        "classification_conflict": bool(
            folder_kind
            and detected
            and detected != folder_kind
            and info.get("confidence") == "High"
        ),
    }


def enrich_components(entries):
    try:
        roots = configured_roots()
    except Exception:
        roots = []

    import inventory_cache
    engine = inventory_cache.revision()

    for entry in entries:
        entry["provider_type"] = entry.get("type")
        entry["provider_base_model"] = entry.get("base_model")

        components = []

        for filename in entry.get("local_files", []):
            try:
                component = identify(filename, roots, engine)
            except OSError:
                continue

            if component:
                components.append(component)

        entry["local_components"] = components

        valid = [
            component for component in components
            if component.get("kind")
            and component.get("complete") is not False
        ]

        if not valid:
            continue

        provider_kind = model_types.normalize(
            entry.get("type")
        )

        kinds = {component["kind"] for component in valid}

        # Prefer the primary generative model in mixed listings.
        if len(kinds) == 1:
            effective = next(iter(kinds))

        elif provider_kind in kinds:
            effective = provider_kind

        elif (
            "diffusion_model" in kinds
            and kinds <= {"diffusion_model", "vae", "text_encoder"}
        ):
            effective = "diffusion_model"

        else:
            entry["mixed_component_types"] = True
            continue

        entry["kind"] = effective
        entry["type"] = model_types.MODEL_TYPES[effective]["label"]

        entry["primary_local_files"] = [
            component["path"]
            for component in valid
            if component["kind"] == effective
        ]

        entry["workflow_context"] = (
            model_types.workflow_context(effective)
        )

    return entries


# MODELMOTH MANUAL IDENTITY RESOLUTION

_automatic_enrich_components = enrich_components


def enrich_components(entries):
    from identity_resolver import apply_entries

    return apply_entries(
        _automatic_enrich_components(entries)
    )


# MODELMOTH SCOPED CONFIGURATION CACHE

from contextvars import ContextVar
from contextlib import contextmanager

_root_snapshot = ContextVar(
    "inventory_root_snapshot", default=None
)

_uncached_configured_roots = configured_roots


def configured_roots():
    snapshot = _root_snapshot.get()

    if snapshot is not None:
        return list(snapshot)

    return _uncached_configured_roots()


@contextmanager
def configuration_snapshot():
    existing = _root_snapshot.get()

    if existing is not None:
        yield
        return

    snapshot = tuple(_uncached_configured_roots())
    token = _root_snapshot.set(snapshot)

    try:
        yield
    finally:
        _root_snapshot.reset(token)
