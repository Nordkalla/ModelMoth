
"""Visual model library and bounded installation reports."""

from collections import Counter

from PySide6.QtCore import Qt, QSize, QSettings, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox,
    QListWidget, QListWidgetItem, QListView,
    QDialog, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QApplication,
    QMessageBox
)

import lora_gallery as engine


class GentleGalleryList(QListWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scroll_remainder = 0.0
        self.sensitivity = 0.48
        self.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )

    def wheelEvent(self, event):
        delta = event.pixelDelta()

        if delta.y():
            movement = (
                delta.y() * self.sensitivity
                + self.scroll_remainder
            )
            pixels = int(movement)
            self.scroll_remainder = movement - pixels

            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - pixels)
            event.accept()
            return

        super().wheelEvent(event)


class LoRAGallery(QWidget):

    def __init__(self, window):
        super().__init__(window)

        self.window = window
        self.entries = []
        self.settings = QSettings("Cottage Tools", "LoRALoom")

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        header = QHBoxLayout()

        title = QLabel("LoRA Gallery")
        title.setObjectName("heading")
        header.addWidget(title, 1)

        self.build_button = QPushButton("Build Gallery")
        self.build_button.clicked.connect(self.build)
        header.addWidget(self.build_button)

        back = QPushButton("Sidebar view")
        back.clicked.connect(window.close_lora_gallery)
        header.addWidget(back)

        layout.addLayout(header)

        subtitle = QLabel(
            "An illustrated collection of your model library."
        )
        subtitle.setObjectName("subtitle")
        layout.addWidget(subtitle)

        toolbar = QHBoxLayout()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search your collection…")
        toolbar.addWidget(self.search, 1)

        self.kind = QComboBox()
        self.kind.addItems(["LoRAs", "All model types"])
        toolbar.addWidget(self.kind)

        self.family = QComboBox()
        toolbar.addWidget(self.family)

        self.size = QComboBox()
        self.size.addItems(["Small", "Medium", "Large"])
        self.size.setCurrentIndex(
            max(0, min(2, self.settings.value(
                "lora_gallery/size", 1, type=int
            )))
        )
        toolbar.addWidget(self.size)

        layout.addLayout(toolbar)

        options = QHBoxLayout()

        self.installed = QCheckBox("Installed only")
        self.installed.setChecked(True)
        options.addWidget(self.installed)

        self.favourites = QCheckBox("Favourite illustrations")
        options.addWidget(self.favourites)

        self.count = QLabel()
        options.addWidget(self.count, 1)

        layout.addLayout(options)

        self.cards = GentleGalleryList()
        self.cards.setViewMode(QListView.ViewMode.IconMode)
        self.cards.setResizeMode(QListView.ResizeMode.Adjust)
        self.cards.setMovement(QListView.Movement.Static)
        self.cards.setLayoutMode(QListView.LayoutMode.Batched)
        self.cards.setBatchSize(24)
        self.cards.setUniformItemSizes(True)
        self.cards.setWordWrap(True)
        self.cards.setSpacing(10)

        self.cards.setStyleSheet("""
            QListWidget {
                background: #f5f3eb;
                border: none;
                padding: 8px;
            }
            QListWidget::item {
                background: #fcfaf3;
                border: 1px solid #dce3d5;
                border-radius: 8px;
                padding: 6px;
                color: #36543c;
            }
            QListWidget::item:hover {
                background: #e7eddf;
                border-color: #a5ba98;
            }
            QListWidget::item:selected {
                background: #d5e3cc;
            }
        """)

        layout.addWidget(self.cards, 1)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.render)

        self.search.textChanged.connect(
            lambda _: self.timer.start()
        )
        self.kind.currentIndexChanged.connect(self.render)
        self.family.currentIndexChanged.connect(self.render)
        self.installed.toggled.connect(self.render)
        self.favourites.toggled.connect(self.render)
        self.size.currentIndexChanged.connect(self.resize_cards)
        self.cards.itemClicked.connect(self.open_model)

        self.resize_cards(self.size.currentIndex())

    def resize_cards(self, index):
        width = [125, 185, 255][index]
        height = int(width * 1.15)

        self.cards.setIconSize(QSize(width, height))
        self.cards.setGridSize(QSize(width + 30, height + 65))
        self.settings.setValue("lora_gallery/size", index)

    def reload(self):
        self.entries = list(self.window.entries)

        previous = self.family.currentText()

        self.family.blockSignals(True)
        self.family.clear()
        self.family.addItem("All families")
        self.family.addItems(sorted({
            str(e.get("base_model") or "Unknown")
            for e in self.entries
        }))
        self.family.setCurrentIndex(
            max(0, self.family.findText(previous))
        )
        self.family.blockSignals(False)

        self.render()

    def filtered(self):
        query = self.search.text().strip().casefold()
        family = self.family.currentText()
        rows = []

        for entry in self.entries:
            kind = str(
                entry.get("kind") or entry.get("type") or ""
            ).lower()

            if self.kind.currentIndex() == 0:
                if kind not in ("lora", "locon", "lycoris"):
                    continue

            if self.installed.isChecked():
                if not entry.get("installed"):
                    continue

            if family != "All families":
                if entry.get("base_model") != family:
                    continue

            text = " ".join(str(entry.get(key, "")) for key in (
                "name", "version", "base_model", "tags",
                "trigger_words", "author"
            )).casefold()

            if query and query not in text:
                continue

            if self.favourites.isChecked():
                try:
                    if not any(
                        r.get("favourite")
                        for r in engine.records(entry)
                    ):
                        continue
                except Exception:
                    continue

            rows.append(entry)

        return sorted(
            rows,
            key=lambda e: (
                e["name"].casefold(),
                str(e.get("version", ""))
            )
        )

    def render(self, *_):
        rows = self.filtered()
        self.cards.clear()
        illustrated = 0

        for entry in rows:
            path = engine.cover(entry)
            illustrated += path != str(engine.PLACEHOLDER)

            text = chr(10).join([
                entry["name"],
                str(entry.get("base_model") or "Unknown"),
                str(entry.get("version") or "")
            ])

            item = QListWidgetItem(QIcon(path), text)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(text)
            self.cards.addItem(item)

        self.count.setText(
            f"{len(rows)} models · {illustrated} illustrated"
        )

    def open_model(self, item):
        entry = item.data(Qt.ItemDataRole.UserRole)
        if not entry:
            return

        self.window.close_lora_gallery()
        self.window.open_favourite_model(entry)
        self.window.tabs.setCurrentIndex(0)

    def build(self):
        window = self.window

        if window.busy():
            return

        if window.gallery_widget.thread is not None:
            QMessageBox.information(
                self, "Gallery busy",
                "Wait for the current gallery request to finish."
            )
            return

        rows = self.filtered()

        if not rows:
            return

        self.build_button.setEnabled(False)

        def complete(results):
            self.build_button.setEnabled(True)
            self.render()
            show_report(window, results, "Gallery build complete")

        window.run_job(
            "Building gallery…",
            lambda: engine.build(rows),
            complete
        )

        def restore_button():
            self.build_button.setEnabled(True)

        window.thread.finished.connect(restore_button)


