"""ModelMoth architecture taxonomy and compatibility."""

from dataclasses import dataclass, asdict
import re


@dataclass(frozen=True)
class Family:
    architecture: str
    family: str
    parent: str = ""


UNKNOWN = Family("Unknown", "Unknown")

# Specific derivatives must precede their parent architectures.

RULES = [
    (r"pony[\s._-]*(?:v|version)?[\s._-]*7\b",
     Family("AuraFlow", "Pony V7", "AuraFlow")),

    (r"pony",
     Family("SDXL", "Pony", "Standard SDXL")),

    (r"noob[\s._-]*ai",
     Family("SDXL", "NoobAI XL", "Illustrious")),

    (r"illustrious",
     Family("SDXL", "Illustrious", "Standard SDXL")),

    (r"animagine",
     Family("SDXL", "Animagine XL", "Standard SDXL")),

    (r"sdxl.*(?:lightning|turbo|hyper)|"
     r"(?:lightning|turbo|hyper).*sdxl",
     Family("SDXL", "Distilled SDXL", "Standard SDXL")),

    (r"sdxl|stable[\s._-]*diffusion[\s._-]*xl|"
     r"\bsd[\s._-]*xl\b",
     Family("SDXL", "Standard SDXL")),

    (r"flux[\s._-]*2",
     Family("FLUX.2", "FLUX.2")),

    (r"flux.*kontext",
     Family("FLUX.1", "Kontext")),

    (r"flux.*schnell",
     Family("FLUX.1", "Schnell")),

    (r"flux.*(?:dev|\bd\b)",
     Family("FLUX.1", "Dev")),

    (r"flux",
     Family("FLUX.1", "Unspecified FLUX.1")),

    (r"qwen[\s._-]*image.*edit",
     Family("Qwen Image", "Image Edit")),

    (r"qwen[\s._-]*image",
     Family("Qwen Image", "Qwen Image")),

    (r"(?<![A-Za-z0-9])qie[ ._-]*[0-9]{4}(?![A-Za-z0-9])",
     Family("Qwen Image", "Image Edit")),

    (r"^qwen$",
     Family("Qwen Image", "Unspecified Qwen Image")),

    (r"z[\s._-]*image.*turbo",
     Family("Z-Image", "Turbo")),

    (r"z[\s._-]*image",
     Family("Z-Image", "Z-Image")),

    (r"aura[\s._-]*flow",
     Family("AuraFlow", "AuraFlow")),

    (r"(?:sd|stable[\s._-]*diffusion)"
     r"[\s._-]*3(?:[.\s_-]*5)?\b",
     Family("SD 3.x", "SD 3.x")),

    (r"(?:sd|stable[\s._-]*diffusion)"
     r"[\s._-]*2(?:[.\s_-]*[01])?\b",
     Family("SD 2.x", "SD 2.x")),

    (r"(?:sd|stable[\s._-]*diffusion)"
     r"[\s._-]*1(?:[.\s_-]*5)?\b",
     Family("SD 1.5", "SD 1.5")),

    (r"wan[\s._-]*2[.\s_-]*2",
     Family("Wan 2.2", "Wan 2.2")),

    (r"wan[\s._-]*2[.\s_-]*1",
     Family("Wan 2.1", "Wan 2.1")),

    (r"hunyuan[\s._-]*video",
     Family("HunyuanVideo", "HunyuanVideo")),

    (r"pixart",
     Family("PixArt", "PixArt")),

    (r"chroma",
     Family("Chroma", "Chroma")),
]

COMPILED = [
    (re.compile(pattern, re.I), family)
    for pattern, family in RULES
]


def classify(base_model="", *, override=None):
    """Classify an explicit provider base-model label."""

    if override:
        return Family(
            override["architecture"],
            override["family"],
            override.get("parent", "")
        )

    value = str(base_model or "").strip()

    for pattern, family in COMPILED:
        if pattern.search(value):
            return family

    return UNKNOWN


def describe(base_model="", *, override=None):
    return asdict(
        classify(base_model, override=override)
    )


def grouping(base_model):
    """Compact sidebar grouping without redundant levels."""

    result = classify(base_model)

    if result.architecture == result.family:
        return (result.architecture,)

    return (result.architecture, result.family)


def compatibility(left, right):
    """Conservative compatibility estimate for adapters."""

    a = left if isinstance(left, Family) else classify(left)
    b = right if isinstance(right, Family) else classify(right)

    if "Unknown" in (a.architecture, b.architecture):
        return {
            "status": "unknown",
            "label": "Compatibility unknown"
        }

    if a.architecture != b.architecture:
        return {
            "status": "different_architecture",
            "label": "Different architectures"
        }

    if a.family == b.family:
        return {
            "status": "same_family",
            "label": "Same model family"
        }

    return {
        "status": "experimental",
        "label": "Shared architecture; compatibility unverified"
    }


def known_families():
    result = {}

    for _, family in COMPILED:
        result.setdefault(
            family.architecture, set()
        ).add(family.family)

    return {
        architecture: sorted(families)
        for architecture, families in sorted(result.items())
    }


