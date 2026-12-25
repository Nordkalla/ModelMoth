"""Safe, extensible model identification for ModelMoth."""

import json
import struct
import re
from pathlib import Path
from collections import Counter

import model_types
import architecture_registry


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
    # Only inspect metadata that actually describes architecture.
    # Never search embedded thumbnails or arbitrary binary strings.
    allowed = {
        "modelspec.title",
        "modelspec.architecture",
        "modelspec.implementation",
        "ss_base_model_version",
        "ss_sd_model_name",
        "ss_network_module",
        "ss_v2",
        "architecture",
        "model_type",
        "base_model",
        "base_model_version",
        "model_name",
    }

    values = [
        str(value)
        for key, value in metadata.items()
        if key.lower() in allowed
        and isinstance(value, (str, int, bool))
        and len(str(value)) <= 1024
    ]

    hints = " ".join([name, *values]).lower()

    def has(pattern):
        return any(pattern in key for key in keys)

    # Distinctive structural signatures.
    z_image = (
        has("context_refiner.")
        and has("noise_refiner.")
        and has("cap_embedder.")
    )

    qwen_image = (
        has("transformer_blocks.")
        and has(".attn.add_q_proj.")
        and has("time_text_embed.")
        and has("img_in.")
    )

    flux_like = (
        has("double_blocks.")
        and has(".img_attn.qkv.")
        and has(".txt_attn.qkv.")
    )

    if z_image:
        return "Z-Image"

    if flux_like:
        if re.search(r"flux[\s_.-]*2", hints):
            return "FLUX.2"

        if re.search(r"flux[\s_.-]*1", hints):
            return "FLUX.1"

        return "FLUX-like"

    if qwen_image:
        return "Qwen Image"

    families = [
        (r"qwen[\s_.-]*image", "Qwen Image"),
        (r"\bqie\b", "Qwen Image"),
        (r"flux[\s_.-]*2", "FLUX.2"),
        (r"flux[\s_.-]*1", "FLUX.1"),
        (r"flux", "FLUX"),
        (r"sdxl|stable.diffusion.xl", "SDXL"),
        (r"pony", "Pony"),
        (r"illustrious", "Illustrious"),
        (r"stable.diffusion.3|sd3", "SD3"),
        (r"sd15|sd1\.5|stable.diffusion.v1", "SD 1.5"),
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

    if has("double_blocks."):
        return "FLUX-like"

    return "Unknown"


def _legacy_classify(path):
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

    # Architecture-specific structural evidence.
    structural = architecture_registry.identify(keys)

    if structural:
        if structural.get("ambiguous"):
            result["architecture_candidates"] = structural["matches"]
            return assign(
                None, "Unknown",
                "Multiple architecture signatures matched"
            )

        result["architecture_id"] = structural["id"]
        result["architecture_evidence"] = structural["evidence"]
        result["architecture_source"] = structural["source"]

        if structural.get("family"):
            result["family"] = structural["family"]

        return assign(
            structural["kind"],
            "High",
            structural["label"] + " structural signature"
        )

    if contains(
        "lora_up", "lora_down", "lora_a.",
        "lora_b.", "hada_w", "lokr_w",
        "dora_scale", "oft_blocks"
    ):
        return assign(
            "lora", "High", "Adapter tensor structure"
        )

    # Z-Image / refiner-based diffusion architecture.
    if (
        contains("context_refiner.")
        and contains("noise_refiner.")
        and contains("cap_embedder.")
    ):
        return assign(
            "diffusion_model", "High",
            "Z-Image diffusion tensor structure"
        )

    # Standalone language and text encoder architectures.
    # Require structural evidence rather than filename alone.

    clip_text = contains(
        "text_model.encoder.layers.",
        "text_model.embeddings.token_embedding.",
        "text_model.embeddings.position_embedding.",
    )

    t5_attention = contains(
        ".selfattention.q.weight",
        ".selfattention.k.weight",
        ".selfattention.v.weight",
    )

    t5_structure = contains(
        "encoder.block.",
        "encoder.final_layer_norm.",
    )

    llama_structure = (
        contains("embed_tokens.weight")
        and contains(
            ".self_attn.q_proj.",
            ".self_attn.k_proj.",
            ".self_attn.v_proj.",
        )
    )

    combined_namespace = contains(
        "model.diffusion_model.",
        "first_stage_model.",
        "cond_stage_model.",
        "conditioner.embedders.",
    )

    diffusion_structure = contains(
        "double_blocks.",
        "single_blocks.",
        "joint_blocks.",
        "single_transformer_blocks.",
        "transformer_blocks.",
    )

    if not combined_namespace and not diffusion_structure:
        if clip_text:
            return assign(
                "text_encoder", "High",
                "Standalone CLIP text encoder tensors"
            )

        if t5_attention and t5_structure:
            return assign(
                "text_encoder", "High",
                "Standalone T5 text encoder tensors"
            )

        if llama_structure:
            return assign(
                "text_encoder", "High",
                "Standalone language encoder tensors"
            )

    diffusion = contains(
        "model.diffusion_model.",
        "double_blocks.",
        "transformer_blocks.",
        "joint_blocks.",
        "single_transformer_blocks.",
        "single_blocks."
    )

    # Generic decoder names are not sufficient to identify
    # a VAE. Require both encoder and decoder structure.
    vae = (
        contains("first_stage_model.")
        or (
            contains("encoder.conv_in.")
            and contains("decoder.conv_out.")
            and contains(
                "encoder.down.",
                "encoder.down_blocks.",
                "encoder.mid.",
                "encoder.mid_block."
            )
            and contains(
                "decoder.up.",
                "decoder.up_blocks.",
                "decoder.mid.",
                "decoder.mid_block."
            )
        )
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

# MODELMOTH UNIFIED CLASSIFICATION PIPELINE

def _apply_model_dna(result, fingerprint):
    import model_dna
    import model_types
    from pathlib import Path



    # Never override an incomplete or invalid file.
    if result.get("complete") is False:
        return result

    dna = model_dna.identify(fingerprint)

    result["dna"] = dna

    if dna.get("status") == "ambiguous":
        result["dna_warning"] = (
            "Multiple architecture signatures matched"
        )
        return result

    if dna.get("status") != "identified":
        return result

    detected = dna.get("kind")
    previous = result.get("kind")

    if detected not in model_types.MODEL_TYPES:
        return result

    if previous and previous != detected:
        result["dna_warning"] = (
            f"Legacy classification: {previous}; "
            f"DNA classification: {detected}"
        )

        # Conflicting evidence requires review.
        result["confidence"] = "Review"
        return result

    result["architecture_id"] = dna.get("id")
    result["architecture"] = dna.get("architecture")
    result["dna_family"] = dna.get("family")
    result["dna_variant"] = dna.get("variant")
    result["dna_confidence"] = dna.get("confidence")

    if not previous:
        result["kind"] = detected
        result["confidence"] = "Probable"
        result["reason"] = (
            "Architecture DNA signature matched"
        )

    if result.get("family") in {
        None, "", "Unknown"
    }:
        result["family"] = (
            dna.get("family") or "Unknown"
        )

    return result

def _apply_adapter_dna(result, fingerprint):


    if result.get("complete") is False:
        return result

    if result.get("kind") != "lora":
        return result

    import adapter_dna
    adapter = adapter_dna.identify(fingerprint)

    result["adapter_dna"] = adapter
    result["adapter_type"] = adapter.get("adapter_type")
    result["adapter_target_count"] = adapter.get(
        "target_count", 0
    )

    status = adapter.get("status")

    if status == "ambiguous":
        result["adapter_warning"] = (
            "Multiple structural training targets"
        )
        return result

    if status != "identified":
        return result

    result["adapter_architecture"] = adapter.get(
        "architecture"
    )
    result["adapter_family"] = adapter.get("family")
    result["adapter_confidence"] = adapter.get(
        "confidence"
    )

    if not result.get("architecture"):
        result["architecture"] = adapter.get(
            "architecture"
        )

    # Preserve declared training variants.
    # Structural similarity alone cannot establish
    # the exact checkpoint used for training.
    if result.get("family") in {
        None, "", "Unknown"
    }:
        result["family"] = (
            adapter.get("family") or "Unknown"
        )

    return result



def classify(path):
    """Single shared classification pipeline."""

    result = _legacy_classify(path)

    if result.get("complete") is False:
        return result

    path = Path(path)

    if (
        path.is_symlink()
        or not path.is_file()
        or path.suffix.lower() not in {
            ".safetensors", ".sft", ".gguf"
        }
    ):
        return result

    import model_fingerprint

    try:
        fingerprint = model_fingerprint.inspect(path)
    except Exception as exc:
        result["complete"] = False
        result["confidence"] = "Review"
        result["dna_error"] = str(exc)
        return result

    result["complete"] = True

    try:
        result = _apply_model_dna(result, fingerprint)
    except Exception as exc:
        result["dna_error"] = str(exc)

    try:
        result = _apply_adapter_dna(result, fingerprint)
    except Exception as exc:
        result["adapter_error"] = str(exc)

    if path.suffix.lower() in {".safetensors", ".sft"}:
        try:
            import extended_dna

            result = extended_dna.enrich(
                result, fingerprint.tensors
            )
        except Exception as exc:
            result["extended_dna_error"] = str(exc)


    result["kind_confidence"] = result.get("confidence")

    if result.get("dna_confidence"):
        result.setdefault(
            "architecture_confidence",
            result["dna_confidence"]
        )

    if result.get("adapter_confidence"):
        result.setdefault(
            "architecture_confidence",
            result["adapter_confidence"]
        )

    result.setdefault(
        "architecture_confidence", "Unknown"
    )

    result["training_family_confidence"] = "Unverified"

    return result
