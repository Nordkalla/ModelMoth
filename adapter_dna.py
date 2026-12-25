"""Structural adapter recognition and base-model matching."""

import re
import json
from pathlib import Path
from collections import defaultdict

import model_fingerprint
import model_dna

REFERENCES = (
    Path.home()
    / "Documents/ModelMoth-References"
    / "architecture-index/local-fingerprints"
)

PAIR_PATTERNS = [
    (r"\.lora_down\.weight$", "down"),
    (r"\.lora_up\.weight$", "up"),
    (r"\.lora_A(?:\.[^.]+)?\.weight$", "down"),
    (r"\.lora_B(?:\.[^.]+)?\.weight$", "up"),
    (r"\.lora\.down\.weight$", "down"),
    (r"\.lora\.up\.weight$", "up"),
    (r"\.lora_linear_layer\.down\.weight$", "down"),
    (r"\.lora_linear_layer\.up\.weight$", "up"),
]

PAIR_PATTERNS = [
    (re.compile(pattern, re.I), direction)
    for pattern, direction in PAIR_PATTERNS
]


def normalize(name):
    name = name.lower()

    # Keep text encoders separate from diffusion layers.
    # SDXL encoder 1 is the CLIP-L component.
    aliases = (
        (
            "conditioner.embedders.0.transformer.text_model.",
            "te1.text_model.",
        ),
        (
            "lora_te1_text_model_",
            "te1.text_model.",
        ),
        (
            "lora_te2_",
            "te2.",
        ),
        (
            "conditioner.embedders.1.model.",
            "te2.",
        ),
    )

    for source, target in aliases:
        if name.startswith(source):
            name = target + name[len(source):]
            break

    for prefix in (
        "base_model.model.",
        "model.diffusion_model.",
        "diffusion_model.",
        "lora_unet_",
        "lora_transformer_",
        "transformer.",
        "unet.",
    ):
        if name.startswith(prefix):
            name = name[len(prefix):]

    name = re.sub(r"\.weight$", "", name)

    return re.sub(r"[^a-z0-9]", "", name)


def adapter_type(fp):
    keys = [key.lower() for key in fp.keys]

    markers = {
        "LoHa": ("hada_w1", "hada_w2"),
        "LoKr": ("lokr_w1", "lokr_w2"),
        "OFT": ("oft_blocks",),
        "BOFT": ("boft",),
        "DoRA": ("dora_scale", "lora_magnitude_vector"),
    }

    detected = [
        label for label, patterns in markers.items()
        if any(
            marker in key
            for marker in patterns
            for key in keys
        )
    ]

    if detected:
        return " + ".join(detected)

    return "LoRA"


def extract_targets(fp):
    pairs = defaultdict(dict)

    for name, tensor in fp.tensors.items():
        for pattern, direction in PAIR_PATTERNS:
            match = pattern.search(name)

            if match:
                target = name[:match.start()]

                pairs[target][direction] = {
                    "name": name,
                    "shape": tensor["shape"],
                }
                break

    targets = []
    unresolved = []

    for name, pair in pairs.items():
        if not {"down", "up"} <= pair.keys():
            unresolved.append({
                "target": name,
                "reason": "Incomplete adapter pair",
            })
            continue

        down = pair["down"]["shape"]
        up = pair["up"]["shape"]

        shape = None

        if len(down) == 2 and len(up) == 2:
            if down[0] == up[1]:
                shape = [up[0], down[1]]

        elif len(down) == 4 and len(up) == 4:
            if down[0] == up[1]:
                if up[2:] == [1, 1]:
                    shape = [
                        up[0], down[1], *down[2:]
                    ]
                elif down[2:] == [1, 1]:
                    shape = [
                        up[0], down[1], *up[2:]
                    ]

        if shape is None:
            unresolved.append({
                "target": name,
                "reason": (
                    "Unsupported decomposition "
                    "or inconsistent adapter rank"
                ),
                "down": down,
                "up": up,
            })
            continue

        targets.append({
            "target": name,
            "normalized": normalize(name),
            "rank": down[0],
            "shape": shape,
        })

    return targets, unresolved


