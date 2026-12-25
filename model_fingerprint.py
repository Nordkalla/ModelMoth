"""Read-only model fingerprints without loading tensor weights."""

import json
import struct
import re
import math
from pathlib import Path
from collections import Counter
from dataclasses import dataclass, field

MAX_HEADER = 100_000_000


@dataclass
class Fingerprint:
    format: str
    tensors: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    @property
    def keys(self):
        return tuple(self.tensors)

    def has(self, suffix):
        return any(
            key == suffix or key.endswith("." + suffix)
            for key in self.keys
        )

    def contains(self, fragment):
        return any(fragment in key for key in self.keys)

    def shape(self, suffix):
        matches = [
            value.get("shape")
            for key, value in self.tensors.items()
            if key == suffix or key.endswith("." + suffix)
        ]
        return matches[0] if len(matches) == 1 else None

    def blocks(self, namespace):
        pattern = re.compile(
            r"(?:^|\.)"
            + re.escape(namespace)
            + r"\.(\d+)\."
        )
        return len({
            int(match.group(1))
            for key in self.keys
            if (match := pattern.search(key))
        })

    def summary(self):
        return {
            "format": self.format,
            "tensor_count": len(self.tensors),
            "stored_elements": sum(
                math.prod(t.get("shape", []))
                for t in self.tensors.values()
            ),
            "dtypes": dict(Counter(
                t.get("dtype", "Unknown")
                for t in self.tensors.values()
            )),
            "metadata": self.metadata,
        }


def safetensors(path):
    path = Path(path)

    with path.open("rb") as handle:
        raw = handle.read(8)

        if len(raw) != 8:
            raise ValueError("Incomplete header")

        length = struct.unpack("<Q", raw)[0]

        if not 0 < length <= MAX_HEADER:
            raise ValueError("Invalid header length")

        if length + 8 > path.stat().st_size:
            raise ValueError("Truncated header")

        header = json.loads(handle.read(length))

    if not isinstance(header, dict):
        raise ValueError("Invalid tensor header")

    metadata = header.pop("__metadata__", {})
    tensors = {}
    ranges = []
    available = path.stat().st_size - length - 8

    for key, tensor in header.items():
        shape = tensor["shape"]
        start, end = tensor["data_offsets"]

        if (
            not isinstance(shape, list)
            or any(
                not isinstance(n, int) or n < 0
                for n in shape
            )
            or not 0 <= start <= end <= available
        ):
            raise ValueError(
                f"Invalid tensor descriptor: {key}"
            )

        ranges.append((start, end))

        tensors[key] = {
            "shape": shape,
            "dtype": tensor["dtype"],
        }

    cursor = 0

    for start, end in sorted(ranges):
        if start != cursor:
            raise ValueError("Overlapping or missing tensor data")
        cursor = end

    if cursor != available:
        raise ValueError("Unexpected tensor payload length")

    return Fingerprint(
        "safetensors",
        tensors,
        metadata
    )


def gguf(path):
    try:
        from gguf import GGUFReader
    except ImportError:
        raise RuntimeError(
            "GGUF inspection requires the gguf package"
        )

    reader = GGUFReader(str(path), mode="r")

    metadata = {}

    for key in (
        "general.architecture",
        "general.name",
        "general.basename",
        "general.size_label",
        "general.file_type",
        "general.quantization_version",
    ):
        item = reader.fields.get(key)

        if item is not None:
            try:
                metadata[key] = str(item.contents())
            except Exception:
                continue

    tensors = {
        tensor.name: {
            "shape": [
                int(n) for n in tensor.shape
            ],
            "dtype": str(tensor.tensor_type.name),
        }
        for tensor in reader.tensors
    }

    return Fingerprint("gguf", tensors, metadata)


def inspect(path):
    path = Path(path)

    with path.open("rb") as handle:
        magic = handle.read(4)

    if magic == b"GGUF":
        return gguf(path)

    if path.suffix.lower() in {
        ".safetensors", ".sft"
    }:
        return safetensors(path)

    raise ValueError(
        "Unsupported safe inspection format: "
        + path.suffix
    )