def show_report(parent, results, title="Installation results"):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)

    screen = parent.screen().availableGeometry()
    dialog.resize(
        min(1000, screen.width() - 100),
        min(650, screen.height() - 100)
    )

    layout = QVBoxLayout(dialog)

    heading = QLabel(title)
    heading.setObjectName("heading")
    layout.addWidget(heading)

    rows = []

    for line in results:
        line = str(line)
        name, separator, details = line.partition(": ")
        details = details if separator else line

        if details.startswith("Installed to "):
            status = (
                "Warning" if "metadata registration failed" in details
                else "Installed"
            )
        elif details in ("Built", "Cached"):
            status = details
        elif details.startswith((
            "Skipped", "Already installed",
            "No artwork", "No remote gallery"
        )):
            status = "Skipped"
        else:
            status = "Error"

        rows.append((name, status, details))

    counts = Counter(row[1] for row in rows)

    summary = QLabel("   ·   ".join(
        f"{count} {status.lower()}"
        for status, count in counts.items()
    ))
    summary.setWordWrap(True)
    layout.addWidget(summary)

    problems = QCheckBox("Problems only")
    layout.addWidget(problems)

    table = QTableWidget()
    table.setColumnCount(3)
    table.setHorizontalHeaderLabels([
        "Model", "Status", "Destination / details"
    ])
    table.setEditTriggers(
        QAbstractItemView.EditTrigger.NoEditTriggers
    )
    table.setSelectionBehavior(
        QAbstractItemView.SelectionBehavior.SelectRows
    )
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.verticalHeader().hide()

    header = table.horizontalHeader()
    header.setSectionResizeMode(
        0, QHeaderView.ResizeMode.Interactive
    )
    header.setSectionResizeMode(
        1, QHeaderView.ResizeMode.ResizeToContents
    )
    header.setSectionResizeMode(
        2, QHeaderView.ResizeMode.Stretch
    )
    table.setColumnWidth(0, 280)

    layout.addWidget(table, 1)

    def populate():
        visible = [
            row for row in rows
            if not problems.isChecked()
            or row[1] in ("Error", "Warning")
        ]

        table.setRowCount(len(visible))

        for i, row in enumerate(visible):
            for j, value in enumerate(row):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                table.setItem(i, j, item)

        table.resizeRowsToContents()

    problems.toggled.connect(populate)
    populate()

    buttons = QHBoxLayout()

    copy = QPushButton("Copy full report")
    copy.clicked.connect(
        lambda: QApplication.clipboard().setText(
            chr(10).join(map(str, results))
        )
    )
    buttons.addWidget(copy)
    buttons.addStretch()

    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    buttons.addWidget(close)

    layout.addLayout(buttons)
    dialog.exec()
