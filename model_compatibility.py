
"""Conservative model compatibility and dependency discovery."""

from pathlib import Path
from model_families import classify_entry, compatibility


BASE_TYPES = {
    "checkpoint",
    "diffusion model",
    "diffusion_model",
    "diffusionmodel",
}

ADAPTER_TYPES = {
    "lora",
    "locon",
    "lycoris",
}


def kind(entry):
    return str(entry.get("type") or "").casefold()


def installed(entry):
    return any(
        Path(path).is_file()
        for path in entry.get("local_files", [])
    )


def candidates(entry, entries):
    source_kind = kind(entry)

    if source_kind in ADAPTER_TYPES:
        targets = BASE_TYPES
    elif source_kind in BASE_TYPES:
        targets = ADAPTER_TYPES
    else:
        return []

    source = classify_entry(entry)
    result = []

    for other in entries:
        if kind(other) not in targets:
            continue

        if not installed(other):
            continue

        target = classify_entry(other)
        relation = compatibility(source, target)

        if relation["status"] not in {
            "same_family", "experimental"
        }:
            continue

        result.append({
            "entry": other,
            "relation": relation,
        })

    return sorted(
        result,
        key=lambda row: (
            row["relation"]["status"] != "same_family",
            row["entry"]["name"].casefold(),
            row["entry"]["version"],
        )
    )


DEPENDENCIES = {
    "Qwen Image": [
        {
            "name": "Qwen Image VAE",
            "categories": ("vae",),
            "tokens": ("qwen", "vae"),
        },
        {
            "name": "Qwen 2.5 VL text encoder",
            "categories": ("text_encoders", "clip"),
            "tokens": ("qwen", "vl"),
        },
    ],
}

WEIGHT_EXTENSIONS = {
    ".safetensors", ".gguf", ".pt",
    ".pth", ".bin", ".ckpt", ".sft",
}


def dependencies(entry):
    import local_inventory

    architecture = classify_entry(entry).architecture
    requirements = DEPENDENCIES.get(architecture, [])

    if not requirements:
        return []

    try:
        import intake
        paths, _ = intake.model_paths()
        roots = local_inventory.configured_roots()
    except Exception:
        return [{
            "name": requirement["name"],
            "status": "Unable to inspect configured paths",
            "files": [],
            "color": "grey",
        } for requirement in requirements]

    results = []

    for requirement in requirements:
        matches = set()
        identified = set()
        rejected = set()
        inspected = False
        errors = False

        expected = requirement.get("expected_kind")

        if not expected:
            expected = (
                "vae"
                if "vae" in requirement["categories"]
                else "text_encoder"
            )

        filenames = requirement.get("filenames", ())
        tokens = requirement.get("tokens", ())

        for category in requirement["categories"]:
            for folder in paths.get(category, []):
                folder = Path(folder)

                if not folder.is_dir():
                    continue

                inspected = True

                try:
                    for file in folder.rglob("*"):
                        if (
                            not file.is_file()
                            or file.suffix.lower()
                            not in WEIGHT_EXTENSIONS
                        ):
                            continue

                        name = file.name.casefold()

                        if filenames:
                            match = name in filenames
                        else:
                            match = bool(tokens) and all(
                                token in name for token in tokens
                            )

                        if not match:
                            continue

                        filename = str(file.resolve())

                        try:
                            info = local_inventory.identify(
                                file, roots
                            )
                        except Exception:
                            errors = True
                            matches.add(filename)
                            continue

                        if not info:
                            continue

                        if (
                            info.get("complete") is False
                            or info.get("classification_conflict")
                        ):
                            rejected.add(filename)
                            continue

                        matches.add(filename)

                        if (
                            info.get("tensor_kind") == expected
                            and info.get("complete") is True
                            and info.get("confidence") ==
                            "Folder and tensor structure agree"
                        ):
                            identified.add(filename)

                except OSError:
                    errors = True

        if identified:
            status = (
                "Component identified; "
                "runtime compatibility untested"
            )
            color = "green"

        elif matches:
            status = "Candidate file found; unverified"
            color = "yellow"

        elif rejected:
            status = "Matching files invalid or misclassified"
            color = "red"

        elif inspected and not errors:
            status = "No matching filename found"
            color = "red"

        else:
            status = "Unable to establish installation status"
            color = "grey"

        results.append({
            "name": requirement["name"],
            "status": status,
            "color": color,
            "files": sorted(matches),
            "identified_files": sorted(identified),
            "rejected_files": sorted(rejected),
        })

    return results



