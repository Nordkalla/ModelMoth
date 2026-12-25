"""Safe, extensible model identification for ModelMoth."""

import json
import struct
import re
from pathlib import Path
from collections import Counter

import model_types


MAX_HEADER = 100 * 1024 * 1024


def inspect_safetensors(path):
    path = Path(path)
    size = path.stat().st_size

    with path.open("rb") as handle:
        prefix = handle.read(8)

        if len(prefix) != 8:
            raise ValueError("Incomplete file header")

        length = struct.unpack("<Q", prefix)[0]

        if not 2 <= length <= MAX_HEADER:
            raise ValueError("Invalid safetensors header")

        if length + 8 > size:
            raise ValueError("Incomplete download")

        header = json.loads(handle.read(length))

    if not isinstance(header, dict):
        raise ValueError("Invalid tensor directory")

    metadata = header.pop("__metadata__", {})
    dtypes = Counter()
    expected = 0
    keys = []

    for key, tensor in header.items():
        if not isinstance(tensor, dict):
            raise ValueError("Invalid tensor entry")

        start, end = tensor["data_offsets"]

        if not 0 <= start <= end:
            raise ValueError("Invalid tensor offsets")

        expected = max(expected, end)
        dtypes[tensor.get("dtype", "Unknown")] += 1
        keys.append(key.lower())

    if not keys:
        raise ValueError("No tensors found")

    expected_size = 8 + length + expected

    if size < expected_size:
        raise ValueError(
            f"Incomplete download: "
            f"{size / expected_size:.1%} present"
        )

    if size != expected_size:
        raise ValueError("Unexpected trailing file data")

    return {
        "metadata": metadata,
        "keys": keys,
        "tensor_count": len(keys),
        "dtypes": dict(dtypes),
        "size": size,
        "expected_size": expected_size,
    }


def architecture(name, metadata, keys):
    hints = (
        name + " " + json.dumps(metadata)
    ).lower()

    families = [
        (r"qwen[\s_.-]*image", "Qwen Image"),
        (r"qie", "Qwen Image"),
        (r"flux[\s_.-]*2", "FLUX.2"),
        (r"flux", "FLUX"),
        (r"sdxl|stable.diffusion.xl", "SDXL"),
        (r"pony", "Pony"),
        (r"illustrious", "Illustrious"),
        (r"stable.diffusion.3|sd3", "SD3"),
        (r"sd15|sd1.5|stable.diffusion.v1", "SD 1.5"),
        (r"wan[\s_.-]*2", "Wan"),
        (r"z[\s_.-]*image", "Z-Image"),
        (r"hunyuan", "Hunyuan"),
        (r"chroma", "Chroma"),
        (r"hidream", "HiDream"),
        (r"lumina", "Lumina"),
    ]

    for pattern, family in families:
        if re.search(pattern, hints):
            return family

    if any("double_blocks." in k for k in keys):
        return "FLUX-like"

    return "Unknown"


def classify(path):
    path = Path(path)
    name = path.name.lower()

    result = {
        "filename": path.name,
        "source": str(path),
        "kind": None,
        "family": "Unknown",
        "confidence": "Unknown",
        "format": path.suffix.lower(),
        "metadata": {},
        "dtypes": {},
        "tensor_count": None,
        "complete": None,
        "reason": "",
    }

    if path.is_symlink() or not path.is_file():
        result["reason"] = "Not a regular model file"
        return result

    result["size"] = path.stat().st_size

    if path.suffix.lower() in {".safetensors", ".sft"}:
        try:
            info = inspect_safetensors(path)
        except Exception as exc:
            result["complete"] = False
            result["reason"] = str(exc)
            return result

        keys = info.pop("keys")
        result.update(info)
        result["complete"] = True

    else:
        keys = []

    metadata = result["metadata"]

    result["family"] = architecture(
        name, metadata, keys
    )

    def contains(*patterns):
        return any(
            pattern in key
            for key in keys
            for pattern in patterns
        )

    def assign(kind, confidence, reason):
        result.update(
            kind=kind,
            confidence=confidence,
            reason=reason,
        )
        return result

    if contains(
        "lora_up", "lora_down", "lora_a.",
        "lora_b.", "hada_w", "lokr_w",
        "dora_scale", "oft_blocks"
    ):
        return assign(
            "lora", "High", "Adapter tensor structure"
        )

    diffusion = contains(
        "model.diffusion_model.",
        "double_blocks.",
        "transformer_blocks.",
        "joint_blocks.",
        "single_transformer_blocks.",
        "single_blocks."
    )

    vae = contains(
        "first_stage_model.",
        "encoder.conv_in",
        "decoder.conv_out"
    )

    text = contains(
        "cond_stage_model.",
        "conditioner.embedders.",
        "text_model.encoder.",
        "embed_tokens.weight"
    )

    if diffusion and (vae or text):
        return assign(
            "checkpoint", "High",
            "Combined model components"
        )

    if contains(
        "controlnet_blocks.",
        "controlnet_cond_embedding.",
        "zero_convs.",
        "control_model."
    ):
        return assign(
            "controlnet", "High",
            "ControlNet tensor structure"
        )

    if contains(
        "vision_model.encoder.",
        "vision_model.embeddings."
    ) and not diffusion:
        return assign(
            "vision_encoder", "High",
            "Vision encoder tensors"
        )

    if diffusion:
        return assign(
            "diffusion_model", "High",
            "Standalone diffusion tensors"
        )

    if vae and not diffusion:
        return assign(
            "vae", "High", "Autoencoder tensors"
        )

    if text:
        return assign(
            "text_encoder", "High",
            "Text encoder tensors"
        )

    if contains("string_to_param", "emb_params"):
        return assign(
            "embedding", "High",
            "Textual inversion tensors"
        )

    if contains("rdb1.conv", "rrdb_trunk"):
        return assign(
            "upscaler", "High",
            "Super-resolution tensors"
        )

    # Filename hints are suggestions, not proof.
    hints = [
        ("lora", r"lora|lycoris|locon"),
        ("controlnet", r"controlnet|control_net"),
        ("hypernetwork", r"hypernetwork"),
        ("vae", r"(^ae\.|vae|autoencoder)"),
        ("vision_encoder", r"clip.vision"),
        ("text_encoder", r"text.encoder|clip_l|clip_g|t5xxl"),
        ("upscaler", r"esrgan|realesr|upscale"),
        ("diffusion_model", r"qwen.image.edit|diffusion.model"),
        ("embedding", r"embedding|textual.inversion"),
        ("checkpoint", r"checkpoint"),
    ]

    for kind, pattern in hints:
        if re.search(pattern, name):
            return assign(
                kind, "Low",
                "Filename suggestion; confirmation required"
            )

    result["reason"] = "Manual classification required"
    return result
