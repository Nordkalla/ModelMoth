# WINDOW CONTROLS V5
# SIDEBAR REFINEMENT V4
from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QPushButton, QTreeWidget, QSplitter,
    QHBoxLayout, QToolButton, QWidget,
    QTabWidget, QVBoxLayout, QLabel, QApplication
)
import qtawesome as qta

SETTINGS = QSettings("Cottage Tools", "LoRALoom")

ICONS = {
    "Import models": "fa5s.plus",
    "Gather downloads": "fa5s.download",
    "Discover local models": "fa5s.search",
    "Refresh metadata": "fa5s.sync",
    "Copy AI context": "fa5s.copy",
    "Export library": "fa5s.file-export",
    "Copy model context": "fa5s.copy",
    "Export model": "fa5s.file-export",
}

POLISH = """
QLabel#brand {
    font-family: Georgia;
    font-size: 29px;
    font-weight: normal;
    color: #36543c;
}

QLabel#subtitle {
    font-size: 12px;
    color: #73806d;
}

QLabel#heading {
    font-family: Georgia;
    font-size: 30px;
    font-weight: normal;
}

QPushButton#sidebarAction {
    padding: 8px 10px;
    text-align: left;
    border: none;
    border-radius: 6px;
}

QTreeWidget {
    border: none;
    outline: none;
    show-decoration-selected: 0;
}

QTreeWidget::item {
    border: none;
    padding: 6px 4px;
    border-radius: 0px;
}

QTreeWidget::item:selected {
    background: #cdddc4;
    color: #30492f;
    border: none;
}


QTreeWidget::branch {
    background: #e9ede3;
    border: none;
    image: none;
}

QTreeWidget::branch:selected {
    background: #e9ede3;
    border: none;
}

QTreeWidget::branch:has-children:closed {
    image: url("__LORALOOM_ICON_DIR__/chevron-right.svg");
}

QTreeWidget::branch:has-children:open {
    image: url("__LORALOOM_ICON_DIR__/chevron-down.svg");
}

QTabWidget::pane {
    border: none;
    background: transparent;
}

QTabWidget::tab-bar {
    alignment: left;
}

QTabBar {
    background: transparent;
    border: none;
    qproperty-drawBase: 0;
}

QTabBar::base {
    border: none;
    background: transparent;
}

QTabBar::tab {
    padding: 12px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    background: transparent;
}

QTabBar::tab:selected {
    border-bottom: 2px solid #8ca680;
    color: #36543c;
}

QToolButton#viewControl {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 7px;
}

QToolButton#viewControl:hover {
    background: #e0e7d9;
}

QTextBrowser {
    background: #fdfbf5;
    border: none;
}

QCheckBox {
    spacing: 7px;
    background: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: none;
    background: transparent;
}

QCheckBox::indicator:unchecked {
    image: url("__LORALOOM_ICON_DIR__/checkbox-off.svg");
}

QCheckBox::indicator:checked {
    image: url("__LORALOOM_ICON_DIR__/checkbox-on.svg");
}

QComboBox::down-arrow {
    image: url("__LORALOOM_ICON_DIR__/chevron-down.svg");
    width: 12px;
    height: 12px;
}

QComboBox::drop-down {
    width: 24px;
    border: none;
    background: transparent;
}
""".replace("__LORALOOM_ICON_DIR__", str(__import__("pathlib").Path(__file__).resolve().parent / "ui_icons"))


def icon(name):
    return qta.icon(name, color="#58734e")


