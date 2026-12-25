"""Build ModelMoth's structural architecture catalogue."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "model_dna"
OUT.mkdir(exist_ok=True)

REF = Path.home() / "Documents/ModelMoth-References"

manifest = json.loads(
    (REF / "manifest.json").read_text()
)

rules = []


def key(name, **constraints):
    return {
        "pattern": r"(?:^|\.)" + re.escape(name) + "$",
        **constraints,
    }


def namespace(name):
    return {
        "pattern": r"(?:^|\.)" + re.escape(name) + r"\."
    }


def add(
    identity, architecture, kind, required,
    *, family=None, variant=None,
    forbidden=None, optional=None,
    repository="comfyui",
    confidence="Probable",
    evidence="Upstream-derived structural candidate"
):
    rules.append({
        "id": identity,
        "architecture": architecture,
        "kind": kind,
        "family": family or architecture,
        "variant": variant,
        "required": required,
        "forbidden": forbidden or [],
        "optional": optional or [],
        "confidence": confidence,
        "source": {
            "repository": repository,
            "revision": manifest["repositories"]
                .get(repository, {}).get("revision"),
            "evidence": evidence,
        },
    })


# ==========================================
# FLUX FAMILY
# ==========================================

add(
    "flux1", "FLUX.1", "diffusion_model",
    [
        key("img_in.weight", shape=[3072, 64]),
        key("txt_in.weight", shape=[3072, 4096]),
        namespace("double_blocks"),
        namespace("single_blocks"),
    ],
    forbidden=[
        key("double_stream_modulation_img.lin.weight"),
        namespace("distilled_guidance_layer"),
        namespace("nerf_blocks"),
        namespace("model.diffusion_model"),
    ],
    evidence="Local FLUX.1 Dev fingerprint and ComfyUI"
)

add(
    "flux2_klein_4b", "FLUX.2", "diffusion_model",
    [
        key("img_in.weight", shape=[3072, 128]),
        key("txt_in.weight", shape=[3072, 7680]),
        key(
            "double_stream_modulation_img.lin.weight",
            shape=[18432, 3072]
        ),
        namespace("double_blocks"),
        namespace("single_blocks"),
    ],
    family="Klein 4B",
    evidence="Both local Klein 4B fingerprints"
)

add(
    "flux2_other", "FLUX.2", "diffusion_model",
    [
        key("double_stream_modulation_img.lin.weight"),
        key("img_in.weight", rank=2),
        namespace("double_blocks"),
        namespace("single_blocks"),
    ],
    forbidden=[
        key("img_in.weight", shape=[3072, 128]),
    ],
    evidence="ComfyUI FLUX.2 discriminator"
)

add(
    "chroma", "Chroma", "diffusion_model",
    [
        namespace("distilled_guidance_layer"),
        namespace("double_blocks"),
        namespace("single_blocks"),
    ],
    forbidden=[
        namespace("nerf_blocks"),
        key("double_stream_modulation_img.lin.weight"),
    ]
)


# ==========================================
# IMAGE DIFFUSION
# ==========================================

add(
    "qwen_image", "Qwen Image", "diffusion_model",
    [
        key("img_in.weight", shape=[3072, 64]),
        key("txt_in.weight", shape=[3072, 3584]),
        namespace("transformer_blocks"),
    ],
    evidence="Local Qwen Image Edit 2511 fingerprint"
)

add(
    "z_image", "Z-Image", "diffusion_model",
    [
        namespace("context_refiner"),
        namespace("noise_refiner"),
        namespace("cap_embedder"),
        key("x_embedder.weight", shape=[3840, 64]),
    ],
    evidence="Local Z-Image Turbo fingerprint"
)

add(
    "sd3_mmdit", "SD3", "diffusion_model",
    [
        key("joint_blocks.0.context_block.attn.qkv.weight"),
        key("x_embedder.proj.weight", rank=4),
    ],
    forbidden=[
        namespace("first_stage_model"),
        namespace("cond_stage_model"),
    ],
    evidence="ComfyUI MMDiT detection"
)

add(
    "auraflow", "AuraFlow", "diffusion_model",
    [
        key("double_layers.0.attn.w1q.weight"),
        namespace("double_layers"),
        namespace("single_layers"),
    ]
)

add(
    "pixart", "PixArt", "diffusion_model",
    [
        key("adaln_single.emb.timestep_embedder.linear_1.bias"),
        key("pos_embed.proj.bias"),
        namespace("transformer_blocks"),
    ],
    forbidden=[
        namespace("video_patch_proj"),
        namespace("audio_patch_proj"),
    ]
)


# ==========================================
# BUNDLED SDXL CHECKPOINTS
# ==========================================

add(
    "sdxl_base_checkpoint", "SDXL", "checkpoint",
    [
        namespace("model.diffusion_model"),
        namespace("first_stage_model"),
        key(
            "conditioner.embedders.0.transformer.text_model."
            "embeddings.token_embedding.weight",
            shape=[49408, 768]
        ),
        key(
            "conditioner.embedders.1.model.token_embedding.weight",
            shape=[49408, 1280]
        ),
    ],
    family="SDXL Base architecture",
    evidence="Local SDXL Base checkpoint fingerprint"
)

add(
    "sdxl_refiner_checkpoint", "SDXL", "checkpoint",
    [
        namespace("model.diffusion_model"),
        namespace("first_stage_model"),
        key(
            "conditioner.embedders.0.model.token_embedding.weight",
            shape=[49408, 1280]
        ),
    ],
    forbidden=[
        namespace("conditioner.embedders.1"),
    ],
    family="SDXL Refiner architecture",
    evidence="Local SDXL Refiner checkpoint fingerprint"
)


# ==========================================
# VIDEO AND MULTIMODAL DIFFUSION
# ==========================================

add(
    "hunyuan_video", "HunyuanVideo", "diffusion_model",
    [
        key(
            "txt_in.individual_token_refiner.blocks.0.norm1.weight"
        ),
        namespace("double_blocks"),
        key("img_in.weight"),
    ]
)

add(
    "hunyuan_video_15_candidate",
    "HunyuanVideo", "diffusion_model",
    [
        key("double_blocks.0.attn.img_attn_qkv.weight"),
        key("double_blocks.0.attn.img_attn_q_norm.weight"),
        key("condition_embedder.time_embedder.linear_1.weight"),
        key("img_in.weight", rank=5),
    ],
    variant="1.5 candidate",
    evidence="ComfyUI video architecture detection"
)

add(
    "wan_candidate", "Wan", "diffusion_model",
    [
        key("blocks.0.self_attn.q.weight"),
        key("patch_embedding.weight", rank=5),
        namespace("text_embedding"),
        namespace("time_embedding"),
    ],
    evidence="Wan-style video transformer structure"
)


# ==========================================
# TEXT AND VISION ENCODERS
# ==========================================

add(
    "clip_l", "CLIP", "text_encoder",
    [
        key(
            "text_model.embeddings.token_embedding.weight",
            shape=[49408, 768]
        ),
        namespace("text_model.encoder.layers"),
        namespace("text_model.final_layer_norm"),
    ],
    family="CLIP-L",
    forbidden=[
        namespace("vision_model"),
        namespace("conditioner.embedders"),
        namespace("cond_stage_model"),
        namespace("model.diffusion_model"),
    ],
    repository="transformers",
    evidence="Local CLIP-L fingerprint"
)

add(
    "clip_vision", "CLIP Vision", "vision_encoder",
    [
        namespace("vision_model.encoder.layers"),
        namespace("vision_model.embeddings"),
        key("visual_projection.weight", rank=2),
    ],
    forbidden=[
        namespace("text_model"),
    ],
    repository="transformers",
    evidence="Local CLIP ViT-H fingerprint"
)

add(
    "t5_xxl", "T5", "text_encoder",
    [
        key(
            "encoder.embed_tokens.weight",
            shape=[32128, 4096]
        ),
        namespace("encoder.block"),
        key("encoder.final_layer_norm.weight"),
    ],
    family="T5 XXL architecture",
    forbidden=[
        namespace("decoder.block"),
        namespace("model.diffusion_model"),
    ],
    repository="transformers",
    evidence="Local T5 XXL FP8 fingerprint"
)

add(
    "qwen3_4b", "Qwen3", "text_encoder",
    [
        key(
            "model.embed_tokens.weight",
            shape=[151936, 2560]
        ),
        key("model.layers.0.self_attn.q_norm.weight"),
        key("model.layers.0.self_attn.k_norm.weight"),
        {
            "pattern": r"^model\.layers\.(\d+)\.",
            "blocks": {"equals": 36},
        },
    ],
    family="Qwen3 4B architecture",
    repository="transformers",
    evidence="Local Qwen3 4B and architectural constraints"
)


# ==========================================
# AUTOENCODERS
# ==========================================

add(
    "flux2_vae", "FLUX.2 AE", "vae",
    [
        key("post_quant_conv.weight", shape=[32, 32, 1, 1]),
        key("quant_conv.weight", shape=[64, 64, 1, 1]),
        namespace("encoder.down_blocks"),
        namespace("decoder.up_blocks"),
        key("bn.running_mean"),
    ],
    family="FLUX.2",
    forbidden=[
        namespace("model.diffusion_model"),
    ],
    evidence="Local FLUX.2 VAE fingerprint"
)

add(
    "flux_style_ae", "16-channel autoencoder", "vae",
    [
        key(
            "decoder.conv_in.weight",
            dimension={"axis": 1, "equals": 16}
        ),
        namespace("encoder.down"),
        namespace("decoder.up"),
        key("encoder.conv_in.weight"),
        key("decoder.conv_out.weight"),
    ],
    forbidden=[
        namespace("first_stage_model"),
        namespace("model.diffusion_model"),
    ],
    evidence="Local FLUX-style AE; exact compatibility unverified"
)


# ==========================================
# ADAPTERS AND CONDITIONING
# ==========================================

add(
    "ip_adapter", "IP-Adapter", "ipadapter",
    [
        namespace("image_proj"),
        {
            "pattern": r"^ip_adapter\.\d+\.to_k_ip\.weight$"
        },
        {
            "pattern": r"^ip_adapter\.\d+\.to_v_ip\.weight$"
        },
    ],
    evidence="Local IP-Adapter Plus fingerprint"
)

add(
    "controlnet_diffusers", "ControlNet", "controlnet",
    [
        namespace("controlnet_cond_embedding"),
        namespace("controlnet_down_blocks"),
        namespace("down_blocks"),
    ],
    repository="diffusers",
    evidence="Local SDXL ControlNet fingerprints"
)

add(
    "controlnet_original", "ControlNet", "controlnet",
    [
        namespace("zero_convs"),
        namespace("input_hint_block"),
        namespace("input_blocks"),
    ]
)


# ==========================================
# SEGMENTATION AND RESTORATION
# ==========================================

add(
    "birefnet", "BiRefNet", "background_removal",
    [
        namespace("bb.layers"),
        namespace("decoder.decoder_block1"),
        namespace("decoder.gdt_convs_2"),
        namespace("squeeze_module"),
    ],
    repository="transformers",
    evidence="Local BiRefNet fingerprint"
)

add(
    "sam", "Segment Anything", "segmentation",
    [
        namespace("image_encoder.patch_embed"),
        namespace("prompt_encoder"),
        namespace("mask_decoder"),
    ],
    repository="transformers",
    evidence="Original SAM component namespaces"
)

add(
    "sam2", "Segment Anything 2", "segmentation",
    [
        namespace("image_encoder.trunk"),
        namespace("memory_attention"),
        namespace("memory_encoder"),
        namespace("sam_mask_decoder"),
    ],
    repository="transformers",
    evidence="SAM2 component namespaces"
)

add(
    "rrdbnet", "RRDBNet", "upscaler",
    [
        key("conv_first.weight", rank=4),
        namespace("body.0.rdb1"),
        key("conv_last.weight", rank=4),
    ],
    repository="spandrel",
    evidence="BasicSR-style RRDBNet structure"
)

add(
    "swinir_candidate", "SwinIR", "upscaler",
    [
        namespace("layers.0.residual_group.blocks"),
        key("conv_first.weight", rank=4),
        key("conv_after_body.weight", rank=4),
        namespace("patch_embed"),
    ],
    forbidden=[
        namespace("layers.0.residual_group.overlap_attn"),
        namespace("conv_before_upsample.0"),
    ],
    repository="spandrel",
    evidence="Conservative SwinIR-style candidate"
)

add(
    "hat_candidate", "HAT", "upscaler",
    [
        namespace("layers.0.residual_group.blocks"),
        namespace("layers.0.residual_group.overlap_attn"),
        key("conv_first.weight", rank=4),
    ],
    repository="spandrel",
    evidence="Hybrid attention restoration structure"
)


# Write only our built-in registry.
# Additional user-defined JSON files are preserved.

target = OUT / "builtin_architectures.json"

target.write_text(json.dumps({
    "schema_version": 1,
    "architectures": rules,
}, indent=2) + "\n")

print("Architecture rules created:", len(rules))
print("Registry:", target)

from collections import Counter

print("\n=== COVERAGE ===")

for kind, count in sorted(
    Counter(rule["kind"] for rule in rules).items()
):
    print(kind, "|", count)
