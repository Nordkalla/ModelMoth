import json
import os
import requests
from pathlib import Path
from datetime import datetime

import intake
import model_types

HOME = Path.home()
EXTENSIONS = model_types.MODEL_TYPES[
    "hypernetwork"
]["extensions"]


def preview():
    paths, defaults = intake.model_paths()
    cache = intake.load_cache()

    existing = intake.installed_hashes(paths, cache)
    rows = []
    seen = set()

    # Search all supported model directories for
    # duplicates, including legacy PyTorch files.
    for folders in paths.values():
        for folder in folders:
            for path in model_types.candidates(
                folder, EXTENSIONS - {".safetensors"}
            ):
                digest = intake.hash_file(path, cache)
                existing.setdefault(digest, []).append(
                    str(path)
                )

    for path in model_types.candidates(
        HOME / "Downloads", EXTENSIONS
    ):
        try:
            digest = intake.hash_file(path, cache)

            if digest in seen:
                continue

            seen.add(digest)

            try:
                remote = intake.civitai_lookup(digest)
            except Exception:
                continue

            if model_types.normalize(
                remote["type"]
            ) != "hypernetwork":
                continue

            family = intake.remote_family(remote["base"])

            row = {
                "source": str(path),
                "filename": path.name,
                "type": "Hypernetwork",
                "family": family,
                "sha256": digest,
                "remote": remote,
                "destination": "",
                "status": "Review",
                "message": ""
            }

            if digest in existing:
                row["status"] = "Duplicate"
                row["message"] = existing[digest][0]

            elif family == "Unknown":
                row["status"] = "Unknown base"

            elif "hypernetworks" not in defaults:
                row["status"] = "No destination"

            else:
                destination = (
                    defaults["hypernetworks"]
                    / family / path.name
                )

                row["destination"] = str(destination)

                row["status"] = (
                    "Filename conflict"
                    if destination.exists()
                    else "Ready"
                )

            rows.append(row)

        except Exception as exc:
            print(f"Skipped {path.name}: {exc}")

    intake.save_cache(cache)
    return rows


def verify(destination, root):
    relative = destination.relative_to(root).as_posix()

    try:
        response = requests.get(
            intake.COMFY_API + "/models/hypernetworks",
            timeout=10
        )

        response.raise_for_status()

        names = {
            str(name).replace("\\", "/")
            for name in response.json()
        }

        if relative in names:
            return "Visible in ComfyUI"

        return "Installed; not yet visible in ComfyUI"

    except Exception as exc:
        return f"Installed; listing unavailable: {exc}"


def install(rows):
    import loom

    paths, defaults = intake.model_paths()
    root = defaults["hypernetworks"].resolve()
    cache = intake.load_cache()
    results = []

    for row in rows:
        if row["status"] != "Ready":
            continue

        source = Path(row["source"])
        destination = Path(row["destination"])

        try:
            if source.is_symlink():
                raise ValueError("Symbolic link refused")

            if not source.resolve().is_relative_to(
                (HOME / "Downloads").resolve()
            ):
                raise ValueError("Invalid source")

            if not destination.resolve().is_relative_to(root):
                raise ValueError("Invalid destination")

            digest = intake.hash_file(source, cache)

            if digest != row["sha256"]:
                raise ValueError("Source changed since preview")

            remote = intake.civitai_lookup(digest)

            if model_types.normalize(
                remote["type"]
            ) != "hypernetwork":
                raise ValueError("Model identity not verified")

            if intake.remote_family(
                remote["base"]
            ) != row["family"]:
                raise ValueError("Base family changed")

            duplicate = False

            for folders in paths.values():
                for folder in folders:
                    for path in model_types.candidates(
                        folder, EXTENSIONS
                    ):
                        if intake.hash_file(path, cache) == digest:
                            duplicate = True
                            break

                    if duplicate:
                        break

                if duplicate:
                    break

            if duplicate:
                raise ValueError("Duplicate already installed")

            destination.parent.mkdir(
                parents=True, exist_ok=True
            )

            # Exclusive hard link: never overwrite.
            os.link(source, destination)

            try:
                if intake.hash_file(
                    destination, cache
                ) != digest:
                    raise ValueError("Destination hash mismatch")

                event = {
                    "time": datetime.now().isoformat(),
                    "type": "Hypernetwork",
                    "source": str(source),
                    "destination": str(destination),
                    "sha256": digest
                }

                with intake.HISTORY.open("a") as handle:
                    handle.write(json.dumps(event) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())

                source.unlink()

            except Exception:
                if source.exists():
                    destination.unlink()
                raise

            message = verify(destination, root)

            try:
                loom.import_model(str(remote["model_id"]))
            except Exception as exc:
                message += f"; catalogue import failed: {exc}"

            results.append(f"{source.name}: {message}")

        except Exception as exc:
            results.append(f"{source.name}: {exc}")

    intake.save_cache(cache)

    loom.scan()
    loom.export_library()

    return results
