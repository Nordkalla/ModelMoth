
"""Searchable native reference for ModelMoth agent commands."""

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QComboBox, QListWidget, QListWidgetItem,
    QPushButton, QSplitter, QWidget, QPlainTextEdit,
    QApplication, QFileDialog, QMessageBox
)
from PySide6.QtCore import Qt

import moth_agent



COMMAND_TITLES = {
    "commands": "Available Commands",
    "catalogue": "Query Catalogue",
    "classify": "Classify Model",
    "families": "Model Families",
    "model-types": "Model Types",
    "model-paths": "Model Paths",
    "compatibility": "Check Compatibility",
    "recipe": "Workflow Recipe",
    "identities": "Manual Identities",
    "audit": "Library Audit",
    "cache-stats": "Cache Statistics",
    "cache-clear": "Clear Cache",
}


def command_title(name):
    return COMMAND_TITLES.get(
        name, name.replace("-", " ").title()
    )


def open_reference(window):
    dialog = QDialog(window)
    dialog.setWindowTitle("ModelMoth · AI Agent Commands")
    dialog.resize(1050, 700)

    layout = QVBoxLayout(dialog)

    title = QLabel("AI Agent Command Centre")
    title.setObjectName("heading")
    layout.addWidget(title)

    subtitle = QLabel(
        "A little field guide to everything the moth can do."
    )
    subtitle.setObjectName("subtitle")
    layout.addWidget(subtitle)

    toolbar = QHBoxLayout()

    search = QLineEdit()
    search.setPlaceholderText(
        "Search commands, arguments or capabilities..."
    )
    toolbar.addWidget(search, 1)

    categories = QComboBox()
    categories.addItem("All Categories")
    categories.addItems(sorted({
        item["category"] for item in moth_agent.COMMANDS
    }))
    toolbar.addWidget(categories)
    layout.addLayout(toolbar)

    splitter = QSplitter(Qt.Orientation.Horizontal)
    listing = QListWidget()
    listing.setMinimumWidth(230)
    splitter.addWidget(listing)

    panel = QWidget()
    details = QVBoxLayout(panel)

    heading = QLabel()
    heading.setObjectName("heading")
    details.addWidget(heading)

    description = QLabel()
    description.setWordWrap(True)
    details.addWidget(description)

    effects = QLabel()
    effects.setWordWrap(True)
    details.addWidget(effects)

    arguments = QPlainTextEdit()
    arguments.setReadOnly(True)
    details.addWidget(arguments, 1)

    details.addWidget(QLabel("Terminal Command"))

    command = QPlainTextEdit()
    command.setReadOnly(True)
    command.setMaximumHeight(115)
    details.addWidget(command)

    copy = QPushButton("Copy Command")
    copy.clicked.connect(
        lambda: QApplication.clipboard().setText(
            command.toPlainText()
        )
    )
    details.addWidget(copy)

    splitter.addWidget(panel)
    splitter.setSizes([280, 720])
    layout.addWidget(splitter, 1)

    status = QLabel()
    layout.addWidget(status)

    def selected():
        item = listing.currentItem()
        if item is None:
            heading.clear()
            description.clear()
            effects.clear()
            arguments.clear()
            command.clear()
            copy.setEnabled(False)
            return

        record = item.data(Qt.ItemDataRole.UserRole)

        heading.setText(command_title(record["name"]))
        description.setText(record["description"])
        effects.setText("Effects: " + record["effect"])

        lines = [
            "Expected output:",
            record["output"],
            "",
            "Arguments:"
        ]

        for name, options in record["arguments"]:
            lines.append(
                name + "  "
                + options.get("help", str(options))
            )

        if not record["arguments"]:
            lines.append("None")

        arguments.setPlainText("\n".join(lines))
        command.setPlainText(record["command"])
        copy.setEnabled(True)

    def populate():
        query = search.text().casefold().strip()
        category = categories.currentText()
        listing.clear()

        for record in moth_agent.reference():
            if category != "All Categories":
                if record["category"] != category:
                    continue

            if query not in json.dumps(
                record, ensure_ascii=False
            ).casefold():
                continue

            item = QListWidgetItem(command_title(record["name"]))
            item.setData(Qt.ItemDataRole.UserRole, record)
            item.setToolTip(record["description"])
            listing.addItem(item)

        status.setText(
            f"{listing.count()} available commands"
        )

        if listing.count():
            listing.setCurrentRow(0)
        else:
            selected()

    listing.currentItemChanged.connect(
        lambda *_: selected()
    )

    search.textChanged.connect(lambda *_: populate())
    categories.currentIndexChanged.connect(
        lambda *_: populate()
    )

    buttons = QHBoxLayout()

    copy_all = QPushButton("Copy Full AI Reference")
    copy_all.clicked.connect(
        lambda: QApplication.clipboard().setText(
            moth_agent.markdown()
        )
    )
    buttons.addWidget(copy_all)

    def export_json():
        path, _ = QFileDialog.getSaveFileName(
            dialog,
            "Export agent reference",
            str(Path.home() / "Desktop"
                / "ModelMoth-Agent-Commands.json"),
            "JSON files (*.json)"
        )

        if not path:
            return

        try:
            Path(path).write_text(
                json.dumps(
                    moth_agent.reference(),
                    indent=2, ensure_ascii=False
                ),
                encoding="utf-8"
            )

            status.setText("Reference exported")

            import sys
            import subprocess

            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path])

        except Exception as exc:
            QMessageBox.warning(
                dialog, "Export failed", str(exc)
            )

    export = QPushButton("Export JSON")
    export.clicked.connect(export_json)
    buttons.addWidget(export)

    buttons.addStretch()

    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    buttons.addWidget(close)

    layout.addLayout(buttons)
    populate()
    dialog.exec()
