from pathlib import Path
from io import BytesIO
import json
import re
import textwrap

from PIL import Image, ImageDraw, ImageFont, ImageOps
import qrcode

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import (
    QApplication, QDialog, QWidget, QLabel,
    QPushButton, QVBoxLayout, QHBoxLayout,
    QComboBox, QCheckBox, QLineEdit, QTextEdit,
    QScrollArea, QFileDialog, QMessageBox,
    QSplitter, QMenu
)

ROOT = Path(__file__).resolve().parent
EXPORTS = ROOT / "exports" / "cards"
EXPORTS.mkdir(parents=True, exist_ok=True)

THEMES = {
    "Herbarium": {
        "paper": "#F7F4E9",
        "ink": "#304D39",
        "muted": "#74836A",
        "line": "#AAB99B",
        "panel": "#E6EBDD",
        "accent": "#54774D",
    },
    "Pressed flowers": {
        "paper": "#FCF2EE",
        "ink": "#694B52",
        "muted": "#947780",
        "line": "#CDB0B6",
        "panel": "#F1E0E2",
        "accent": "#A07180",
    },
    "Antique parchment": {
        "paper": "#F0E3C7",
        "ink": "#59452E",
        "muted": "#8A7758",
        "line": "#BCA57D",
        "panel": "#E7D7B7",
        "accent": "#8D7046",
    },
    "Midnight botanical": {
        "paper": "#20372F",
        "ink": "#F2EAD6",
        "muted": "#B0C0A6",
        "line": "#69836D",
        "panel": "#30493C",
        "accent": "#D0C39A",
    },
    "Minimal ivory": {
        "paper": "#FBFAF5",
        "ink": "#353C34",
        "muted": "#81877D",
        "line": "#D1D5CB",
        "panel": "#EFEFE8",
        "accent": "#596957",
    },
}


def font(size, serif=False, bold=False):
    candidates = []

    if serif:
        candidates.extend([
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
            if bold else
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
        ])
    else:
        candidates.extend([
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
            if bold else
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ])

    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)

    return ImageFont.load_default(size=size)


def version_url(entry):
    if entry.get("provider", "civitai") != "civitai":
        return entry.get("source_url") or ""

    return (
        f"https://civitai.com/models/{entry['model_id']}"
        f"?modelVersionId={entry['version_id']}"
    )


def model_summary(entry):
    triggers = entry.get("trigger_words") or []

    if isinstance(triggers, str):
        triggers = [triggers]

    return "\n".join([
        entry.get("name", "Untitled model"),
        f"Version: {entry.get('version', '')}",
        f"Creator: {entry.get('author', 'Unknown')}",
        f"Architecture: {entry.get('base_model', 'Unknown')}",
        f"Trigger words: {', '.join(triggers) or 'Not published'}",
        version_url(entry),
    ])


def gallery_images(entry):
    import gallery

    try:
        data = gallery.read(
            entry["model_id"], entry["version_id"]
        )
    except Exception:
        data = {}

    if isinstance(data, list):
        images = data
    else:
        images = data.get("images", [])

    result = []

    for item in images:
        if not isinstance(item, dict):
            continue

        path = None

        for key in (
            "original", "fullsize", "original_path", "thumbnail"
        ):
            value = item.get(key)

            if isinstance(value, str):
                candidate = Path(value).expanduser()

                if not candidate.is_absolute():
                    candidate = ROOT / candidate

                if candidate.is_file():
                    path = candidate
                    break

        if path:
            result.append({
                **item,
                "_artwork": str(path),
            })

    return result


def wrapped(draw, text, face, width):
    output = []

    for paragraph in str(text or "").splitlines():
        words = paragraph.split()

        if not words:
            output.append("")
            continue

        line = ""

        for word in words:
            candidate = (line + " " + word).strip()

            if line and draw.textlength(
                candidate, font=face
            ) > width:
                output.append(line)
                line = word
            else:
                line = candidate

        output.append(line)

    return output


