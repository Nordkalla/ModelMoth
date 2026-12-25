from pathlib import Path

MODEL_TYPES = {
    "lora": {
        "label": "LoRA",
        "category": "loras",
        "loader": "LoraLoader",
        "extensions": {
            ".safetensors", ".pt", ".ckpt", ".pth"
        },
        "modifies_clip": True
    },
    "hypernetwork": {
        "label": "Hypernetwork",
        "category": "hypernetworks",
        "loader": "HypernetworkLoader",
        "extensions": {
            ".pt", ".pth", ".ckpt", ".safetensors",
            ".bin", ".pt2", ".pkl", ".sft"
        },
        "modifies_clip": False
    }
}


def normalize(value):
    value = str(value).lower().replace(" ", "")

    if value in {"lora", "locon", "dora"}:
        return "lora"

    if value == "hypernetwork":
        return "hypernetwork"

    return None


def specification(value):
    return MODEL_TYPES.get(normalize(value), {})


def workflow_context(value):
    spec = specification(value)

    if not spec:
        return {}

    result = {
        "model_type": spec["label"],
        "comfyui_category": spec["category"],
        "comfyui_loader": spec["loader"],
        "strength_default": 1.0,
        "modifies_clip": spec["modifies_clip"]
    }

    if normalize(value) == "hypernetwork":
        result.update({
            "model_input": "MODEL",
            "model_output": "MODEL",
            "filename_input": "hypernetwork_name",
            "strength_input": "strength",
            "compatibility_note": (
                "Requires a compatible attention architecture. "
                "Do not assume FLUX compatibility. "
                "Consult creator recommendations."
            )
        })

    return result


def candidates(root, extensions):
    root = Path(root)

    if not root.is_dir():
        return

    for path in root.rglob("*"):
        if (
            path.is_file()
            and not path.is_symlink()
            and path.suffix.lower() in extensions
        ):
            yield path


# MODELMOTH EXTENSIBLE MODEL REGISTRY

MODEL_TYPES.update({
    "checkpoint": {
        "label": "Checkpoint",
        "category": "checkpoints",
        "loader": "CheckpointLoaderSimple",
        "extensions": {
            ".safetensors", ".ckpt", ".pt", ".pth"
        },
        "modifies_clip": False
    },
    "diffusion_model": {
        "label": "Diffusion model",
        "category": "diffusion_models",
        "loader": "UNETLoader",
        "extensions": {
            ".safetensors", ".pt", ".pth", ".gguf"
        },
        "modifies_clip": False
    },
    "vae": {
        "label": "VAE",
        "category": "vae",
        "loader": "VAELoader",
        "extensions": {
            ".safetensors", ".pt", ".ckpt", ".pth"
        },
        "modifies_clip": False
    },
    "controlnet": {
        "label": "ControlNet",
        "category": "controlnet",
        "loader": "ControlNetLoader",
        "extensions": {
            ".safetensors", ".pt", ".pth", ".ckpt"
        },
        "modifies_clip": False
    },
    "text_encoder": {
        "label": "Text encoder",
        "category": "text_encoders",
        "loader": "CLIPLoader",
        "extensions": {
            ".safetensors", ".pt", ".pth", ".gguf"
        },
        "modifies_clip": False
    },
    "embedding": {
        "label": "Embedding",
        "category": "embeddings",
        "loader": None,
        "extensions": {
            ".safetensors", ".pt", ".bin"
        },
        "modifies_clip": False
    },
    "upscaler": {
        "label": "Upscaler",
        "category": "upscale_models",
        "loader": "UpscaleModelLoader",
        "extensions": {
            ".safetensors", ".pt", ".pth"
        },
        "modifies_clip": False
    }
})

