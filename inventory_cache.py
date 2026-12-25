"""Persistent installed-model recognition cache."""

import hashlib
import json
import sqlite3
from pathlib import Path
from contextlib import closing

import classifier
import adapter_dna
import model_verification

DB = Path(__file__).resolve().parent / "library/inventory-cache.db"


def revision():
    model_verification.engine_revision.cache_clear()
    digest = hashlib.sha256(
        model_verification.engine_revision().encode()
    )
    for path in sorted(adapter_dna.REFERENCES.glob("*.json")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def signature(path):
    stat = path.stat()
    return json.dumps([
        stat.st_dev, stat.st_ino, stat.st_size,
        stat.st_mtime_ns, stat.st_ctime_ns
    ])


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=3)
    con.execute("""
        CREATE TABLE IF NOT EXISTS inventory (
            path TEXT PRIMARY KEY,
            signature TEXT NOT NULL,
            revision TEXT NOT NULL,
            result TEXT NOT NULL
        )
    """)
    return con


def inspect(filename, engine):
    path = Path(filename)
    before = signature(path)

    try:
        with closing(connect()) as con:
            row = con.execute(
                "SELECT result FROM inventory "
                "WHERE path=? AND signature=? AND revision=?",
                (str(path), before, engine)
            ).fetchone()

        if row:
            result = json.loads(row[0])
            if signature(path) == before:
                return result
    except (sqlite3.Error, ValueError, OSError):
        pass

    result = classifier.classify(path)

    if signature(path) != before:
        raise OSError("Model changed during inspection")

    if result.get("complete") is not True:
        return result

    if any(
        value for key, value in result.items()
        if key.endswith("_error")
    ):
        return result

    # Only retain fields consumed by the inventory.
    compact = {
        key: result.get(key)
        for key in (
            "kind", "family", "confidence", "complete"
        )
    }

    try:
        with closing(connect()) as con:
            with con:
                con.execute(
                    "INSERT OR REPLACE INTO inventory "
                    "VALUES (?, ?, ?, ?)",
                    (
                        str(path), before, engine,
                        json.dumps(compact)
                    )
                )
    except (sqlite3.Error, OSError):
        pass

    return compact


def clear():
    with closing(connect()) as con:
        with con:
            con.execute("DELETE FROM inventory")
