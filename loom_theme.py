from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QToolButton,
    QSizePolicy, QTextBrowser
)
from PySide6.QtGui import QFont
from bs4 import BeautifulSoup
from html import escape
import re


STYLE = """
QWidget {
    color: #39483a;
    font-family: "Helvetica Neue";
    font-size: 13px;
}

QMainWindow, QDialog {
    background: #f8f6ef;
}

QFrame#sidebar {
    background: #e9ede3;
    border-right: 1px solid #d6ddce;
}

QLabel#brand {
    font-family: Georgia;
    font-size: 29px;
    font-weight: normal;
    color: #36543c;
}

QLabel#heading {
    font-family: Georgia;
    font-size: 28px;
    font-weight: normal;
    color: #36543c;
}

QLabel#subtitle, QLabel#metadata {
    color: #73806d;
    font-size: 12px;
}

QPushButton, QToolButton {
    background: #e9ede2;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 8px 12px;
    color: #40553d;
}

QPushButton:hover, QToolButton:hover {
    background: #dce6d4;
}

QPushButton:pressed, QToolButton:pressed {
    background: #cbdac2;
}

QPushButton:disabled {
    color: #a4ada0;
    background: #eeefe9;
}

QPushButton#primary {
    background: #506e49;
    color: #ffffff;
}

QPushButton#primary:hover {
    background: #42603c;
}

QPushButton#sidebarAction {
    text-align: left;
    background: transparent;
    padding: 7px 10px;
    border: none;
}

QPushButton#sidebarAction:hover {
    background: #d7e2cf;
}

QToolButton#sectionToggle {
    text-align: left;
    background: transparent;
    color: #687962;
    font-weight: 600;
    font-size: 11px;
    padding: 8px 4px;
    border: none;
}

QToolButton#sectionToggle:hover {
    background: #dce5d5;
}

QLineEdit, QComboBox, QTextEdit {
    background: #fffdf7;
    border: 1px solid #d9dfd2;
    border-radius: 7px;
    padding: 8px;
    selection-background-color: #c8d9bf;
    selection-color: #344833;
}

QLineEdit:focus, QTextEdit:focus {
    border-color: #8ca680;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background: #fffdf7;
    selection-background-color: #d5e2cc;
    selection-color: #344833;
    border: 1px solid #d9dfd2;
    padding: 4px;
}

QTextBrowser {
    background: #fdfbf5;
    border: none;
    border-radius: 8px;
    selection-background-color: #d0dfc7;
    selection-color: #344833;
}

QTreeWidget, QListWidget {
    background: transparent;
    border: none;
    outline: none;
    alternate-background-color: #f0f2eb;
}

QTreeWidget::item {
    padding: 6px 3px;
    min-height: 20px;
    border-radius: 5px;
}

QTreeWidget::item:selected,
QListWidget::item:selected {
    background: #cbdcc3;
    color: #30492f;
}

QTreeWidget::item:hover:!selected,
QListWidget::item:hover:!selected {
    background: #dce6d5;
}

QListWidget::item {
    padding: 6px;
    border-radius: 8px;
}

QTabWidget::pane {
    border: none;
    background: transparent;
    top: -1px;
}

QTabBar::tab {
    background: transparent;
    color: #77836f;
    padding: 12px 15px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
}

QTabBar::tab:selected {
    color: #3e6039;
    border-bottom: 2px solid #78956c;
    font-weight: 600;
}

QTabBar::tab:hover {
    color: #3e6039;
    background: #eef0e7;
}

QSplitter::handle {
    background: #dce1d5;
    width: 1px;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 3px;
}

QScrollBar::handle:vertical {
    background: #b9c7b0;
    min-height: 28px;
    border-radius: 3px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 3px;
}

QScrollBar::handle:horizontal {
    background: #b9c7b0;
    min-width: 28px;
    border-radius: 3px;
}

QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}

QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}

QHeaderView::section {
    background: #e9ede3;
    border: none;
    padding: 10px;
    color: #52664c;
    font-weight: 600;
}

QStatusBar {
    background: #eef0e7;
    color: #75816e;
    font-size: 11px;
}

QProgressBar {
    background: #e4e9dd;
    border: none;
    border-radius: 3px;
    min-height: 5px;
    max-height: 5px;
}

QProgressBar::chunk {
    background: #86a078;
    border-radius: 3px;
}

QToolTip {
    background: #fffdf6;
    color: #3c5038;
    border: 1px solid #cbd7c2;
    padding: 7px;
    font-size: 12px;
}
"""


