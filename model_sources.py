
"""Curated model sources and conservative search fallbacks."""

from urllib.parse import quote
from html import escape

HF = "https://huggingface.co/"

SOURCES = {}


def register(architecture, variant, repo, category,
             note="", label="Publisher repository"):

    SOURCES.setdefault(
        (architecture, variant), []
    ).append({
        "label": label,
        "url": HF + repo,
        "category": category,
        "note": note,
    })


register(
    "FLUX.1", "Dev",
    "Comfy-Org/Flux-1-Dev",
    "See distribution instructions",
    "ComfyUI-ready files. Check bundled components.",
    "ComfyUI distribution"
)

register(
    "FLUX.1", "Dev",
    "black-forest-labs/FLUX.1-dev",
    "diffusion_models",
    "Original weights. Gated access and license terms apply."
)

for size in ("4B", "9B"):
    for suffix, repo_variant in (
        ("Base", "base-" + size),
        ("Distilled", size),
    ):
        register(
            "FLUX.2",
            f"Klein {size} {suffix}",
            "black-forest-labs/FLUX.2-klein-" + repo_variant,
            "diffusion_models",
            "Review license and choose ComfyUI-compatible weights."
        )

register(
    "FLUX.2", "Dev",
    "black-forest-labs/FLUX.2-dev",
    "diffusion_models",
    "Review license and hardware requirements."
)

register(
    "SDXL", "Standard SDXL",
    "stabilityai/stable-diffusion-xl-base-1.0",
    "checkpoints",
    "Choose the single-file base checkpoint."
)

register(
    "SD 1.5", "SD 1.5",
    "stable-diffusion-v1-5/stable-diffusion-v1-5",
    "checkpoints",
    "Archived distribution. Choose a single-file checkpoint.",
    "Model archive"
)

register(
    "Qwen Image", "Image Edit 2511",
    "Comfy-Org/Qwen-Image-Edit/tree/main/split_files/diffusion_models",
    "diffusion_models",
    "Select a 2511 file, not an earlier Image Edit version.",
    "ComfyUI model files"
)

register(
    "Z-Image", "Turbo",
    "Comfy-Org/Z-Image-Turbo",
    "diffusion_models",
    "Includes instructions for companion components.",
    "ComfyUI distribution"
)


COMPONENT_SOURCES = {
    "CLIP-L text encoder": {
        "url": HF + "comfyanonymous/flux_text_encoders",
        "category": "text_encoders",
        "note": "Choose CLIP-L weights.",
    },
    "T5 XXL text encoder": {
        "url": HF + "comfyanonymous/flux_text_encoders",
        "category": "text_encoders",
        "note": "Choose a compatible T5 XXL precision.",
    },
    "FLUX.1 autoencoder": {
        "url": HF + "black-forest-labs/FLUX.1-dev",
        "category": "vae",
        "note": "Locate the original ae.safetensors file.",
    },
    "Qwen 3 4B encoder": {
        "url": HF + (
            "Comfy-Org/Z-Image-Turbo/tree/main/"
            "split_files/text_encoders"
        ),
        "category": "text_encoders",
        "note": "Confirm the encoder required by your workflow.",
    },
}


def search_sources(query):
    encoded = quote(query, safe="")

    return [
        {
            "label": "Search Hugging Face",
            "url": HF + "models?search=" + encoded,
            "category": "",
            "note": "Search results are not verified matches.",
        },
        {
            "label": "Search Civitai",
            "url": "https://civitai.com/search/models?query=" + encoded,
            "category": "",
            "note": "Check model type and exact training target.",
        },
    ]


def base_sources(architecture, variant):
    exact = SOURCES.get((architecture, variant))

    if exact:
        return exact

    # Do not silently choose distilled versus undistilled.
    if architecture == "FLUX.2" and variant in {
        "Klein 4B", "Klein 9B"
    }:
        result = []

        for suffix in ("Base", "Distilled"):
            for item in SOURCES.get(
                (architecture, variant + " " + suffix), []
            ):
                result.append({
                    **item,
                    "label": variant + " " + suffix,
                    "note": (
                        "Possible target; confirm training variant. "
                        + item["note"]
                    ),
                })

        if result:
            return result

    query = architecture + " " + variant

    if architecture == "Unknown":
        return []

    return search_sources(query)


def component_sources(name):
    source = COMPONENT_SOURCES.get(name)

    if source:
        return [{
            **source,
            "label": "Browse component files",
        }]

    return search_sources(name)


def render_sources(sources):
    if not sources:
        return (
            '<p style="color:#75816f;">'
            'Identify the training target before downloading.'
            '</p>'
        )

    parts = []

    for source in sources:
        url = escape(source["url"], quote=True)
        label = escape(source["label"])
        note = escape(source.get("note", ""))
        category = escape(source.get("category", ""))

        destination = (
            f'<br>Installation: <code>{category}</code>'
            if category else ""
        )

        parts.append(f"""
        <p style="margin-left:12px;">
          <a href="{url}"
             style="color:#416b3e;font-size:14px;">
            <b>{label} &#8599;</b>
          </a>
          <br>
          <span style="color:#75816f;font-size:12px;">
            {note}{destination}
          </span>
        </p>
        """)

    return "".join(parts)


# MODELMOTH DOWNLOAD WORKSHOP LINKS

from urllib.parse import urlparse, quote

_original_render_sources = render_sources


def render_sources(sources):
    output = []

    for source in sources:
        output.append(
            _original_render_sources([source])
        )

        url = source["url"]
        parsed = urlparse(url)

        parts = parsed.path.strip("/").split("/")

        if (
            parsed.hostname == "huggingface.co"
            and len(parts) >= 2
            and parts[0] != "models"
        ):
            target = quote(url, safe="")

            output.append(f"""
            <p style="margin-left:12px;">
              <a href="modelmoth-download:{target}"
                 style="color:#416b3e;font-size:13px;">
                <b>Generate download command</b>
              </a>
            </p>
            """)

    return "".join(output)
