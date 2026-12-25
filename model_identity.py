"""Persistent user-confirmed identities keyed by file content."""

import re
import json
import sqlite3
import hashlib
from pathlib import Path
from datetime import datetime, timezone

DB = (
    Path(__file__).resolve().parent
    / "library"
    / "loraloom.db"
)

FIELDS = {
    "kind",
    "architecture",
    "family",
    "variant",
    "parent",
    "loader",
    "category",
    "notes",
}


def connect():
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row

    con.execute("""
        CREATE TABLE IF NOT EXISTS model_identity_overrides (
            sha256 TEXT PRIMARY KEY,
            identity_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    con.commit()
    return con


def normalize_hash(digest):
    digest = str(digest).strip().lower()

    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid SHA-256")

    return digest


def file_hash(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as handle:
        before = handle.fileno()

        import os
        original = os.fstat(before)

        for chunk in iter(
            lambda: handle.read(8 * 1024 * 1024),
            b""
        ):
            digest.update(chunk)

        current = os.fstat(before)

        if (
            original.st_size != current.st_size
            or original.st_mtime_ns != current.st_mtime_ns
            or original.st_ctime_ns != current.st_ctime_ns
        ):
            raise ValueError(
                "File changed during hashing"
            )

    return digest.hexdigest()


def get(digest):
    digest = normalize_hash(digest)

    with connect() as con:
        row = con.execute("""
            SELECT identity_json
            FROM model_identity_overrides
            WHERE sha256 = ?
        """, (digest,)).fetchone()

    return json.loads(row[0]) if row else None


def save(digest, identity):
    digest = normalize_hash(digest)

    unknown = set(identity) - FIELDS

    if unknown:
        raise ValueError(
            f"Unknown identity fields: {unknown}"
        )

    cleaned = {
        key: str(value).strip()
        for key, value in identity.items()
        if value is not None and str(value).strip()
    }

    if not cleaned:
        raise ValueError("Empty identity assignment")

    now = datetime.now(timezone.utc).isoformat()

    with connect() as con:
        con.execute("""
            INSERT INTO model_identity_overrides
            VALUES (?, ?, ?, ?)
            ON CONFLICT(sha256) DO UPDATE SET
                identity_json = excluded.identity_json,
                updated_at = excluded.updated_at
        """, (
            digest,
            json.dumps(cleaned, ensure_ascii=False),
            now,
            now,
        ))

    return cleaned


def reset(digest):
    digest = normalize_hash(digest)

    with connect() as con:
        con.execute("""
            DELETE FROM model_identity_overrides
            WHERE sha256 = ?
        """, (digest,))


def all_assignments():
    with connect() as con:
        rows = con.execute("""
            SELECT *
            FROM model_identity_overrides
            ORDER BY updated_at DESC
        """).fetchall()

    return [
        {
            "sha256": row["sha256"],
            "identity": json.loads(row["identity_json"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def resolve(automatic, digest):
    manual = get(digest)

    result = dict(automatic)

    if manual:
        result["automatic_identity"] = dict(automatic)
        result.update(manual)
        result["identity_source"] = "Manual assignment"
        result["manual_identity"] = manual
    else:
        result["identity_source"] = "Automatic"

    return result
