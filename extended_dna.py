
"""Structural recognition for legacy and modern model families."""

import re


def identify(tensors, kind=None):
    t = {k.lower(): v for k, v in tensors.items()}

    def shape(k):
        value = t[k]
        if isinstance(value, dict):
            return tuple(value.get("shape", ()))
        return tuple(value.shape)

    def matching(pattern):
        return [k for k in t if re.search(pattern, k)]

    def has(pattern):
        return bool(matching(pattern))

    def result(family, evidence, new_kind=None,
               confidence="Probable"):
        return {
            "family": family,
            "kind": new_kind or kind,
            "confidence": confidence,
            "evidence": evidence,
        }

    # Dual-encoder textual inversion.
    if set(t) == {"clip_g", "clip_l"}:
        g, l = shape("clip_g"), shape("clip_l")
        if (
            len(g) == len(l) == 2
            and g[-1] == 1280
            and l[-1] == 768
            and g[0] == l[0]
        ):
            return result(
                "SDXL", "Dual CLIP embedding tensors",
                "embedding", "High"
            )

    # Legacy Diffusers attention processor adapters.
    legacy = matching(
        r"\.processor\.to_\w+_lora\.down\.weight$"
    )

    pairs = [
        k for k in legacy
        if k.replace(".down.weight", ".up.weight") in t
    ]

    legacy_adapter = (
        len(pairs) >= 4
        and all(
            re.search(
                r"\.processor\.to_\w+_lora\."
                r"(down|up)\.weight$", k
            )
            for k in t
        )
    )

    if legacy_adapter:
        kind = "lora"

    adapter = kind == "lora"

    def paired_dimensions(stem, down, up):
        for k in t:
            if not k.endswith(stem + ".lora_down.weight"):
                continue

            other = k.replace(
                ".lora_down.weight", ".lora_up.weight"
            )

            if other not in t:
                continue

            a, b = shape(k), shape(other)

            if (
                len(a) == len(b) == 2
                and a[0] == b[1]
                and a[1] == down
                and b[0] == up
            ):
                return True

        return False

    if adapter:
        if all((
            paired_dimensions(
                "_attn_qkv_proj", 5376, 21504
            ),
            paired_dimensions(
                "_attn_out_proj", 7168, 5376
            ),
            paired_dimensions(
                "_mlp_fc1", 5376, 28672
            ),
            paired_dimensions(
                "_mlp_fc2", 14336, 5376
            ),
        )):
            return result(
                "MiniMax H3",
                "H3 attention and MLP projection dimensions"
            )

        def krea_projection(name, output):
            keys = matching(
                r"blocks\.\d+\.attn\."
                + name + r"\.lora_a\.weight$"
            )

            for k in keys:
                other = k.replace(
                    ".lora_a.weight", ".lora_b.weight"
                )

                if other not in t:
                    continue

                a, b = shape(k), shape(other)

                if (
                    len(a) == len(b) == 2
                    and a[1] == 6144
                    and b[0] == output
                    and a[0] == b[1]
                ):
                    return True

            return False

        if all((
            krea_projection("gate", 6144),
            krea_projection("wq", 6144),
            krea_projection("wk", 1536),
            krea_projection("wv", 1536),
            krea_projection("wo", 6144),
        )):
            return result(
                "Krea 2",
                "6144-wide gated attention with grouped KV"
            )


    # Stable Diffusion UNet cross-attention dimensions.
    widths = set()

    for k in t:
        if not re.search(
            r"(input_blocks|output_blocks|middle_block|"
            r"down_blocks|up_blocks|mid_block)", k
        ):
            continue

        if not re.search(
            r"attn2[._](?:processor[._])?to[._][kv]"
            r"(?:_lora)?[._]", k
        ):
            continue

        if adapter:
            valid = re.search(
                r"(lora_down\.weight|lora_a\.weight|"
                r"hada_w1_b|_lora\.down\.weight)$", k
            )
        else:
            valid = k.endswith((
                "attn2.to_k.weight",
                "attn2.to_v.weight"
            ))

        s = shape(k)
        if valid and len(s) == 2:
            widths.add(s[1])

    if len(widths) == 1:
        width = next(iter(widths))
        family = {
            768: "SD 1.5",
            1024: "SD 2.x",
            2048: "SDXL",
        }.get(width)

        if family and kind in {
            "lora", "checkpoint", "diffusion_model"
        }:
            return result(
                family,
                f"UNet cross-attention width {width}",
                kind,
                "High" if legacy_adapter else "Probable"
            )

    # Krea 2 full models, including quantized variants.
    if (
        not adapter
        and has(r"(?:^|\.)txtfusion\.projector\.weight$")
        and has(r"(?:^|\.)first\.weight$")
        and has(r"blocks\.\d+\.attn\.wq\.")
    ):
        return result(
            "Krea 2",
            "TextFusion projector and Krea attention",
            "diffusion_model", "High"
        )

    if adapter:
        if (
            has(r"txtfusion\.layerwise_blocks\.\d+\.attn\.")
            and has(r"txtfusion\.layerwise_blocks\.\d+\.mlp\.")
        ):
            return result(
                "Krea 2", "TextFusion adapter targets"
            )

        q = matching(
            r"blocks\.\d+\.attn\.wq\.lora_a\.weight$"
        )

        if (
            q
            and all(shape(k)[-1] == 6144 for k in q)
            and has(r"blocks\.\d+\.attn\.gate\.lora_a")
            and has(r"blocks\.\d+\.mlp\.down\.lora_a")
        ):
            return result(
                "Krea 2",
                "6144-wide gated attention adapter"
            )

        if (
            has(r"layers\.\d+\.proj\.ffn_up_gate\.lora_a")
            and has(r"layers\.\d+\.proj\.ffn_down\.lora_a")
            and has(r"layers\.\d+\.proj\.qkv\.lora_a")
        ):
            return result(
                "MOSS-Image", "Fused MOSS projection targets"
            )

        if (
            has(r"blocks\.\d+\.adaln_modulation_cross_attn\.")
            and has(r"blocks\.\d+\.cross_attn\.q_proj\.")
            and has(r"blocks\.\d+\.mlp\.layer1\.")
        ):
            return result(
                "Anima / Cosmos Predict2",
                "Cosmos-family adaptive transformer targets"
            )

    if not adapter:
        if (
            has(r"shared_block_modulation\.weight$")
            and has(r"layers\.\d+\.proj\.ffn_up_gate\.weight$")
        ):
            return result(
                "MOSS-Image", "Shared modulation and fused FFN",
                "diffusion_model", "High"
            )

        if (
            has(r"blocks\.\d+\.mlp\.layer1\.weight$")
            and has(r"llm_adapter\.blocks\.\d+\.cross_attn\.q_proj")
        ):
            return result(
                "Anima", "Cosmos blocks with LLM adapter",
                "diffusion_model", "High"
            )

    return None


def enrich(result, tensors):
    if result.get("complete") is False:
        return result

    detected = identify(tensors, result.get("kind"))

    if not detected:
        return result

    result = dict(result)
    result["extended_dna"] = detected

    result["structural_family"] = detected["family"]
    result["structural_family_confidence"] = detected["confidence"]

    if not result.get("architecture"):
        result["architecture"] = detected["family"]
        result["architecture_confidence"] = detected["confidence"]
        result["architecture_evidence"] = detected["evidence"]


    previous = result.get("kind")
    new_kind = detected.get("kind")

    if new_kind and new_kind != previous:
        if previous and not (
            previous == "diffusion_model"
            and new_kind == "lora"
            and detected["confidence"] == "High"
        ):
            result["confidence"] = "Review"
            result["extended_dna_warning"] = (
                f"Existing type {previous}; "
                f"structural candidate {new_kind}"
            )
            return result

        result["kind"] = new_kind
        result["confidence"] = detected["confidence"]
        result["reason"] = detected["evidence"]

    if result.get("family") in (None, "", "Unknown"):
        result["family"] = detected["family"]

    return result
