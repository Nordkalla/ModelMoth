
"""Audit and repair misplaced installed model components."""

import json
import os
from pathlib import Path
from datetime import datetime, timezone

import classifier
import installer
import intake
import loom
import local_inventory
import model_types

from moth_progress import report, waiting


HISTORY = (
    Path(__file__).resolve().parent
    / "library"
    / "repair-history.jsonl"
)


def audit(full=False):
    import model_verification
    model_verification.engine_revision.cache_clear()
    roots = local_inventory.configured_roots()
    _, defaults = intake.model_paths()

    waiting("Locating installed model weights…")

    candidates = set()

    for root, kind in roots:
        if not root.is_dir():
            continue

        for path in root.rglob("*.safetensors"):
            if path.is_file() and not path.is_symlink():
                candidates.add(path.resolve())

    rows = []
    total = len(candidates)

    for number, path in enumerate(sorted(candidates), 1):
        report(
            number - 1, total,
            f"Auditing {path.name}",
            force=True,
        )

        row = {
            "filename": path.name,
            "source": str(path),
            "destination": "",
            "family": "Unknown",
            "kind": None,
            "folder_kind": None,
            "confidence": "Unknown",
            "size": 0,
            "status": "Review",
            "message": "",
        }

        try:
            original = installer.signature(path)

            folder_kind = next(
                (
                    kind for root, kind in roots
                    if path.is_relative_to(root)
                ),
                None,
            )

            if not full:
                cached = model_verification.cached_checkpoint(
                    path, original, folder_kind
                )

                if cached is not None:
                    rows.append(cached)
                    report(
                        number, total,
                        "Verified checkpoint skipped",
                        force=True,
                    )
                    continue

            info = classifier.classify(path)
            row["audit_cached"] = False
            kind = info.get("kind")

            row.update({
                "signature": original,
                "size": original[2],
                "kind": kind,
                "folder_kind": folder_kind,
                "family": info.get("family", "Unknown"),
                "architecture": info.get("architecture"),
                "variant": info.get("dna_variant"),
                "confidence": info.get("confidence", "Unknown"),
                "message": info.get("reason", ""),
            })

            if installer.signature(path) != original:
                raise ValueError("File changed during audit")

            if info.get("complete") is False:
                row["status"] = "Invalid"

            elif (
                info.get("complete") is not True
                or info.get("confidence") != "High"
                or kind not in model_types.MODEL_TYPES
            ):
                row["status"] = "Review"

            elif kind == folder_kind:
                row["status"] = "Correct"

            else:
                destination = installer.destination_for(
                    row, kind, defaults
                )

                row["destination"] = str(destination)

                if (
                    destination.exists()
                    or destination.is_symlink()
                ):
                    row["status"] = "Conflict"
                    row["message"] = "Destination already exists"

                else:
                    row["status"] = "Misplaced"
                    row["message"] = (
                        "High-confidence structural classification "
                        "differs from installation folder"
                    )

        except Exception as exc:
            row["status"] = "Error"
            row["message"] = str(exc)

        rows.append(row)

        report(
            number, total,
            "Model files inspected",
            force=True,
        )

    import model_verification
    return model_verification.annotate(rows)


