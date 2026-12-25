from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QTreeWidget,
    QTreeWidgetItem, QDialogButtonBox, QHeaderView
)


class IntakeDialog(QDialog):
    def __init__(self, rows, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Gather downloads")
        self.resize(1150, 580)
        self.rows = rows

        layout = QVBoxLayout(self)

        heading = QLabel("🌿 Downloads intake")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        description = QLabel(
            "Review identified models before installation. "
            "Duplicates, conflicts and unsupported models "
            "will remain in Downloads."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([
            "File", "Type", "Base family",
            "Status", "Destination / details"
        ])

        self.tree.setRootIsDecorated(False)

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

            item.setToolTip(
                4, row["destination"] or row["message"]
            )

            if row["status"] == "Ready":
                item.setFlags(
                    item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                item.setCheckState(
                    0, Qt.CheckState.Checked
                )

        header = self.tree.header()

        for column in range(4):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents
            )

        header.setStretchLastSection(True)
        layout.addWidget(self.tree)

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

    def selected(self):
        result = []

        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            row = self.rows[
                item.data(0, Qt.ItemDataRole.UserRole)
            ]

            if (
                row["status"] == "Ready"
                and item.checkState(0) == Qt.CheckState.Checked
            ):
                result.append(row)

        return result
