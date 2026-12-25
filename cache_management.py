
"""Safe management of disposable intake caches."""

import sqlite3
from contextlib import closing

import intake
import metadata_lookup
import inventory_cache

from PySide6.QtWidgets import QMessageBox


def statistics():
    cache = intake.load_cache()

    result = {
        "hashes": sum(
            bool(entry.get("sha256"))
            for entry in cache.values()
        ),
        "classifications": sum(
            "classification" in entry
            for entry in cache.values()
        ),
        "metadata": 0,
    }

    if metadata_lookup.CACHE.exists():
        with closing(sqlite3.connect(metadata_lookup.CACHE)) as con:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type='table' AND name='metadata'"
            ).fetchone()

            if exists:
                result["metadata"] = con.execute(
                    "SELECT COUNT(*) FROM metadata"
                ).fetchone()[0]

    result["inventory"] = 0

    if inventory_cache.DB.exists():
        with closing(inventory_cache.connect()) as con:
            result["inventory"] = con.execute(
                "SELECT COUNT(*) FROM inventory"
            ).fetchone()[0]

    return result


def clear(kind):
    if kind not in {
        "metadata", "classifications", "hashes", "all", "inventory"
    }:
        raise ValueError("Unknown cache category")

    if kind == "inventory":
        inventory_cache.clear()
        return

    if kind in {"metadata", "all"}:
        if metadata_lookup.CACHE.exists():
            with closing(sqlite3.connect(metadata_lookup.CACHE)) as con:
                with con:
                    exists = con.execute(
                        "SELECT 1 FROM sqlite_master "
                        "WHERE type='table' AND name='metadata'"
                    ).fetchone()

                    if exists:
                        con.execute("DELETE FROM metadata")

    if kind in {"hashes", "classifications", "all"}:
        cache = intake.load_cache()

        if kind == "all":
            cache = {}

        elif kind == "hashes":
            for entry in cache.values():
                entry.pop("sha256", None)
                entry.pop("signature", None)
                entry.pop("file_identity", None)

        elif kind == "classifications":
            for entry in cache.values():
                for key in list(entry):
                    if key.startswith("classification"):
                        entry.pop(key)

        intake.save_cache(cache)


def describe(stats):
    return chr(10).join([
        f"Cached file hashes: {stats['hashes']}",
        f"Cached classifications: {stats['classifications']}",
        f"Cached metadata records: {stats['metadata']}",
        f"Cached installed models: {stats['inventory']}",
    ])


def manage(window, kind):
    if window.busy():
        return

    try:
        stats = statistics()

        if kind == "statistics":
            QMessageBox.information(
                window,
                "Cache statistics",
                describe(stats)
            )
            return

        descriptions = {
            "inventory": (
                "Installed model structures will be inspected "
                "again during the next catalogue refresh."
            ),
            "metadata": (
                "Online metadata will be fetched again."
            ),
            "classifications": (
                "Model tensor structures will be inspected again."
            ),
            "hashes": (
                "Model files will be hashed again. "
                "Large models may take considerable time. "
                "Their classifications may also need rebuilding."
            ),
            "all": (
                "Hashes, classifications and online metadata "
                "will all be rebuilt."
            ),
        }

        message = chr(10).join([
            describe(stats),
            "",
            descriptions[kind],
            "",
            "Installed models, catalogue records, manual identities "
            "and verification records will not be deleted.",
            "",
            "Clear the selected cache?"
        ])

        answer = QMessageBox.question(
            window,
            "Confirm cache reset",
            message,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        if window.busy():
            return

        clear(kind)

        QMessageBox.information(
            window,
            "Cache cleared",
            describe(statistics())
        )

        window.statusBar().showMessage(
            "Selected cache cleared"
        )

    except Exception as exc:
        QMessageBox.warning(
            window, "Cache management", str(exc)
        )
