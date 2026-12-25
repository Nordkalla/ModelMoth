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



# MODELMOTH RESPONSIVE HOVER

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QProxyStyle, QStyle
)


class MothResponsiveStyle(QProxyStyle):

    def styleHint(
        self, hint, option=None,
        widget=None, returnData=None
    ):
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return 150

        if hint == QStyle.StyleHint.SH_ToolTip_FallAsleepDelay:
            return 1500

        return super().styleHint(
            hint, option, widget, returnData
        )


class MothHoverFilter(QObject):

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show:
            if isinstance(obj, QAbstractItemView):
                obj.setMouseTracking(True)
                obj.viewport().setMouseTracking(True)
                obj.viewport().setAttribute(
                    Qt.WidgetAttribute.WA_Hover, True
                )

        return False


class Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress_changed = Signal(object, object, str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    @Slot()
    def run(self):
        try:
            from moth_progress import reporting

            with reporting(self.progress_changed.emit):
                result = self.function()

            self.finished.emit(result)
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

        from PySide6.QtGui import QAction, QKeySequence

        self.settings_action = QAction("Settings…", self)
        self.settings_action.setMenuRole(
            QAction.MenuRole.PreferencesRole
        )
        self.settings_action.setShortcut(
            QKeySequence("Ctrl+,")
        )
        self.settings_action.triggered.connect(
            self._open_moth_settings
        )

        self.addAction(self.settings_action)

        for menu_action in self.menuBar().actions():
            menu = menu_action.menu()

            if menu and "library" in menu.title().lower():
                menu.addSeparator()
                menu.addAction(self.settings_action)
                break

        self.reload()

        # MODELMOTH BACKGROUND AUDITS

        from PySide6.QtCore import QTimer

        self.background_audit_timer = QTimer(self)
        self.background_audit_timer.setInterval(30 * 60 * 1000)
        self.background_audit_timer.timeout.connect(
            self.background_audit
        )

        self.background_audit_rows = []

        if self.auto_audit_action.isChecked():
            self.background_audit_timer.start()
            QTimer.singleShot(5000, self.background_audit)

        # CARD WORKSHOP INTEGRATION
        from PySide6.QtCore import QTimer
        import card_workshop
        QTimer.singleShot(
            0, lambda: card_workshop.install(self)
        )

        from PySide6.QtCore import QSettings, QTimer
        if QSettings().value(
            "library/gallery_view", False, type=bool
        ):
            QTimer.singleShot(0, self.open_lora_gallery)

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

        from moth_agent_gui import open_reference

        tools = self.menuBar().addMenu("Tools")
        from download_workshop import open_hf_builder

        hf_builder = QAction(
            "Hugging Face Command Builder…", self
        )
        hf_builder.triggered.connect(
            lambda: open_hf_builder(self)
        )
        tools.addAction(hf_builder)

        agent_action = QAction("AI Agent Commands…", self)
        agent_action.triggered.connect(
            lambda: open_reference(self)
        )
        tools.addAction(agent_action)

        repair_action = QAction(
            "Audit & Repair Library…", self
        )
        repair_action.triggered.connect(
            self.audit_library
        )
        library.addAction(repair_action)

        full_audit_action = QAction(
            "Full Library Audit…", self
        )

        full_audit_action.triggered.connect(
            lambda: self.audit_library(full=True)
        )

        library.addAction(full_audit_action)

        import moth_settings

        self.auto_audit_action = QAction(
            "Automatic library audits", self
        )

        self.auto_audit_action.setCheckable(True)
        self.auto_audit_action.setChecked(
            moth_settings.load().get("auto_audit", True)
        )

        self.auto_audit_action.toggled.connect(
            self.toggle_auto_audit
        )

        library.addAction(self.auto_audit_action)

        identity_action = QAction("Assign Model Identity…", self)
        identity_action.setShortcut("Ctrl+Shift+I")
        identity_action.triggered.connect(self.edit_model_identity)
        library.addAction(identity_action)

        from cache_management import manage

        cache_menu = library.addMenu("Cache Management")

        for label, kind in [
            ("Cache statistics…", "statistics"),
            ("Clear metadata cache…", "metadata"),
            ("Clear classification cache…", "classifications"),
            ("Clear installed-model cache…", "inventory"),
            ("Clear file hash cache…", "hashes"),
            ("Clear all Gather Downloads caches…", "all"),
        ]:
            action = QAction(label, self)
            action.triggered.connect(
                lambda checked=False, k=kind: manage(self, k)
            )
            cache_menu.addAction(action)

        library.addSeparator()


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


        self.mascot = QSvgWidget(str(
            Path(__file__).resolve().parent
            / "assets/modelmoth-mascot.svg"
        ))
        self.mascot.setFixedSize(46, 46)
        self.mascot.setToolTip("Your little librarian.")
        brand_row.addWidget(self.mascot)
        brand_row.addWidget(brand)
        brand_row.addStretch()

        left.addLayout(brand_row)

        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets/modelmoth-mascot.svg")))


        subtitle = QLabel("An illuminated library of latent magic.")
        subtitle.setObjectName("subtitle")
        left.addWidget(subtitle)



        # MODELMOTH SIDEBAR SETTINGS
        from PySide6.QtWidgets import QPushButton
        import settings_gui

        def open_moth_settings():
            dialog = settings_gui.SettingsDialog(self)

            if dialog.exec():
                self.statusBar().showMessage(
                    "Settings saved. Rescan to update "
                    "installed model locations."
                )

        self._open_moth_settings = open_moth_settings

        self.settings_button = QPushButton("Settings")
        self.settings_button.setObjectName("mothSettings")
        self.settings_button.setToolTip(
            "Configure ComfyUI paths, model destinations "
            "and installation preferences."
        )
        self.settings_button.clicked.connect(
            open_moth_settings
        )

        import qtawesome as qta

        self.settings_button.setIcon(
            qta.icon("fa5s.cog", color="#50764b")
        )

        self.settings_button.setStyleSheet("""
            QPushButton#mothSettings {
                text-align: left;
                padding: 7px 10px;
                background: transparent;
                border: none;
                border-radius: 6px;
                color: #34523a;
            }

            QPushButton#mothSettings:hover {
                background: #d3e1cb;
            }
        """)

        from PySide6.QtCore import QTimer

        QTimer.singleShot(
            0,
            lambda: left.addWidget(self.settings_button)
        )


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

        self.lora_gallery_button = QPushButton("LoRA Gallery")
        self.lora_gallery_button.setObjectName("sidebarAction")
        self.lora_gallery_button.setIcon(
            qta.icon("fa5s.th-large", color="#50764b")
        )
        self.lora_gallery_button.clicked.connect(
            self.open_lora_gallery
        )
        left.addWidget(self.lora_gallery_button)



        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the library…")
        self.search.textChanged.connect(self.render_tree)
        left.addWidget(self.search)

        self.filters_section = CollapsibleSection(
            "Filters", "filters", False
        )

        self.filters_section.body.addWidget(QLabel("Architecture / model family"))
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

        self.installed = QCheckBox("Hide uninstalled versions")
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

        from lora_gallery_gui import LoRAGallery
        self.lora_gallery_page = LoRAGallery(self)
        self.lora_gallery_page.hide()
        right.addWidget(self.lora_gallery_page, 1)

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

        # MODELMOTH INSTALLED VISIBILITY
        from PySide6.QtCore import QSettings as VisibilitySettings

        visibility = self.installed
        settings = VisibilitySettings()
        visibility.blockSignals(True)
        visibility.setChecked(
            settings.value(
                "library/hide_uninstalled", True, type=bool
            )
        )
        visibility.blockSignals(False)

        visibility.setToolTip(
            "Hide versions without matched local model files."
        )

        visibility.toggled.connect(
            lambda checked: VisibilitySettings().setValue(
                "library/hide_uninstalled", checked
            )
        )

        container = self.tree.parentWidget()
        layout = container.layout()

        if isinstance(layout, QVBoxLayout):
            index = layout.indexOf(self.tree)
            if index >= 0:
                old_parent = visibility.parentWidget()
                if old_parent and old_parent.layout():
                    old_parent.layout().removeWidget(visibility)
                layout.insertWidget(index, visibility)
                visibility.show()



    def open_lora_gallery(self):
        self.close_favourites()

        for widget in self.model_widgets:
            if widget is not self.progress:
                widget.hide()

        for i in range(self.model_actions.count()):
            widget = self.model_actions.itemAt(i).widget()
            if widget:
                widget.hide()

        self.lora_gallery_page.reload()
        self.lora_gallery_page.show()
        self.lora_gallery_button.setStyleSheet(
            "background: #cdddc4; font-weight: 600;"
        )

        from PySide6.QtCore import QSettings
        QSettings().setValue("library/gallery_view", True)

    def close_lora_gallery(self):
        if self.lora_gallery_page.isHidden():
            return

        self.lora_gallery_page.hide()

        for widget in self.model_widgets:
            if widget is not self.progress:
                widget.show()

        for i in range(self.model_actions.count()):
            widget = self.model_actions.itemAt(i).widget()
            if widget:
                widget.show()

        self.progress.setVisible(self.thread is not None)
        self.lora_gallery_button.setStyleSheet("")

        from PySide6.QtCore import QSettings
        QSettings().setValue("library/gallery_view", False)

    def open_favourites(self):
        self.close_lora_gallery()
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
        from model_families import classify_entry
        from PySide6.QtCore import QSignalBlocker

        previous_family = self.base.currentData()
        self.entries = loom.catalogue()

        blockers = [
            QSignalBlocker(widget)
            for widget in (
                self.base, self.exact_base, self.kind
            )
        ]

        try:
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

            families = {}

            for entry in self.entries:
                taxonomy = classify_entry(entry)
                families.setdefault(
                    taxonomy.architecture, set()
                ).add(taxonomy.family)

            self.base.clear()
            self.base.addItem("All architectures", "")

            for architecture in sorted(families):
                self.base.addItem(
                    architecture,
                    "arch:" + architecture
                )

                for family in sorted(families[architecture]):
                    if family != architecture:
                        self.base.addItem(
                            "    " + family,
                            "family:" + architecture + "/" + family
                        )

            index = self.base.findData(previous_family)
            self.base.setCurrentIndex(max(0, index))

        finally:
            for blocker in blockers:
                blocker.unblock()

        self.render_tree()

    def filtered(self):
        query = self.search.text().strip().lower()
        family = self.base.currentData()
        exact = self.exact_base.currentData()
        kind = self.kind.currentData()

        result = []

        for entry in self.entries:
            if family:
                from model_families import classify_entry

                taxonomy = classify_entry(entry)

                if family.startswith("arch:"):
                    if taxonomy.architecture != family[5:]:
                        continue

                elif family.startswith("family:"):
                    key = (
                        taxonomy.architecture
                        + "/" + taxonomy.family
                    )

                    if key != family[7:]:
                        continue

                elif entry["family"] != family:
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
        self.tree.setIndentation(9)

        filtered = self.filtered()
        # MODELMOTH ARCHITECTURE TAXONOMY
        from model_families import classify

        groups = {}
        architecture_families = {}
        architecture_models = {}

        for entry in filtered:
            from model_families import classify_entry

            taxonomy = classify_entry(entry)
            architecture = taxonomy.architecture
            family = taxonomy.family

            if architecture == "Unknown":
                family = entry.get("family") or "Unknown"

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
            key = (kind, architecture, family)

            groups.setdefault(key, {})
            groups[key].setdefault(model_id, [])
            groups[key][model_id].append(entry)

            architecture_families.setdefault(
                (kind, architecture), set()
            ).add(family)

            architecture_models.setdefault(
                (kind, architecture), set()
            ).add(model_id)

        selected_item = None
        first_item = None

        type_nodes = {}
        architecture_nodes = {}

        order = {
            "LoRAs": 0,
            "Checkpoints": 1,
            "Diffusion models": 2,
            "VAEs": 3,
            "Text encoders": 4,
        }

        for (kind, architecture, family), models in sorted(
            groups.items(),
            key=lambda pair: (
                order.get(pair[0][0], 99),
                pair[0][0].casefold(),
                pair[0][1].casefold(),
                pair[0][2].casefold()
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
            arch_id = (kind, architecture)
            arch_key = f"architecture:{kind}:{architecture}"

            family_key = (
                f"family:{kind}:{architecture}:{family}"
            )

            legacy_key = f"family:{kind}:{family}"

            font = QFont()
            font.setBold(True)

            families = architecture_families[arch_id]

            # Avoid extra nesting for a single family.
            compact = len(families) == 1

            if compact:
                label = architecture

                if family != architecture:
                    label += " / " + family

                count = len(models)

                parent = QTreeWidgetItem(
                    type_nodes[kind],
                    [f"{label} · {count}"]
                )

                parent.setData(0, role + 1, family_key)
                parent.setFont(0, font)
                parent.setToolTip(0, label)

            else:
                if arch_id not in architecture_nodes:
                    count = len(architecture_models[arch_id])

                    arch_node = QTreeWidgetItem(
                        type_nodes[kind],
                        [f"{architecture} · {count}"]
                    )

                    arch_node.setData(
                        0, role + 1, arch_key
                    )

                    arch_node.setFont(0, font)
                    arch_node.setToolTip(
                        0,
                        architecture
                        + " architecture; individual family "
                        + "compatibility may vary."
                    )

                    arch_node.setExpanded(
                        self.first_load
                        or arch_key in expanded
                        or bool(self.search.text())
                        or bool(self.base.currentData())
                        or bool(self.exact_base.currentData())
                    )

                    architecture_nodes[arch_id] = arch_node

                parent = QTreeWidgetItem(
                    architecture_nodes[arch_id],
                    [f"{family} · {len(models)}"]
                )

                parent.setData(0, role + 1, family_key)
                parent.setFont(0, font)

                parent.setToolTip(
                    0, architecture + " / " + family
                )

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
                or legacy_key in expanded
                or arch_key in expanded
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
            ancestor = selected_item.parent()

            while ancestor is not None:
                ancestor.setExpanded(True)
                ancestor = ancestor.parent()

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

        if hasattr(self, "lora_gallery_page"):
            self.close_lora_gallery()

        self.current = entry
        self.copy_button.setEnabled(True)
        self.export_button.setEnabled(True)

        self.heading.setText(entry["name"])

        # MODELMOTH IDENTITY BUTTON
        if not hasattr(self, "identity_button"):
            from PySide6.QtWidgets import (
                QPushButton, QHBoxLayout
            )

            for button in self.findChildren(QPushButton):
                label = button.text().replace("&", "").strip()

                if label.lower() != "card workshop":
                    continue

                parent = button.parentWidget()

                if parent is None:
                    continue

                root_layout = parent.layout()

                def find_button_layout(layout):
                    if layout is None:
                        return None

                    for i in range(layout.count()):
                        item = layout.itemAt(i)

                        if item.widget() is button:
                            return layout

                        nested = item.layout()

                        if nested is not None:
                            found = find_button_layout(nested)

                            if found is not None:
                                return found

                    return None

                layout = find_button_layout(root_layout)

                if not isinstance(layout, QHBoxLayout):
                    continue

                self.identity_button = QPushButton(
                    "Edit identity…", parent
                )

                self.identity_button.clicked.connect(
                    self.edit_model_identity
                )

                layout.insertWidget(
                    layout.indexOf(button),
                    self.identity_button
                )

                break

        if hasattr(self, "identity_button"):
            self.identity_button.setEnabled(True)

        self.metadata.setText(
            f"{entry['version']}  ·  "
            f"{entry['base_model']}  ·  "
            f"{entry['type']}  ·  "
            f"{'Installed' if entry['installed'] else 'Unmatched'}"
        )

        render_model(self, entry)

        # MODELMOTH NATIVE COMPATIBILITY
        from compatibility_dashboard import CompatibilityDashboard

        if not hasattr(self, "compatibility_view"):
            self.compatibility_view = CompatibilityDashboard(self)
            self.tabs.addTab(
                self.compatibility_view,
                "Compatibility"
            )

        self.compatibility_view.set_entry(entry, self.entries)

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

        self.progress.setRange(0, 0)
        self.progress.setFormat("%p%")
        self.progress.setTextVisible(True)
        self.progress.setMinimumHeight(19)
        self.progress.show()
        self.statusBar().showMessage(message)

        self._job_callback = callback
        self.thread = QThread(self)
        self.worker = Worker(function)
        self.worker.moveToThread(self.thread)

        queued = Qt.ConnectionType.QueuedConnection

        self.worker.progress_changed.connect(
            self.update_job_progress, queued
        )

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

    @Slot(object, object, str)
    def update_job_progress(self, done, total, label):
        if total <= 0:
            self.progress.setRange(0, 0)
            self.statusBar().showMessage(label)
            return

        fraction = max(0.0, min(1.0, done / total))

        self.progress.setRange(0, 1000)
        self.progress.setValue(round(fraction * 1000))
        self.progress.setFormat(f"{fraction * 100:.1f}%")

        if label.startswith(("Hashing ", "Copying ")):
            detail = (
                f"{done / 1073741824:.2f} / "
                f"{total / 1073741824:.2f} GiB"
            )
        else:
            detail = f"{done} / {total}"

        self.statusBar().showMessage(
            f"{label}  ·  {detail}"
        )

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
            from moth_progress import report, waiting

            for index, url in enumerate(urls):
                report(
                    index, len(urls),
                    "Retrieving model metadata",
                    force=True,
                )
                try:
                    results.append(loom.import_model(url))
                except Exception as exc:
                    results.append({
                        "url": url,
                        "error": str(exc)
                    })
            report(
                len(urls), len(urls),
                "Metadata requests processed",
                force=True,
            )
            waiting("Exporting catalogue…")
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

    def edit_model_identity(self):
        from pathlib import Path
        from PySide6.QtWidgets import QInputDialog
        from identity_editor import IdentityEditor

        entry = getattr(self, "current", None) or {}

        files = []

        for filename in (
            entry.get("primary_local_files")
            or entry.get("local_files")
            or []
        ):
            path = Path(filename).expanduser()

            if path.is_file():
                resolved = str(path.resolve())

                if resolved not in files:
                    files.append(resolved)

        selected = None

        if len(files) == 1:
            selected = files[0]

        elif len(files) > 1:
            selected, accepted = QInputDialog.getItem(
                self,
                "Choose model component",
                "Select the file whose identity you want to edit:",
                files,
                0,
                False,
            )

            if not accepted:
                return

        IdentityEditor(
            self,
            filename=selected
        ).exec()

        self.reload()



    def toggle_auto_audit(self, enabled):
        import moth_settings

        settings = moth_settings.load()
        settings["auto_audit"] = bool(enabled)
        moth_settings.save(settings)

        if hasattr(self, "background_audit_timer"):
            if enabled:
                self.background_audit_timer.start()
                self.background_audit()
            else:
                self.background_audit_timer.stop()

    def background_audit(self):
        import library_repair
        from PySide6.QtWidgets import QApplication

        if not self.auto_audit_action.isChecked():
            return

        if self.thread is not None or self.busy():
            return

        if QApplication.activeModalWidget() is not None:
            return

        def work():
            try:
                return {
                    "rows": library_repair.audit(full=False)
                }
            except Exception as exc:
                return {"error": str(exc)}

        self.run_job(
            "Checking library health in background…",
            work,
            self.background_audit_complete
        )

    def background_audit_complete(self, result):
        if result.get("error"):
            self.statusBar().showMessage(
                "Background audit unavailable: "
                + result["error"]
            )
            return

        rows = result["rows"]
        self.background_audit_rows = rows

        skipped = sum(
            bool(row.get("audit_cached")) for row in rows
        )

        issues = sum(
            row.get("status") != "Correct"
            for row in rows
        )

        recheck = sum(
            row.get("verification") == "Recheck"
            for row in rows
        )

        inspected = len(rows) - skipped

        message = (
            f"Library health: {inspected} inspected, "
            f"{skipped} verified/skipped, "
            f"{issues} issues, {recheck} need reverification"
        )

        self.statusBar().showMessage(message)

        self.auto_audit_action.setToolTip(message)

    def audit_library(self, full=False):
        import library_repair

        self.run_job(
            "Auditing installed models…",
            lambda: library_repair.audit(full=full),
            self.show_library_audit,
        )

    def show_library_audit(self, rows):
        import library_repair
        from PySide6.QtCore import QTimer

        def review_when_ready():
            if self.thread is not None:
                QTimer.singleShot(
                    100, review_when_ready
                )
                return

            selected = library_repair.review_dialog(
                self, rows
            )

            if not selected:
                return

            self.run_job(
                "Repairing installed models…",
                lambda: library_repair.repair(selected),
                self.library_repair_complete,
            )

        QTimer.singleShot(100, review_when_ready)

    def library_repair_complete(self, results):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(
            self,
            "Library repair results",
            "\\n".join(results)
        )

        self.statusBar().showMessage(
            "Library repair complete; reopen to refresh view"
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

        from lora_gallery_gui import show_report
        show_report(self, results, "Installation results")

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
    app._moth_style = MothResponsiveStyle("Fusion")
    app.setStyle(app._moth_style)

    from loom_theme import install_botanical_theme
    install_botanical_theme(app)


    app._moth_hover = MothHoverFilter(app)
    app.installEventFilter(app._moth_hover)
    import moth_hover
    moth_hover.install(app)
    app.setStyleSheet(STYLE + """
        QToolTip {
            background-color: #faf9f1;
            color: #34523a;
            border: 1px solid #bdcdb5;
            padding: 6px 9px;
        }

        QComboBox:hover {
            border-color: #8ba681;
        }
    """)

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