def fitted_title(draw, text, width):
    for size in range(68, 33, -2):
        face = font(size, serif=True, bold=True)
        lines = wrapped(draw, text, face, width)

        if len(lines) <= 3:
            return face, lines

    face = font(34, serif=True, bold=True)
    return face, wrapped(draw, text, face, width)


def leaf(draw, x, y, color, scale=1):
    def point(a, b):
        return (x + int(a * scale), y + int(b * scale))

    draw.line(
        [point(0, 55), point(28, 0)],
        fill=color, width=max(2, int(3 * scale))
    )

    for a, b, c, d in [
        (-2, 10, 15, 34),
        (15, 2, 35, 21),
        (-10, 27, 9, 47),
        (8, 24, 30, 42),
    ]:
        draw.ellipse(
            [point(a, b), point(c, d)],
            fill=color
        )


def generation_fields(item):
    meta = item.get("meta") or item.get("metadata") or {}

    if not isinstance(meta, dict):
        return []

    weights = []

    for resource in meta.get("resources") or []:
        if (
            isinstance(resource, dict)
            and str(resource.get("type", "")).lower() == "lora"
            and resource.get("weight") is not None
        ):
            weights.append(
                f"{resource.get('name', 'LoRA')}: "
                f"{resource['weight']}"
            )

    return [
        ("Checkpoint", meta.get("Model") or meta.get("model")),
        ("Sampler", meta.get("sampler")),
        ("Scheduler", meta.get("scheduler")
         or meta.get("Schedule type")),
        ("Steps", meta.get("steps")),
        ("CFG", meta.get("cfgScale")),
        ("Guidance", meta.get("Distilled CFG Scale")
         or meta.get("guidance")),
        ("Seed", meta.get("seed")),
        ("LoRA weights", ", ".join(weights)),
    ]