DOCUMENT_CSS = """
body {
    font-family: "Helvetica Neue";
    font-size: 15px;
    font-weight: normal;
    color: #41483d;
}
h1 {
    font-family: Georgia;
    font-size: 25px;
    font-weight: normal;
    color: #36543c;
    margin-top: 20px;
    margin-bottom: 14px;
}
h2 {
    font-family: Georgia;
    font-size: 21px;
    font-weight: normal;
    color: #405d3b;
    margin-top: 24px;
    margin-bottom: 12px;
}
h3 {
    font-family: Georgia;
    font-size: 17px;
    color: #52694a;
    margin-top: 18px;
    margin-bottom: 10px;
}
p {
    margin-top: 8px;
    margin-bottom: 12px;
    line-height: 155%;
}
li {
    margin-bottom: 5px;
}
a {
    color: #57794b;
}
pre {
    background-color: #edf1e6;
    color: #40563b;
    font-family: Menlo;
    font-size: 12px;
    white-space: pre-wrap;
}
code {
    background-color: #edf1e6;
    color: #40563b;
    font-family: Menlo;
    font-size: 12px;
}
blockquote {
    color: #718168;
    margin-left: 22px;
    font-style: italic;
}
table {
    border-collapse: collapse;
}
td, th {
    padding: 8px;
    border: 1px solid #d9dfd2;
}
th {
    background-color: #e6ecdf;
}
hr {
    color: #d9dfd2;
}
"""


class CollapsibleSection(QWidget):
    def __init__(self, title, key, expanded=True):
        super().__init__()

        self.settings = QSettings(
            "Cottage Tools", "LoRALoom"
        )

        self.key = "sidebar/" + key

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)

        self.toggle = QToolButton()
        self.toggle.setObjectName("sectionToggle")
        self.toggle.setText(title.upper())
        self.toggle.setCheckable(True)

        self.toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )

        self.toggle.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed
        )

        self.toggle.setToolTip(
            f"Expand or collapse {title.lower()} "
            "to give the library more room."
        )

        outer.addWidget(self.toggle)

        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 0, 0, 5)
        self.body.setSpacing(4)

        outer.addWidget(self.content)

        state = self.settings.value(
            self.key, expanded, type=bool
        )

        self.toggle.toggled.connect(self.set_expanded)
        self.toggle.setChecked(state)
        self.set_expanded(state)

    def set_expanded(self, expanded):
        self.content.setVisible(expanded)

        self.toggle.setArrowType(
            Qt.ArrowType.DownArrow
            if expanded
            else Qt.ArrowType.RightArrow
        )

        self.settings.setValue(self.key, expanded)


