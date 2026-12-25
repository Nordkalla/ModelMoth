from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QTreeWidget,
    QTreeWidgetItem, QDialogButtonBox, QHeaderView,
    QComboBox, QPushButton, QInputDialog
)

import intake
import installer
import model_types


class IntakeDialog(QDialog):

    def __init__(self, rows, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Gather downloads")
        self.resize(1180, 620)

        self.rows = rows
        _, self.defaults = intake.model_paths()

        layout = QVBoxLayout(self)

        heading = QLabel("Downloads intake")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        description = QLabel(
            "Review model types and installation destinations. "
            "Select a type to resolve unidentified models. "
            "Duplicates and incomplete downloads remain untouched."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)

        # MODELMOTH INTAKE POLISH
        from pathlib import Path
        from PySide6.QtCore import QSize

        icons = (
            Path(__file__).resolve().parent / "ui_icons"
        ).as_posix()


        self.tree.setUniformRowHeights(True)
        self.tree.setUpdatesEnabled(False)

        self.tree.setStyleSheet("""
            QTreeWidget::item {
                min-height: 38px;
                padding: 3px;
            }

            QTreeWidget::indicator {
                width: 17px;
                height: 17px;
            }

            QTreeWidget::indicator:checked {
                image: url(CHECKED_ICON);
            }

            QTreeWidget::indicator:unchecked {
                image: url(UNCHECKED_ICON);
            }

            QComboBox {
                min-height: 24px;
                padding: 3px 22px 3px 8px;
                border: 1px solid #cbd5c3;
                border-radius: 7px;
                background: #fbfaf5;
                color: #34523a;
            }

            QComboBox::drop-down {
                width: 20px;
                border: none;
            }
        """.replace(
            "CHECKED_ICON", icons + "/checkbox-on.svg"
        ).replace(
            "UNCHECKED_ICON", icons + "/checkbox-off.svg"
        ))

        self.tree.setIndentation(0)

        self.tree.setHeaderLabels([
            "File", "Model type", "Base family",
            "Status", "Destination / details"
        ])

        for index, row in enumerate(rows):
            item = QTreeWidgetItem(self.tree, [
                row["filename"],
                row["type"],
                row["family"],
                row["status"],
                row["destination"] or row["message"]
            ])

            item.setData(
                0, Qt.ItemDataRole.UserRole, index
            )

            item.setSizeHint(0, QSize(0, 40))
            item.setToolTip(0, row["filename"])
            self.update_item(item, row)

            if row.get("blocked"):
                continue

            combo = QComboBox()
            combo.setMinimumHeight(30)
            combo.setMaxVisibleItems(12)
            combo.addItem("Select model type", None)

            for kind, spec in sorted(
                model_types.MODEL_TYPES.items(),
                key=lambda pair: pair[1]["label"].lower()
            ):
                combo.addItem(spec["label"], kind)

            selected = combo.findData(row.get("kind"))
            combo.setCurrentIndex(max(0, selected))

            combo.currentIndexChanged.connect(
                lambda _, i=item, r=row, c=combo:
                    self.change_type(i, r, c)
            )

            self.tree.setItemWidget(item, 1, combo)

        header = self.tree.header()

        header.setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )

        for column, width in enumerate(
            (310, 195, 120, 105)
        ):
            self.tree.setColumnWidth(column, width)

        header.setStretchLastSection(True)
        layout.addWidget(self.tree)

        assign = QPushButton("Assign model identity…")
        assign.clicked.connect(self.assign_identity)
        assign.setMaximumWidth(240)
        layout.addWidget(
            assign, alignment=Qt.AlignmentFlag.AlignLeft
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.button(
            QDialogButtonBox.StandardButton.Ok
        ).setText("Install selected models")

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        from desktop import polish_dropdowns
        polish_dropdowns(self)
        self.tree.setUpdatesEnabled(True)

    def assign_identity(self):
        from PySide6.QtWidgets import QMessageBox
        import model_families

        item = self.tree.currentItem()

        if item is None:
            return

        row = self.rows[
            item.data(0, Qt.ItemDataRole.UserRole)
        ]

        if row.get("blocked") or not row.get("sha256"):
            QMessageBox.information(
                self, "Identity unavailable",
                "This file cannot be assigned during intake."
            )
            return

        families = model_families.known_families()
        architectures = sorted(families)

        current = model_families.classify(
            row.get("family", "")
        )

        detected = (
            row.get("architecture") or current.architecture
        )

        if detected not in architectures:
            architectures.insert(0, detected or "Unknown")

        index = architectures.index(detected or "Unknown")

        architecture, accepted = QInputDialog.getItem(
            self, "Model architecture",
            "Architecture:", architectures, index, True
        )

        if not accepted or not architecture.strip():
            return

        architecture = architecture.strip()
        choices = families.get(architecture, [architecture])

        index = (
            choices.index(current.family)
            if current.family in choices else 0
        )

        family, accepted = QInputDialog.getItem(
            self, "Training family",
            "Family:", choices, index, True
        )

        if not accepted or not family.strip():
            return

        family = family.strip()

        identity = dict(row.get("manual_identity") or {})
        identity.update(row.get("pending_identity") or {})
        identity.update(
            architecture=architecture,
            family=family
        )

        row["pending_identity"] = identity
        row["architecture"] = architecture
        row["family"] = family
        row["training_family_confidence"] = "Manual assignment"

        installer.configure_row(
            row, row.get("kind"), self.defaults
        )

        item.setText(2, family)
        self.update_item(item, row)

    def update_item(self, item, row):
        item.setText(2, row.get("family") or "Unknown")
        item.setText(3, row["status"])

        details = [
            "Architecture: " + str(
                row.get("architecture") or "Unknown"
            ),
            "Type confidence: " + str(
                row.get("kind_confidence") or "Unknown"
            ),
            "Architecture confidence: " + str(
                row.get("architecture_confidence") or "Unknown"
            ),
            "Training family: " + str(
                row.get("training_family_confidence") or "Unverified"
            ),
        ]

        if row.get("provider_family"):
            details.append(
                "Provider: " + row["provider_family"]
            )

        if row.get("structural_family"):
            details.append(
                "Structural: " + row["structural_family"]
            )

        if row.get("family_warning"):
            details.append(row["family_warning"])

        item.setToolTip(2, chr(10).join(details))

        detail = (
            row["destination"]
            if row["status"] in {"Ready", "Duplicate"}
            else row["message"]
        )

        item.setText(4, detail)
        item.setToolTip(4, detail)

        flags = item.flags()

        if row["status"] == "Ready":
            item.setFlags(
                flags | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(
                0, Qt.CheckState.Checked
            )
        else:
            item.setData(
                0, Qt.ItemDataRole.CheckStateRole, None
            )
            item.setFlags(
                flags & ~Qt.ItemFlag.ItemIsUserCheckable
            )

    def change_type(self, item, row, combo):
        kind = combo.currentData()

        installer.configure_row(
            row, kind, self.defaults
        )

        self.update_item(item, row)

    def selected(self):
        result = []

        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)

            row = self.rows[
                item.data(0, Qt.ItemDataRole.UserRole)
            ]

            if (
                row["status"] == "Ready"
                and not row.get("blocked")
                and item.checkState(0)
                == Qt.CheckState.Checked
            ):
                result.append(row)

        return result
