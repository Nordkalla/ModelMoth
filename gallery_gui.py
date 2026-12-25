import json
from html import escape
import qtawesome as qta
from PySide6.QtCore import QSettings
from pathlib import Path

from PySide6.QtCore import (
    Qt, QObject, Signal, Slot, QThread, QSize
)
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QListWidget,
    QListWidgetItem, QListView, QTextBrowser,
    QSplitter, QDialog, QScrollArea,
    QApplication, QMessageBox, QComboBox
)

import gallery
from loom_theme import ReadingBrowser


class GalleryWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    @Slot()
    def run(self):
        try:
            self.finished.emit(self.function())
        except Exception as exc:
            self.failed.emit(str(exc))


class GalleryWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.entry = None
        self.records = []
        self.thread = None
        self.worker = None
        self.callback = None
        self.loaded_version = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(12)

        heading = QLabel("🌿 Illustrated field guide")
        heading.setStyleSheet(
            "font-family: Georgia; font-size: 22px; "
            "color: #36543c;"
        )
        layout.addWidget(heading)

        self.status = QLabel(
            "Select a model to view its gallery."
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        toolbar = QHBoxLayout()

        self.refresh_button = QPushButton("Refresh creator gallery")
        self.community_button = QPushButton("Gather community images")
        self.filter = QComboBox()

        self.filter.addItems([
            "All images",
            "Creator",
            "Community",
            "Favourites"
        ])

        self.refresh_button.setToolTip(
            "Refresh the examples published by the model creator."
        )
        self.community_button.setToolTip(
            "Retrieve additional community examples from Civitai."
        )
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.community_button)
        toolbar.addStretch()
        toolbar.addWidget(self.filter)

        self.details_button = QPushButton()
        self.details_button.setCheckable(True)
        self.details_button.setToolTip(
            "Show or hide the selected illustration's "
            "prompt, generation settings and actions."
        )
        toolbar.addWidget(self.details_button)

        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.images = QListWidget()
        self.images.setViewMode(QListView.ViewMode.IconMode)
        self.images.setResizeMode(QListView.ResizeMode.Adjust)
        self.images.setMovement(QListView.Movement.Static)
        self.images.setIconSize(QSize(160, 190))
        self.images.setGridSize(QSize(185, 230))
        self.images.setSpacing(8)
        self.images.setWordWrap(True)

        splitter.addWidget(self.images)

        details = QWidget()
        self.details_panel = details
        self.gallery_splitter = splitter
        self.view_settings = QSettings(
            "Cottage Tools", "LoRALoom"
        )
        detail_layout = QVBoxLayout(details)

        self.metadata = ReadingBrowser()
        self.metadata.setOpenExternalLinks(False)
        self.metadata.setProperty(
            "compactInspector", True
        )
        self.metadata.set_reading_mode(True)
        self.metadata.document().setDocumentMargin(12)
        self.metadata.setMinimumWidth(0)

        detail_layout.addWidget(self.metadata)

        self.copy_prompt = QPushButton("Copy prompt")
        self.copy_settings = QPushButton("Copy generation settings")
        self.star = QPushButton("♡ Favourite")
        self.fullsize = QPushButton("View full-size image")

        self.copy_prompt.setToolTip(
            "Copy the selected illustration's original prompt."
        )
        self.copy_settings.setToolTip(
            "Copy all available generation metadata as JSON."
        )
        self.star.setToolTip(
            "Add or remove this illustration from favourites."
        )
        self.fullsize.setToolTip(
            "Retrieve and display the full-resolution illustration."
        )

        for button in (
            self.copy_prompt,
            self.copy_settings,
            self.star,
            self.fullsize
        ):
            detail_layout.addWidget(button)

        cover_button = QPushButton("Set as gallery cover")
        cover_button.clicked.connect(self.set_library_cover)
        detail_layout.addWidget(cover_button)

        splitter.addWidget(details)
        splitter.setSizes([650, 300])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setChildrenCollapsible(False)

        self.details_width = self.view_settings.value(
            "gallery/details_width", 320, type=int
        )

        self.details_button.toggled.connect(
            self.set_details_visible
        )

        expanded = self.view_settings.value(
            "gallery/details_visible", True, type=bool
        )

        self.details_button.setChecked(expanded)
        self.set_details_visible(expanded)

        layout.addWidget(splitter, 1)

        self.refresh_button.clicked.connect(
            lambda: self.refresh(False)
        )

        self.community_button.clicked.connect(
            lambda: self.refresh(True)
        )

        self.filter.currentTextChanged.connect(
            self.render
        )

        self.images.currentItemChanged.connect(
            self.show_details
        )

        self.images.itemDoubleClicked.connect(
            lambda _: self.open_original()
        )

        self.copy_prompt.clicked.connect(
            self.copy_current_prompt
        )

        self.copy_settings.clicked.connect(
            self.copy_current_settings
        )

        self.star.clicked.connect(
            self.toggle_favourite
        )

        self.fullsize.clicked.connect(
            self.open_original
        )

    # COLLAPSIBLE GALLERY INSPECTOR

    def set_details_visible(self, visible):
        if not visible:
            sizes = self.gallery_splitter.sizes()

            if len(sizes) > 1 and sizes[1] > 100:
                self.details_width = sizes[1]
                self.view_settings.setValue(
                    "gallery/details_width",
                    self.details_width
                )

        self.details_panel.setVisible(visible)

        self.details_button.setText(
            "Hide details" if visible else "Show details"
        )

        self.details_button.setIcon(
            qta.icon(
                "fa5s.chevron-right"
                if visible else "fa5s.chevron-left",
                color="#58734e"
            )
        )

        if visible:
            width = max(
                600, self.gallery_splitter.width()
            )

            self.gallery_splitter.setSizes([
                max(200, width - self.details_width),
                self.details_width
            ])

        self.view_settings.setValue(
            "gallery/details_visible", visible
        )


    def supports_remote_gallery(self):
        if not self.entry:
            return False

        import hf_gallery

        if hf_gallery.repository(self.entry):
            return True

        return (
            self.entry.get("provider", "civitai") == "civitai"
            and int(self.entry["model_id"]) > 0
            and int(self.entry["version_id"]) > 0
        )


    def update_provider_controls(self):
        import hf_gallery

        supported = self.supports_remote_gallery()
        idle = self.thread is None

        hf = bool(
            self.entry
            and hf_gallery.repository(self.entry)
        )

        self.refresh_button.setEnabled(supported and idle)
        self.community_button.setEnabled(
            supported and idle and not hf
        )
        self.community_button.setVisible(not hf)

        self.refresh_button.setText(
            "Refresh model-card images"
            if hf else "Refresh creator gallery"
        )

        record = self.current()
        meta = (record or {}).get("meta") or {}

        self.copy_prompt.setEnabled(
            bool(meta.get("prompt"))
        )
        self.copy_settings.setEnabled(bool(meta))
        self.star.setEnabled(bool(record) and idle)
        self.fullsize.setEnabled(bool(record) and idle)

        if self.entry and not supported:
            self.status.setText(
                "No supported remote gallery is associated "
                "with this model."
            )

    def set_entry(self, entry):
        self.entry = entry

        if not entry:
            self.records = []
            self.render()
            return

        model_id = entry["model_id"]
        version_id = entry["version_id"]

        self.records = gallery.read(
            model_id, version_id
        )

        self.loaded_version = version_id
        self.render()
        self.update_provider_controls()


    def run_job(self, function, callback):
        if self.thread is not None:
            return

        self.callback = callback

        self.thread = QThread(self)
        self.worker = GalleryWorker(function)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)

        self.worker.finished.connect(
            self.succeeded,
            Qt.ConnectionType.QueuedConnection
        )

        self.worker.failed.connect(
            self.failed,
            Qt.ConnectionType.QueuedConnection
        )

        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)

        self.thread.finished.connect(
            self.worker.deleteLater
        )

        self.thread.finished.connect(
            self.cleanup,
            Qt.ConnectionType.QueuedConnection
        )

        self.refresh_button.setEnabled(False)
        self.community_button.setEnabled(False)
        self.fullsize.setEnabled(False)

        self.thread.start()

    @Slot(object)
    def succeeded(self, result):
        if self.callback:
            self.callback(result)

    @Slot(str)
    def failed(self, message):
        self.status.setText(
            "Gallery request failed: " + message
        )

    @Slot()
    def cleanup(self):
        thread = self.thread
        self.thread = None
        self.worker = None
        self.callback = None

        if thread:
            thread.deleteLater()

        self.update_provider_controls()
        self.fullsize.setEnabled(bool(self.records))


    def refresh(self, community=False):
        import hf_gallery

        if self.thread is not None:
            return

        if not self.supports_remote_gallery():
            self.update_provider_controls()
            return

        entry = dict(self.entry)
        model_id = entry["model_id"]
        version_id = entry["version_id"]

        hf = bool(hf_gallery.repository(entry))

        if hf and community:
            return

        provider = "Hugging Face" if hf else "Civitai"

        self.status.setText(
            "Gathering illustrations from " + provider + "..."
        )

        def complete(records):
            if (
                self.entry
                and self.entry["model_id"] == model_id
                and self.entry["version_id"] == version_id
            ):
                self.records = records
                self.render()

                if hf and not records:
                    self.status.setText(
                        "No supported illustrations were "
                        "found in this model card."
                    )

        if hf:
            job = lambda: hf_gallery.refresh(entry)
        else:
            job = lambda: gallery.refresh(
                model_id, version_id, community
            )

        self.run_job(job, complete)

    def render(self, *_):
        self.images.clear()
        self.metadata.clear()

        mode = self.filter.currentText()

        for record in self.records:
            if (
                mode == "Favourites"
                and not record.get("favourite")
            ):
                continue

            if (
                mode in ("Creator", "Community")
                and record["source"] != mode
            ):
                continue

            prefix = (
                "★ " if record.get("favourite") else ""
            )

            item = QListWidgetItem(
                prefix + record["source"] + " example"
            )

            item.setData(
                Qt.ItemDataRole.UserRole,
                record["key"]
            )

            thumbnail = record.get("thumbnail")

            if thumbnail and Path(thumbnail).exists():
                item.setIcon(QIcon(thumbnail))

            if record.get("error"):
                item.setText("⚠ Image unavailable")
                item.setToolTip(record["error"])

            self.images.addItem(item)

        cached = sum(
            bool(record.get("thumbnail"))
            and Path(record["thumbnail"]).is_file()
            for record in self.records
        )

        unavailable = len(self.records) - cached

        self.status.setText(
            f"{cached}/{len(self.records)} illustrations cached · "
            f"{self.images.count()} displayed"
            + (
                f" · {unavailable} unavailable"
                if unavailable else ""
            )
        )

        if self.images.count():
            self.images.setCurrentRow(0)

        self.update_provider_controls()

    def current(self):
        item = self.images.currentItem()

        if not item:
            return None

        key = item.data(Qt.ItemDataRole.UserRole)

        return next(
            (
                record for record in self.records
                if record["key"] == key
            ),
            None
        )

    def show_details(self, *_):
        record = self.current()
        self.update_provider_controls()

        if not record:
            self.metadata.clear()
            return

        meta = record.get("meta") or {}

        def e(value):
            return escape(str(value))

        parts = [
            "<h2>" + e(record["source"]) + " example</h2>",
            "<p>"
            + e(record.get("width", "?"))
            + " × "
            + e(record.get("height", "?"))
            + " pixels</p>",
            "<hr>"
        ]

        labels = {
            "cfgScale": "CFG scale",
            "clipSkip": "CLIP skip",
            "negativePrompt": "Negative prompt",
            "prompt": "Prompt",
            "sampler": "Sampler",
            "scheduler": "Scheduler",
            "steps": "Steps",
            "seed": "Seed",
            "Model": "Base model",
            "Size": "Resolution"
        }

        preferred = [
            "prompt", "negativePrompt", "Model",
            "sampler", "scheduler", "steps",
            "cfgScale", "seed", "clipSkip", "Size"
        ]

        keys = [key for key in preferred if key in meta]
        keys += [key for key in meta if key not in keys]

        if not keys:
            parts.append(
                "<p>No generation metadata was published.</p>"
            )

        for key in keys:
            value = meta[key]

            if value is None or value == "":
                continue

            label = labels.get(
                key,
                str(key).replace("_", " ").capitalize()
            )

            parts.append("<h3>" + e(label) + "</h3>")

            if isinstance(value, (dict, list)):
                value = json.dumps(
                    value, indent=2, ensure_ascii=False
                )

                parts.append(
                    "<p><code>"
                    + e(value).replace(chr(10), "<br>")
                    + "</code></p>"
                )

            else:
                parts.append(
                    "<p>"
                    + e(value).replace(chr(10), "<br>")
                    + "</p>"
                )

        self.metadata.set_document("".join(parts))

        self.star.setText(
            "★ Favourited"
            if record.get("favourite")
            else "♡ Favourite"
        )

    def copy_current_prompt(self):
        record = self.current()

        if record:
            QApplication.clipboard().setText(
                str(record.get("meta", {}).get("prompt", ""))
            )

    def copy_current_settings(self):
        record = self.current()

        if record:
            QApplication.clipboard().setText(
                json.dumps(
                    record.get("meta") or {},
                    indent=2,
                    ensure_ascii=False
                )
            )

    def toggle_favourite(self):
        record = self.current()

        if not record or not self.entry:
            return

        if self.thread is not None:
            return

        self.records = gallery.favourite(
            self.entry["model_id"],
            self.entry["version_id"],
            record["key"]
        )

        self.render()

    def set_library_cover(self):
        record = self.current()

        if not record or not self.entry or self.thread is not None:
            return

        import lora_gallery

        lora_gallery.set_cover(self.entry, record["key"])
        self.records = lora_gallery.records(self.entry)
        self.status.setText("Library cover updated.")

    def open_original(self):
        record = self.current()

        if not record or not self.entry:
            return

        model_id = self.entry["model_id"]
        version_id = self.entry["version_id"]

        self.status.setText(
            "Retrieving full-resolution illustration…"
        )

        self.run_job(
            lambda: gallery.original(
                model_id, version_id, record
            ),
            self.show_original
        )

    def show_original(self, path):
        dialog = QDialog(self)
        dialog.setWindowTitle("Gallery illustration")
        dialog.resize(900, 800)

        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()

        image = QLabel()
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image.setPixmap(QPixmap(path))

        scroll.setWidget(image)
        scroll.setWidgetResizable(True)

        layout.addWidget(scroll)

        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)

        dialog.exec()
