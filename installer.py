import moth_settings
"""Universal, non-destructive model installation."""

import errno
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from datetime import datetime, timezone

import classifier
import model_types




EXTENSIONS = {
    ".safetensors", ".sft", ".gguf", ".ckpt",
    ".pt", ".pth", ".bin", ".onnx", ".pt2", ".pkl"
}


def signature(path):
    s = path.stat()
    return (
        s.st_dev, s.st_ino, s.st_size,
        s.st_mtime_ns, s.st_ctime_ns
    )


def digest_file(path):
    from moth_progress import hashing

    path = Path(path)
    total = path.stat().st_size
    processed = 0
    digest = hashlib.sha256()

    hashing(path, 0, total, force=True)

    with path.open("rb") as handle:
        for block in iter(
            lambda: handle.read(8 * 1024 * 1024), b""
        ):
            digest.update(block)
            processed += len(block)
            hashing(path, processed, total)

    return digest.hexdigest()



def catalogue_hashes():
    import loom

    index = {}

    with loom.db() as con:
        for row in con.execute("SELECT raw FROM models"):
            model = json.loads(row["raw"])

            for version in model.get("modelVersions", []):
                for item in version.get("files", []):
                    digest = (
                        item.get("hashes") or {}
                    ).get("SHA256")

                    if digest:
                        index[digest.lower()] = {
                            "kind": (
                                model.get("_kind")
                                or model_types.normalize(
                                    model.get("type")
                                )
                            ),
                            "family": version.get(
                                "baseModel", "Unknown"
                            ),
                            "provider": model.get(
                                "_provider", "civitai"
                            ),
                            "model_id": model["id"],
                        }

    return index


def installed_index(paths, cache):
    import intake
    from moth_progress import report, waiting

    index = {}
    visited = set()
    candidates = []

    waiting("Locating installed model files…")

    for folders in paths.values():
        for folder in folders:
            folder = Path(folder)

            if not folder.is_dir():
                continue

            for path in folder.rglob("*"):
                if (
                    not path.is_file()
                    or path.is_symlink()
                    or path.suffix.lower() not in EXTENSIONS
                ):
                    continue

                resolved = path.resolve()

                if resolved in visited:
                    continue

                visited.add(resolved)
                candidates.append(path)

    from parallel_hashing import hash_many

    hashes = hash_many(
        candidates, cache, "Hashing installed models"
    )

    for path in candidates:
        result = hashes[path]

        if isinstance(result, Exception):
            raise RuntimeError(
                f"Cannot index {path.name}: {result}"
            )

        digest, original = result

        if signature(path) != tuple(original):
            raise RuntimeError(
                f"Installed model changed: {path.name}"
            )

        index.setdefault(digest, []).append(str(path))

    return index



def destination_for(row, kind, defaults):
    spec = model_types.MODEL_TYPES.get(kind)

    if not spec:
        raise ValueError("Select a model type")

    category = spec["category"]

    root = defaults.get(category)

    if root is None:
        aliases = {
            "diffusion_models": "unet",
            "text_encoders": "clip",
        }

        root = defaults.get(aliases.get(category))

    if root is None:
        raise ValueError(
            f"No configured destination for {category}"
        )

    root = Path(root).expanduser().resolve()

    filename = Path(row["source"]).name

    # Keep the existing family-based organisation
    # for LoRAs and hypernetworks.
    family = row.get("family") or "Unknown"

    if (
        kind in {"lora", "hypernetwork"}
        and moth_settings.load().get(
            "organise_family", True
        )
    ):
        if family != "Unknown":
            safe = "".join(
                c for c in family
                if c.isalnum() or c in " ._-"
            ).strip(" .")

            if safe:
                return root / safe / filename

    return root / filename