def render_card(
    entry, artwork, theme="Herbarium",
    kind="Model card", title=None, notes="",
    show_qr=True, show_triggers=True,
    show_creator=True
):
    palette = THEMES[theme]
    W = 1200
    M = 80
    inner = W - 2 * M

    paper = palette["paper"]
    ink = palette["ink"]
    muted = palette["muted"]
    line = palette["line"]
    panel = palette["panel"]
    accent = palette["accent"]

    # Measure all text before creating the final canvas.
    # This prevents clipping long titles or instructions.

    scratch = Image.new("RGB", (W, 100))
    measure = ImageDraw.Draw(scratch)

    heading, title_lines = fitted_title(
        measure, title or entry.get("name", "Untitled"), inner
    )

    body_font = font(30)
    label_font = font(23, bold=True)
    small_font = font(23)

    fields = [
        ("Architecture", entry.get("base_model")),
        ("Version", entry.get("version")),
    ]

    if show_creator:
        fields.append(("Creator", entry.get("author")))

    triggers = entry.get("trigger_words") or []

    if isinstance(triggers, str):
        triggers = [triggers]

    if show_triggers and triggers:
        fields.append(("Trigger words", ", ".join(triggers)))

    if kind == "Generation recipe" and artwork:
        fields.extend(generation_fields(artwork[0]))

    if notes.strip():
        fields.append(("Usage notes", notes.strip()))

    fields = [
        (label, str(value))
        for label, value in fields
        if value is not None and str(value).strip()
    ]

    field_lines = [
        (label, wrapped(measure, value, body_font, inner - 48))
        for label, value in fields
    ]

    art_height = 950 if kind != "Showcase card" else 850

    header_height = 155 + len(title_lines) * 82
    fields_height = sum(
        68 + len(lines) * 40
        for _, lines in field_lines
    )

    H = (
        M + header_height + art_height
        + fields_height + 270 + M
    )

    image = Image.new("RGB", (W, H), paper)
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (28, 28, W - 28, H - 28),
        radius=30, outline=line, width=3
    )

    draw.rounded_rectangle(
        (43, 43, W - 43, H - 43),
        radius=22, outline=line, width=1
    )

    y = M

    leaf(draw, M + 8, y, accent, 0.8)

    draw.text(
        (M + 55, y + 5), "ModelMoth",
        font=font(31, serif=True, bold=True), fill=accent
    )

    draw.text(
        (W - M, y + 12),
        kind.upper(),
        font=label_font, fill=muted, anchor="ra"
    )

    y += 78
    draw.line((M, y, W - M, y), fill=line, width=2)
    y += 32

    for title_line in title_lines:
        draw.text(
            (M, y), title_line,
            font=heading, fill=ink
        )
        y += 82

    y += 20

    draw.rounded_rectangle(
        (M, y, W - M, y + art_height),
        radius=18, fill=panel
    )

    def paste_art(item, box):
        x, top, width, height = box

        try:
            with Image.open(item["_artwork"]) as source:
                source = ImageOps.exif_transpose(source)
                source = source.convert("RGB")

                fitted = ImageOps.contain(
                    source,
                    (width, height),
                    Image.Resampling.LANCZOS
                )

                image.paste(
                    fitted,
                    (
                        x + (width - fitted.width) // 2,
                        top + (height - fitted.height) // 2,
                    )
                )
        except Exception:
            draw.text(
                (x + width // 2, top + height // 2),
                "Artwork unavailable",
                font=small_font, fill=muted, anchor="mm"
            )

    if artwork:
        if kind == "Showcase card":
            selected = artwork[:4]

            cols = 2 if len(selected) > 1 else 1
            rows = (len(selected) + cols - 1) // cols

            cell_w = (inner - 48) // cols
            cell_h = (art_height - 48) // rows

            for i, item in enumerate(selected):
                paste_art(item, (
                    M + 24 + (i % cols) * cell_w + 8,
                    y + 24 + (i // cols) * cell_h + 8,
                    cell_w - 16,
                    cell_h - 16
                ))
        else:
            paste_art(
                artwork[0],
                (M + 24, y + 24,
                 inner - 48, art_height - 48)
            )
    else:
        leaf(
            draw, W // 2 - 40,
            y + art_height // 2 - 120,
            accent, 3
        )

        draw.text(
            (W // 2, y + art_height // 2 + 100),
            "A little piece of latent magic",
            font=font(35, serif=True),
            fill=muted, anchor="mm"
        )

    y += art_height + 38

    for label, lines in field_lines:
        draw.text(
            (M + 16, y),
            label.upper(),
            font=label_font, fill=muted
        )

        y += 34

        for value_line in lines:
            draw.text(
                (M + 16, y),
                value_line,
                font=body_font, fill=ink
            )
            y += 40

        y += 34

    draw.line((M, y, W - M, y), fill=line, width=2)
    y += 35

    if show_qr:
        qr = qrcode.QRCode(
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8, border=4
        )

        qr.add_data(version_url(entry))
        qr.make(fit=True)

        qr_image = qr.make_image(
            fill_color=ink,
            back_color=paper
        ).convert("RGB")

        qr_image = qr_image.resize(
            (190, 190), Image.Resampling.NEAREST
        )

        image.paste(qr_image, (W - M - 190, y))

    draw.text(
        (M, y + 10),
        "An illuminated library of latent magic.",
        font=font(28, serif=True),
        fill=accent
    )

    draw.text(
        (M, y + 65),
        f"civitai.com/models/{entry['model_id']}",
        font=small_font, fill=muted
    )

    draw.text(
        (M, y + 105),
        f"Model version {entry['version_id']}",
        font=small_font, fill=muted
    )

    return image


class CardWorkshop(QDialog):
    def __init__(self, entry, parent=None):
        super().__init__(parent)

        self.entry = entry
        self.images = gallery_images(entry)
        self.rendered = None

        self.setWindowTitle("ModelMoth · Card Workshop")
        self.resize(1180, 850)

        root = QVBoxLayout(self)

        title = QLabel("Card Workshop")
        title.setStyleSheet(
            "font-family: Georgia;"
            "font-size: 27px;"
            "color: #34533d;"
        )
        root.addWidget(title)

        subtitle = QLabel(
            "A little collection of collectible latent magic."
        )
        root.addWidget(subtitle)

        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, 1)

        controls = QWidget()
        form = QVBoxLayout(controls)
        controls.setMinimumWidth(280)
        controls.setMaximumWidth(420)

        def add_control(label, widget):
            form.addWidget(QLabel(label))
            form.addWidget(widget)

        self.kind = QComboBox()
        self.kind.addItems([
            "Model card",
            "Generation recipe",
            "Showcase card"
        ])
        add_control("Card format", self.kind)

        self.theme = QComboBox()
        self.theme.addItems(list(THEMES))
        add_control("Visual theme", self.theme)

        self.title_input = QLineEdit(
            entry.get("name", "")
        )
        add_control("Card title", self.title_input)

        self.artwork = QComboBox()

        if self.images:
            for i, item in enumerate(self.images):
                source = item.get("source", "Gallery")
                self.artwork.addItem(
                    f"{i + 1}. {source} illustration"
                )
        else:
            self.artwork.addItem("No cached illustrations")

        add_control("Featured artwork", self.artwork)

        self.notes = QTextEdit()
        self.notes.setPlaceholderText(
            "Optional verified strength, usage notes, "
            "or your own observations..."
        )
        self.notes.setMaximumHeight(150)
        add_control("Usage notes", self.notes)

        self.creator = QCheckBox("Show creator attribution")
        self.creator.setChecked(True)
        self.creator.setEnabled(False)

        self.triggers = QCheckBox("Include trigger words")
        self.triggers.setChecked(True)

        self.qr = QCheckBox("Include Civitai QR code")
        self.qr.setChecked(True)

        form.addWidget(self.creator)
        form.addWidget(self.triggers)
        form.addWidget(self.qr)

        note = QLabel(
            "Showcase cards use up to four cached illustrations, "
            "starting with your selected artwork. "
            "Recipe cards use the selected image's published settings."
        )
        note.setWordWrap(True)
        form.addWidget(note)

        form.addStretch()

        copy = QPushButton("Copy card image")
        copy.clicked.connect(self.copy_card)
        form.addWidget(copy)

        save = QPushButton("Export high-resolution PNG")
        save.clicked.connect(self.save_card)
        form.addWidget(save)

        close = QPushButton("Close workshop")
        close.clicked.connect(self.close)
        form.addWidget(close)

        split.addWidget(controls)

        self.preview = QLabel()
        self.preview.setAlignment(
            Qt.AlignmentFlag.AlignHCenter |
            Qt.AlignmentFlag.AlignTop
        )
        self.preview.setStyleSheet(
            "background: #e9ede2; padding: 18px;"
        )

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.preview)
        self.scroll.setStyleSheet(
            "QScrollArea { border: none; background: #e9ede2; }"
        )

        split.addWidget(self.scroll)
        split.setStretchFactor(1, 1)
        split.setSizes([320, 780])

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.update_preview)

        for control in (self.kind, self.theme, self.artwork):
            control.currentIndexChanged.connect(self.schedule)

        self.title_input.textChanged.connect(self.schedule)
        self.notes.textChanged.connect(self.schedule)
        self.triggers.toggled.connect(self.schedule)
        self.qr.toggled.connect(self.schedule)

        self.schedule()

    def schedule(self, *_):
        self.timer.start()

    def selected_artwork(self):
        if not self.images:
            return []

        index = max(0, self.artwork.currentIndex())

        if self.kind.currentText() == "Showcase card":
            ordered = (
                self.images[index:] + self.images[:index]
            )
            return ordered[:4]

        return [self.images[index]]

    def build_card(self):
        return render_card(
            self.entry,
            self.selected_artwork(),
            theme=self.theme.currentText(),
            kind=self.kind.currentText(),
            title=self.title_input.text(),
            notes=self.notes.toPlainText(),
            show_qr=self.qr.isChecked(),
            show_triggers=self.triggers.isChecked(),
            show_creator=True
        )

    def update_preview(self):
        try:
            self.rendered = self.build_card()

            buffer = BytesIO()
            self.rendered.save(buffer, format="PNG")

            pixmap = QPixmap()
            pixmap.loadFromData(buffer.getvalue(), "PNG")

            width = max(
                200, self.scroll.viewport().width() - 48
            )

            pixmap = pixmap.scaledToWidth(
                min(width, 760),
                Qt.TransformationMode.SmoothTransformation
            )

            self.preview.setPixmap(pixmap)
            self.preview.setMinimumHeight(
                pixmap.height() + 36
            )

        except Exception as exc:
            self.preview.setText(
                f"Could not render card:\n{exc}"
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)

        if hasattr(self, "timer"):
            self.schedule()

    def copy_card(self):
        try:
            image = self.build_card()
            buffer = BytesIO()
            image.save(buffer, format="PNG")

            QApplication.clipboard().setImage(
                QImage.fromData(buffer.getvalue(), "PNG")
            )

            QMessageBox.information(
                self, "Card copied",
                "Your card is ready to paste."
            )
        except Exception as exc:
            QMessageBox.warning(self, "Card error", str(exc))

    def save_card(self):
        name = re.sub(
            r"[^a-zA-Z0-9_-]+", "-",
            self.title_input.text()
        ).strip("-").lower() or "loraloom"

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export model card",
            str(EXPORTS / f"{name}.png"),
            "PNG image (*.png)"
        )

        if not path:
            return

        if not path.lower().endswith(".png"):
            path += ".png"

        try:
            self.build_card().save(path, dpi=(300, 300))
        except Exception as exc:
            QMessageBox.warning(self, "Export error", str(exc))
            return

        QMessageBox.information(
            self, "Card exported", path
        )


