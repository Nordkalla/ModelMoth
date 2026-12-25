"""Shared catalogue identity resolution."""

from pathlib import Path
import model_identity
import model_types


def installed_assignments():
    import loom

    assignments = {
        row["sha256"]: row["identity"]
        for row in model_identity.all_assignments()
    }

    result = {}

    with loom.db() as con:
        rows = con.execute(
            "SELECT path, sha256, size, mtime FROM local_files"
        ).fetchall()

    for row in rows:
        manual = assignments.get(row["sha256"].lower())

        if not manual:
            continue

        path = Path(row["path"])

        try:
            stat = path.stat()

            if (
                stat.st_size != row["size"]
                or stat.st_mtime != row["mtime"]
            ):
                continue

            result[str(path.resolve())] = manual

        except OSError:
            continue

    return result


def apply_entries(entries):
    assignments = installed_assignments()

    for entry in entries:
        paths = (
            entry.get("primary_local_files")
            or entry.get("local_files")
            or []
        )

        identities = [
            assignments.get(str(Path(path).resolve()))
            for path in paths
        ]

        identities = [
            identity for identity in identities
            if identity
        ]

        if not identities:
            continue

        manual = identities[0]

        if any(
            identity != manual
            for identity in identities[1:]
        ):
            entry["identity_conflict"] = (
                "Multiple manual identities for this version"
            )
            continue

        entry["automatic_identity"] = {
            key: entry.get(key)
            for key in ("kind", "type", "family", "base_model")
        }

        entry["manual_identity"] = dict(manual)
        entry["identity_source"] = "Manual assignment"

        kind = manual.get("kind")

        if kind in model_types.MODEL_TYPES:
            entry["kind"] = kind
            entry["type"] = model_types.MODEL_TYPES[kind]["label"]
            entry["workflow_context"] = (
                model_types.workflow_context(kind)
            )

        if manual.get("family"):
            entry["family"] = manual["family"]

        if manual.get("architecture") or manual.get("family"):
            entry["base_model"] = " ".join(
                dict.fromkeys(
                    value for value in (
                        manual.get("architecture"),
                        manual.get("family"),
                    )
                    if value
                )
            )

        for field in (
            "architecture", "variant", "parent",
            "loader", "category",
        ):
            if manual.get(field):
                entry[field] = manual[field]

    return entries