def configure_row(row, kind, defaults):
    row["kind"] = kind
    row["destination"] = ""

    spec = model_types.MODEL_TYPES.get(kind, {})

    row["type"] = spec.get("label", "Unknown")

    if row.get("blocked"):
        return row

    try:
        destination = destination_for(
            row, kind, defaults
        )

        row["destination"] = str(destination)

        if destination.exists() or destination.is_symlink():
            row["status"] = "Conflict"
            row["message"] = "Destination already exists"
        else:
            row["status"] = "Ready"
            row["message"] = "Ready for installation"

    except Exception as exc:
        row["status"] = "Review"
        row["message"] = str(exc)

    return row



def resolve_family(info, provider_family=None):
    """Reconcile structural and provider evidence."""
    import model_families

    local = info.get("structural_family") or info.get("family")
    remote = str(provider_family or "").strip()

    a = model_families.classify(local)
    b = model_families.classify(remote)

    result = {
        "family": info.get("family") or "Unknown",
        "architecture": info.get("architecture"),
        "provider_family": remote or None,
        "structural_family": local,
        "training_family_confidence": "Unverified",
    }

    if a.architecture != "Unknown":
        result["architecture"] = a.architecture
        if model_families.classify(
            result["family"]
        ).architecture == "Unknown":
            result["family"] = local

    if remote.lower() in {
        "", "unknown", "other", "none", "n/a"
    }:
        return result

    if b.architecture == "Unknown":
        if a.architecture == "Unknown":
            result["family"] = remote
            result["training_family_confidence"] = "Provider declared"
        return result

    if (
        a.architecture != "Unknown"
        and a.architecture != b.architecture
    ):
        result["family_warning"] = (
            f"Structural family: {local}; provider family: {remote}"
        )
        return result

    relation = model_families.compatibility(a, b)

    if relation["status"] == "different_variant":
        result["family_warning"] = (
            f"Structural variant: {local}; provider variant: {remote}"
        )
        return result

    result["family"] = remote
    result["architecture"] = b.architecture
    result["training_family_confidence"] = "Provider declared"

    return result



def cached_classification(path, cache, revision):
    import intake

    before = signature(path)
    key = str(path.resolve())
    entry = cache.get(key, {})

    if (
        entry.get("classification_signature") == list(before)
        and entry.get("classification_revision") == revision
        and isinstance(entry.get("classification"), dict)
    ):
        return dict(entry["classification"])

    result = classifier.classify(path)

    if signature(path) != before:
        raise RuntimeError("Download is still changing")

    return result


def remember_classification(path, cache, revision, result):
    import intake

    if result.get("complete") is not True:
        return

    if any(
        value for key, value in result.items()
        if key.endswith("_error")
    ):
        return

    before = signature(path)
    entry = cache.get(str(path.resolve()))

    if not entry or entry.get("file_identity") != list(before):
        return

    entry["classification_signature"] = list(before)
    entry["classification_revision"] = revision
    entry["classification"] = result

    intake.save_cache(cache)


