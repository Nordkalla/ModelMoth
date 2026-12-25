"""Index upstream model detection evidence without importing it."""

import ast
import json
import re
from pathlib import Path

ROOT = Path.home() / "Documents" / "ModelMoth-References"
OUTPUT = ROOT / "architecture-index"
OUTPUT.mkdir(exist_ok=True)

manifest = json.loads(
    (ROOT / "manifest.json").read_text()
)

records = []
errors = []

tensor_pattern = re.compile(
    r"(?:weight|bias|embedding|projection|"
    r"transformer_blocks|double_blocks|single_blocks|"
    r"attn|encoder|decoder|norm)",
    re.IGNORECASE
)


def inspect_source(repo, path):
    try:
        source = path.read_text(
            encoding="utf-8",
            errors="replace"
        )
        tree = ast.parse(source)

    except (OSError, SyntaxError) as exc:
        errors.append({
            "path": str(path),
            "error": str(exc),
        })
        return

    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue

        condition = ast.get_source_segment(
            source, node.test
        ) or ""

        literals = sorted({
            child.value
            for child in ast.walk(node.test)
            if isinstance(child, ast.Constant)
            and isinstance(child.value, str)
            and tensor_pattern.search(child.value)
            and len(child.value) < 500
        })

        if not literals:
            continue

        if not any(
            token in condition
            for token in (
                "state_dict", "state_keys",
                "keys", ".shape", "tensor",
                "sd[", "sd."
            )
        ):
            continue

        records.append({
            "repository": repo,
            "revision": manifest["repositories"]
                .get(repo, {}).get("revision"),
            "path": str(path.relative_to(ROOT)),
            "line": node.lineno,
            "condition": condition[:5000],
            "tensor_literals": literals,
        })


comfy = ROOT / "comfyui"

for name in (
    "model_detection.py",
    "supported_models.py",
    "supported_models_base.py",
    "sd.py",
    "controlnet.py",
):
    path = comfy / "comfy" / name

    if path.is_file():
        inspect_source("comfyui", path)


spandrel = ROOT / "spandrel"

if spandrel.is_dir():
    for path in spandrel.rglob("*.py"):
        if "architectures" in path.parts:
            inspect_source("spandrel", path)


(OUTPUT / "structural-conditions.json").write_text(
    json.dumps(records, indent=2)
)

(OUTPUT / "index-errors.json").write_text(
    json.dumps(errors, indent=2)
)

print("Structural conditions indexed:", len(records))
print("Parse errors:", len(errors))

print("\n=== INDEXED REPOSITORIES ===")

for repo in sorted({
    record["repository"] for record in records
}):
    count = sum(
        record["repository"] == repo
        for record in records
    )
    print(repo, "|", count)

print("\n=== COMFYUI STRUCTURAL CONDITIONS ===")

for record in records:
    if (
        record["repository"] == "comfyui"
        and record["path"].endswith(
            "model_detection.py"
        )
    ):
        print(
            "\nLINE", record["line"],
            "\n", record["condition"]
        )

print("\nIndex:", OUTPUT)
