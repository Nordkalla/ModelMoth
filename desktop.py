import sys
import json
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QThread, Signal, Slot
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QSplitter, QTreeWidget, QTreeWidgetItem,
    QLabel, QPushButton, QLineEdit, QComboBox, QCheckBox,
    QTextBrowser, QTextEdit, QTabWidget, QDialog,
    QDialogButtonBox, QFileDialog, QMessageBox,
    QProgressBar, QFrame, QToolBar
)

import loom


# HERBARIUM UI V2
from loom_theme import (
    STYLE, CollapsibleSection,
    ReadingBrowser, render_model
)



# MODELMOTH BOTANICAL DROPDOWNS

from PySide6.QtWidgets import (
    QComboBox, QListView, QFrame, QProxyStyle, QStyle
)


class BotanicalComboStyle(QProxyStyle):
    def styleHint(
        self, hint, option=None, widget=None,
        returnData=None
    ):
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0

        return super().styleHint(
            hint, option, widget, returnData
        )



def polish_dropdowns(window):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QRegion, QPainterPath
    from PySide6.QtCore import QRectF
    from PySide6.QtCore import QObject, QEvent

    class PopupPolisher(QObject):
        def eventFilter(self, obj, event):
            if event.type() in (
                QEvent.Type.Show,
                QEvent.Type.Resize
            ):
                path = QPainterPath()
                path.addRoundedRect(
                    QRectF(obj.rect()), 9, 9
                )
                obj.setMask(QRegion(
                    path.toFillPolygon().toPolygon()
                ))
            return False

    window._combo_styles = []
    window._popup_filters = []

    for combo in window.findChildren(QComboBox):
        style = BotanicalComboStyle("Fusion")
        style.setParent(combo)
        window._combo_styles.append(style)
        combo.setStyle(style)

        view = QListView(combo)
        view.setFrameShape(QFrame.Shape.NoFrame)
        view.setSpacing(1)
        view.setUniformItemSizes(True)

        combo.setView(view)
        combo.setMaxVisibleItems(12)

        view.setStyleSheet("""
            QListView {
                background: #faf8f0;
                color: #344b38;
                border: none;
                padding: 3px;
                outline: none;
                font-size: 13px;
            }

            QListView::item {
                min-height: 23px;
                padding: 3px 8px;
                border: none;
                border-radius: 5px;
            }

            QListView::item:hover {
                background: #e4ecde;
                color: #304c35;
            }

            QListView::item:selected {
                background: #c7dbc0;
                color: #29472e;
                border: none;
            }
        """)

        popup = view.window()

        if popup is not window and popup is not combo:
            popup.setWindowFlag(
                Qt.WindowType.FramelessWindowHint, True
            )

            popup.setAttribute(
                Qt.WidgetAttribute.WA_TranslucentBackground,
                True
            )

            popup.setStyleSheet("""
                QFrame {
                    background: #faf8f0;
                    border: 1px solid #a9bca0;
                    border-radius: 9px;
                }
            """)

            if popup.layout():
                popup.layout().setContentsMargins(2, 2, 2, 2)

            polisher = PopupPolisher(popup)
            popup.installEventFilter(polisher)
            window._popup_filters.append(polisher)


class Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    @Slot()
    def run(self):
        try:
            self.finished.emit(self.function())
        except Exception:
            self.failed.emit(traceback.format_exc())


class ImportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gather models")
        self.resize(620, 380)

        layout = QVBoxLayout(self)
        heading = QLabel("Gather a little magic")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        layout.addWidget(QLabel(
            "Paste Civitai, Hugging Face or GitHub URLs, one per line."
        ))

        self.urls = QTextEdit()
        self.urls.setPlaceholderText(
            "https://huggingface.co/Comfy-Org/Qwen-Image-Edit"
        )
        layout.addWidget(self.urls)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(
            QDialogButtonBox.StandardButton.Ok
        ).setText("Import models")

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return self.urls.toPlainText().split()