def preview():
    import intake
    from moth_progress import report, waiting

    paths, defaults = intake.model_paths()
    cache = intake.load_cache()

    import model_verification

    model_verification.engine_revision.cache_clear()
    revision = model_verification.engine_revision()

    known = catalogue_hashes()
    installed = installed_index(paths, cache)

    rows = []
    pending_metadata = []
    pending_hashes = []
    candidates = []

    waiting("Locating downloaded model files…")

    for path in sorted(moth_settings.downloads().rglob("*")):
        if (
            not path.is_file()
            or path.is_symlink()
            or path.suffix.lower() not in EXTENSIONS
        ):
            continue

        # MODELMOTH DOWNLOAD FILTER
        name = path.name.lower()

        if name.startswith("v8_context_snapshot"):
            continue

        if path.suffix.lower() == ".bin":
            # Generic binary files are not automatically
            # assumed to contain model weights.
            if not name.startswith((
                "pytorch_model",
                "diffusion_pytorch_model",
                "model-",
                "model."
            )):
                continue

        if any(
            part.lower().endswith(".app")
            for part in path.parts
        ):
            continue

        candidates.append(path)

    total = len(candidates)

    for number, path in enumerate(candidates, 1):
        report(
            number - 1, total,
            f"Inspecting downloads · {path.name}",
            force=True,
        )

        row = {
            "filename": path.name,
            "source": str(path),
            "destination": "",
            "type": "Unknown",
            "family": "Unknown",
            "kind": None,
            "status": "Review",
            "message": "",
            "sha256": None,
            "blocked": False,
            "provider": "local",
        }

        try:
            before = signature(path)
            entry = cache.get(str(path.resolve()), {})
            previous_hash = entry.get("sha256")

            if (
                entry.get("file_identity") == list(before)
                and previous_hash in installed
            ):
                previous = entry.get("classification", {})

                row.update({
                    "sha256": previous_hash,
                    "signature": before,
                    "kind": previous.get("kind"),
                    "family": previous.get("family") or "Unknown",
                    "status": "Duplicate",
                    "destination": installed[previous_hash][0],
                    "message": "Already installed · cached SHA-256",
                    "blocked": True,
                })

                spec = model_types.MODEL_TYPES.get(
                    row["kind"], {}
                )
                row["type"] = spec.get("label", "Unknown")

                rows.append(row)
                continue

            info = cached_classification(
                path, cache, revision
            )

            row.update({
                "family": info.get("family") or "Unknown",
                "kind": info.get("kind"),
                "confidence": info.get("confidence"),
                "architecture": info.get("architecture"),
                "kind_confidence": info.get(
                    "kind_confidence", info.get("confidence")
                ),
                "architecture_confidence": info.get(
                    "architecture_confidence", "Unknown"
                ),
                "training_family_confidence": "Unverified",
                "message": info.get("reason", ""),
            })

            if info.get("complete") is False:
                row.update({
                    "status": "Error",
                    "blocked": True,
                })
                rows.append(row)
                continue

            pending_hashes.append(
                (row, path, before, info)
            )

        except Exception as exc:
            row.update({
                "status": "Error",
                "message": str(exc),
                "blocked": True,
            })

        rows.append(row)

    from parallel_hashing import hash_many

    hashes = hash_many(
        [path for row, path, before, info in pending_hashes],
        cache,
        "Hashing downloads"
    )

    for row, path, before, info in pending_hashes:
        try:
            result = hashes[path]

            if isinstance(result, Exception):
                raise result

            digest, hashed_identity = result

            if tuple(hashed_identity) != before:
                raise RuntimeError(
                    "Download changed since classification"
                )

            if signature(path) != before:
                raise ValueError("Download is still changing")

            remember_classification(
                path, cache, revision, info
            )

            row["sha256"] = digest
            row["signature"] = before

            if digest in installed:
                row.update({
                    "status": "Duplicate",
                    "destination": installed[digest][0],
                    "message": "Already installed",
                    "blocked": True,
                })

                spec = model_types.MODEL_TYPES.get(
                    row["kind"], {}
                )
                row["type"] = spec.get("label", "Unknown")

                continue


            pending_metadata.append(
                (row, path, before, digest, info)
            )

        except Exception as exc:
            row.update({
                "status": "Error",
                "message": str(exc),
                "blocked": True,
            })


    from metadata_lookup import lookup_many

    def metadata_progress(done, count, cached):
        report(
            done, count,
            f"Looking up metadata · {done}/{count} · {cached} cached",
            force=True
        )

    remote_results = lookup_many(
        [
            digest
            for row, path, before, digest, info in pending_metadata
            if digest not in known
        ],
        metadata_progress
    )

    for row, path, before, digest, info in pending_metadata:
        try:
            if signature(path) != before:
                raise ValueError("Download changed during metadata lookup")

            match = known.get(digest)
            remote = remote_results.get(digest)

            if not match and remote and remote.get("model_id"):
                match = {
                    "kind": model_types.normalize(
                        remote.get("type")
                    ),
                    "family": intake.remote_family(
                        remote.get("base") or ""
                    ),
                    "provider": "civitai",
                    "model_id": remote["model_id"],
                }

            if match:
                row["provider"] = match["provider"]
                row["model_id"] = match["model_id"]

                remote_kind = match.get("kind")
                local_kind = row.get("kind")

                if remote_kind in model_types.MODEL_TYPES:
                    if (
                        local_kind
                        and local_kind != remote_kind
                        and info.get("confidence") == "High"
                    ):
                        row["classification_conflict"] = (
                            f"Local tensors indicate {local_kind}; "
                            f"provider metadata indicates {remote_kind}"
                        )
                    else:
                        row["kind"] = remote_kind

                row.update(
                    resolve_family(info, match.get("family"))
                )

                if not row.get("classification_conflict"):
                    row["confidence"] = "Hash verified"

            if not match:
                row.update(resolve_family(info))

            import model_identity

            manual = model_identity.get(digest)

            if manual:
                row["manual_identity"] = manual
                row["identity_source"] = "Manual assignment"

                for field in ("kind", "architecture", "family"):
                    if manual.get(field):
                        row[field] = manual[field]

                if manual.get("kind"):
                    row["confidence"] = "Manual assignment"

                if manual.get("family"):
                    row["training_family_confidence"] = "Manual assignment"

            configure_row(
                row, row["kind"], defaults
            )

            if row.get("classification_conflict"):
                # High-confidence structural identification
                # takes precedence over provider taxonomy.
                row["provider_warning"] = row[
                    "classification_conflict"
                ]

                row["original_provider"] = row.get("provider")
                row["original_model_id"] = row.get("model_id")

                # Register the component under its verified
                # local type, not the conflicting remote type.
                row["provider"] = "local"
                row.pop("model_id", None)

                if row["status"] == "Ready":
                    row["message"] = (
                        "Structurally verified; "
                        "provider category differs"
                    )

            # Unverified formats and weak classifications
            # require explicit user confirmation.
            if row["status"] == "Ready" and (
                row["confidence"] not in {
                    "High", "Hash verified", "Manual assignment"
                }
                or (
                    info.get("complete") is not True
                    and not match
                )
            ):
                row["status"] = "Review"
                row["message"] = (
                    "Confirm model type before installing"
                )

        except Exception as exc:
            row.update({
                "status": "Error",
                "message": str(exc),
                "blocked": True,
            })

    if total:
        report(
            total, total,
            "Download inspection complete",
            force=True,
        )

    intake.save_cache(cache)
    return rows