def open_workshop(window):
    entry = getattr(window, "current", None)

    if not isinstance(entry, dict):
        QMessageBox.information(
            window, "Card Workshop",
            "Select a model version first."
        )
        return

    dialog = CardWorkshop(entry, window)
    dialog.exec()


def share_menu(window, button):
    entry = getattr(window, "current", None)

    if not isinstance(entry, dict):
        QMessageBox.information(
            window, "Share model",
            "Select a model version first."
        )
        return

    menu = QMenu(button)

    menu.addAction(
        "Copy Civitai version link",
        lambda: QApplication.clipboard().setText(
            version_url(entry)
        )
    )

    menu.addAction(
        "Copy model summary",
        lambda: QApplication.clipboard().setText(
            model_summary(entry)
        )
    )

    menu.addSeparator()

    menu.addAction(
        "Open Card Workshop",
        lambda: open_workshop(window)
    )

    menu.exec(
        button.mapToGlobal(button.rect().bottomLeft())
    )


def install(window):
    # Locate the existing model action row without replacing
    # any of the current ModelMoth interface.

    for button in window.findChildren(QPushButton):
        if "copy model context" not in button.text().lower():
            continue

        parent = button.parentWidget()

        if parent is None:
            continue

        def find_layout(layout):
            if layout is None:
                return None

            for i in range(layout.count()):
                item = layout.itemAt(i)

                if item.widget() is button:
                    return layout

                if item.layout():
                    found = find_layout(item.layout())

                    if found is not None:
                        return found

            return None

        layout = find_layout(parent.layout())

        if layout is None:
            continue

        share = QPushButton("Share model")
        share.setObjectName("shareLoraButton")
        share.setToolTip(
            "Share a model link, copy its summary, "
            "or create a collectible model card."
        )
        share.clicked.connect(
            lambda checked=False: share_menu(window, share)
        )

        workshop = QPushButton("Card Workshop")
        workshop.setToolTip(
            "Design and export collectible model cards."
        )
        workshop.clicked.connect(
            lambda checked=False: open_workshop(window)
        )

        layout.addWidget(share)
        layout.addWidget(workshop)

        print("Card Workshop attached to model actions.")
        return

    print("Could not locate model action row.")
    print("Card Workshop remains available through the CLI.")


if __name__ == "__main__":
    import sys
    import loom

    entries = loom.catalogue()

    if len(sys.argv) > 1:
        entries = [
            entry for entry in entries
            if str(entry["version_id"]) == sys.argv[1]
        ]

    if not entries:
        raise SystemExit("No matching model version.")

    app = QApplication(sys.argv[:1])
    workshop = CardWorkshop(entries[0])
    workshop.exec()