class ModelMoth(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("ModelMoth")
        self.resize(1400, 900)
        self.setMinimumSize(900, 600)

        self.entries = []
        self.current = None
        self.thread = None
        self.worker = None
        self.expanded = set()
        self.first_load = True

        self.make_interface()
        polish_dropdowns(self)
        self.make_menus()
        self.reload()

        # CARD WORKSHOP INTEGRATION
        from PySide6.QtCore import QTimer
        import card_workshop
        QTimer.singleShot(
            0, lambda: card_workshop.install(self)
        )

    def button(self, text, callback, primary=False):
        button = QPushButton(text)
        if primary:
            button.setObjectName("primary")
        button.clicked.connect(callback)
        return button

    def make_toolbar(self):
        toolbar = QToolBar("Library")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        for title, callback in [
            ("Import models", self.import_models),
            ("Gather downloads", self.gather_downloads),
            ("Discover local models", self.scan_files),
            ("Refresh metadata", self.refresh_models),
            ("Copy AI context", self.copy_filtered),
            ("Export library", self.export_filtered),
        ]:
            action = QAction(title, self)
            action.triggered.connect(callback)
            toolbar.addAction(action)

    def make_menus(self):
        library = self.menuBar().addMenu("Library")

        for title, shortcut, callback in [
            ("Import models", "Ctrl+I", self.import_models),
            ("Discover local models", "Ctrl+Shift+S", self.scan_files),
            ("Refresh metadata", "Ctrl+R", self.refresh_models),
            ("Export library", "Ctrl+E", self.export_filtered),
            ("Copy AI context", "Ctrl+Shift+C", self.copy_filtered),
            ("Find models", "Ctrl+F", self.focus_search),
        ]:
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            library.addAction(action)

    def make_interface(self):
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.setCentralWidget(splitter)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(270)

        left = QVBoxLayout(sidebar)
        left.setContentsMargins(18, 20, 18, 16)
        left.setSpacing(7)

        brand = QLabel("ModelMoth")
        brand.setObjectName("brand")

        from PySide6.QtSvgWidgets import QSvgWidget
        from PySide6.QtWidgets import QHBoxLayout
        from PySide6.QtGui import QIcon
        from pathlib import Path

        moth_path = (
            Path(__file__).resolve().parent
            / "assets/modelmoth.svg"
        )

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(0, 0, 0, 0)
        brand_row.setSpacing(7)

        moth = QSvgWidget(str(moth_path))
        moth.setFixedSize(34, 34)

        brand_row.addWidget(moth)
        brand_row.addWidget(brand)
        brand_row.addStretch()

        left.addLayout(brand_row)

        self.setWindowIcon(QIcon(str(moth_path)))


        subtitle = QLabel("An illuminated library of latent magic.")
        subtitle.setObjectName("subtitle")
        left.addWidget(subtitle)

        self.tools_section = CollapsibleSection(
            "Tools", "tools", True
        )

        for title, callback, tooltip in [
            (
                "＋  Import models",
                self.import_models,
                "Import model metadata and instructions "
                "from Civitai, Hugging Face or GitHub."
            ),
            (
                "↓  Gather downloads",
                self.gather_downloads,
                "Inspect downloaded models, check for "
                "duplicates and review installation destinations."
            ),
            (
                "⌕  Discover local models",
                self.scan_files,
                "Identify installed models by their SHA256 "
                "hash and import matching Civitai records."
            ),
            (
                "↻  Refresh metadata",
                self.refresh_models,
                "Update creator descriptions, versions "
                "and model metadata from their original providers."
            ),
            (
                "▤  Copy AI context",
                self.copy_filtered,
                "Copy the currently filtered library as "
                "compact Markdown for AI assistance."
            ),
            (
                "↗  Export library",
                self.export_filtered,
                "Export the currently filtered library "
                "as Markdown or JSON."
            )
        ]:
            action = self.button(title, callback)
            action.setObjectName("sidebarAction")
            action.setToolTip(tooltip)
            self.tools_section.body.addWidget(action)

        left.addWidget(self.tools_section)

        # GLOBAL FAVOURITES WORKSPACE
        import qtawesome as qta

        self.favourites_button = self.button(
            "Favourites", self.open_favourites
        )
        self.favourites_button.setObjectName("sidebarAction")
        self.favourites_button.setIcon(
            qta.icon("fa5s.heart", color="#65835b")
        )
        self.favourites_button.setToolTip(
            "Browse favourite illustrations and generation "
            "recipes across the entire library."
        )
        left.addWidget(self.favourites_button)



        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the library…")
        self.search.textChanged.connect(self.render_tree)
        left.addWidget(self.search)

        self.filters_section = CollapsibleSection(
            "Filters", "filters", False
        )

        self.filters_section.body.addWidget(QLabel("Base model family"))
        self.base = QComboBox()
        self.base.currentIndexChanged.connect(self.render_tree)
        self.filters_section.body.addWidget(self.base)

        self.filters_section.body.addWidget(QLabel("Exact base model"))
        self.exact_base = QComboBox()
        self.exact_base.currentIndexChanged.connect(self.render_tree)
        self.filters_section.body.addWidget(self.exact_base)

        self.filters_section.body.addWidget(QLabel("Model type"))
        self.kind = QComboBox()
        self.kind.currentIndexChanged.connect(self.render_tree)
        self.filters_section.body.addWidget(self.kind)

        self.filters_section.body.addWidget(QLabel("Sort within family"))
        self.sort = QComboBox()
        self.sort.addItems([
            "Name",
            "Personal rating",
            "Installed first"
        ])
        self.sort.currentIndexChanged.connect(self.render_tree)
        self.filters_section.body.addWidget(self.sort)

        self.installed = QCheckBox("Matched local files only")
        self.installed.toggled.connect(self.render_tree)
        self.filters_section.body.addWidget(self.installed)

        left.addWidget(self.filters_section)

        library_label = QLabel("MODEL LIBRARY")
        library_label.setStyleSheet(
            "font-size: 11px; font-weight: 600; "
            "color: #687962; padding-top: 8px;"
        )
        left.addWidget(library_label)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.currentItemChanged.connect(self.select_model)
        self.tree.itemClicked.connect(
            lambda *_: self.close_favourites()
        )

        left.addWidget(self.tree, 1)

        tree_controls = QHBoxLayout()
        tree_controls.addWidget(self.button(
            "Expand all", self.tree.expandAll
        ))
        tree_controls.addWidget(self.button(
            "Collapse all", self.tree.collapseAll
        ))
        left.addLayout(tree_controls)

        self.count = QLabel("Empty library")
        self.count.setObjectName("subtitle")
        left.addWidget(self.count)

        splitter.addWidget(sidebar)

        inspector = QWidget()
        right = QVBoxLayout(inspector)
        right.setContentsMargins(36, 30, 36, 24)
        right.setSpacing(15)

        self.heading = QLabel("Welcome to the library 🍄")
        self.heading.setObjectName("heading")
        self.heading.setWordWrap(True)
        right.addWidget(self.heading)

        self.metadata = QLabel(
            "Gather some models to begin your collection."
        )
        self.metadata.setObjectName("metadata")
        self.metadata.setWordWrap(True)
        right.addWidget(self.metadata)

        actions = QHBoxLayout()

        self.copy_button = self.button(
            "Copy model context", self.copy_selected, True
        )
        self.copy_button.setToolTip(
            "Copy this model's instructions and settings "
            "as Markdown for AI assistance."
        )
        actions.addWidget(self.copy_button)

        self.export_button = self.button(
            "Export model", self.export_selected
        )
        self.export_button.setToolTip(
            "Export this model version as Markdown or JSON."
        )
        actions.addWidget(self.export_button)
        actions.addStretch()
        right.addLayout(actions)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.overview = self.browser()
        self.instructions = self.browser()
        self.examples = self.browser()
        self.files = self.browser()

        self.tabs.addTab(self.overview, "Overview")
        self.tabs.addTab(self.instructions, "Instructions")
        self.tabs.addTab(self.examples, "Examples")
        self.tabs.addTab(self.files, "Files")

        notes_page = QWidget()
        notes_layout = QVBoxLayout(notes_page)
        notes_layout.setContentsMargins(16, 16, 16, 16)

        notes_layout.addWidget(QLabel("Personal observations"))
        self.notes = QTextEdit()
        self.notes.setPlaceholderText(
            "Useful prompts, preferred weights, experiments…"
        )
        notes_layout.addWidget(self.notes, 1)

        notes_layout.addWidget(QLabel("Personal rating"))
        self.rating = QComboBox()
        self.rating.addItems([
            "0 — Untested",
            "1 — Disappointing",
            "2 — Limited",
            "3 — Usable",
            "4 — Very good",
            "5 — Excellent"
        ])
        notes_layout.addWidget(self.rating)
        notes_layout.addWidget(self.button(
            "Save notes", self.save_notes, True
        ))

        self.tabs.addTab(notes_page, "Notes")

        # LORALOOM GALLERY INTEGRATION
        from gallery_gui import GalleryWidget
        self.gallery_widget = GalleryWidget(self)
        self.tabs.addTab(self.gallery_widget, 'Gallery')
        # GALLERY LAZY LOADING
        self.tabs.currentChanged.connect(self.gallery_tab_changed)
        right.addWidget(self.tabs, 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        right.addWidget(self.progress)



        from favourites_gui import FavouritesPage

        self.model_layout = right
        self.favourites_page = FavouritesPage(self)
        self.favourites_page.hide()

        self.model_widgets = [
            right.itemAt(i).widget()
            for i in range(right.count())
            if right.itemAt(i).widget() is not None
        ]

        self.model_actions = actions
        right.addWidget(self.favourites_page, 1)

        splitter.addWidget(inspector)
        splitter.setSizes([310, 1090])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        self.overview.setMarkdown(
            "# Welcome to ModelMoth\n\n"
            "Import models from multiple sources to build your library.\n\n"
            "Models are grouped by their intended base model family. "
            "Each version has its own compatibility record."
        )

        self.copy_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.statusBar().showMessage("Ready")


    def open_favourites(self):
        self.favourites_page.reload()

        for widget in self.model_widgets:
            widget.hide()

        for i in range(self.model_actions.count()):
            widget = self.model_actions.itemAt(i).widget()
            if widget:
                widget.hide()

        self.favourites_page.show()
        self.favourites_button.setProperty("active", True)
        self.favourites_button.setStyleSheet(
            "background: #cdddc4; font-weight: 600;"
        )

    def close_favourites(self):
        if self.favourites_page.isHidden():
            return

        self.favourites_page.hide()

        for widget in self.model_widgets:
            if widget is not self.progress:
                widget.show()

        for i in range(self.model_actions.count()):
            widget = self.model_actions.itemAt(i).widget()
            if widget:
                widget.show()

        self.progress.setVisible(self.thread is not None)

        self.favourites_button.setProperty("active", False)
        self.favourites_button.setStyleSheet("")

    def open_favourite_model(self, row):
        from PySide6.QtWidgets import QTreeWidgetItemIterator

        self.close_favourites()

        self.search.clear()
        self.base.setCurrentIndex(0)
        self.exact_base.setCurrentIndex(0)
        self.kind.setCurrentIndex(0)
        self.installed.setChecked(False)

        iterator = QTreeWidgetItemIterator(self.tree)
        matches = []

        while iterator.value():
            item = iterator.value()

            if item.data(
                0, Qt.ItemDataRole.UserRole
            ) == row["version_id"]:
                matches.append(item)

            iterator += 1

        if matches:
            item = matches[-1]
            parent = item.parent()

            while parent:
                parent.setExpanded(True)
                parent = parent.parent()

            self.tree.setCurrentItem(item)
            self.select_model(item, None)
            self.tree.scrollToItem(item)
            self.tabs.setCurrentWidget(self.gallery_widget)

        else:
            QMessageBox.information(
                self, "Source model unavailable",
                "The source version is no longer in the catalogue."
            )
            self.open_favourites()

    def browser(self):
        return ReadingBrowser()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def set_options(self, widget, values, title):
        old = widget.currentData()
        widget.blockSignals(True)
        widget.clear()
        widget.addItem(title, "")
        for value in sorted(set(values)):
            widget.addItem(value, value)
        index = widget.findData(old)
        widget.setCurrentIndex(max(0, index))
        widget.blockSignals(False)

    def reload(self):
        self.entries = loom.catalogue()

        self.set_options(
            self.base,
            [e["family"] for e in self.entries],
            "All families"
        )
        self.set_options(
            self.exact_base,
            [e["base_model"] for e in self.entries],
            "All base models"
        )
        self.set_options(
            self.kind,
            [e["type"] for e in self.entries],
            "All model types"
        )
        self.render_tree()

    def filtered(self):
        query = self.search.text().strip().lower()
        family = self.base.currentData()
        exact = self.exact_base.currentData()
        kind = self.kind.currentData()

        result = []

        for entry in self.entries:
            if family and entry["family"] != family:
                continue
            if exact and entry["base_model"] != exact:
                continue
            if kind and entry["type"] != kind:
                continue
            if self.installed.isChecked() and not entry["installed"]:
                continue
            if query and query not in json.dumps(
                entry, ensure_ascii=False
            ).lower():
                continue
            result.append(entry)

        mode = self.sort.currentIndex()

        def sort_key(e):
            secondary = (
                -e["rating"] if mode == 1 else
                -int(e["installed"]) if mode == 2 else 0
            )
            return (
                e["family"].lower(),
                secondary,
                e["name"].lower(),
                e["version"]
            )

        return sorted(result, key=sort_key)

    def render_tree(self, *_):
        if not hasattr(self, "tree"):
            return

        role = Qt.ItemDataRole.UserRole

        expanded = set()

        def remember(item):
            key = item.data(0, role + 1)

            if key and item.isExpanded():
                expanded.add(key)

            for i in range(item.childCount()):
                remember(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            remember(self.tree.topLevelItem(i))

        selected_id = (
            self.current["version_id"]
            if self.current else None
        )

        self.tree.blockSignals(True)
        self.tree.clear()
        self.tree.setIndentation(10)

        filtered = self.filtered()
        groups = {}

        for entry in filtered:
            family = entry["family"]
            model_id = entry["model_id"]

            kind = str(entry.get("type") or "Unclassified")
            kind = {
                "lora": "LoRAs",
                "locon": "LoRAs",
                "checkpoint": "Checkpoints",
                "diffusion model": "Diffusion models",
                "vae": "VAEs",
                "hypernetwork": "Hypernetworks",
                "text encoder": "Text encoders",
                "vision encoder": "Vision encoders",
                "embedding": "Embeddings",
                "controlnet": "ControlNet",
                "upscaler": "Upscalers",
            }.get(kind.casefold(), kind)
            groups.setdefault((kind, family), {})
            groups[(kind, family)].setdefault(model_id, [])
            groups[(kind, family)][model_id].append(entry)

        selected_item = None
        first_item = None

        type_nodes = {}

        order = {
            "LoRAs": 0,
            "Checkpoints": 1,
            "Diffusion models": 2,
            "VAEs": 3,
            "Text encoders": 4,
        }

        for (kind, family), models in sorted(
            groups.items(),
            key=lambda pair: (
                order.get(pair[0][0], 99),
                pair[0][0].casefold(),
                pair[0][1].casefold()
            )
        ):
            if kind not in type_nodes:
                category = QTreeWidgetItem(
                    self.tree, [kind]
                )
                category.setData(
                    0, role + 1, f"type:{kind}"
                )
                category_font = QFont()
                category_font.setBold(True)
                category.setFont(0, category_font)
                category.setExpanded(
                    self.first_load
                    or f"type:{kind}" in expanded
                    or not any(
                        k.startswith("type:")
                        for k in expanded
                    )
                )
                type_nodes[kind] = category
            family_key = f"family:{kind}:{family}"

            parent = QTreeWidgetItem(
                type_nodes[kind],
                [f"{family}  ·  {len(models)} models"]
            )

            parent.setData(0, role + 1, family_key)

            font = QFont()
            font.setBold(True)
            parent.setFont(0, font)

            for model_id, versions in models.items():

                versions.sort(
                    key=lambda e: not e["installed"]
                )

                preferred = versions[0]
                name = preferred["name"]

                if len(versions) == 1:
                    prefix = "✓ " if preferred["installed"] else ""

                    item = QTreeWidgetItem(parent, [
                        prefix + name + " · " + preferred["version"]
                    ])

                    item.setData(
                        0, role, preferred["version_id"]
                    )

                    item.setToolTip(
                        0,
                        name + "\\n" + preferred["base_model"]
                        + " | " + preferred["type"]
                    )

                    if first_item is None:
                        first_item = item

                    if preferred["version_id"] == selected_id:
                        selected_item = item

                    continue

                model_key = f"model:{kind}:{family}:{model_id}"

                installed_count = sum(
                    e["installed"] for e in versions
                )

                prefix = "✓ " if installed_count else ""

                model = QTreeWidgetItem(parent, [
                    prefix + name
                ])

                model.setData(
                    0, role, preferred["version_id"]
                )

                model.setData(
                    0, role + 1, model_key
                )

                model.setToolTip(
                    0,
                    name + "\\n" + f"{len(versions)} versions · "
                    f"{installed_count} installed"
                )

                model.setFont(0, font)

                if first_item is None:
                    first_item = model

                for entry in versions:
                    prefix = "✓ " if entry["installed"] else "○ "

                    label = (
                        prefix + entry["version"]
                        + (
                            " · Installed"
                            if entry["installed"]
                            else " · Not installed"
                        )
                    )

                    item = QTreeWidgetItem(model, [label])

                    item.setData(
                        0, role, entry["version_id"]
                    )

                    item.setToolTip(
                        0,
                        entry["base_model"]
                        + " | " + entry["type"]
                    )

                    if entry["version_id"] == selected_id:
                        selected_item = item

                model.setExpanded(
                    model_key in expanded
                    or self.first_load
                    or any(
                        e["version_id"] == selected_id
                        for e in versions
                    )
                )

            parent.setExpanded(
                self.first_load
                or family_key in expanded
                or bool(self.search.text())
                or bool(self.base.currentData())
                or bool(self.exact_base.currentData())
                or any(
                    e["version_id"] == selected_id
                    for versions in models.values()
                    for e in versions
                )
            )

        if groups:
            self.first_load = False

        selected_item = selected_item or first_item

        if selected_item:
            self.tree.setCurrentItem(selected_item)

        self.tree.blockSignals(False)

        if selected_item:
            self.select_model(selected_item, None)

        matched = sum(
            e["installed"] for e in self.entries
        )

        model_count = len({
            e["model_id"] for e in filtered
        })

        self.count.setText(
            f"{model_count} models · "
            f"{len(filtered)} versions · "
            f"{matched} matched"
        )


    def gallery_tab_changed(self, index):
        if self.tabs.widget(index) is self.gallery_widget:
            if self.current:
                self.gallery_widget.set_entry(self.current)
                if not self.gallery_widget.records:
                    self.gallery_widget.refresh(False)

    def select_model(self, item, previous):
        if item is None:
            return

        version_id = item.data(0, Qt.ItemDataRole.UserRole)

        if version_id is None:
            return

        entry = next(
            (e for e in self.entries
             if e["version_id"] == version_id),
            None
        )

        if entry is None:
            return

        self.current = entry
        self.copy_button.setEnabled(True)
        self.export_button.setEnabled(True)

        self.heading.setText(entry["name"])
        self.metadata.setText(
            f"{entry['version']}  ·  "
            f"{entry['base_model']}  ·  "
            f"{entry['type']}  ·  "
            f"{'Installed' if entry['installed'] else 'Unmatched'}"
        )

        render_model(self, entry)

        example_text = ["# Generation examples"]

        for i, example in enumerate(entry["examples"], 1):
            example_text.extend([
                f"## Example {i}",
                "```json",
                json.dumps(
                    example["metadata"],
                    indent=2,
                    ensure_ascii=False
                ),
                "```"
            ])

        if not entry["examples"]:
            example_text.append(
                "No generation examples were supplied by the source."
            )

        self.examples.setMarkdown("\n\n".join(example_text))

        self.files.setMarkdown(
            "# Published files\n\n" +
            "\n".join(
                f"- `{f}`" for f in entry["filenames"]
            ) +
            "\n\n# Matched local files\n\n" +
            (
                "\n".join(
                    f"- `{f}`" for f in entry["local_files"]
                ) or "No matching local file found."
            )
        )

        self.notes.setPlainText(entry["note"])
        self.rating.setCurrentIndex(entry["rating"])

        if hasattr(self, 'gallery_widget'):
            self.gallery_widget.set_entry(entry)
            if self.tabs.currentWidget() is self.gallery_widget:
                if not self.gallery_widget.records:
                    self.gallery_widget.refresh(False)

    def busy(self):
        if self.thread is not None:
            QMessageBox.information(
                self, "Library busy",
                "Another library operation is still running."
            )
            return True
        return False

    def run_job(self, message, function, callback):
        if self.busy():
            return

        self.progress.show()
        self.statusBar().showMessage(message)

        self._job_callback = callback
        self.thread = QThread(self)
        self.worker = Worker(function)
        self.worker.moveToThread(self.thread)

        queued = Qt.ConnectionType.QueuedConnection

        self.thread.started.connect(self.worker.run)

        self.worker.finished.connect(
            self.job_succeeded, queued
        )
        self.worker.failed.connect(
            self.job_failed, queued
        )

        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)

        self.thread.finished.connect(
            self.worker.deleteLater
        )
        self.thread.finished.connect(
            self.job_finished, queued
        )

        self.thread.start()

    @Slot(object)
    def job_succeeded(self, result):
        assert QThread.currentThread() == QApplication.instance().thread()

        callback = self._job_callback

        try:
            callback(result)
        except Exception:
            self.job_failed(traceback.format_exc())

    @Slot()
    def job_finished(self):
        self.progress.hide()

        thread = self.thread
        self.thread = None
        self.worker = None

        if thread:
            thread.deleteLater()

    @Slot(str)
    def job_failed(self, message):
        assert QThread.currentThread() == QApplication.instance().thread()

        self.statusBar().showMessage("Operation failed")
        QMessageBox.warning(self, "Library error", message)

    def import_models(self):
        if self.busy():
            return

        dialog = ImportDialog(self)

        if not dialog.exec():
            return

        urls = dialog.values()
        if not urls:
            return

        def work():
            results = []
            for url in urls:
                try:
                    results.append(loom.import_model(url))
                except Exception as exc:
                    results.append({
                        "url": url,
                        "error": str(exc)
                    })
            loom.export_library()
            return results

        def complete(results):
            self.reload()
            lines = []
            for result in results:
                if "error" in result:
                    lines.append(
                        f"Failed: {result['url']}\n"
                        f"{result['error']}"
                    )
                else:
                    lines.append(
                        f"✓ {result['name']} "
                        f"({result['versions']} versions)"
                    )
            self.statusBar().showMessage("Import complete")
            QMessageBox.information(
                self, "Gathering complete",
                "\n\n".join(lines)
            )

        self.run_job(
            "Gathering model metadata…", work, complete
        )

    def gather_downloads(self):
        import intake

        if self.busy():
            return

        self.run_job(
            "Inspecting downloaded models…",
            intake.preview,
            self.show_intake
        )

    def show_intake(self, rows):
        from intake_gui import IntakeDialog
        from PySide6.QtCore import QTimer

        dialog = IntakeDialog(rows, self)

        if not dialog.exec():
            return

        selected = dialog.selected()

        if not selected:
            return

        def start_install():
            import intake

            if self.thread is not None:
                QTimer.singleShot(100, start_install)
                return

            self.run_job(
                "Installing selected models…",
                lambda: intake.install(selected),
                self.intake_complete
            )

        QTimer.singleShot(0, start_install)

    def intake_complete(self, results):
        self.reload()

        QMessageBox.information(
            self,
            "Downloads gathered",
            chr(10).join(results)
        )

        self.statusBar().showMessage(
            "Downloads intake complete"
        )

    def scan_files(self):
        if self.busy():
            return

        def work():
            return loom.discover_local_models()

        def complete(result):
            self.reload()

            lines = [
                f"Local files scanned: {result['files']}",
                f"Already catalogued: {result['already_known']}",
                f"Newly identified hashes: {result['discovered']}",
                f"Not found on Civitai: {result['unidentified']}",
                f"Previously unidentified: {result['cached_misses']}",
                f"Errors: {len(result['errors'])}"
            ]

            if result["models"]:
                lines.append("")
                lines.append("Newly imported models:")
                lines.extend(
                    f"  • {name}"
                    for name in result["models"]
                )

            if result["errors"]:
                lines.append("")
                lines.append("Discovery issues:")
                lines.extend(result["errors"])

            self.statusBar().showMessage(
                f"Discovery complete: "
                f"{result['discovered']} newly identified"
            )

            QMessageBox.information(
                self,
                "Library discovery complete",
                chr(10).join(lines)
            )

        self.run_job(
            "Scanning and identifying local models…",
            work,
            complete
        )

    def refresh_models(self):
        def work():
            with loom.db() as con:
                ids = [
                    r["id"] for r in con.execute(
                        "SELECT id FROM models"
                    )
                ]

            failures = []

            for mid in ids:
                try:
                    loom.refresh_catalogued_model(mid)
                except Exception as exc:
                    failures.append(f"{mid}: {exc}")

            loom.export_library()

            return {
                "total": len(ids),
                "failures": failures
            }

        def complete(result):
            self.reload()
            self.statusBar().showMessage(
                f"Refreshed {result['total']} models · "
                f"{len(result['failures'])} failures"
            )
            if result["failures"]:
                QMessageBox.warning(
                    self, "Refresh issues",
                    "\n".join(result["failures"])
                )

        self.run_job(
            "Refreshing creator metadata…", work, complete
        )

    def save_notes(self):
        if self.current is None:
            return

        version_id = self.current["version_id"]

        with loom.db() as con:
            con.execute(
                "INSERT OR REPLACE INTO notes VALUES (?, ?, ?)",
                (
                    version_id,
                    self.notes.toPlainText(),
                    self.rating.currentIndex()
                )
            )

        loom.export_library()
        self.reload()
        self.statusBar().showMessage("Personal notes saved")

    def copy_entries(self, entries):
        QApplication.clipboard().setText(
            loom.markdown(entries, compact=True)
        )
        self.statusBar().showMessage(
            f"Copied AI context for {len(entries)} versions"
        )

    def copy_selected(self):
        if self.current:
            self.copy_entries([self.current])

    def copy_filtered(self):
        self.copy_entries(self.filtered())

    def export_entries(self, entries):
        path, chosen = QFileDialog.getSaveFileName(
            self,
            "Export model catalogue",
            str(loom.ROOT / "exports" / "catalogue.md"),
            "Markdown (*.md);;JSON (*.json)"
        )

        if not path:
            return

        target = Path(path)

        if chosen.startswith("JSON"):
            target = target.with_suffix(".json")
            content = json.dumps(
                entries, indent=2, ensure_ascii=False
            )
        else:
            target = target.with_suffix(".md")
            content = loom.markdown(entries)

        try:
            target.write_text(content, encoding="utf-8")
            self.statusBar().showMessage(
                f"Exported {len(entries)} versions to {target}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def export_selected(self):
        if self.current:
            self.export_entries([self.current])

    def export_filtered(self):
        self.export_entries(self.filtered())

    def closeEvent(self, event):
        if self.thread is not None and self.thread.isRunning():
            QMessageBox.information(
                self, "Library busy",
                "Please wait for the current operation to finish."
            )
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("LoRALoom")
    app.setOrganizationName("Cottage Tools")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)

    window = ModelMoth()
    # APPLY UI POLISH V3
    from loom_polish import apply
    apply(window)
    # FILL AVAILABLE DESKTOP V5
    from PySide6.QtCore import QTimer

    def fill_available_desktop(window=window):
        screen = window.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = window.frameGeometry()
        client = window.geometry()
        left = client.left() - frame.left()
        top = client.top() - frame.top()
        right = frame.right() - client.right()
        bottom = frame.bottom() - client.bottom()
        window.setGeometry(
            available.adjusted(
                left, top, -right, -bottom
            )
        )

    QTimer.singleShot(100, fill_available_desktop)
    window.show()
    sys.exit(app.exec())
