"""Extensible structural model identification."""

import json
import re
from pathlib import Path
from functools import lru_cache

import model_fingerprint

ROOT = Path(__file__).resolve().parent
REGISTRY = ROOT / "model_dna"
REGISTRY.mkdir(exist_ok=True)


@lru_cache(maxsize=4096)
def regex(pattern):
    return re.compile(pattern, re.IGNORECASE)


def matching(fp, pattern):
    expression = regex(pattern)

    return [
        (key, tensor)
        for key, tensor in fp.tensors.items()
        if expression.search(key)
    ]


def evaluate(fp, condition):
    pattern = condition["pattern"]
    matches = matching(fp, pattern)

    if "rank" in condition:
        matches = [
            (key, tensor)
            for key, tensor in matches
            if len(tensor["shape"]) == condition["rank"]
        ]

    if "shape" in condition:
        expected = condition["shape"]

        matches = [
            (key, tensor)
            for key, tensor in matches
            if len(tensor["shape"]) == len(expected)
            and all(
                wanted is None or actual == wanted
                for actual, wanted in zip(
                    tensor["shape"], expected
                )
            )
        ]

    if "dimension" in condition:
        dimension = condition["dimension"]
        axis = dimension["axis"]

        def valid(tensor):
            shape = tensor["shape"]

            if not -len(shape) <= axis < len(shape):
                return False

            value = shape[axis]

            return (
                value >= dimension.get("min", 0)
                and value <= dimension.get("max", 10**12)
                and (
                    "equals" not in dimension
                    or value == dimension["equals"]
                )
            )

        matches = [
            (key, tensor)
            for key, tensor in matches
            if valid(tensor)
        ]

    if "blocks" in condition:
        block_ids = set()

        for key, _ in matches:
            match = regex(pattern).search(key)

            if match and match.lastindex:
                block_ids.add(match.group(1))

        count = len(block_ids)
        limits = condition["blocks"]

        passed = (
            count >= limits.get("min", 0)
            and count <= limits.get("max", 10**12)
            and (
                "equals" not in limits
                or count == limits["equals"]
            )
        )

        return passed, {
            "pattern": pattern,
            "block_count": count,
            "examples": [key for key, _ in matches[:3]],
        }

    count = len(matches)

    passed = (
        count >= condition.get("min_matches", 1)
        and count <= condition.get("max_matches", 10**12)
    )

    return passed, {
        "pattern": pattern,
        "matches": count,
        "examples": [
            {
                "tensor": key,
                "shape": tensor["shape"],
            }
            for key, tensor in matches[:3]
        ],
    }


def load_rules():
    rules = []
    seen = set()

    for path in sorted(REGISTRY.glob("*.json")):
        data = json.loads(path.read_text())

        if data.get("schema_version") != 1:
            raise ValueError(
                f"Unsupported registry schema: {path}"
            )

        for rule in data["architectures"]:
            identity = rule["id"]

            if identity in seen:
                raise ValueError(
                    f"Duplicate architecture: {identity}"
                )

            seen.add(identity)

            if len(rule.get("required", [])) < 2:
                raise ValueError(
                    f"Insufficient evidence: {identity}"
                )

            for group in (
                "required", "optional", "forbidden"
            ):
                for condition in rule.get(group, []):
                    regex(condition["pattern"])

            rules.append(rule)

    return rules


def identify(fp):
    candidates = []

    for rule in load_rules():
        evidence = []

        if any(
            evaluate(fp, condition)[0]
            for condition in rule.get("forbidden", [])
        ):
            continue

        for condition in rule["required"]:
            passed, detail = evaluate(fp, condition)

            if not passed:
                break

            evidence.append(detail)

        else:
            optional = []

            for condition in rule.get("optional", []):
                passed, detail = evaluate(fp, condition)

                if passed:
                    optional.append(detail)

            candidates.append({
                "id": rule["id"],
                "architecture": rule["architecture"],
                "kind": rule["kind"],
                "family": rule.get("family"),
                "variant": rule.get("variant"),
                "source": rule.get("source"),
                "evidence": evidence,
                "optional_evidence": optional,
                "confidence": rule.get(
                    "confidence", "Probable"
                ),
            })

    if not candidates:
        return {
            "status": "unknown",
            "candidates": [],
        }

    if len(candidates) > 1:
        return {
            "status": "ambiguous",
            "candidates": candidates,
        }

    return {
        "status": "identified",
        **candidates[0],
        "candidates": candidates,
    }


def inspect(path):
    return identify(
        model_fingerprint.inspect(path)
    )