def base_index(fp):
    index = defaultdict(list)

    for name, tensor in fp.tensors.items():
        if not name.endswith(".weight"):
            continue

        if len(tensor["shape"]) not in {2, 4}:
            continue

        index[normalize(name)].append({
            "name": name,
            "shape": tensor["shape"],
        })

    return index


def compare(targets, base, index=None):
    if index is None:
        index = base_index(base)

    matched = []
    conflicts = []
    missing = []

    for target in targets:
        candidates = index.get(
            target["normalized"], []
        )

        if not candidates:
            missing.append(target["target"])
            continue

        valid = [
            candidate for candidate in candidates
            if candidate["shape"] == target["shape"]
        ]

        if len(valid) == 1:
            matched.append({
                "adapter": target["target"],
                "base": valid[0]["name"],
                "shape": target["shape"],
            })

        elif len(valid) > 1:
            missing.append(target["target"])

        else:
            conflicts.append({
                "adapter": target["target"],
                "expected": target["shape"],
                "available": [
                    candidate["shape"]
                    for candidate in candidates
                ],
            })

    total = len(targets)

    return {
        "targets": total,
        "matched": len(matched),
        "conflicts": len(conflicts),
        "unmatched": len(missing),
        "coverage": len(matched) / max(total, 1),
        "matched_examples": matched[:5],
        "conflict_examples": conflicts[:5],
        "unmatched_examples": missing[:5],
    }


def reference_models():
    for path in sorted(REFERENCES.glob("*.json")):
        record = json.loads(path.read_text())

        if record["installation_category"] not in {
            "checkpoint", "diffusion_model"
        }:
            continue

        fp = model_fingerprint.Fingerprint(
            record["format"],
            record["tensors"],
        )

        yield record, fp



from functools import lru_cache


def reference_revision():
    files = sorted(REFERENCES.glob("*.json"))
    files += sorted(model_dna.REGISTRY.glob("*.json"))

    revision = []

    for path in files:
        stat = path.stat()
        revision.append((
            str(path),
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns
        ))

    return tuple(revision)


@lru_cache(maxsize=1)
def prepared_references(revision):
    prepared = []

    for record, base in reference_models():
        prepared.append((
            record,
            base,
            base_index(base),
            model_dna.identify(base)
        ))

    if reference_revision() != revision:
        raise RuntimeError(
            "Reference files changed during preparation"
        )

    return tuple(prepared)


def identify(fp):
    targets, unresolved = extract_targets(fp)
    subtype = adapter_type(fp)

    result = {
        "kind": "lora",
        "adapter_type": subtype,
        "target_count": len(targets),
        "unresolved_count": len(unresolved),
        "unresolved_examples": unresolved[:5],
        "candidates": [],
        "status": "unknown",
    }

    if not targets:
        return result

    for record, base, index, identity in prepared_references(reference_revision()):
        evidence = compare(targets, base, index=index)

        if not evidence["matched"]:
            continue


        result["candidates"].append({
            "filename": record["filename"],
            "architecture": identity.get("architecture"),
            "family": identity.get("family"),
            **evidence,
        })

    result["candidates"].sort(
        key=lambda item: (
            item["conflicts"] == 0,
            item["coverage"],
            item["matched"],
        ),
        reverse=True,
    )

    supported = [
        item for item in result["candidates"]
        if item["conflicts"] == 0
        and item["matched"] >= 3
        and item["coverage"] >= 0.80
    ]

    if not supported:
        return result

    families = {
        (item["architecture"], item["family"])
        for item in supported
        if item["architecture"]
    }

    if len(families) == 1:
        architecture, family = next(iter(families))

        result.update({
            "status": "identified",
            "architecture": architecture,
            "family": family,
            "confidence": "Probable structural target",
        })

    elif len(families) > 1:
        result["status"] = "ambiguous"

    return result
