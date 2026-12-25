
"""ModelMoth agent command registry and JSON CLI."""

import argparse
import contextlib
import json
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

COMMANDS = [
    {
        "name": "commands",
        "category": "Reference",
        "description": "List all supported agent commands.",
        "effect": "Read only",
        "arguments": [],
        "example": "commands",
        "output": "Command definitions and usage information."
    },
    {
        "name": "catalogue",
        "category": "Catalogue",
        "description": "Query the model library by name or base family.",
        "effect": "May update derived inspection caches",
        "arguments": [
            ["--search", {"default": "", "help": "Search text"}],
            ["--base", {"default": "", "help": "Base family filter"}],
            ["--installed", {"action": "store_true"}]
        ],
        "example": 'catalogue --installed --search "flux"',
        "output": "Matching catalogue entries."
    },
    {
        "name": "classify",
        "category": "Recognition",
        "description": "Inspect a local model using the recognition engine.",
        "effect": "Inspection only",
        "arguments": [
            ["path", {"help": "Local model file"}]
        ],
        "example": 'classify "/path/to/model.safetensors"',
        "output": "Detected model type, architecture and evidence."
    },
    {
        "name": "families",
        "category": "Recognition",
        "description": "List supported architecture families.",
        "effect": "Read only",
        "arguments": [],
        "example": "families",
        "output": "Known model family taxonomy."
    },
    {
        "name": "model-types",
        "category": "Recognition",
        "description": "List recognized model categories.",
        "effect": "Read only",
        "arguments": [],
        "example": "model-types",
        "output": "Model category registry."
    },
    {
        "name": "model-paths",
        "category": "Configuration",
        "description": "Inspect resolved ComfyUI model directories.",
        "effect": "Read only",
        "arguments": [],
        "example": "model-paths",
        "output": "Resolved directories and configuration defaults."
    },
    {
        "name": "compatibility",
        "category": "Compatibility",
        "description": "Compare two declared model families.",
        "effect": "Read only",
        "arguments": [
            ["left", {"help": "First model family"}],
            ["right", {"help": "Second model family"}]
        ],
        "example": 'compatibility "SDXL" "Illustrious"',
        "output": "Family compatibility assessment, not a runtime test."
    },
    {
        "name": "recipe",
        "category": "Compatibility",
        "description": "Retrieve a supported workflow dependency recipe.",
        "effect": "Read only; no downloads",
        "arguments": [
            ["architecture", {"help": "Architecture name"}],
            ["variant", {"help": "Architecture variant"}]
        ],
        "example": 'recipe "FLUX.1" "Dev"',
        "output": "Known dependency recipe, if available."
    },
    {
        "name": "identities",
        "category": "Recognition",
        "description": "List manually assigned model identities.",
        "effect": "May initialize database schema",
        "arguments": [],
        "example": "identities",
        "output": "Stored manual identity assignments."
    },
    {
        "name": "audit",
        "category": "Maintenance",
        "description": "Inspect library placement without relocating files.",
        "effect": "May update inspection or verification schema",
        "arguments": [
            ["--full", {"action": "store_true"}]
        ],
        "example": "audit --full",
        "output": "Audit findings and proposed destinations."
    },
    {
        "name": "cache-stats",
        "category": "Maintenance",
        "description": "Count cached hashes, metadata and classifications.",
        "effect": "Read only; may initialize cache schema",
        "arguments": [],
        "example": "cache-stats",
        "output": "Cache record counts."
    },
    {
        "name": "cache-clear",
        "category": "Maintenance",
        "description": "Clear one disposable cache after explicit confirmation.",
        "effect": "Modifies derived caches",
        "arguments": [
            ["kind", {"choices": [
                "metadata", "classifications", "hashes",
                "inventory", "all"
            ]}],
            ["--yes", {"action": "store_true"}]
        ],
        "example": "cache-clear inventory --yes",
        "output": "Updated cache statistics."
    }
]


def command_prefix():
    return (
        "cd " + shlex.quote(str(ROOT))
        + " && "
        + shlex.quote(str(ROOT / ".venv/bin/python"))
        + " moth_agent.py "
    )


def reference():
    return [
        dict(item, command=command_prefix() + item["example"])
        for item in COMMANDS
    ]


def markdown():
    lines = [
        "# ModelMoth AI Agent Reference",
        "",
        "Commands return JSON on stdout.",
        "Diagnostics and errors go to stderr.",
        "Do not run modifying commands without user approval.",
        "Classification is evidence-based, not a runtime guarantee.",
        ""
    ]

    for item in reference():
        lines.extend([
            "## " + item["name"],
            item["description"],
            "",
            "Category: " + item["category"],
            "Effects: " + item["effect"],
            "Output: " + item["output"],
            "",
            "```bash",
            item["command"],
            "```",
            ""
        ])

        for name, options in item["arguments"]:
            lines.append(
                "- " + name + ": "
                + options.get("help", str(options))
            )

        lines.append("")

    return "\n".join(lines)


def execute(args):
    name = args.command

    if name == "commands":
        return reference()

    if name == "catalogue":
        import loom
        return loom.catalogue(
            base=args.base,
            search=args.search,
            installed=args.installed
        )

    if name == "classify":
        import classifier
        path = Path(args.path).expanduser().resolve()

        if not path.is_file():
            raise ValueError("Model file does not exist")

        return classifier.classify(path)

    if name == "families":
        import model_families
        return model_families.known_families()

    if name == "model-types":
        import model_types
        return model_types.MODEL_TYPES

    if name == "model-paths":
        import intake
        paths, defaults = intake.model_paths()
        return {"paths": paths, "defaults": defaults}

    if name == "compatibility":
        import model_families as families
        return families.compatibility(
            families.classify(args.left),
            families.classify(args.right)
        )

    if name == "recipe":
        import workflow_recipes
        return workflow_recipes.recipe(
            args.architecture, args.variant
        )

    if name == "identities":
        import model_identity
        return model_identity.all_assignments()

    if name == "audit":
        import library_repair
        return library_repair.audit(full=args.full)

    if name == "cache-stats":
        import cache_management
        return cache_management.statistics()

    if name == "cache-clear":
        if not args.yes:
            raise ValueError(
                "Explicit --yes confirmation required"
            )

        import cache_management
        cache_management.clear(args.kind)
        return cache_management.statistics()

    raise ValueError("Unsupported command")


def json_default(value):
    if isinstance(value, Path):
        return str(value)

    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)

    raise TypeError(
        "Unsupported JSON value: " + type(value).__name__
    )


def main():
    parser = argparse.ArgumentParser(
        description="ModelMoth AI agent interface"
    )

    sub = parser.add_subparsers(
        dest="command", required=True
    )

    for item in COMMANDS:
        command = sub.add_parser(
            item["name"], help=item["description"],
            description=item["description"]
            + " Effects: " + item["effect"]
        )

        for name, options in item["arguments"]:
            command.add_argument(name, **options)

    args = parser.parse_args()

    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = execute(args)

        payload = json.dumps(
            result, indent=2,
            ensure_ascii=False,
            default=json_default
        )

        print(payload)
        return 0

    except Exception as exc:
        print(json.dumps({
            "error": str(exc),
            "command": args.command
        }), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