def record_event(event):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)

    event = dict(event)
    event["time"] = datetime.now(
        timezone.utc
    ).isoformat()

    with HISTORY.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def relocate(row):
    if row["status"] != "Misplaced":
        raise ValueError("Model is not eligible for repair")

    source = Path(row["source"])
    destination = Path(row["destination"])

    roots = local_inventory.configured_roots()
    _, defaults = intake.model_paths()

    if source.is_symlink() or source.resolve() != source:
        raise ValueError("Invalid source path")

    if not any(
        source.is_relative_to(root)
        for root, kind in roots
    ):
        raise ValueError("Source is outside configured roots")

    original = installer.signature(source)

    if original != tuple(row["signature"]):
        raise ValueError("Source changed since audit")

    info = classifier.classify(source)

    if (
        info.get("complete") is not True
        or info.get("confidence") != "High"
        or info.get("kind") != row["kind"]
    ):
        raise ValueError("Classification changed since audit")

    expected_destination = installer.destination_for(
        row, row["kind"], defaults
    )

    if expected_destination != destination:
        raise ValueError("Destination changed since audit")

    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Destination already exists")

    if destination.parent.resolve() != destination.parent:
        raise ValueError("Destination contains symbolic links")

    digest = installer.digest_file(source)

    if installer.signature(source) != original:
        raise ValueError("Source changed during hashing")

    event = {
        "source": str(source),
        "destination": str(destination),
        "sha256": digest,
        "kind": row["kind"],
        "family": row["family"],
        "size": original[2],
    }

    # Confirm that the existing catalogue association
    # does not contradict the actual file contents.
    with loom.db() as con:
        existing = con.execute(
            "SELECT sha256 FROM local_files WHERE path=?",
            (str(source),),
        ).fetchone()

        if (
            existing
            and existing[0]
            and existing[0].lower() != digest.lower()
        ):
            raise ValueError(
                "Catalogue hash differs from file; rescan first"
            )

        if con.execute(
            "SELECT 1 FROM local_files WHERE path=?",
            (str(destination),),
        ).fetchone():
            raise ValueError(
                "Destination already has a catalogue record"
            )

    record_event({
        **event,
        "status": "planned",
    })

    # Existing installer function publishes the destination
    # exclusively and verifies its SHA-256.
    # It leaves the original source intact.
    installer.transfer(
        source, destination, digest, original
    )

    record_event({
        **event,
        "status": "destination_verified",
    })

    stat = destination.stat()

    # Preserve model IDs, provider metadata and notes.
    # Only the physical path association changes.
    try:
        with loom.db() as con:
            con.execute(
                "BEGIN IMMEDIATE"
            )

            existing = con.execute(
                "SELECT sha256 FROM local_files WHERE path=?",
                (str(source),),
            ).fetchone()

            if (
                existing
                and existing[0]
                and existing[0].lower() != digest.lower()
            ):
                raise ValueError(
                    "Catalogue changed during repair"
                )

            con.execute(
                """
                INSERT INTO local_files
                    (path, sha256, size, mtime)
                VALUES (?, ?, ?, ?)
                """,
                (
                    str(destination),
                    digest,
                    stat.st_size,
                    stat.st_mtime,
                ),
            )

            con.execute(
                "DELETE FROM local_files WHERE path=?",
                (str(source),),
            )

            con.commit()

    except Exception:
        # Keep both verified copies if database
        # reconciliation fails. Never risk losing weights.
        record_event({
            **event,
            "status": "database_repair_failed",
        })
        raise

    record_event({
        **event,
        "status": "catalogue_updated",
    })

    # A hard link may have changed ctime.
    if installer.signature(source)[:4] != original[:4]:
        record_event({
            **event,
            "status": "source_retained_changed",
        })
        return "Catalogue updated; changed source retained"

    try:
        source.unlink()

    except OSError as exc:
        record_event({
            **event,
            "status": "source_retained",
            "error": str(exc),
        })
        return f"Catalogue updated; source retained: {exc}"

    record_event({
        **event,
        "status": "completed",
    })

    return f"Repaired: {source.name}"


def repair(rows):
    results = []

    selected = [
        row for row in rows
        if row["status"] == "Misplaced"
    ]

    total = len(selected)

    for number, row in enumerate(selected, 1):
        report(
            number - 1, total,
            f"Repairing {row['filename']}",
            force=True,
        )

        try:
            results.append(relocate(row))

        except Exception as exc:
            results.append(
                f"{row['filename']}: {exc}"
            )

        finally:
            report(
                number, total,
                "Repair requests processed",
                force=True,
            )

    local_inventory.inspect_cached.cache_clear()

    try:
        waiting("Refreshing catalogue…")
        loom.scan()
        loom.export_library()

    except Exception as exc:
        results.append(
            f"Catalogue refresh failed: {exc}"
        )

    return results


