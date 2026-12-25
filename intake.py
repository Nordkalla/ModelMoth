import os
import re
import json
import yaml
import time
import struct
import hashlib
import subprocess
import requests
from pathlib import Path
from datetime import datetime

HOME = Path.home()
ROOT = Path(__file__).resolve().parent
DOWNLOADS = HOME / "Downloads"
COMFY_API = "http://127.0.0.1:8188"
HISTORY = ROOT / "library" / "intake-history.jsonl"
HASH_CACHE = ROOT / "library" / "intake-hashes.json"
SETTINGS = ROOT / "library" / "intake-settings.json"


def configuration():
    if SETTINGS.exists():
        settings = json.loads(SETTINGS.read_text())
        override = settings.get("config")
        if override:
            return Path(override).expanduser()

    process = subprocess.check_output(
        ["ps", "-axo", "command"],
        text=True
    )

    pattern = (
        r"--extra-model-paths-config\s+"
        r"(.+?\.ya?ml)(?=\s+--|$)"
    )

    for line in process.splitlines():
        match = re.search(pattern, line)

        if match:
            path = Path(
                match.group(1).strip().strip("'\"")
            )

            if path.is_file():
                return path

    folder = (
        HOME / "Library/Application Support"
        / "Comfy Desktop/instance-model-paths"
    )

    configs = sorted(
        folder.glob("*.yaml"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    if len(configs) == 1:
        return configs[0]

    raise RuntimeError(
        "Cannot identify the active ComfyUI configuration. "
        "Start ComfyUI or configure intake-settings.json."
    )


def model_paths():
    config = configuration()
    data = yaml.safe_load(config.read_text())

    paths = {}
    defaults = {}

    for section in data.values():
        if not isinstance(section, dict):
            continue

        base = Path(os.path.expandvars(
            str(section.get("base_path", config.parent))
        )).expanduser()

        if not base.is_absolute():
            base = config.parent / base

        for category, value in section.items():
            if category in {
                "base_path", "is_default",
                "all_model_folders"
            }:
                continue

            if not isinstance(value, str):
                continue

            for part in value.splitlines():
                if not part.strip():
                    continue

                path = (base / part.strip()).resolve()

                paths.setdefault(category, [])

                if path not in paths[category]:
                    paths[category].append(path)

                if section.get("is_default"):
                    defaults.setdefault(category, path)

    for category, folders in paths.items():
        if folders:
            defaults.setdefault(category, folders[0])

    return paths, defaults


def hash_file(path, cache):
    path = Path(path)
    key = str(path.resolve())

    def identity(stat):
        return [
            stat.st_dev, stat.st_ino, stat.st_size,
            stat.st_mtime_ns, stat.st_ctime_ns
        ]

    before = identity(path.stat())
    previous = cache.get(key, {})
    digest = previous.get("sha256", "")

    valid = (
        isinstance(digest, str)
        and len(digest) == 64
        and all(c in "0123456789abcdefABCDEF" for c in digest)
    )

    if valid and previous.get("signature") == before[2:]:
        if previous.get("file_identity") in (None, before):
            previous["file_identity"] = before
            return digest.lower()

    from moth_progress import hashing

    digest = hashlib.sha256()
    processed = 0
    hashing(path, 0, before[2], force=True)

    with path.open("rb") as handle:
        if identity(os.fstat(handle.fileno())) != before:
            raise RuntimeError("File changed before hashing")

        for chunk in iter(
            lambda: handle.read(8 * 1024 * 1024), b""
        ):
            digest.update(chunk)
            processed += len(chunk)
            hashing(path, processed, before[2])

        if identity(os.fstat(handle.fileno())) != before:
            raise RuntimeError("File changed while hashing")

    if identity(path.stat()) != before:
        raise RuntimeError("File changed while hashing")

    value = digest.hexdigest()

    cache[key] = {
        "signature": before[2:],
        "file_identity": before,
        "sha256": value
    }

    save_cache(cache)
    return value


def load_cache():
    try:
        return json.loads(HASH_CACHE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_cache(cache):
    import tempfile

    HASH_CACHE.parent.mkdir(parents=True, exist_ok=True)

    fd, name = tempfile.mkstemp(
        prefix=".intake-cache-",
        dir=HASH_CACHE.parent
    )

    temporary = Path(name)

    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(cache, handle)
            handle.flush()
            os.fsync(handle.fileno())

        temporary.replace(HASH_CACHE)
    finally:
        temporary.unlink(missing_ok=True)


def inspect_header(path):
    with path.open("rb") as handle:
        raw = handle.read(8)

        if len(raw) != 8:
            raise ValueError("Incomplete safetensors file")

        length = struct.unpack("<Q", raw)[0]

        if length < 2 or length > 100_000_000:
            raise ValueError("Invalid safetensors header")

        header = json.loads(handle.read(length))

    metadata = header.pop("__metadata__", {})
    keys = {key.lower() for key in header}

    data_size = path.stat().st_size - 8 - length

    for tensor in header.values():
        start, end = tensor["data_offsets"]

        if not 0 <= start <= end <= data_size:
            raise ValueError("Incomplete tensor data")

    pairs = 0

    for key in keys:
        for down, up in (
            (".lora_down.weight", ".lora_up.weight"),
            (".lora_a.weight", ".lora_b.weight"),
            (".lora.down.weight", ".lora.up.weight")
        ):
            if key.endswith(down):
                other = key[:-len(down)] + up

                if other in keys:
                    pairs += 1

    architecture = str(
        metadata.get("modelspec.architecture", "")
    ).lower()

    if pairs:
        kind = "LoRA"

    elif (
        any(k.startswith("encoder.") for k in keys)
        and any(k.startswith("decoder.") for k in keys)
    ):
        kind = "VAE"

    else:
        kind = "Unknown"

    training = " ".join(
        str(metadata.get(k, ""))
        for k in (
            "ss_sd_model_name",
            "ss_base_model_version",
            "ss_network_module",
            "modelspec.architecture"
        )
    ).lower()

    if "pony" in training:
        family = "Pony"
    elif "illustrious" in training:
        family = "Illustrious"
    elif "noobai" in training:
        family = "NoobAI"
    elif any(x in training for x in (
        "flux-2", "flux2", "flux.2", "klein"
    )):
        family = "FLUX.2"
    elif "flux" in training:
        family = "FLUX.1"
    elif any(x in training for x in (
        "sdxl", "sd_xl", "diffusion-xl"
    )):
        family = "SDXL"
    elif any(x in training for x in (
        "sd_v1", "sd1.5", "sd15",
        "diffusion-v1", "sd_v1-5"
    )):
        family = "SD15"
    elif "z_image" in training or "z-image" in training:
        family = "Z-Image"
    else:
        family = "Unknown"

    return {
        "type": kind,
        "family": family,
        "architecture": architecture,
        "pairs": pairs,
        "metadata": metadata
    }


def civitai_lookup(digest):
    import loom

    version = loom.api_get(
        f"/model-versions/by-hash/{digest}"
    )

    model_id = version.get("modelId")

    if not model_id:
        raise ValueError("No parent model ID")

    model = loom.api_get(f"/models/{model_id}")

    return {
        "model_id": model_id,
        "version_id": version.get("id"),
        "name": model.get("name", ""),
        "type": model.get("type", ""),
        "base": version.get("baseModel", "")
    }


def remote_family(base):
    value = base.lower()

    for needles, family in (
        (("pony",), "Pony"),
        (("illustrious",), "Illustrious"),
        (("noob",), "NoobAI"),
        (("flux.2", "flux 2", "flux2", "klein"), "FLUX.2"),
        (("flux",), "FLUX.1"),
        (("sdxl", "sd xl"), "SDXL"),
        (("sd 1.5", "sd1.5"), "SD15"),
        (("z-image", "z image"), "Z-Image"),
    ):
        if any(needle in value for needle in needles):
            return family

    return "Unknown"


def installed_hashes(paths, cache):
    hashes = {}
    visited = set()

    for folders in paths.values():
        for folder in folders:
            if not folder.is_dir():
                continue

            for path in folder.rglob("*.safetensors"):
                resolved = path.resolve()

                if resolved in visited:
                    continue

                visited.add(resolved)

                digest = hash_file(path, cache)
                hashes.setdefault(digest, []).append(
                    str(resolved)
                )

    return hashes


def preview():
    paths, defaults = model_paths()
    cache = load_cache()
    existing = installed_hashes(paths, cache)

    rows = []
    seen = set()

    for path in sorted(DOWNLOADS.rglob("*.safetensors")):
        if path.is_symlink():
            continue

        row = {
            "source": str(path),
            "filename": path.name,
            "status": "Review",
            "destination": "",
            "type": "Unknown",
            "family": "Unknown",
            "remote": {},
            "message": ""
        }

        try:
            info = inspect_header(path)
            digest = hash_file(path, cache)

            row.update(info)
            row["sha256"] = digest

            if digest in existing:
                row["status"] = "Duplicate"
                row["message"] = existing[digest][0]

            elif digest in seen:
                row["status"] = "Duplicate download"

            elif info["type"] != "LoRA":
                row["status"] = "Not a LoRA"
                row["message"] = (
                    "Non-LoRA files remain untouched"
                )

            else:
                try:
                    remote = civitai_lookup(digest)
                    row["remote"] = remote

                    if remote["type"].lower() != "lora":
                        row["status"] = "Type conflict"
                        row["message"] = remote["type"]

                    else:
                        family = remote_family(remote["base"])

                        if family != "Unknown":
                            local = row["family"]

                            compatible = (
                                local == "Unknown"
                                or local == family
                                or (
                                    local == "SDXL"
                                    and family in {
                                        "Pony", "Illustrious", "NoobAI"
                                    }
                                )
                            )

                            if compatible:
                                row["family"] = family
                            else:
                                row["status"] = "Base conflict"

                except Exception as exc:
                    row["message"] = (
                        f"Civitai lookup unavailable: {exc}"
                    )

                if row["status"] == "Review":
                    if row["family"] == "Unknown":
                        row["status"] = "Unknown base"

                    elif "loras" not in defaults:
                        row["status"] = "No destination"

                    else:
                        destination = (
                            defaults["loras"]
                            / row["family"]
                            / path.name
                        )

                        row["destination"] = str(destination)

                        if destination.exists():
                            row["status"] = "Filename conflict"
                        else:
                            row["status"] = "Ready"

            seen.add(digest)

        except Exception as exc:
            row["status"] = "Error"
            row["message"] = str(exc)

        rows.append(row)

    save_cache(cache)
    return rows


def verify_listing(destination, root):
    relative = destination.relative_to(root).as_posix()

    try:
        for attempt in range(3):
            response = requests.get(
                COMFY_API + "/models/loras",
                timeout=5
            )
            response.raise_for_status()

            names = [
                str(name).replace("\\", "/")
                for name in response.json()
            ]

            if relative in names:
                return "Visible in ComfyUI"

            time.sleep(1)

        return "Installed; ComfyUI listing not refreshed"

    except Exception:
        return "Installed; ComfyUI API unavailable"


def install(rows):
    import loom

    paths, defaults = model_paths()
    cache = load_cache()
    existing = installed_hashes(paths, cache)
    results = []

    for row in rows:
        if row["status"] != "Ready":
            continue

        source = Path(row["source"])
        destination = Path(row["destination"])
        root = defaults["loras"]

        try:
            if not source.resolve().is_relative_to(
                DOWNLOADS.resolve()
            ):
                raise ValueError("Source outside Downloads")

            if not destination.resolve().is_relative_to(root):
                raise ValueError("Invalid destination")

            if source.is_symlink():
                raise ValueError("Symbolic link refused")

            digest = hash_file(source, cache)

            if digest != row["sha256"]:
                raise ValueError("Source changed since preview")

            if digest in existing:
                raise ValueError("Duplicate now exists")

            if inspect_header(source)["type"] != "LoRA":
                raise ValueError("LoRA validation failed")

            destination.parent.mkdir(
                parents=True, exist_ok=True
            )

            if destination.exists():
                raise FileExistsError(destination)

            # Exclusive creation prevents accidental overwrite.
            # Both directories are on the same Mac filesystem.
            os.link(source, destination)

            try:
                if hash_file(destination, cache) != digest:
                    raise ValueError("Destination hash mismatch")

                event = {
                    "time": datetime.now().isoformat(),
                    "source": str(source),
                    "destination": str(destination),
                    "sha256": digest
                }

                with HISTORY.open("a") as handle:
                    handle.write(json.dumps(event) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())

                source.unlink()

            except Exception:
                if source.exists():
                    destination.unlink()
                raise

            existing[digest] = [str(destination)]

            verification = verify_listing(destination, root)
            message = verification

            model_id = row["remote"].get("model_id")

            if model_id:
                try:
                    loom.import_model(str(model_id))
                except Exception as exc:
                    message += f"; catalogue import failed: {exc}"

            results.append(
                f"{source.name}: {message}"
            )

        except Exception as exc:
            results.append(f"{source.name}: {exc}")

    save_cache(cache)

    loom.scan()
    loom.export_library()

    return results


# MODELMOTH UNIVERSAL INSTALLER

def preview():
    import installer
    return installer.preview()


def install(rows):
    import installer
    return installer.install(rows)


# MODELMOTH PERSISTENT SETTINGS

_native_model_paths = model_paths
_native_configuration = configuration


def configuration():
    import moth_settings

    config = moth_settings.load().get("config")

    if config:
        return moth_settings.expand(config)

    return _native_configuration()


def model_paths():
    import moth_settings

    return moth_settings.resolve(_native_model_paths)