def transfer(source, destination, expected, original):
    """Exclusive publication, verified before source removal."""

    destination.parent.mkdir(
        parents=True, exist_ok=True
    )

    created = False
    temporary = None

    try:
        try:
            os.link(source, destination)
            created = True

        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise

            # Cross-volume copy into a temporary file,
            # then publish without overwriting anything.
            fd, name = tempfile.mkstemp(
                prefix=".modelmoth-",
                dir=destination.parent
            )
            temporary = Path(name)

            with os.fdopen(fd, "wb") as target:
                with source.open("rb") as origin:
                    from moth_progress import report

                    total = original[2]
                    copied = 0

                    report(
                        0, total,
                        f"Copying {source.name}",
                        force=True,
                    )

                    while True:
                        block = origin.read(8 * 1024 * 1024)

                        if not block:
                            break

                        target.write(block)
                        copied += len(block)

                        report(
                            copied, total,
                            f"Copying {source.name}",
                        )

                target.flush()
                os.fsync(target.fileno())

            if digest_file(temporary) != expected:
                raise ValueError("Copied file hash mismatch")

            os.link(temporary, destination)
            created = True

        if digest_file(destination) != expected:
            raise ValueError("Destination hash mismatch")

        # Creating a hard link changes ctime.
        # Compare the remaining source attributes.
        if signature(source)[:4] != original[:4]:
            raise ValueError("Source changed during installation")

    except Exception:
        if created:
            destination.unlink(missing_ok=True)
        raise

    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def register_local(row, destination, digest):
    import universal_catalogue

    record = {
        "provider": "local",
        "external_id": digest,
        "name": destination.stem,
        "author": "Unknown",
        "source_url": None,
        "description": (
            "Locally installed model. "
            "Online metadata has not been associated."
        ),
        "base_model": row.get("family"),
        "kind": row["kind"],
        "files": [{
            "filename": destination.name,
            "sha256": digest,
            "size": destination.stat().st_size,
        }]
    }

    universal_catalogue.store(record)