def classify_entry(entry):
    """Shared version-aware catalogue classification."""

    original = entry.get("family") or ""

    result = classify(
        entry.get("base_model") or original
    )

    if result.architecture == "Unknown":
        result = classify(original)

    if result.architecture == "Qwen Image":
        hint = classify(entry.get("version", ""))

        if (
            hint.architecture == "Qwen Image"
            and hint.family == "Image Edit"
        ):
            result = hint

    return result


# MODELMOTH COMPONENT-AWARE TAXONOMY

EXTRA_RULES = [
    (
        r"flux[\s._-]*2.*klein.*9[\s._-]*b",
        Family("FLUX.2", "Klein 9B")
    ),
    (
        r"flux[\s._-]*2.*klein.*4[\s._-]*b",
        Family("FLUX.2", "Klein 4B")
    ),
    (
        r"klein.*9[\s._-]*b",
        Family("FLUX.2", "Klein 9B")
    ),
    (
        r"klein.*4[\s._-]*b",
        Family("FLUX.2", "Klein 4B")
    ),
    (
        r"flux[\s._-]*2.*dev",
        Family("FLUX.2", "Dev")
    ),
    (
        r"(?:sd[\s._-]*xl|stable.diffusion.xl).*refiner",
        Family("SDXL", "Refiner")
    ),
]

COMPILED = [
    (re.compile(pattern, re.I), family)
    for pattern, family in EXTRA_RULES
] + COMPILED


_previous_classify_entry = classify_entry


def classify_entry(entry):
    result = _previous_classify_entry(entry)

    paths = entry.get(
        "primary_local_files",
        entry.get("local_files", [])
    )

    from pathlib import Path

    hints = [
        entry.get("base_model", ""),
        entry.get("version", ""),
        *[Path(path).stem for path in paths],
        entry.get("name", ""),
    ]

    specific = {
        "Klein 4B", "Klein 9B", "Refiner",
        "Image Edit",
    }

    for hint in hints:
        candidate = classify(hint)

        if candidate.architecture == "Unknown":
            continue

        if result.architecture == "Unknown":
            result = candidate

        elif (
            candidate.architecture == result.architecture
            and candidate.family in specific
        ):
            result = candidate

        elif (
            result.architecture == "FLUX.2"
            and candidate.architecture == "FLUX.2"
            and candidate.family == "Dev"
            and result.family == "FLUX.2"
        ):
            result = candidate

    return result


_previous_compatibility = compatibility


def compatibility(left, right):
    a = left if isinstance(left, Family) else classify(left)
    b = right if isinstance(right, Family) else classify(right)

    if a.architecture == b.architecture == "FLUX.2":
        distinct = {"Klein 4B", "Klein 9B", "Dev"}

        if (
            a.family in distinct
            and b.family in distinct
            and a.family != b.family
        ):
            return {
                "status": "different_variant",
                "label": "Different FLUX.2 model variants",
            }

    if a.architecture == b.architecture == "SDXL":
        if (a.family == "Refiner") != (b.family == "Refiner"):
            return {
                "status": "different_variant",
                "label": "SDXL base and refiner differ",
            }

    return _previous_compatibility(a, b)


# MODELMOTH SDXL FILENAME ALIASES

COMPILED = [
    (
        re.compile(r"sd[\s._-]*xl.*refiner", re.I),
        Family("SDXL", "Refiner")
    ),
    (
        re.compile(r"sd[\s._-]*xl", re.I),
        Family("SDXL", "Standard SDXL")
    ),
] + COMPILED


# MODELMOTH MANUAL IDENTITY RESOLUTION

_automatic_family_classification = classify_entry


def classify_entry(entry):
    automatic_entry = dict(entry)

    if entry.get("automatic_identity"):
        automatic_entry.update(
            entry["automatic_identity"]
        )

    result = _automatic_family_classification(
        automatic_entry
    )

    manual = entry.get("manual_identity") or {}

    if any(
        manual.get(field)
        for field in ("architecture", "family", "parent")
    ):
        return Family(
            manual.get("architecture") or result.architecture,
            manual.get("family") or result.family,
            manual.get("parent") or result.parent,
        )

    return result


# Additional structurally recognized architectures.

MODERN_RULES = [
    (
        r"krea[\s._-]*2",
        Family("Krea 2", "Krea 2")
    ),
    (
        r"minimax[\s._-]*h3",
        Family("MiniMax H3", "MiniMax H3")
    ),
    (
        r"moss[\s._-]*image",
        Family("MOSS-Image", "MOSS-Image")
    ),
    (
        r"anima\s*/\s*cosmos",
        Family("Cosmos Predict2", "Unspecified derivative")
    ),
    (
        r"\banima\b",
        Family("Cosmos Predict2", "Anima")
    ),
    (
        r"cosmos[\s._-]*predict[\s._-]*2",
        Family("Cosmos Predict2", "Cosmos Predict2")
    ),
]

COMPILED = [
    (re.compile(pattern, re.I), family)
    for pattern, family in MODERN_RULES
] + COMPILED

# Specific SDXL derivatives must precede generic aliases.
COMPILED = sorted(
    COMPILED,
    key=lambda item: item[1].family == "Standard SDXL"
)