ALIASES = {
    "lora": "lora",
    "locon": "lora",
    "dora": "lora",
    "lycoris": "lora",
    "hypernetwork": "hypernetwork",
    "checkpoint": "checkpoint",
    "diffusionmodel": "diffusion_model",
    "unet": "diffusion_model",
    "vae": "vae",
    "controlnet": "controlnet",
    "textencoder": "text_encoder",
    "clip": "text_encoder",
    "embedding": "embedding",
    "textualinversion": "embedding",
    "upscaler": "upscaler",
    "upscalemodel": "upscaler"
}


def normalize(value):
    key = "".join(
        c for c in str(value).lower()
        if c.isalnum()
    )
    return ALIASES.get(key)


def scan_categories():
    result = {}

    for spec in MODEL_TYPES.values():
        if not spec.get("category"):
            continue
        result.setdefault(
            spec["category"], set()
        ).update(spec["extensions"])

    result["unet"] = result["diffusion_models"]
    result["clip"] = result["text_encoders"]

    return result


_legacy_workflow_context = workflow_context


def workflow_context(value):
    kind = normalize(value)

    if kind in {"lora", "hypernetwork"}:
        return _legacy_workflow_context(value)

    spec = specification(value)

    if not spec:
        return {}

    return {
        "model_type": spec["label"],
        "comfyui_category": spec["category"],
        "comfyui_loader": spec["loader"],
        "compatibility_note": (
            "Confirm architecture, file format and "
            "required components before loading."
        )
    }


# MODELMOTH ADDITIONAL MODEL CATEGORIES

for _kind, _label, _category, _loader in [
    ("vision_encoder", "Vision encoder",
     "clip_vision", "CLIPVisionLoader"),
    ("audio_encoder", "Audio encoder",
     "audio_encoders", None),
    ("ipadapter", "IP-Adapter",
     "ipadapter", None),
    ("model_patch", "Model patch",
     "model_patches", None),
    ("style_model", "Style model",
     "style_models", None),
    ("latent_upscaler", "Latent upscaler",
     "latent_upscale_models", None),
    ("background_removal", "Background removal",
     "background_removal", None),
    ("detection", "Detection model",
     "detection", None),
    ("classifier", "Classifier",
     "classifiers", None),
    ("frame_interpolation", "Frame interpolation",
     "frame_interpolation", None),
    ("geometry_estimation", "Geometry estimation",
     "geometry_estimation", None),
    ("optical_flow", "Optical flow",
     "optical_flow", None),
    ("photomaker", "PhotoMaker",
     "photomaker", None),
    ("gligen", "GLIGEN", "gligen", None),
    ("vae_approx", "Approximate VAE",
     "vae_approx", None),
]:
    MODEL_TYPES[_kind] = {
        "label": _label,
        "category": _category,
        "loader": _loader,
        "extensions": {
            ".safetensors", ".pt", ".pth",
            ".bin", ".gguf", ".onnx", ".sft"
        },
        "modifies_clip": False,
    }

    for _alias in (_kind, _label, _category):
        ALIASES[
            "".join(
                c for c in _alias.lower()
                if c.isalnum()
            )
        ] = _kind


# MODELMOTH SPECIALIZED ARCHITECTURES

for _kind, _label, _category in [
    ("segmentation", "Segmentation", None),
    ("depth_estimation", "Depth estimation", None),
    ("pose_estimation", "Pose estimation", None),
    ("audio_generation", "Audio generation", None),
    ("video_generation", "Video generation", None),
    ("geometry_generation", "3D generation", None),
    ("language_model", "Language model", None),
    ("restoration", "Image restoration", None),
    ("custom", "Custom model", None),
]:
    MODEL_TYPES.setdefault(_kind, {
        "label": _label,
        "category": _category,
        "loader": None,
        "extensions": {
            ".safetensors", ".gguf", ".onnx",
            ".pt", ".pth", ".bin", ".sft"
        },
        "modifies_clip": False,
        "manual_destination": True,
    })

    for _alias in (_kind, _label):
        ALIASES[
            "".join(
                c for c in _alias.lower()
                if c.isalnum()
            )
        ] = _kind