def install(rows):
    import intake
    import loom

    paths, defaults = intake.model_paths()
    cache = intake.load_cache()

    installed = installed_index(paths, cache)
    from moth_progress import report, waiting

    results = []

    selected = [
        row for row in rows
        if row["status"] == "Ready"
        and not row.get("blocked")
    ]

    total = len(selected)

    for number, row in enumerate(selected, 1):
        source = Path(row["source"])

        report(
            number - 1, total,
            f"Installing {source.name}",
            force=True,
        )

        try:
            if (
                source.is_symlink()
                or not source.resolve().is_relative_to(
                    moth_settings.downloads().resolve()
                )
            ):
                raise ValueError("Invalid source path")

            original = signature(source)

            if original != tuple(row["signature"]):
                raise ValueError("Source changed since preview")

            info = classifier.classify(source)

            if info.get("complete") is False:
                raise ValueError(info["reason"])

            digest = digest_file(source)

            if digest != row["sha256"]:
                raise ValueError("Source hash changed")

            if signature(source) != original:
                raise ValueError("Source is still changing")

            if digest in installed:
                raise ValueError("Duplicate already installed")

            destination = destination_for(
                row, row["kind"], defaults
            )

            if str(destination) != row["destination"]:
                raise ValueError("Destination changed since review")

            if destination.exists() or destination.is_symlink():
                raise FileExistsError("Destination already exists")

            root = destination.parent.resolve()

            if root != destination.parent:
                raise ValueError("Destination contains symbolic links")

            transfer(
                source, destination, digest, original
            )

            event = {
                "time": datetime.now(
                    timezone.utc
                ).isoformat(),
                "source": str(source),
                "destination": str(destination),
                "sha256": digest,
                "type": row["kind"],
                "provider": row["provider"],
            }

            try:
                intake.HISTORY.parent.mkdir(
                    parents=True, exist_ok=True
                )

                with intake.HISTORY.open("a") as handle:
                    handle.write(json.dumps(event) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())

            except Exception:
                # Source is still intact.
                destination.unlink(missing_ok=True)
                raise

            if moth_settings.load().get(
                "remove_source", True
            ):
                source.unlink()

            if row.get("pending_identity"):
                import model_identity

                model_identity.save(
                    digest, row["pending_identity"]
                )

            installed[digest] = [str(destination)]

            message = (
                f"{source.name}: Installed to "
                f"{destination}"
            )

            try:
                if row.get("model_id") is None:
                    register_local(
                        row, destination, digest
                    )

                elif row["provider"] == "civitai":
                    loom.import_model(
                        str(row["model_id"])
                    )

            except Exception as exc:
                message += (
                    f"; metadata registration failed: {exc}"
                )

            results.append(message)

        except Exception as exc:
            results.append(f"{source.name}: {exc}")

        finally:
            report(
                number, total,
                "Installation requests processed",
                force=True,
            )

    intake.save_cache(cache)

    try:
        waiting("Refreshing installed model catalogue…")
        loom.scan()
        waiting("Exporting updated catalogue…")
        loom.export_library()
    except Exception as exc:
        results.append(
            f"Catalogue refresh failed: {exc}"
        )

    return results