def report(entry, entries):
    family = classify_entry(entry)

    lines = [
        "# Model compatibility",
        "",
        f"**Architecture:** {family.architecture}",
        "",
        f"**Family:** {family.family}",
        "",
        f"**Provider base label:** {entry.get('base_model', 'Unknown')}",
        "",
        "Compatibility is inferred from catalogue metadata.",
        "Shared architecture does not guarantee working adapters.",
        "",
    ]

    if kind(entry) in ADAPTER_TYPES:
        lines.append("## Installed base models")
    elif kind(entry) in BASE_TYPES:
        lines.append("## Installed adapters")
    else:
        lines.append("## Related models")

    lines.append("")

    matches = candidates(entry, entries)

    if not matches:
        lines.append(
            "No installed catalogue matches identified."
        )

    for row in matches:
        other = row["entry"]
        relation = row["relation"]

        lines.extend([
            f"### {other['name']}",
            f"**Version:** {other['version']}",
            "",
            relation["label"],
            "",
        ])

    lines.extend(["", "## Workflow dependencies", ""])

    requirements = dependencies(entry)

    if not requirements:
        lines.append(
            "No dependency rules are registered for this family."
        )

    for requirement in requirements:
        lines.extend([
            f"### {requirement['name']}",
            requirement["status"],
            "",
        ])

        for file in requirement["files"]:
            lines.append(f"- `{Path(file).name}`")

        lines.append("")

    return chr(10).join(lines)


# MODELMOTH VISUAL COMPATIBILITY

import html
import re
import model_types


def effective_kind(entry):
    return model_types.normalize(
        entry.get("kind") or entry.get("type")
    )


def variant(entry):
    family = classify_entry(entry)

    hints = " ".join([
        str(entry.get("base_model") or ""),
        str(entry.get("version") or ""),
        *[
            Path(path).stem
            for path in entry.get(
                "primary_local_files",
                entry.get("local_files", [])
            )
        ],
    ]).lower()

    if family.family.startswith("Klein"):
        if re.search(r"\bbase\b|[_-]base", hints):
            return family.family + " Base"

        if effective_kind(entry) in BASE_TYPES:
            return family.family + " Distilled"

    if family.architecture == "Qwen Image":
        match = re.search(
            r"(?:qie|edit)[\s._-]*(\d{4})",
            hints
        )

        if match:
            return family.family + " " + match.group(1)

    return family.family


def visual_relation(left, right):
    a = classify_entry(left)
    b = classify_entry(right)

    relation = compatibility(a, b)
    status = relation["status"]

    if status == "unknown":
        return "grey", "Architecture not established"

    if status in {
        "different_architecture", "different_variant"
    }:
        return "red", relation["label"]

    if status == "experimental":
        return "yellow", "Shared architecture; unverified"

    av = variant(left)
    bv = variant(right)

    if av != bv:
        return "yellow", "Related family; different variant"

    if "unspecified" in av.lower():
        return "yellow", "Exact training target unknown"

    if av in {"FLUX.2", "Unknown"}:
        return "yellow", "Exact model variant unknown"

    return "green", "Matches declared training family"


PALETTE = {
    "green": ("#e5eedc", "#416b3e", "#a8c29a", "MATCH"),
    "yellow": ("#f7eed6", "#8a681e", "#d8c28b", "POSSIBLE"),
    "red": ("#f4e4df", "#994c44", "#d7aaa2", "INCOMPATIBLE"),
    "grey": ("#ecece5", "#73796c", "#c9cdc1", "UNKNOWN"),
}


def esc(value):
    return html.escape(str(value or ""))


def visual_card(title, subtitle, color, detail=""):
    colors = {
        "green": "#507b47",
        "yellow": "#ad8735",
        "red": "#b65c53",
        "grey": "#92998b",
    }

    fg = colors[color]

    icon = (
        Path(__file__).resolve().parent
        / "assets" / "compatibility"
        / f"{color}.png"
    ).as_uri()

    extra = (
        f'<br><span style="color:#798473;'
        f'font-size:11px;">{esc(detail)}</span>'
        if detail else ""
    )

    return f"""
    <table width="100%" cellspacing="0"
           cellpadding="4" border="0">
      <tr>
        <td width="30" valign="middle">
          <img src="{icon}" width="21" height="21"/>
        </td>
        <td valign="middle">
          <span style="font-size:14px;
                       color:#344638;">
            <b>{esc(title)}</b>
          </span>
          <br>
          <span style="font-size:12px;color:{fg};">
            {esc(subtitle)}
          </span>
          {extra}
        </td>
      </tr>
    </table>
    """


