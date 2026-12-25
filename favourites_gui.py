"""Native global favourites workspace."""

import json
from pathlib import Path

import qtawesome as qta

from PySide6.QtCore import QSize, Qt, QTimer, QSettings
from PySide6.QtGui import QPixmap, QIcon, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QScrollArea,
    QApplication, QFileDialog, QMessageBox,
    QFrame, QToolButton, QPlainTextEdit,
    QListWidget, QListWidgetItem, QListView, QSizePolicy
)

import favourites



from PySide6.QtWidgets import (
    QSplitter, QScrollArea, QWidget, QLabel,
    QVBoxLayout, QHBoxLayout, QPushButton, QSizePolicy
)
from PySide6.QtCore import Qt, QTimer, QSettings
from PySide6.QtGui import QPixmap

# SPLIT ILLUSTRATION VIEW V4

class IllustrationCanvas(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.original_pixmap = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(100, 100)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Ignored
        )
        self.setStyleSheet("""
            QLabel {
                background: #eeefe5;
                border: 1px solid #e0e4d7;
                border-radius: 10px;
            }
        """)

    def load_image(self, path):
        self.original_pixmap = QPixmap(str(path or ""))
        self.fit_image()

    def fit_image(self):
        if self.original_pixmap.isNull():
            self.clear()
            self.setText("Illustration unavailable")
            return

        self.setPixmap(self.original_pixmap.scaled(
            max(1, self.width() - 32),
            max(1, self.height() - 32),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_image()


class FavouritesPage(QWidget):

    def __init__(self, window):
        super().__init__(window)

        self.window = window
        self.rows = []
        self.selected_row = None
        self.gallery_scroll_position = 0
        self.visible_rows = []
        self.thumbnail_size = 190
        # RESPONSIVE FAVOURITES V2
        self.columns = 2
        self.wide = QSettings(
            "Cottage Tools", "LoRALoom"
        ).value("view/wide", False, type=bool)

        self.layout_timer = QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.setInterval(150)
        self.layout_timer.timeout.connect(self.render)
        self.last_columns = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(14)

        header = QHBoxLayout()

        title = QLabel("Collected inspiration")
        title.setObjectName("heading")
        header.addWidget(title, 1)

        back = QPushButton("Back to model")
        back.setIcon(qta.icon(
            "fa5s.arrow-left", color="#58734e"
        ))
        back.clicked.connect(window.close_favourites)
        header.addWidget(back)

        layout.addLayout(header)

        subtitle = QLabel(
            "A little collection of illustrations and "
            "the recipes that brought them to life."
        )
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        toolbar = QHBoxLayout()

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search models, prompts and settings…"
        )
        self.search.textChanged.connect(self.render)
        toolbar.addWidget(self.search, 1)

        self.family = QComboBox()
        self.family.currentIndexChanged.connect(self.render)
        toolbar.addWidget(self.family)

        self.thumbnail_control = QComboBox()
        self.thumbnail_control.addItems([
            "Small thumbnails",
            "Medium thumbnails",
            "Large thumbnails"
        ])
        self.thumbnail_control.setCurrentIndex(1)
        self.thumbnail_control.currentIndexChanged.connect(
            self.change_thumbnail_size
        )
        toolbar.addWidget(self.thumbnail_control)

        layout.addLayout(toolbar)

        actions = QHBoxLayout()

        self.count = QLabel()
        actions.addWidget(self.count, 1)

        copy = QPushButton("Copy collection")
        copy.setToolTip(
            "Copy the filtered collection as Markdown."
        )
        copy.clicked.connect(self.copy_collection)
        actions.addWidget(copy)

        export = QPushButton("Export")
        export.setToolTip(
            "Export the filtered collection as Markdown or JSON."
        )
        export.clicked.connect(self.export_collection)
        actions.addWidget(export)

        layout.addLayout(actions)

        # THUMBNAIL GALLERY V3

        self.thumbnails = QListWidget()
        self.thumbnails.setObjectName("favouriteThumbnails")
        self.thumbnails.setViewMode(
            QListView.ViewMode.IconMode
        )
        self.thumbnails.setResizeMode(
            QListView.ResizeMode.Adjust
        )
        self.thumbnails.setMovement(
            QListView.Movement.Static
        )
        self.thumbnails.setWrapping(True)
        self.thumbnails.setSpacing(10)
        self.thumbnails.setWordWrap(True)
        self.thumbnails.setUniformItemSizes(True)
        self.thumbnails.setIconSize(QSize(190, 190))
        self.thumbnails.setGridSize(QSize(220, 235))

        self.thumbnails.setStyleSheet("""
            QListWidget {
                background: #f5f3eb;
                border: none;
                outline: none;
                padding: 8px;
            }
            QListWidget::item {
                background: #fcfaf3;
                border: 1px solid #e0e5d8;
                border-radius: 8px;
                padding: 6px;
                color: #40553d;
            }
            QListWidget::item:hover {
                background: #e9eee2;
                border: 1px solid #b5c6aa;
            }
            QListWidget::item:selected {
                background: #d5e3cc;
                border: 1px solid #9eb693;
                color: #36543c;
            }
        """)

        self.thumbnails.itemClicked.connect(
            self.open_thumbnail
        )

        layout.addWidget(self.thumbnails, 1)

        self.detail_navigation = QWidget()
        navigation = QHBoxLayout(self.detail_navigation)
        navigation.setContentsMargins(0, 0, 0, 0)

        return_button = QPushButton("All favourites")
        return_button.setIcon(qta.icon(
            "fa5s.arrow-left", color="#58734e"
        ))
        return_button.clicked.connect(self.return_to_gallery)
        navigation.addWidget(return_button)

        navigation.addStretch()

        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(
            lambda: self.navigate(-1)
        )
        navigation.addWidget(self.previous_button)

        self.position_label = QLabel()
        navigation.addWidget(self.position_label)

        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(
            lambda: self.navigate(1)
        )
        navigation.addWidget(self.next_button)

        layout.addWidget(self.detail_navigation)
        self.detail_navigation.hide()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("favouritesScroll")
        self.scroll.setStyleSheet(
            "QScrollArea#favouritesScroll {"
            "background: #f5f3eb; border: none;"
            "}"
        )
        self.scroll.viewport().setStyleSheet(
            "background: #f5f3eb;"
        )
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.scroll, 1)

        self.body = QWidget()
        self.body.setObjectName("favouritesBody")
        self.body.setStyleSheet(
            "QWidget#favouritesBody {"
            "background: #f5f3eb;"
            "}"
        )
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 4, 8, 8)
        self.grid.setSpacing(18)
        self.grid.setAlignment(
            Qt.AlignmentFlag.AlignTop |
            Qt.AlignmentFlag.AlignHCenter
        )

        self.scroll.setWidget(self.body)

        self.viewer_settings = QSettings(
            "Cottage Tools", "LoRALoom"
        )

        self.inspector_visible = self.viewer_settings.value(
            "favourites/inspector_visible", True, type=bool
        )

        self.inspector_width = self.viewer_settings.value(
            "favourites/inspector_width", 420, type=int
        )

        self.illustration_splitter = QSplitter(
            Qt.Orientation.Horizontal
        )
        self.illustration_splitter.setChildrenCollapsible(False)
        self.illustration_splitter.setHandleWidth(8)
        self.illustration_splitter.setStyleSheet("""
            QSplitter::handle {
                background: #f5f3eb;
            }
            QSplitter::handle:hover {
                background: #b8c9ae;
            }
        """)

        self.image_canvas = IllustrationCanvas()
        self.illustration_splitter.addWidget(self.image_canvas)

        self.scroll.setMinimumWidth(280)
        self.scroll.setMaximumWidth(16777215)

        self.illustration_splitter.addWidget(self.scroll)
        self.illustration_splitter.setStretchFactor(0, 1)
        self.illustration_splitter.setStretchFactor(1, 0)

        layout.addWidget(self.illustration_splitter, 1)
        self.illustration_splitter.hide()

        self.inspector_button = QPushButton("Hide recipe")
        self.inspector_button.setToolTip(
            "Show or hide the generation metadata inspector."
        )
        self.inspector_button.clicked.connect(
            self.toggle_inspector
        )

        self.detail_navigation.layout().addWidget(
            self.inspector_button
        )

        self.illustration_splitter.splitterMoved.connect(
            self.remember_inspector_width
        )



        self.scroll.hide()

        self.shortcuts = []

        for key, callback in [
            ("Escape", self.return_to_gallery),
            ("Left", lambda: self.navigate(-1)),
            ("Right", lambda: self.navigate(1))
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(
                Qt.ShortcutContext.WidgetWithChildrenShortcut
            )
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)




    def column_count(self):
        return 1

    def set_reading_mode(self, wide):
        self.wide = bool(wide)

        self.thumbnails.setMaximumWidth(
            16777215
        )

        self.layout().setAlignment(
            self.thumbnails,
            Qt.AlignmentFlag(0)
        )

        self.thumbnails.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding
        )

        if self.selected_row is not None:
            self.render_detail()

    def change_thumbnail_size(self, index):
        self.thumbnail_size = [130, 190, 260][index]

        size = self.thumbnail_size

        self.thumbnails.setIconSize(QSize(size, size))
        self.thumbnails.setGridSize(
            QSize(size + 30, size + 45)
        )

    def open_thumbnail(self, item):
        index = item.data(Qt.ItemDataRole.UserRole)

        if not isinstance(index, int):
            return

        if not 0 <= index < len(self.visible_rows):
            return

        self.gallery_scroll_position = (
            self.thumbnails.verticalScrollBar().value()
        )

        self.selected_row = self.visible_rows[index]
        self.render_detail()

    def return_to_gallery(self):
        if self.selected_row is None:
            return

        self.selected_row = None
        self.detail_navigation.hide()
        self.illustration_splitter.hide()
        self.scroll.hide()
        self.thumbnail_control.show()
        self.thumbnails.show()

        self.render()

        QTimer.singleShot(
            0,
            lambda: self.thumbnails.verticalScrollBar().setValue(
                self.gallery_scroll_position
            )
        )

    def navigate(self, direction):
        if self.selected_row is None:
            return

        try:
            index = self.visible_rows.index(self.selected_row)
        except ValueError:
            return

        index += direction

        if 0 <= index < len(self.visible_rows):
            self.selected_row = self.visible_rows[index]
            self.render_detail()

    def clear_detail(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()

            if widget:
                widget.hide()
                widget.deleteLater()

    def remember_inspector_width(self, *_):
        if self.inspector_visible:
            sizes = self.illustration_splitter.sizes()

            if len(sizes) == 2 and sizes[1] >= 280:
                self.inspector_width = sizes[1]
                self.viewer_settings.setValue(
                    "favourites/inspector_width",
                    self.inspector_width
                )

    def apply_inspector_visibility(self):
        self.scroll.setVisible(self.inspector_visible)

        self.inspector_button.setText(
            "Hide recipe"
            if self.inspector_visible
            else "Show recipe"
        )

        if self.inspector_visible:
            width = self.illustration_splitter.width()
            right = min(
                self.inspector_width,
                max(280, width // 2)
            )

            self.illustration_splitter.setSizes([
                max(100, width - right), right
            ])

        self.image_canvas.fit_image()

    def toggle_inspector(self):
        self.inspector_visible = not self.inspector_visible

        self.viewer_settings.setValue(
            "favourites/inspector_visible",
            self.inspector_visible
        )

        self.apply_inspector_visibility()

    def render_detail(self):
        row = self.selected_row

        if row is None:
            return

        self.clear_detail()

        self.thumbnails.hide()
        self.thumbnail_control.hide()
        self.detail_navigation.show()
        self.illustration_splitter.show()

        self.body.setMaximumWidth(16777215)

        image = row["image"]
        path = image.get("thumbnail") or ""

        for field in ("original", "fullsize", "original_path"):
            candidate = image.get(field)

            if isinstance(candidate, str) and Path(candidate).is_file():
                path = candidate
                break

        self.image_canvas.load_image(path)

        self.image_canvas.setToolTip(
            "Double-click to open the source model gallery."
        )

        self.image_canvas.mouseDoubleClickEvent = (
            lambda event: self.window.open_favourite_model(row)
        )

        card = self.card(row, True)
        card.setMaximumWidth(16777215)
        card.setMinimumWidth(0)

        self.grid.addWidget(card, 0, 0)
        self.grid.setColumnStretch(0, 1)

        try:
            index = self.visible_rows.index(row)
        except ValueError:
            index = 0

        total = len(self.visible_rows)

        self.position_label.setText(
            f"{index + 1} / {total}"
        )

        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index + 1 < total)

        self.apply_inspector_visibility()

        QTimer.singleShot(
            0, self.apply_inspector_visibility
        )

        QTimer.singleShot(
            0,
            lambda: self.scroll.verticalScrollBar().setValue(0)
        )

    def reload(self):
        self.rows = favourites.collection()

        previous = self.family.currentText()

        self.family.blockSignals(True)
        self.family.clear()
        self.family.addItem("All families")
        self.family.addItems(sorted({
            row["family"] for row in self.rows
        }))

        index = self.family.findText(previous)
        self.family.setCurrentIndex(max(0, index))
        self.family.blockSignals(False)

        self.render()

    def filtered(self):
        family = self.family.currentText()
        query = self.search.text().strip().lower()

        return [
            row for row in self.rows
            if (
                family == "All families"
                or row["family"] == family
            )
            and (
                not query
                or query in json.dumps(
                    row, ensure_ascii=False
                ).lower()
            )
        ]

    def label(self, text, bold=False):
        label = QLabel(str(text))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setStyleSheet("background: transparent;")
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        if bold:
            label.setStyleSheet(
                "background: transparent; font-weight: 600; color: #36543c;"
            )

        return label

    def expandable(self, title, content, expanded=False):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        toggle = QToolButton()
        toggle.setText(title)
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        toggle.setChecked(expanded)

        layout.addWidget(toggle)

        text = QPlainTextEdit()
        text.setPlainText(content)
        text.setReadOnly(True)
        text.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        text.setMinimumHeight(110)
        text.setMaximumHeight(230)
        text.setStyleSheet(
            "background: #f1f3eb;"
            "border: 1px solid #dce3d5;"
            "border-radius: 6px;"
            "padding: 8px;"
        )
        layout.addWidget(text)

        def update(visible):
            text.setVisible(visible)
            toggle.setArrowType(
                Qt.ArrowType.DownArrow if visible
                else Qt.ArrowType.RightArrow
            )

        toggle.toggled.connect(update)
        update(expanded)

        return widget

    def card(self, row, detailed):
        image = row["image"]
        meta = image.get("meta") or {}

        meta = dict(meta or {})

        if not meta.get("scheduler"):
            meta["scheduler"] = (
                meta.get("Schedule type")
                or meta.get("Scheduler")
            )

        if meta.get("lora_strength") is None:
            weights = [
                str(resource["weight"])
                for resource in meta.get("resources", [])
                if isinstance(resource, dict)
                and str(resource.get("type", "")).lower() == "lora"
                and resource.get("weight") is not None
            ]

            if weights:
                meta["lora_strength"] = ", ".join(weights)

        if meta.get("guidance") is None:
            meta["guidance"] = meta.get("Distilled CFG Scale")

        card = QFrame()
        card.setObjectName("favouriteCard")
        card.setMinimumWidth(0)
        card.setMaximumWidth(820 if detailed else 420)
        card.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred
        )
        card.setStyleSheet(
            "QFrame#favouriteCard {"
            "background: #fcfaf3;"
            "border: 1px solid #dce3d5;"
            "border-radius: 10px;"
            "}"
        )

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(9)

        source = QPushButton(
            row["model_name"] + " · " + row["version"]
        )
        source.setToolTip(
            "Open the exact source model version."
        )
        source.clicked.connect(
            lambda: self.window.open_favourite_model(row)
        )
        layout.addWidget(source)

        layout.addWidget(self.label(
            row["base_model"] + " · "
            + image.get("source", "Unknown")
        ))

        layout.addWidget(self.label(
            f"{image.get('width') or '?'} × "
            f"{image.get('height') or '?'} pixels"
        ))

        settings = QGridLayout()
        settings.setSpacing(8)

        fields = [
            ("Checkpoint", ("Model", "model")),
            ("Sampler", ("sampler",)),
            ("Scheduler", ("scheduler",)),
            ("Steps", ("steps",)),
            ("CFG", ("cfgScale", "cfg")),
            ("Seed", ("seed",)),
            ("CLIP skip", ("clipSkip",)),
            ("LoRA strength", ("loraStrength", "lora_strength"))
        ]

        for i, (title, keys) in enumerate(fields):
            value = next(
                (
                    meta[k] for k in keys
                    if k in meta and meta[k] is not None
                    and meta[k] != ""
                ),
                "Not published"
            )

            settings.addWidget(
                self.label(title, True), i, 0
            )
            settings.addWidget(
                self.label(value), i, 1
            )

        settings.setColumnStretch(1, 1)
        layout.addLayout(settings)

        prompt = str(
            meta.get("prompt") or "Not published"
        )
        negative = str(
            meta.get("negativePrompt") or "Not published"
        )

        layout.addWidget(self.expandable(
            "Positive prompt", prompt, detailed
        ))

        layout.addWidget(self.expandable(
            "Negative prompt", negative, bool(meta.get("negativePrompt"))
        ))

        layout.addWidget(self.expandable(
            "Complete generation metadata",
            json.dumps(meta, indent=2, ensure_ascii=False)
        ))

        buttons = QHBoxLayout()

        copy = QPushButton("Copy prompt")
        copy.setEnabled(bool(meta.get("prompt")))
        copy.clicked.connect(
            lambda: QApplication.clipboard().setText(prompt)
        )
        buttons.addWidget(copy)

        recipe = QPushButton("Copy recipe")
        recipe.clicked.connect(
            lambda: QApplication.clipboard().setText(
                favourites.markdown([row])
            )
        )
        buttons.addWidget(recipe)

        layout.addLayout(buttons)

        remove = QPushButton("Remove favourite")
        remove.setIcon(qta.icon(
            "fa5s.heart-broken", color="#92776a"
        ))
        remove.setToolTip(
            "Remove from favourites without deleting the image."
        )
        remove.clicked.connect(
            lambda: self.remove(row)
        )
        layout.addWidget(remove)

        return card

    def render(self, *_):
        if not hasattr(self, "thumbnails"):
            return

        rows = self.filtered()
        self.visible_rows = rows

        self.count.setText(
            f"{len(rows)} of {len(self.rows)} favourites"
        )

        if self.selected_row is not None:
            if self.selected_row in rows:
                self.render_detail()
                return

            self.selected_row = None

        self.detail_navigation.hide()
        self.illustration_splitter.hide()
        self.scroll.hide()
        self.thumbnails.show()
        self.thumbnail_control.show()

        self.thumbnails.clear()

        for index, row in enumerate(rows):
            image = row["image"]

            item = QListWidgetItem(
                row["model_name"] + " · " + str(row["version"])
            )

            item.setData(
                Qt.ItemDataRole.UserRole, index
            )

            item.setToolTip(
                row["model_name"] + "\n"
                + str(row["version"]) + "\n"
                + row["base_model"] + "\n"
                + f"{image.get('width', '?')} × "
                + f"{image.get('height', '?')} pixels"
            )

            pixmap = QPixmap(
                image.get("thumbnail") or ""
            )

            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap))

            self.thumbnails.addItem(item)

        if not rows:
            item = QListWidgetItem(
                "No matching favourites"
                if self.rows else
                "Favourite illustrations in any model gallery."
            )

            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.thumbnails.addItem(item)

        self.thumbnails.setMaximumWidth(
            16777215
        )

        self.layout().setAlignment(
            self.thumbnails,
            Qt.AlignmentFlag(0)
        )

        self.thumbnails.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding
        )

    def remove(self, row):
        if self.window.gallery_widget.thread is not None:
            QMessageBox.information(
                self, "Gallery busy",
                "Wait for the current gallery operation to finish."
            )
            return

        self.selected_row = None
        favourites.remove(row)

        if self.window.current:
            self.window.gallery_widget.set_entry(
                self.window.current
            )

        self.reload()

    def copy_collection(self):
        QApplication.clipboard().setText(
            favourites.markdown(self.filtered())
        )

    def export_collection(self):
        path, selected = QFileDialog.getSaveFileName(
            self, "Export favourites",
            str(favourites.ROOT / "exports" / "favourites.md"),
            "Markdown (*.md);;JSON (*.json)"
        )

        if not path:
            return

        target = Path(path)

        if not target.suffix:
            target = target.with_suffix(
                ".json" if selected.startswith("JSON") else ".md"
            )

        rows = self.filtered()

        target.write_text(
            json.dumps(rows, indent=2, ensure_ascii=False)
            if target.suffix.lower() == ".json"
            else favourites.markdown(rows)
        )