def review_dialog(parent, rows):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout,
        QLabel, QPushButton, QTableWidget,
        QTableWidgetItem, QHeaderView,
        QAbstractItemView, QMessageBox, QApplication,
    )

    dialog = QDialog(parent)
    dialog.setWindowTitle("Audit & Repair Library")
    dialog.resize(1150, 650)

    layout = QVBoxLayout(dialog)

    heading = QLabel("Library health")
    heading.setStyleSheet(
        "font-size: 24px; font-weight: 600;"
    )
    layout.addWidget(heading)

    counts = {
        status: sum(
            row["status"] == status for row in rows
        )
        for status in (
            "Correct", "Misplaced", "Review",
            "Conflict", "Invalid", "Error"
        )
    }

    skipped = sum(
        bool(row.get("audit_cached")) for row in rows
    )
    inspected = len(rows) - skipped

    summary = QLabel(
        f"{inspected} inspected   ·   {skipped} skipped   ·   "
        f"{counts['Correct']} correctly placed   ·   "
        f"{counts['Misplaced']} misplaced   ·   "
        f"{counts['Review']} need review   ·   "
        f"{counts['Conflict']} conflicts   ·   "
        f"{counts['Invalid'] + counts['Error']} errors"
    )
    summary.setWordWrap(True)
    layout.addWidget(summary)

    explanation = QLabel(
        "Only high-confidence, complete models with an "
        "unoccupied destination can be repaired. "
        "Catalogue identities, notes and ratings are preserved."
    )
    explanation.setWordWrap(True)
    layout.addWidget(explanation)

    table = QTableWidget(len(rows), 8)

    # MODELMOTH AUDIT table THEME
    from PySide6.QtGui import QPalette, QColor
    from PySide6.QtCore import Qt

    audit_palette = table.palette()

    for role, color in [
        (QPalette.ColorRole.Base, "#faf9f2"),
        (QPalette.ColorRole.AlternateBase, "#edf1e7"),
        (QPalette.ColorRole.Text, "#304b39"),
        (QPalette.ColorRole.Window, "#f5f3ea"),
        (QPalette.ColorRole.WindowText, "#304b39"),
        (QPalette.ColorRole.Highlight, "#c5d9bc"),
        (QPalette.ColorRole.HighlightedText, "#24432e"),
    ]:
        audit_palette.setColor(role, QColor(color))

    table.setPalette(audit_palette)
    table.viewport().setPalette(audit_palette)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
    table.verticalHeader().setDefaultSectionSize(32)
    table.verticalHeader().hide()

    table.setStyleSheet("""
        QTableWidget {
            background-color: #faf9f2;
            alternate-background-color: #edf1e7;
            color: #304b39;
            border: 1px solid #cbd4c3;
            border-radius: 6px;
            selection-background-color: #c5d9bc;
            selection-color: #24432e;
            outline: none;
        }

        QTableWidget::item {
            padding: 5px;
            border-bottom: 1px solid #e1e5da;
        }

        QTableWidget::item:selected {
            background-color: #c5d9bc;
            color: #24432e;
        }

        QHeaderView::section {
            background-color: #dfe8d8;
            color: #36533b;
            border: none;
            border-bottom: 1px solid #b9c9b2;
            padding: 9px 6px;
            font-weight: 600;
        }

        QTableCornerButton::section {
            background-color: #dfe8d8;
            border: none;
        }
    """)


    table.setHorizontalHeaderLabels([
        "Repair", "Model", "Status", "Detected type",
        "Family", "Current location", "Proposed destination", "Verified"
    ])

    table.setEditTriggers(
        QAbstractItemView.EditTrigger.NoEditTriggers
    )

    table.setSelectionMode(
        QAbstractItemView.SelectionMode.NoSelection
    )

    table.verticalHeader().hide()

    rows = sorted(
        rows,
        key=lambda row: (
            row["status"] != "Misplaced",
            row["status"] == "Correct",
            row["filename"].lower(),
        ),
    )

    colors = {
        "Correct": "#6b9b72",
        "Misplaced": "#c49649",
        "Review": "#c49649",
        "Conflict": "#c66d69",
        "Invalid": "#c66d69",
        "Error": "#c66d69",
    }

    from PySide6.QtGui import QColor

    for index, row in enumerate(rows):
        check = QTableWidgetItem()

        if row["status"] == "Misplaced":
            check.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            check.setCheckState(Qt.CheckState.Unchecked)

        else:
            check.setFlags(Qt.ItemFlag.NoItemFlags)

        table.setItem(index, 0, check)

        kind = model_types.MODEL_TYPES.get(
            row["kind"], {}
        ).get("label", "Unknown")

        values = [
            row["filename"],
            (
                "Verified / skipped"
                if row.get("audit_cached")
                else "Correct folder"
                if row["status"] == "Correct"
                else row["status"]
            ),
            kind,
            row["family"],
            row["source"],
            row["destination"] or "—",
        ]

        for column, value in enumerate(values, 1):
            item = QTableWidgetItem(str(value))
            item.setToolTip(
                str(value) + "\n" + row["message"]
            )

            if column == 2:
                item.setForeground(
                    QColor(colors[row["status"]])
                )

            table.setItem(index, column, item)

        verification = QTableWidgetItem()

        if row["status"] == "Correct":
            verification.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
            )

            verification.setCheckState(
                Qt.CheckState.Checked
                if row.get("verification") == "Verified"
                else Qt.CheckState.Unchecked
            )

            if row.get("verification") == "Recheck":
                verification.setText("Recheck")

            verification.setToolTip(
                "Confirm that this model's classification "
                "is correct. Confirmation is saved by SHA-256."
            )
        else:
            verification.setFlags(Qt.ItemFlag.NoItemFlags)

        table.setItem(index, 7, verification)

    header = table.horizontalHeader()
    header.setSectionResizeMode(
        7, QHeaderView.ResizeMode.ResizeToContents
    )

    for column in range(5):
        header.setSectionResizeMode(
            column,
            QHeaderView.ResizeMode.ResizeToContents
        )

    for column in (5, 6):
        header.setSectionResizeMode(
            column,
            QHeaderView.ResizeMode.Stretch
        )

    layout.addWidget(table, 1)

    warning = QLabel(
        "Repair changes physical file paths. Existing saved "
        "ComfyUI workflows may need their loader selections "
        "updated afterwards. Close active workflows before repair."
    )
    warning.setWordWrap(True)
    layout.addWidget(warning)

    buttons = QHBoxLayout()
    buttons.addStretch()

    cancel = QPushButton("Close")
    cancel.clicked.connect(dialog.reject)
    buttons.addWidget(cancel)

    apply = QPushButton("Repair selected models")
    buttons.addWidget(apply)
    layout.addLayout(buttons)

    def selected():
        return [
            row for index, row in enumerate(rows)
            if row["status"] == "Misplaced"
            and table.item(index, 0).checkState()
                == Qt.CheckState.Checked
        ]

    def update_button(*args):
        count = len(selected())
        apply.setEnabled(count > 0)
        apply.setText(
            f"Repair selected models ({count})"
        )

    def verification_changed(item):
        if item.column() != 7:
            return

        import model_verification

        row = rows[item.row()]
        checked = (
            item.checkState() == Qt.CheckState.Checked
        )

        previous = row.get("verification", "Unverified")

        table.blockSignals(True)
        QApplication.setOverrideCursor(
            Qt.CursorShape.WaitCursor
        )

        try:
            state = model_verification.set_verified(
                row, checked
            )

            row["verification"] = state
            item.setText("")

        except Exception as exc:
            item.setCheckState(
                Qt.CheckState.Checked
                if previous == "Verified"
                else Qt.CheckState.Unchecked
            )

            QMessageBox.warning(
                dialog, "Verification failed", str(exc)
            )

        finally:
            QApplication.restoreOverrideCursor()
            table.blockSignals(False)

    table.itemChanged.connect(verification_changed)
    table.itemChanged.connect(update_button)
    apply.clicked.connect(dialog.accept)
    update_button()

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return []

    return selected()