def visual_candidates(entry, entries):
    source = effective_kind(entry)

    if source in ADAPTER_TYPES:
        targets = BASE_TYPES
    elif source in BASE_TYPES:
        targets = ADAPTER_TYPES
    else:
        return []

    result = []

    for other in entries:
        if effective_kind(other) not in targets:
            continue

        if not installed(other):
            continue

        if other["version_id"] == entry["version_id"]:
            continue

        if effective_kind(other) in BASE_TYPES:
            import local_inventory

            try:
                roots = local_inventory.configured_roots()
                components = [
                    local_inventory.identify(filename, roots)
                    for filename in other.get(
                        "primary_local_files",
                        other.get("local_files", [])
                    )
                ]

                components = [
                    component for component in components
                    if component
                ]

                if components and all(
                    component.get("complete") is False
                    or component.get("classification_conflict")
                    or component.get("tensor_kind") in {
                        "text_encoder", "vae",
                        "vision_encoder", "lora",
                        "controlnet", "embedding"
                    }
                    for component in components
                ):
                    continue

            except Exception:
                pass

        color, reason = visual_relation(entry, other)

        result.append((color, reason, other))

    order = {
        "green": 0,
        "yellow": 1,
        "grey": 2,
        "red": 3,
    }

    return sorted(
        result,
        key=lambda row: (
            order[row[0]],
            row[2]["name"].casefold(),
            row[2]["version"],
        )
    )


DEPENDENCIES["FLUX.2"] = [
    {
        "name": "FLUX.2 VAE",
        "categories": ("vae",),
        "filenames": ("flux2-vae.safetensors",),
        "expected_kind": "vae",
    },
]

DEPENDENCIES["FLUX.1"] = [
    {
        "name": "FLUX.1 autoencoder",
        "categories": ("vae",),
        "filenames": ("ae.safetensors",),
        "expected_kind": "vae",
    },
    {
        "name": "CLIP-L text encoder",
        "categories": ("text_encoders", "clip"),
        "filenames": ("clip_l.safetensors",),
        "expected_kind": "text_encoder",
    },
    {
        "name": "T5 XXL text encoder",
        "categories": ("text_encoders", "clip"),
        "tokens": ("t5", "xxl"),
        "expected_kind": "text_encoder",
    },
]