class ReadingBrowser(QTextBrowser):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setOpenExternalLinks(True)
        self.setFont(QFont("Helvetica Neue", 14))
        self.document().setDocumentMargin(24)
        self._wide_reading = False
        self.document().setDefaultStyleSheet(DOCUMENT_CSS)

    # READING WIDTH V3

    def set_reading_mode(self, wide):
        self._wide_reading = bool(wide)
        self.update_reading_width()

    def update_reading_width(self):
        width = self.width()

        margin = (
            16 if self._wide_reading
            else max(16, (width - 880) // 2)
        )

        if self.contentsMargins().left() != margin:
            self.setContentsMargins(
                margin, 0, margin, 0
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_reading_width()

    def setMarkdown(self, markdown):
        super().setMarkdown(markdown)

        html = self.document().toHtml()

        # Remove generated font declarations so the
        # reading stylesheet controls the typography.
        html = re.sub(
            r"font-family\s*:[^;\"<>]+;?",
            "",
            html
        )

        html = re.sub(
            r"font-size\s*:[^;\"<>]+;?",
            "",
            html
        )

        html = html.replace(
            "</head>",
            "<style>" + DOCUMENT_CSS + "</style></head>",
            1
        )

        super().setHtml(html)

    def set_document(self, html):
        super().setHtml(
            "<html><head><style>"
            + DOCUMENT_CSS
            + "</style></head><body>"
            + html
            + "</body></html>"
        )


def creator_html(raw, fallback):
    if not raw:
        return "".join(
            "<p>" + escape(part) + "</p>"
            for part in (fallback or "Not provided.").split("\n\n")
        )

    soup = BeautifulSoup(raw, "html.parser")

    for tag in soup.find_all([
        "script", "style", "iframe", "object",
        "embed", "img", "video", "audio",
        "form", "link", "meta"
    ]):
        tag.decompose()

    allowed = {
        "p", "br", "div", "span",
        "h1", "h2", "h3", "h4", "h5", "h6",
        "strong", "b", "em", "i", "u", "s",
        "ul", "ol", "li", "blockquote",
        "pre", "code", "hr", "a",
        "table", "thead", "tbody", "tr", "td", "th"
    }

    for tag in list(soup.find_all(True)):
        if tag.name not in allowed:
            tag.unwrap()
            continue

        attrs = {}

        if tag.name == "a":
            href = str(tag.get("href", ""))

            if href.startswith(("https://", "http://")):
                attrs["href"] = href

        if tag.name in ("td", "th"):
            for key in ("colspan", "rowspan"):
                if str(tag.get(key, "")).isdigit():
                    attrs[key] = tag[key]

        tag.attrs = attrs

    return str(soup)


def render_model(window, entry):
    def e(value):
        return escape(str(value or ""))

    description = creator_html(
        entry.get("description_html"),
        entry.get("description")
    )

    version = creator_html(
        entry.get("version_description_html"),
        entry.get("version_description")
        or "No separate version description."
    )

    triggers = ", ".join(entry.get("trigger_words", []))
    tags = ", ".join(entry.get("tags", []))

    window.overview.set_document(
        "<h2>About this model</h2>"
        "<p><b>Creator</b> &nbsp; "
        + e(entry.get("author") or "Unknown")
        + "</p><p><b>Base architecture</b> &nbsp; "
        + e(entry.get("base_model"))
        + "</p><h3>Trigger words</h3>"
        + "<p><code>"
        + e(triggers or "Not documented.")
        + "</code></p><h3>Tags</h3><p>"
        + e(tags or "None provided.")
        + "</p><p><a href='"
        + e(entry.get("url"))
        + "'>Original model listing</a></p>"
        + "<hr><h2>Creator description</h2>"
        + description
        + "<h2>Version notes</h2>"
        + version
    )

    window.instructions.set_document(
        "<h1>Creator instructions</h1>"
        + description
        + "<hr><h2>Version-specific instructions</h2>"
        + version
    )


# MODELMOTH GLOBAL LIGHT THEME

BOTANICAL_COLORS = {
    "window": "#f8f6ef",
    "surface": "#fffdf7",
    "reading": "#fdfbf5",
    "alternate": "#edf1e7",
    "sidebar": "#e9ede3",
    "text": "#39483a",
    "muted": "#73806d",
    "border": "#d6ddce",
    "button": "#e9ede2",
    "selection": "#cbdcc3",
    "selected_text": "#30492f",
    "accent": "#506e49",
    "disabled": "#a4ada0",
}


def botanical_palette():
    from PySide6.QtGui import QPalette, QColor

    c = BOTANICAL_COLORS
    palette = QPalette()
    role = QPalette.ColorRole

    colors = {
        "Window": c["window"],
        "WindowText": c["text"],
        "Base": c["surface"],
        "AlternateBase": c["alternate"],
        "Text": c["text"],
        "Button": c["button"],
        "ButtonText": c["text"],
        "BrightText": "#ffffff",
        "Light": "#ffffff",
        "Midlight": "#edf1e7",
        "Mid": "#cbd7c2",
        "Dark": "#a5b59b",
        "Shadow": "#879780",
        "Highlight": c["selection"],
        "HighlightedText": c["selected_text"],
        "Link": "#57794b",
        "LinkVisited": "#78856e",
        "ToolTipBase": c["surface"],
        "ToolTipText": c["text"],
        "PlaceholderText": "#899784",
        "Accent": c["accent"],
    }

    for group in (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    ):
        for name, color in colors.items():
            enum = getattr(role, name, None)

            if enum is not None:
                palette.setColor(
                    group, enum, QColor(color)
                )

    disabled = QPalette.ColorGroup.Disabled

    for name in (
        "Text", "WindowText", "ButtonText",
        "PlaceholderText", "HighlightedText",
    ):
        enum = getattr(role, name, None)

        if enum is not None:
            palette.setColor(
                disabled, enum, QColor(c["disabled"])
            )

    palette.setColor(
        disabled, role.Base, QColor("#f0f1eb")
    )
    palette.setColor(
        disabled, role.Button, QColor("#eeefe9")
    )

    return palette


GLOBAL_SURFACES = """
QTableView, QTreeView, QListView {
    background-color: #fffdf7;
    alternate-background-color: #edf1e7;
    color: #39483a;
    selection-background-color: #cbdcc3;
    selection-color: #30492f;
    gridline-color: #d6ddce;
}

QTableView::item:selected,
QTreeView::item:selected,
QListView::item:selected {
    background-color: #cbdcc3;
    color: #30492f;
}

QTreeWidget, QListWidget {
    background-color: transparent;
}

QHeaderView {
    background-color: #e9ede3;
    color: #52664c;
}

QHeaderView::section {
    background-color: #e9ede3;
    color: #52664c;
    border: none;
    border-bottom: 1px solid #d6ddce;
    padding: 8px;
}

QTableCornerButton::section {
    background-color: #e9ede3;
    border: none;
}

QMenu {
    background-color: #fffdf7;
    color: #39483a;
    border: 1px solid #d6ddce;
    padding: 5px;
}

QMenu::item {
    padding: 7px 24px;
    background-color: transparent;
}

QMenu::item:selected {
    background-color: #cbdcc3;
    color: #30492f;
}

QMenu::item:disabled {
    color: #a4ada0;
}

QMenu::separator {
    height: 1px;
    background-color: #d6ddce;
    margin: 4px 8px;
}

QFileDialog, QMessageBox, QInputDialog {
    background-color: #f8f6ef;
    color: #39483a;
}

QFileDialog QTreeView,
QFileDialog QListView,
QFileDialog QTableView {
    background-color: #fffdf7;
    alternate-background-color: #edf1e7;
    color: #39483a;
    border: 1px solid #d6ddce;
}

QFileDialog QSplitter {
    background-color: #f8f6ef;
}

QScrollArea {
    background-color: #f8f6ef;
    border: none;
}

QAbstractSpinBox, QPlainTextEdit,
QDateEdit, QTimeEdit {
    background-color: #fffdf7;
    color: #39483a;
    border: 1px solid #d6ddce;
    border-radius: 6px;
    padding: 6px;
    selection-background-color: #cbdcc3;
    selection-color: #30492f;
}

QGroupBox {
    color: #39483a;
    border: 1px solid #d6ddce;
    border-radius: 7px;
    margin-top: 12px;
    padding-top: 10px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}
"""


def install_botanical_theme(app):
    from PySide6.QtCore import Qt

    # Qt versions supporting an explicit color scheme
    # should never inherit the OS dark appearance.
    hints = app.styleHints()
    setter = getattr(hints, "setColorScheme", None)
    schemes = getattr(Qt, "ColorScheme", None)

    if setter is not None and schemes is not None:
        setter(schemes.Light)

    # Keep file dialogs inside our controlled Qt theme.
    attribute = getattr(
        Qt.ApplicationAttribute,
        "AA_DontUseNativeDialogs",
        None,
    )

    if attribute is not None:
        app.setAttribute(attribute, True)

    app.setPalette(botanical_palette())


STYLE += GLOBAL_SURFACES
