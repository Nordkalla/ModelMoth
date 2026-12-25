"""Native editor for content-addressed model identities."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QComboBox, QLineEdit, QTextEdit,
    QPushButton, QFileDialog, QMessageBox,
)

import classifier
import model_identity
import model_types
import model_families


class IdentityWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = Path(path)

    def run(self):
        try:
            digest = model_identity.file_hash(self.path)
            automatic = classifier.classify(self.path)
            manual = model_identity.get(digest)

            self.loaded.emit({
                "digest": digest,
                "automatic": automatic,
                "manual": manual or {},
            })
        except Exception as exc:
            self.failed.emit(str(exc))


class IdentityEditor(QDialog):

    def __init__(self, parent=None, filename=None):
        super().__init__(parent)

        self.setWindowTitle("ModelMoth · Model Identity")
        self.resize(740, 680)

        self.digest = None
        self.filename = None
        self.worker = None
        self.automatic = {}
        self.manual = {}

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        heading = QLabel("Model identity")
        heading.setStyleSheet(
            "font-size: 24px; font-weight: 600;"
        )
        layout.addWidget(heading)

        description = QLabel(
            "Assign a model identity without changing "
            "its weights or original provider metadata."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        picker = QHBoxLayout()

        self.file_label = QLabel("No model selected")
        self.file_label.setWordWrap(True)
        picker.addWidget(self.file_label, 1)

        self.choose_button = QPushButton("Choose model…")
        self.choose_button.clicked.connect(self.choose)
        picker.addWidget(self.choose_button)

        layout.addLayout(picker)

        self.evidence = QLabel(
            "Select a model to inspect its automatic identity."
        )
        self.evidence.setWordWrap(True)
        self.evidence.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.evidence.setStyleSheet(
            "background: #e8eee3; color: #304b39;"
            "padding: 14px; border-radius: 8px;"
        )
        layout.addWidget(self.evidence)

        form = QFormLayout()
        form.setSpacing(10)

        self.kind = QComboBox()
        self.kind.addItem("Automatic", "")
        for key, spec in sorted(
            model_types.MODEL_TYPES.items(),
            key=lambda item: item[1]["label"]
        ):
            self.kind.addItem(spec["label"], key)

        self.kind.setCurrentIndex(0)

        self.architecture = QComboBox()
        self.architecture.setEditable(True)

        self.family = QComboBox()
        self.family.setEditable(True)

        self.variant = QLineEdit()
        self.parent_family = QLineEdit()
        self.category = QLineEdit()
        self.loader = QLineEdit()
        self.notes = QTextEdit()
        self.notes.setMaximumHeight(110)

        self.taxonomy = model_families.known_families()

        self.architecture.addItems(
            [""] + sorted(self.taxonomy)
        )

        self.architecture.currentTextChanged.connect(
            self.update_families
        )

        self.variant.setPlaceholderText(
            "Optional, e.g. distilled or base"
        )
        self.category.setPlaceholderText(
            "Optional ComfyUI category"
        )
        self.loader.setPlaceholderText(
            "Optional loader node"
        )
        self.notes.setPlaceholderText(
            "Training source, evidence or personal notes"
        )

        for label, widget in (
            ("Model type", self.kind),
            ("Architecture", self.architecture),
            ("Family", self.family),
            ("Variant", self.variant),
            ("Parent family", self.parent_family),
            ("Category", self.category),
            ("Loader", self.loader),
            ("Notes", self.notes),
        ):
            form.addRow(label, widget)

        layout.addLayout(form)

        self.status = QLabel(
            "Assignments are saved by SHA-256. "
            "No model files will be moved."
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        layout.addStretch()

        buttons = QHBoxLayout()

        self.reset_button = QPushButton(
            "Reset to automatic"
        )
        self.reset_button.clicked.connect(self.reset)
        self.reset_button.setEnabled(False)
        buttons.addWidget(self.reset_button)

        buttons.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)

        self.save_button = QPushButton("Save assignment")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save)
        self.save_button.setStyleSheet(
            "background: #456b4d; color: white;"
            "padding: 9px 18px; border-radius: 6px;"
        )
        buttons.addWidget(self.save_button)

        layout.addLayout(buttons)

        self.setStyleSheet("""
            QDialog {
                background: #f5f3ea;
                color: #304b39;
            }
            QLabel {
                color: #304b39;
            }
            QLineEdit, QComboBox, QTextEdit {
                background: #fffef8;
                color: #304b39;
                border: 1px solid #b9c8b1;
                border-radius: 5px;
                padding: 6px;
            }
            QComboBox QAbstractItemView {
                background: #fffef8;
                color: #304b39;
                selection-background-color: #c5d9bc;
                selection-color: #24432e;
            }
        """)

        if filename:
            self.load_file(filename)

    def update_families(self, architecture):
        previous = self.family.currentText()

        self.family.blockSignals(True)
        self.family.clear()
        self.family.addItems(
            [""] + self.taxonomy.get(architecture, [])
        )
        self.family.setCurrentText(previous)
        self.family.blockSignals(False)

    def choose(self):
        try:
            start = Path.home()

            if self.filename:
                start = self.filename.parent
            else:
                for candidate in (
                    Path.home() / "ComfyUI-Shared/models",
                    Path.home() / "Documents/ComfyUI/models",
                ):
                    if candidate.is_dir():
                        start = candidate
                        break

            dialog = QFileDialog(self)
            dialog.setWindowTitle("Select model")
            dialog.setOption(
                QFileDialog.Option.DontUseNativeDialog,
                True
            )
            dialog.setDirectory(str(start))
            dialog.setFileMode(
                QFileDialog.FileMode.ExistingFile
            )
            dialog.setAcceptMode(
                QFileDialog.AcceptMode.AcceptOpen
            )
            dialog.setNameFilters([
                "Model files (*.safetensors *.sft *.gguf "
                "*.ckpt *.pt *.pth *.bin *.onnx)",
                "All files (*)",
            ])
            dialog.resize(900, 600)

            # MODELMOTH PICKER PALETTE
            from PySide6.QtGui import QPalette, QColor
            from PySide6.QtWidgets import QAbstractItemView

            palette = dialog.palette()

            for role, color in (
                (QPalette.ColorRole.Window, "#f5f3ea"),
                (QPalette.ColorRole.WindowText, "#304b39"),
                (QPalette.ColorRole.Base, "#faf9f2"),
                (QPalette.ColorRole.AlternateBase, "#edf1e7"),
                (QPalette.ColorRole.Text, "#304b39"),
                (QPalette.ColorRole.Button, "#e3eadc"),
                (QPalette.ColorRole.ButtonText, "#304b39"),
                (QPalette.ColorRole.Highlight, "#c5d9bc"),
                (QPalette.ColorRole.HighlightedText, "#24432e"),
            ):
                palette.setColor(role, QColor(color))

            dialog.setPalette(palette)

            dialog.setStyleSheet("""
                QFileDialog {
                    background: #f5f3ea;
                    color: #304b39;
                }
                QTreeView, QListView, QTableView {
                    background-color: #faf9f2;
                    alternate-background-color: #edf1e7;
                    color: #304b39;
                    border: 1px solid #c4d0bd;
                    selection-background-color: #c5d9bc;
                    selection-color: #24432e;
                }
                QTreeView::item, QListView::item {
                    min-height: 26px;
                    color: #304b39;
                }
                QTreeView::item:selected,
                QListView::item:selected {
                    background: #c5d9bc;
                    color: #24432e;
                }
                QHeaderView {
                    background: #dfe8d8;
                }
                QHeaderView::section {
                    background: #dfe8d8;
                    color: #304b39;
                    padding: 7px;
                    border: none;
                    border-bottom: 1px solid #c4d0bd;
                }
                QSplitter {
                    background: #f5f3ea;
                }
            """)

            for view in dialog.findChildren(QAbstractItemView):
                view.setPalette(palette)
                view.viewport().setPalette(palette)
                view.viewport().setAutoFillBackground(True)


            if dialog.exec():
                selected = dialog.selectedFiles()

                if selected:
                    self.load_file(selected[0])

        except Exception as exc:
            import traceback
            traceback.print_exc()

            QMessageBox.warning(
                self,
                "Unable to select model",
                str(exc)
            )

    def load_file(self, filename):
        self.filename = Path(filename).resolve()
        self.digest = None

        self.file_label.setText(str(self.filename))
        self.evidence.setText(
            "Inspecting model and calculating SHA-256…"
        )

        self.choose_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.reset_button.setEnabled(False)

        self.worker = IdentityWorker(self.filename, self)
        self.worker.loaded.connect(self.populate)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(
            lambda: self.choose_button.setEnabled(True)
        )
        self.worker.start()

    def populate(self, result):
        self.digest = result["digest"]
        self.automatic = result["automatic"]
        self.manual = result["manual"]

        automatic = self.automatic

        self.evidence.setText(
            "Automatic detection: "
            + str(automatic.get("kind") or "Unknown")
            + " · "
            + str(automatic.get("family") or "Unknown")
            + "\nConfidence: "
            + str(automatic.get("confidence", "Unknown"))
            + "\n"
            + str(automatic.get("reason", ""))
        )

        # MODELMOTH AUTOMATIC SUGGESTIONS
        detected_kind = automatic.get("kind") or ""
        detected_family = automatic.get("family") or ""

        taxonomy = model_families.classify(detected_family)

        spec = model_types.MODEL_TYPES.get(
            detected_kind, {}
        )

        detected_architecture = (
            automatic.get("architecture")
            or taxonomy.architecture
            or ""
        )

        suggestions = (
            (
                self.architecture.lineEdit(),
                detected_architecture
            ),
            (
                self.family.lineEdit(),
                taxonomy.family or detected_family
            ),
            (
                self.parent_family,
                taxonomy.parent
            ),
            (
                self.variant,
                automatic.get("variant")
            ),
            (
                self.category,
                spec.get("category")
            ),
            (
                self.loader,
                spec.get("loader")
            ),
        )

        for widget, value in suggestions:
            value = str(value or "").strip()

            if value and value.lower() != "unknown":
                widget.setPlaceholderText(
                    "Automatic: " + value
                )
            else:
                widget.setPlaceholderText(
                    "Not automatically determined"
                )

        self.kind.setItemText(
            0,
            "Automatic"
            + (
                " (" + spec.get("label", detected_kind) + ")"
                if detected_kind else ""
            )
        )

        identity = self.manual

        index = self.kind.findData(
            identity.get("kind", "")
        )
        self.kind.setCurrentIndex(max(index, 0))

        self.architecture.setCurrentText(
            identity.get("architecture", "")
        )
        self.family.setCurrentText(
            identity.get("family", "")
        )

        for field, widget in (
            ("variant", self.variant),
            ("parent", self.parent_family),
            ("category", self.category),
            ("loader", self.loader),
        ):
            widget.setText(identity.get(field, ""))

        self.notes.setPlainText(identity.get("notes", ""))

        self.status.setText(
            ("Manual assignment exists" if identity
             else "Automatic identity")
            + " · SHA-256: "
            + self.digest[:16] + "…"
        )

        self.save_button.setEnabled(True)
        self.reset_button.setEnabled(bool(identity))

    def failed(self, message):
        self.evidence.setText("Inspection failed: " + message)

    def save(self):
        if not self.digest:
            return

        identity = {
            "kind": self.kind.currentData(),
            "architecture": self.architecture.currentText(),
            "family": self.family.currentText(),
            "variant": self.variant.text(),
            "parent": self.parent_family.text(),
            "category": self.category.text(),
            "loader": self.loader.text(),
            "notes": self.notes.toPlainText(),
        }

        try:
            self.manual = model_identity.save(
                self.digest, identity
            )
        except Exception as exc:
            QMessageBox.warning(
                self, "Assignment not saved", str(exc)
            )
            return

        self.reset_button.setEnabled(True)
        self.status.setText(
            "Manual identity saved. Model file unchanged."
        )

    def reset(self):
        if not self.digest:
            return

        answer = QMessageBox.question(
            self,
            "Reset identity",
            "Remove this manual assignment?"
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        model_identity.reset(self.digest)

        self.populate({
            "digest": self.digest,
            "automatic": self.automatic,
            "manual": {},
        })

        self.status.setText("Automatic identity restored.")

    def done(self, result):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "Inspection running",
                "Please wait for model inspection to finish."
            )
            return
        super().done(result)