def report_html(entry, entries, show_incompatible=True):
    family = classify_entry(entry)
    target = variant(entry)

    parts = [f"""
    <html>
    <body style="background-color:#faf9f1;
        color:#344638; font-size:13px;">

    <h1 style="font-family:Georgia;
        color:#31583e; font-size:25px;">
        Model compatibility
    </h1>

    <table width="100%" cellpadding="8"
        cellspacing="4">
      <tr>
        <td width="50%" bgcolor="#e8ecdf">
          <span style="color:#6d8068;">ARCHITECTURE</span>
          <br><b style="font-size:21px;color:#31583e;">
            {esc(family.architecture)}
          </b>
        </td>
        <td width="50%" bgcolor="#e8ecdf">
          <span style="color:#6d8068;">MODEL VARIANT</span>
          <br><b style="font-size:21px;color:#31583e;">
            {esc(target)}
          </b>
        </td>
      </tr>
    </table>

    <p style="color:#75816f;">
      Provider base label: {esc(entry.get("base_model"))}
    </p>
    """]

    source = effective_kind(entry)

    heading = (
        "Installed base models"
        if source in ADAPTER_TYPES
        else "Installed adapters"
        if source in BASE_TYPES
        else "Related models"
    )

    parts.append(f"<h2>{heading}</h2>")

    rows = visual_candidates(entry, entries)

    matches = [
        row for row in rows
        if row[0] in {"green", "yellow"}
    ]

    if source in ADAPTER_TYPES:
        exact = any(row[0] == "green" for row in rows)
        possible = any(row[0] == "yellow" for row in rows)
        unknown = any(row[0] == "grey" for row in rows)

        if exact:
            color = "green"
            heading = "Matching base model installed"
            message = (
                "An installed model matches the declared "
                "training target. Runtime compatibility "
                "has not been verified."
            )
        elif possible or unknown:
            color = "yellow"
            heading = "Base model compatibility uncertain"
            message = (
                "Installed candidates exist, but an exact "
                "training target match has not been established."
            )
        else:
            color = "red"
            heading = "No matching base model installed"
            message = (
                f"Target: {family.architecture} / {target}. "
                "No matching base was identified in your "
                "installed catalogue."
            )

        bg, fg, border, _ = PALETTE[color]

        icon = (
            Path(__file__).resolve().parent
            / "assets" / "compatibility"
            / f"{color}.png"
        ).as_uri()

        banner = f"""
        <table width="100%" cellspacing="0"
               cellpadding="12"
               style="background-color:{bg};
                      border:1px solid {border};">
          <tr>
            <td width="42" valign="middle">
              <img src="{icon}" width="32" height="32"/>
            </td>
            <td valign="middle">
              <b style="font-size:19px;color:{fg};">
                {esc(heading)}
              </b>
              <br>
              <span style="font-size:13px;color:{fg};">
                {esc(message)}
              </span>
            </td>
          </tr>
        </table>
        <p style="margin:8px;">&nbsp;</p>
        """

        parts.insert(len(parts) - 1, banner)

        # MODELMOTH DOWNLOAD SOURCES
        if not exact:
            from model_sources import (
                base_sources, render_sources
            )

            sources = base_sources(
                family.architecture, target
            )

            parts.insert(
                len(parts) - 1,
                "<h2>Find the intended base model</h2>"
                + render_sources(sources)
                + "<p style='color:#75816f;'>"
                  "Download the appropriate weights, then "
                  "use Gather Downloads to install them."
                  "</p><hr>"
            )

    if not rows:
        parts.append(
            "<p>No relevant installed catalogue entries.</p>"
        )

    for color, reason, other in rows:
        if color == "red" and not show_incompatible:
            continue

        parts.append(visual_card(
            other["name"] + " · " + other["version"],
            reason,
            color,
            variant(other),
        ))

    # MODELMOTH COMPLETE SETUP ACTIONS
    from workflow_recipes import recipe
    from urllib.parse import quote
    import json

    plan = recipe(family.architecture, target)

    if plan and source in BASE_TYPES | ADAPTER_TYPES:
        links = []

        def setup_link(label, include_base):
            payload = quote(json.dumps([
                family.architecture,
                target,
                include_base,
            ]), safe="")

            return (
                f'<p><a href="modelmoth-setup:{payload}" '
                'style="color:#416b3e;font-size:15px;">'
                f'<b>{label}</b></a></p>'
            )

        if plan["dependencies"]:
            links.append(setup_link(
                "Download all required dependencies",
                False,
            ))

        if plan["base"]:
            links.append(setup_link(
                "Complete model setup",
                True,
            ))

        if links:
            parts.append(
                "<h2>Download planner</h2>"
                + "".join(links)
                + "<p>Review missing files and generate "
                  "one terminal command.</p><hr>"
            )

    parts.append("<h2>Workflow components</h2>")

    requirements = []

    if source in BASE_TYPES | ADAPTER_TYPES:
        requirements = dependencies(entry)

        if (
            family.architecture == "FLUX.2"
            and family.family.startswith("Klein")
        ):
            size = "9b" if "9B" in family.family else "4b"

            import intake

            try:
                paths, _ = intake.model_paths()

                found = sorted({
                    str(file)
                    for category in ("text_encoders", "clip")
                    for folder in paths.get(category, [])
                    if Path(folder).is_dir()
                    for file in Path(folder).rglob("*")
                    if file.is_file()
                    and file.suffix.lower() in WEIGHT_EXTENSIONS
                    and "qwen" in file.name.lower()
                    and size in file.name.lower()
                })

                requirements.append({
                    "name": "Qwen 3 " + size.upper() + " encoder",
                    "status": (
                        "Candidate filename found; unverified"
                        if found else
                        "No matching filename found"
                    ),
                    "files": found,
                })

            except Exception:
                pass

    for requirement in requirements:
        files = requirement["files"]

        parts.append(visual_card(
            requirement["name"],
            requirement["status"],
            requirement.get("color", "yellow"),
            ", ".join(Path(f).name for f in files),
        ))

        if not files:
            from model_sources import (
                component_sources, render_sources
            )

            parts.append(render_sources(
                component_sources(requirement["name"])
            ))


    if not requirements:
        parts.append(
            "<p>No separate component rules registered "
            "for this selection.</p>"
        )

    parts.append("""
    <hr>
    <p style="color:#75816f;font-size:11px;">
      Green: matching declared target.
      Yellow: possible or unverified.
      Red: different architecture or incompatible variant.
      Grey: insufficient identification.
      <br><br>
      Recommendations are inferred from metadata and
      local file identification, not runtime testing.
    </p>
    </body></html>
    """)

    return "".join(parts)