def apply(window):
    if getattr(window, "_polished", False):
        return

    window._polished = True

    window.setStyleSheet(
        window.styleSheet() + POLISH
    )

    for button in window.findChildren(QPushButton):
        label = button.text()

        for name, glyph in ICONS.items():
            if label.strip().endswith(name):
                button.setText(name)
                button.setIcon(icon(glyph))
                break

    for tree in window.findChildren(QTreeWidget):
        tree.setAllColumnsShowFocus(False)
        tree.setAttribute(
            Qt.WidgetAttribute.WA_MacShowFocusRect,
            False
        )

    for tabs in window.findChildren(QTabWidget):
        tabs.tabBar().setDrawBase(False)

    splitter = next(
        (
            item
            for item in window.findChildren(QSplitter)
            if item.count() >= 2
            and item.orientation()
            == Qt.Orientation.Horizontal
        ),
        None
    )

    if splitter is None:
        return

    sidebar = splitter.widget(0)
    inspector = splitter.widget(1)
    layout = inspector.layout()

    if not isinstance(layout, QVBoxLayout):
        return

    controls = QWidget()
    row = QHBoxLayout(controls)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(5)

    # Sidebar header and collapsed-state control.

    sidebar_layout = sidebar.layout()
    brand = sidebar.findChild(QLabel, "brand")

    sidebar_button = QToolButton()
    sidebar_button.setObjectName("viewControl")
    sidebar_button.setIcon(icon("fa5s.angle-double-left"))
    sidebar_button.setToolTip("Collapse library sidebar")

    restore_button = QToolButton()
    restore_button.setObjectName("viewControl")
    restore_button.setIcon(icon("fa5s.angle-double-right"))
    restore_button.setToolTip("Expand library sidebar")

    if brand is not None and sidebar_layout is not None:
        brand_index = sidebar_layout.indexOf(brand)

        if brand_index >= 0:
            sidebar_layout.removeWidget(brand)

            header = QWidget(sidebar)
            header_layout = QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(4)
            header_layout.addWidget(brand, 1)
            header_layout.addWidget(sidebar_button)

            sidebar_layout.insertWidget(
                brand_index, header
            )

        else:
            sidebar_layout.insertWidget(0, sidebar_button)

    elif sidebar_layout is not None:
        sidebar_layout.insertWidget(0, sidebar_button)

    # A narrow rail becomes visible only when the
    # sidebar is collapsed.
    rail = QWidget()
    rail.setObjectName("collapsedSidebarRail")
    rail.setFixedWidth(36)

    rail.setStyleSheet(
        "QWidget#collapsedSidebarRail {"
        "background: #e9ede3;"
        "border-right: 1px solid #d6ddce;"
        "}"
    )

    rail_layout = QVBoxLayout(rail)
    rail_layout.setContentsMargins(3, 8, 3, 0)
    rail_layout.addWidget(restore_button)
    rail_layout.addStretch()

    splitter.insertWidget(0, rail)
    rail.hide()

    row.addStretch()

    reading_button = QToolButton()
    reading_button.setObjectName("viewControl")
    reading_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )

    row.addWidget(reading_button)
    layout.insertWidget(0, controls)

    def set_sidebar_visible(visible):
        if not visible and not sidebar.isHidden():
            SETTINGS.setValue(
                "view/sidebar_width",
                max(270, sidebar.width())
            )

        sidebar.setVisible(visible)
        rail.setVisible(not visible)

        if visible:
            width = SETTINGS.value(
                "view/sidebar_width", 310, type=int
            )

            splitter.setSizes([
                0,
                width,
                max(400, splitter.width() - width)
            ])

        else:
            splitter.setSizes([
                36, 0, max(400, splitter.width() - 36)
            ])

        SETTINGS.setValue("view/sidebar", visible)

    def toggle_sidebar():
        set_sidebar_visible(sidebar.isHidden())

    sidebar_button.clicked.connect(
        lambda: set_sidebar_visible(False)
    )

    restore_button.clicked.connect(
        lambda: set_sidebar_visible(True)
    )

    shortcut = QShortcut(
        QKeySequence("Ctrl+B"), window
    )

    shortcut.activated.connect(toggle_sidebar)
    window._sidebar_shortcut = shortcut

    splitter.setStretchFactor(0, 0)
    splitter.setStretchFactor(1, 0)
    splitter.setStretchFactor(2, 1)

    set_sidebar_visible(
        SETTINGS.value(
            "view/sidebar", True, type=bool
        )
    )

    from loom_theme import ReadingBrowser

    def update_reading():
        wide = SETTINGS.value(
            "view/wide", False, type=bool
        )

        reading_button.setText(
            "Wide view" if wide else "Reading view"
        )

        reading_button.setIcon(
            icon(
                "fa5s.expand-alt"
                if wide else "fa5s.book-open"
            )
        )

        reading_button.setToolTip(
            "Switch between comfortable reading "
            "width and full-width documents."
        )

        for browser in window.findChildren(
            ReadingBrowser
        ):
            if not browser.property("compactInspector"):
                browser.set_reading_mode(wide)


        # FAVOURITES VIEW SYNC
        if hasattr(window, "favourites_page"):
            window.favourites_page.set_reading_mode(wide)

    def toggle_reading():
        wide = SETTINGS.value(
            "view/wide", False, type=bool
        )
        SETTINGS.setValue("view/wide", not wide)
        update_reading()

    reading_button.clicked.connect(toggle_reading)
    update_reading()


# MODELMOTH ROW HOVER

POLISH += """
QTreeWidget::item:hover:!selected,
QListWidget::item:hover:!selected {
    background-color: #e1eadb;
}

QTreeWidget::item:selected {
    background-color: #c4d9bb;
    color: #294a32;
}

QPushButton#sidebarAction:hover {
    background-color: #d4e3cd;
}
"""


# MODELMOTH HOVER CONTRAST V2
POLISH += """
QTreeWidget::item:hover:!selected {
    background-color: #d6e6ce;
}
QTreeWidget::item:selected:hover {
    background-color: #b4cfa8;
}
QPushButton#sidebarAction:hover {
    background-color: #c9ddbf;
}
QTabBar::tab:hover:!selected {
    background-color: #e0ead9;
}
"""
