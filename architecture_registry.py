
"""Declarative, structural architecture identification."""

import json
import re
from pathlib import Path
from functools import lru_cache

import model_types

REGISTRY = (
    Path(__file__).resolve().parent
    / "architecture_signatures.json"
)


@lru_cache(maxsize=8)
def load_registry(mtime):
    data = json.loads(REGISTRY.read_text())

    if data.get("schema_version") != 1:
        raise ValueError("Unsupported signature schema")

    rules = data["architectures"]
    seen = set()

    for rule in rules:
        if rule["id"] in seen:
            raise ValueError("Duplicate architecture ID")

        seen.add(rule["id"])

        if rule["kind"] not in model_types.MODEL_TYPES:
            raise ValueError("Unknown model category")

        if len(rule["required"]) < 2:
            raise ValueError("Insufficient structural evidence")

        for pattern in (
            rule["required"] + rule.get("excluded", [])
        ):
            re.compile(pattern)

    return rules


def identify(keys):
    keys = tuple(key.lower() for key in keys)

    rules = load_registry(
        REGISTRY.stat().st_mtime_ns
    )

    matches = []

    for rule in rules:
        evidence = []

        for pattern in rule["required"]:
            regex = re.compile(pattern)

            match = next(
                (key for key in keys if regex.search(key)),
                None,
            )

            if match is None:
                break

            evidence.append(match)

        else:
            if any(
                re.search(pattern, key)
                for pattern in rule.get("excluded", [])
                for key in keys
            ):
                continue

            matches.append({
                "id": rule["id"],
                "label": rule["label"],
                "kind": rule["kind"],
                "family": rule.get("family"),
                "evidence": evidence,
                "source": rule.get("source"),
            })

    if not matches:
        return None

    if len(matches) > 1:
        return {
            "ambiguous": True,
            "matches": matches,
        }

    return matches[0]
