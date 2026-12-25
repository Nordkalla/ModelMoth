"""Persistent human confirmation of model classification."""

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

import model_identity
import classifier
import installer

DB = Path(__file__).resolve().parent / "library/loraloom.db"


def connect():
    con = sqlite3.connect(DB, timeout=30)
    con.execute("""
        CREATE TABLE IF NOT EXISTS model_verifications (
            sha256 TEXT PRIMARY KEY,
            evidence TEXT NOT NULL,
            verified_at TEXT NOT NULL
        )
    """)
    con.commit()
    return con


def evidence(row, digest):
    return json.dumps({
        "kind": row.get("kind"),
        "family": row.get("family"),
        "architecture": row.get("architecture"),
        "variant": row.get("variant"),
        "manual_identity": model_identity.get(digest),
    }, sort_keys=True)


def lookup(row, digest):
    with connect() as con:
        record = con.execute(
            "SELECT evidence FROM model_verifications "
            "WHERE sha256=?", (digest,)
        ).fetchone()

    if not record:
        return "Unverified"

    if record[0] != evidence(row, digest):
        return "Recheck"

    return "Verified"


def annotate(rows):
    import loom

    with loom.db() as con:
        cached = {
            row["path"]: dict(row)
            for row in con.execute(
                "SELECT * FROM local_files"
            )
        }

    for row in rows:
        row["verification"] = "Unverified"

        if row["status"] != "Correct":
            continue

        path = Path(row["source"])
        record = cached.get(str(path))

        if not record:
            continue

        try:
            stat = path.stat()

            if (
                stat.st_size != record["size"]
                or stat.st_mtime != record["mtime"]
            ):
                continue

            digest = record["sha256"].lower()
            row["verification"] = lookup(row, digest)

        except OSError:
            continue

    return rows


def set_verified(row, checked, *, digest=None):
    path = Path(row["source"])
    original = installer.signature(path)

    if original != tuple(row["signature"]):
        raise ValueError("File changed. Run another audit.")

    digest = digest or installer.digest_file(path)

    if installer.signature(path) != original:
        raise ValueError("File changed during verification.")

    if checked:
        if row["status"] != "Correct":
            raise ValueError("Resolve classification issues first.")

        info = classifier.classify(path)

        if (
            info.get("complete") is not True
            or info.get("confidence") != "High"
            or info.get("kind") != row["kind"]
            or info.get("family") != row["family"]
            or info.get("architecture") != row.get("architecture")
            or info.get("dna_variant") != row.get("variant")
        ):
            raise ValueError("Classification changed. Audit again.")

        with connect() as con:
            con.execute("""
                INSERT OR REPLACE INTO model_verifications
                VALUES (?, ?, ?)
            """, (
                digest,
                evidence(row, digest),
                datetime.now(timezone.utc).isoformat(),
            ))

    else:
        with connect() as con:
            con.execute(
                "DELETE FROM model_verifications WHERE sha256=?",
                (digest,)
            )

    return "Verified" if checked else "Unverified"


# MODELMOTH VERIFIED CHECKPOINTS

import hashlib
from functools import lru_cache


@lru_cache(maxsize=1)
def engine_revision():
    root = Path(__file__).resolve().parent
    digest = hashlib.sha256()

    files = [
        root / name for name in (
            "classifier.py", "extended_dna.py",
            "model_dna.py",
            "adapter_dna.py",
            "model_fingerprint.py",
            "architecture_registry.py",
            "architecture_signatures.json",
            "model_types.py",
            "model_families.py",
        )
    ]

    files.extend(sorted(
        (root / "model_dna").rglob("*.json")
    ))

    for path in files:
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode())
            digest.update(path.read_bytes())

    return digest.hexdigest()


def checkpoint_connection():
    con = connect()
    con.execute("""
        CREATE TABLE IF NOT EXISTS verification_checkpoints (
            sha256 TEXT PRIMARY KEY,
            engine TEXT NOT NULL,
            identity TEXT NOT NULL,
            snapshot TEXT NOT NULL
        )
    """)
    con.commit()
    return con


def cached_checkpoint(path, signature, folder_kind):
    import loom

    with loom.db() as con:
        record = con.execute(
            "SELECT sha256, size, mtime "
            "FROM local_files WHERE path=?",
            (str(path),)
        ).fetchone()

    if not record:
        return None

    stat = path.stat()

    if (
        stat.st_size != record["size"]
        or stat.st_mtime != record["mtime"]
    ):
        return None

    digest = record["sha256"].lower()

    with checkpoint_connection() as con:
        saved = con.execute(
            "SELECT engine, identity, snapshot "
            "FROM verification_checkpoints WHERE sha256=?",
            (digest,)
        ).fetchone()

    if not saved:
        return None

    if saved[0] != engine_revision():
        return None

    identity = json.dumps(
        model_identity.get(digest),
        sort_keys=True
    )

    if saved[1] != identity:
        return None

    row = json.loads(saved[2])

    if tuple(row["signature"]) != tuple(signature):
        return None

    if row.get("kind") != folder_kind:
        return None

    if lookup(row, digest) != "Verified":
        return None

    row.update({
        "source": str(path),
        "filename": path.name,
        "folder_kind": folder_kind,
        "verification": "Verified",
        "audit_cached": True,
        "message": "Verified checkpoint; file unchanged",
    })

    return row


_original_set_verified = set_verified


def set_verified(row, checked):
    path = Path(row["source"])
    original = installer.signature(path)

    if original != tuple(row["signature"]):
        raise ValueError("File changed. Run another audit.")

    digest = installer.digest_file(path)

    if installer.signature(path) != original:
        raise ValueError("File changed during hashing.")

    state = _original_set_verified(
        row, checked, digest=digest
    )

    if installer.signature(path) != tuple(row["signature"]):
        raise ValueError("File changed during confirmation")

    with checkpoint_connection() as con:
        if checked:
            con.execute("""
                INSERT OR REPLACE INTO verification_checkpoints
                VALUES (?, ?, ?, ?)
            """, (
                digest,
                engine_revision(),
                json.dumps(
                    model_identity.get(digest),
                    sort_keys=True
                ),
                json.dumps(row, sort_keys=True),
            ))
        else:
            con.execute(
                "DELETE FROM verification_checkpoints "
                "WHERE sha256=?", (digest,)
            )

    return state
