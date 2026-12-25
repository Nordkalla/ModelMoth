
"""Native compatibility dashboard for ModelMoth."""

from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QWidget, QScrollArea, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QMessageBox,
)

import model_compatibility as mc
import model_sources
from workflow_recipes import recipe


COLORS = {
    "green": "#507b47",
    "yellow": "#ad8735",
    "red": "#b65c53",
    "grey": "#92998b",
}

BACKGROUNDS = {
    "green": "#e7eedf",
    "yellow": "#f7eed6",
    "red": "#f4e4df",
    "grey": "#ecece5",
}

ASSETS = (
    Path(__file__).resolve().parent
    / "assets" / "compatibility"
)


class CompatibilityDashboard(QScrollArea):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }

            QWidget#compatibilityContent {
                background: #faf9f1;
            }

            QFrame[card="true"] {
                background: #fffef8;
                border: 1px solid #dce1d4;
                border-radius: 12px;
            }

            QPushButton {
                background: #e5ecdd;
                color: #41633c;
                border: 1px solid #d4dfca;
                border-radius: 7px;
                padding: 9px 14px;
                font-weight: 600;
                min-height: 18px;
            }

            QPushButton:hover {
                background: #d3e2c8;
                border-color: #a9bf9b;
            }

            QPushButton:pressed {
                background: #c4d7b8;
            }

            QPushButton[primary="true"] {
                background: #456b40;
                color: white;
                border: 1px solid #456b40;
            }

            QPushButton[primary="true"]:hover {
                background: #365b32;
            }

            QPushButton[quiet="true"] {
                background: transparent;
                border: none;
                text-align: left;
                padding: 5px;
            }

            QPushButton[quiet="true"]:hover {
                background: #edf1e6;
            }
        """)

    def reset(self):
        old = self.takeWidget()

        if old:
            old.deleteLater()

        self.content = QWidget()
        self.content.setObjectName("compatibilityContent")

        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(24, 20, 24, 24)
        self.body.setSpacing(15)

        self.setWidget(self.content)

    def label(self, text, size=13,
              color="#344638", bold=False):

        widget = QLabel(str(text))
        widget.setTextFormat(Qt.TextFormat.PlainText)
        widget.setWordWrap(True)

        widget.setStyleSheet(
            f"font-size:{size}px;"
            f"color:{color};"
            f"font-weight:{600 if bold else 400};"
            "background:transparent;"
            "border:none;"
        )

        return widget

    def heading(self, text):
        return self.label(text, 19, "#31583e", True)

    def card(self, background=None):
        frame = QFrame()
        frame.setProperty("card", True)

        if background:
            frame.setStyleSheet(
                "QFrame[card='true'] {"
                f"background:{background};"
                "border:1px solid #d5dbce;"
                "border-radius:12px;"
                "}"
            )

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        return frame, layout

    def button(self, text, callback, primary=False):
        button = QPushButton(text)

        if primary:
            button.setProperty("primary", True)

        button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )

        button.clicked.connect(
            lambda checked=False: callback()
        )

        return button

    def separator(self):
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(
            "background:#e1e5d9;border:none;"
        )
        return line

    def icon(self, color, size=22):
        label = QLabel()
        label.setFixedSize(size, size)
        label.setStyleSheet(
            "background:transparent;border:none;"
        )

        pixmap = QPixmap(
            str(ASSETS / f"{color}.png")
        )

        if not pixmap.isNull():
            label.setPixmap(pixmap.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        else:
            label.setText({
                "green": "✓",
                "yellow": "!",
                "red": "×",
                "grey": "?",
            }[color])

            label.setStyleSheet(
                f"color:{COLORS[color]};"
                "font-size:20px;"
                "background:transparent;"
                "border:none;"
            )

        return label

    def status_row(self, title, subtitle,
                   color, detail="", action=None,
                   prominent=False):

        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(12)

        row.addWidget(
            self.icon(color, 30 if prominent else 22)
        )

        labels = QVBoxLayout()
        labels.setSpacing(3)

        labels.addWidget(self.label(
            title,
            19 if prominent else 14,
            COLORS[color] if prominent else "#344638",
            True,
        ))

        labels.addWidget(self.label(
            subtitle, 12, COLORS[color]
        ))

        if detail:
            labels.addWidget(self.label(
                detail, 11, "#798473"
            ))

        row.addLayout(labels, 1)

        if action:
            row.addWidget(
                self.button(action[0], action[1])
            )

        return widget

    def open_setup(self, architecture, target, include_base):
        try:
            from download_workshop import open_setup

            open_setup(
                architecture, target, include_base, self
            )
        except Exception as exc:
            QMessageBox.warning(
                self, "Download planner", str(exc)
            )

    def open_download(self, url):
        try:
            from download_workshop import open_workshop

            open_workshop(url, self)
        except Exception as exc:
            QMessageBox.warning(
                self, "Download Workshop", str(exc)
            )

    def specific_repo(self, url):
        parsed = urlparse(url)
        parts = parsed.path.strip("/").split("/")

        return (
            parsed.hostname == "huggingface.co"
            and len(parts) >= 2
            and parts[0] != "models"
        )

    def source_rows(self, layout, sources):
        for index, source in enumerate(sources):
            if index:
                layout.addWidget(self.separator())

            url = source["url"]

            row = QHBoxLayout()
            row.setSpacing(10)

            labels = QVBoxLayout()
            labels.setSpacing(3)

            labels.addWidget(self.label(
                source["label"], 14, bold=True
            ))

            if source.get("note"):
                labels.addWidget(self.label(
                    source["note"], 12, "#75816f"
                ))

            if source.get("category"):
                labels.addWidget(self.label(
                    "Destination: " + source["category"],
                    11, "#75816f"
                ))

            row.addLayout(labels, 1)

            if self.specific_repo(url):
                row.addWidget(self.button(
                    "Get command",
                    lambda u=url: self.open_download(u)
                ))

            row.addWidget(self.button(
                "Open source",
                lambda u=url:
                    QDesktopServices.openUrl(QUrl(u))
            ))

            layout.addLayout(row)

    def collapsible(self, title, rows, expanded=False):
        frame, layout = self.card()

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 4, 0, 0)
        body.setSpacing(5)

        for row in rows:
            body.addWidget(row)

        toggle = QPushButton()
        toggle.setProperty("quiet", True)
        toggle.setCheckable(True)
        toggle.setChecked(expanded)

        def update(checked):
            toggle.setText(
                ("▾  " if checked else "▸  ") + title
            )
            content.setVisible(checked)

        toggle.toggled.connect(update)

        layout.addWidget(toggle)
        layout.addWidget(content)

        update(expanded)

        return frame

    def set_entry(self, entry, entries):
        self.reset()

        family = mc.classify_entry(entry)
        target = mc.variant(entry)
        source = mc.effective_kind(entry)

        is_adapter = source in mc.ADAPTER_TYPES
        is_base = source in mc.BASE_TYPES

        rows = mc.visual_candidates(entry, entries)

        exact = any(r[0] == "green" for r in rows)
        possible = any(
            r[0] in {"yellow", "grey"} for r in rows
        )

        plan = recipe(family.architecture, target)

        self.body.addWidget(self.heading(
            "Model compatibility"
        ))

        if is_adapter:
            if exact:
                color = "green"
                title = "Matching base model installed"
                message = (
                    "Declared training target matches. "
                    "Runtime compatibility is not verified."
                )
            elif possible:
                color = "yellow"
                title = "Base model compatibility uncertain"
                message = (
                    "An exact training target match "
                    "has not been established."
                )
            else:
                color = "red"
                title = "No matching base model installed"
                message = (
                    "Required target: "
                    + family.architecture + " / " + target
                )

        elif is_base:
            present = mc.installed(entry)
            color = "green" if present else "grey"
            title = (
                "Base model installed"
                if present else "Base model not installed"
            )
            message = "Review the workflow components below."

        else:
            color = "grey"
            title = "Model component"
            message = "Compatibility depends on the workflow."

        banner, top = self.card(BACKGROUNDS[color])

        top.addWidget(self.status_row(
            title, message, color, prominent=True
        ))

        # Download actions above every technical section.
        if plan and (is_adapter or is_base):
            actions = QHBoxLayout()
            actions.setSpacing(10)

            if plan["base"]:
                actions.addWidget(self.button(
                    "Complete model setup",
                    lambda: self.open_setup(
                        family.architecture, target, True
                    ),
                    primary=True,
                ))

            if plan["dependencies"]:
                actions.addWidget(self.button(
                    "Download all required dependencies",
                    lambda: self.open_setup(
                        family.architecture, target, False
                    ),
                    primary=not bool(plan["base"]),
                ))

            actions.addStretch(1)
            top.addLayout(actions)

        elif is_adapter or is_base:
            top.addWidget(self.label(
                "No complete workflow recipe registered. "
                "Individual model sources are available below.",
                12, "#75816f"
            ))

        self.body.addWidget(banner)

        # Architecture summary.
        summary = QHBoxLayout()
        summary.setSpacing(12)

        for label, value in (
            ("ARCHITECTURE", family.architecture),
            ("TRAINING TARGET", target),
        ):
            frame, body = self.card()

            body.addWidget(self.label(
                label, 11, "#798473", True
            ))

            body.addWidget(self.label(
                value, 19, "#31583e", True
            ))

            summary.addWidget(frame, 1)

        self.body.addLayout(summary)

        # Workflow requirements.
        if is_adapter or is_base:
            self.body.addWidget(self.heading(
                "Workflow components"
            ))

            frame, body = self.card()
            requirements = mc.dependencies(entry)

            if plan and plan.get("bundled"):
                body.addWidget(self.label(
                    "Separate components may not be needed "
                    "when using a bundled checkpoint.",
                    12, "#75816f"
                ))

            if requirements:
                for index, requirement in enumerate(requirements):
                    if index:
                        body.addWidget(self.separator())

                    name = requirement["name"]
                    files = requirement.get("files") or []
                    status = requirement.get(
                        "status", "Not verified"
                    )

                    state = requirement.get(
                        "color",
                        "yellow" if files else "red"
                    )
                    action = None

                    for candidate in model_sources.component_sources(name):
                        url = candidate["url"]

                        if self.specific_repo(url):
                            action = (
                                "Get command",
                                lambda u=url:
                                    self.open_download(u)
                            )
                            break

                    body.addWidget(self.status_row(
                        name, status, state,
                        ", ".join(Path(f).name for f in files),
                        action=action,
                    ))

            elif plan and plan["dependencies"]:
                for component in plan["dependencies"]:
                    url = (
                        "https://huggingface.co/"
                        + component["repo"]
                        + "/blob/main/"
                        + component["path"]
                    )

                    body.addWidget(self.status_row(
                        component["label"],
                        "Check installation in download planner",
                        "grey",
                        component["category"],
                        action=(
                            "Get command",
                            lambda u=url:
                                self.open_download(u)
                        )
                    ))

            else:
                body.addWidget(self.label(
                    "No separate component requirements "
                    "registered for this selection.",
                    13, "#75816f"
                ))

            self.body.addWidget(frame)

        # Individual model sources.
        if (is_adapter and not exact) or (
            is_base and not mc.installed(entry)
        ):
            self.body.addWidget(self.heading(
                "Model sources"
            ))

            frame, body = self.card()

            sources = model_sources.base_sources(
                family.architecture, target
            )

            if sources:
                self.source_rows(body, sources)
            else:
                body.addWidget(self.label(
                    "Identify the training target first.",
                    12, "#75816f"
                ))

            self.body.addWidget(frame)

        # Model comparisons, with incompatible rows hidden.
        groups = {
            "green": [],
            "uncertain": [],
            "red": [],
        }

        for color, reason, other in rows:
            widget = self.status_row(
                str(other.get("name", "Model"))
                + " · "
                + str(other.get("version", "")),
                reason, color, mc.variant(other),
            )

            key = (
                color if color in {"green", "red"}
                else "uncertain"
            )

            groups[key].append(widget)

        for key, label, expanded in (
            ("green", "Matching installed models", True),
            ("uncertain", "Uncertain compatibility", True),
            ("red", "Incompatible installed models", False),
        ):
            group = groups[key]

            if group:
                self.body.addWidget(self.collapsible(
                    f"{label} ({len(group)})",
                    group,
                    expanded,
                ))

        self.body.addWidget(self.label(
            "Compatibility uses metadata and local tensor inspection. "
            "Filename matches do not establish runtime compatibility.",
            11, "#798473"
        ))

        self.body.addStretch(1)

        QTimer.singleShot(
            0, lambda: self.verticalScrollBar().setValue(0)
        )
