
"""Curated ComfyUI workflow component recipes."""

from pathlib import Path


def file(label, repo, path, category):
    return {
        "label": label,
        "repo": repo,
        "path": path,
        "category": category,
    }


def split(label, repo, category, filename):
    return file(
        label, repo,
        f"split_files/{category}/{filename}",
        category,
    )


def recipe(architecture, variant):
    if architecture == "FLUX.1" and variant == "Dev":
        return {
            "base": [
                file(
                    "FLUX.1 Dev bundled FP8 checkpoint",
                    "Comfy-Org/Flux-1-Dev",
                    "flux1-dev-fp8.safetensors",
                    "checkpoints",
                )
            ],
            "dependencies": [
                file(
                    "CLIP-L",
                    "comfyanonymous/flux_text_encoders",
                    "clip_l.safetensors",
                    "text_encoders",
                ),
                file(
                    "T5 XXL FP8",
                    "comfyanonymous/flux_text_encoders",
                    "t5xxl_fp8_e4m3fn.safetensors",
                    "text_encoders",
                ),
                file(
                    "FLUX.1 VAE",
                    "black-forest-labs/FLUX.1-dev",
                    "ae.safetensors",
                    "vae",
                ),
            ],
            "bundled": True,
        }

    if architecture == "FLUX.2":
        if variant.startswith("Klein 4B"):
            size = "4B"
            encoder = "4b"
        elif variant.startswith("Klein 9B"):
            size = "9B"
            encoder = "8b"
        else:
            return None

        repo = "Comfy-Org/Flux-2-Klein-" + size

        bases = []

        if variant.endswith("Base"):
            bases.append(split(
                f"Klein {size} Base",
                repo,
                "diffusion_models",
                f"flux-2-klein-base-{size.lower()}.safetensors",
            ))

        elif variant.endswith("Distilled"):
            bases.append(split(
                f"Klein {size} Distilled",
                repo,
                "diffusion_models",
                f"flux-2-klein-{size.lower()}.safetensors",
            ))

        return {
            "base": bases,
            "dependencies": [
                split(
                    f"Qwen 3 {encoder.upper()}",
                    repo,
                    "text_encoders",
                    f"qwen_3_{encoder}.safetensors",
                ),
                split(
                    "FLUX.2 VAE",
                    repo,
                    "vae",
                    "flux2-vae.safetensors",
                ),
            ],
            "bundled": False,
        }

    if (
        architecture == "Qwen Image"
        and variant == "Image Edit 2511"
    ):
        return {
            "base": [
                split(
                    "Qwen Image Edit 2511 FP8 Mixed",
                    "Comfy-Org/Qwen-Image-Edit",
                    "diffusion_models",
                    "qwen_image_edit_2511_fp8mixed.safetensors",
                )
            ],
            "dependencies": [
                split(
                    "Qwen 2.5 VL 7B FP8",
                    "Comfy-Org/HunyuanVideo_1.5_repackaged",
                    "text_encoders",
                    "qwen_2.5_vl_7b_fp8_scaled.safetensors",
                ),
                split(
                    "Qwen Image VAE",
                    "Comfy-Org/Qwen-Image_ComfyUI",
                    "vae",
                    "qwen_image_vae.safetensors",
                ),
            ],
            "bundled": False,
        }

    if architecture == "Z-Image" and variant == "Turbo":
        repo = "Comfy-Org/Z-Image-Turbo"

        return {
            "base": [
                split(
                    "Z-Image Turbo BF16",
                    repo,
                    "diffusion_models",
                    "z_image_turbo_bf16.safetensors",
                )
            ],
            "dependencies": [
                split(
                    "Qwen 3 4B",
                    repo,
                    "text_encoders",
                    "qwen_3_4b.safetensors",
                ),
                split(
                    "Z-Image VAE",
                    repo,
                    "vae",
                    "ae.safetensors",
                ),
            ],
            "bundled": False,
        }

    if (
        architecture == "SDXL"
        and variant == "Standard SDXL"
    ):
        return {
            "base": [
                file(
                    "SDXL Base 1.0",
                    "stabilityai/stable-diffusion-xl-base-1.0",
                    "sd_xl_base_1.0.safetensors",
                    "checkpoints",
                )
            ],
            "dependencies": [],
            "bundled": True,
        }

    return None


def installed_candidates(component, paths):
    category = component["category"]

    aliases = {
        "text_encoders": ("text_encoders", "clip"),
        "diffusion_models": ("diffusion_models", "unet"),
    }

    filename = Path(component["path"]).name
    found = []

    for key in aliases.get(category, (category,)):
        for folder in paths.get(key, []):
            folder = Path(folder)

            if not folder.is_dir():
                continue

            for path in folder.rglob(filename):
                if path.is_file():
                    found.append(path)

    return found
