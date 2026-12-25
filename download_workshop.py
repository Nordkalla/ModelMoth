
"""ModelMoth repository browser and terminal command builder."""

import json
import re
import shlex
import urllib.request
from urllib.parse import quote, unquote, urlparse

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
    QPlainTextEdit, QCheckBox, QComboBox,
    QLineEdit, QFileDialog, QHeaderView,
)

EXTENSIONS = (
    ".safetensors", ".gguf", ".ckpt",
    ".pt", ".pth", ".sft", ".bin",
)


def repository_from_url(url):
    parsed = urlparse(url)

    if parsed.hostname != "huggingface.co":
        raise ValueError("Not a Hugging Face repository.")

    parts = [
        unquote(part)
        for part in parsed.path.strip("/").split("/")
    ]

    if len(parts) < 2 or parts[0] == "models":
        raise ValueError("Select a specific model repository.")

    repo = "/".join(parts[:2])
    revision = "main"
    prefix = ""

    if len(parts) >= 4 and parts[2] in {
        "tree", "blob", "resolve"
    }:
        revision = parts[3]
        prefix = "/".join(parts[4:])

    return repo, revision, prefix


def precision(filename):
    name = filename.lower()

    for pattern, label in (
        (r"fp8|float8|e4m3|e5m2", "FP8"),
        (r"bf16|bfloat16", "BF16"),
        (r"fp16|float16", "FP16"),
        (r"fp32|float32", "FP32"),
        (r"q[2-8]_[a-z0-9_]+", "GGUF quantized"),
        (r"\.gguf$", "GGUF"),
        (r"int8", "INT8"),
        (r"int4|nf4", "4-bit"),
    ):
        if re.search(pattern, name):
            return label

    return "Unspecified"


def component(filename):
    name = filename.lower()

    if "clip_vision" in name or "clip-vit" in name:
        return "Vision encoder"

    if "text_encoder" in name or any(
        token in name for token in (
            "clip_l", "clip_g", "t5xxl", "t5_xxl"
        )
    ):
        return "Text encoder"

    if (
        "/vae/" in "/" + name
        or "vae" in name.rsplit("/", 1)[-1]
        or name.rsplit("/", 1)[-1] == "ae.safetensors"
    ):
        return "VAE"

    if "lora" in name or "lycoris" in name:
        return "Adapter"

    if "diffusion_models/" in name:
        return "Diffusion model"

    if "checkpoints/" in name:
        return "Checkpoint"

    return "Model weights"


class RepositoryWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, repo, revision, prefix, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.revision = revision
        self.prefix = prefix

    def run(self):
        try:
            from huggingface_hub import HfApi

            api = HfApi()

            info = api.model_info(
                self.repo,
                revision=self.revision,
                files_metadata=True,
            )

            rows = []

            for item in info.siblings or []:
                name = item.rfilename

                if not name.lower().endswith(EXTENSIONS):
                    continue

                if self.prefix and not (
                    name == self.prefix
                    or name.startswith(self.prefix + "/")
                ):
                    continue

                rows.append({
                    "name": name,
                    "size": item.size,
                    "precision": precision(name),
                    "component": component(name),
                })

            self.loaded.emit({
                "files": rows,
                "gated": bool(info.gated),
                "revision": info.sha or self.revision,
            })

        except Exception as exc:
            self.failed.emit(str(exc))


class DownloadWorkshop(QDialog):
    def __init__(self, url, parent=None, start_worker=True):
        super().__init__(parent)

        self.repo, self.revision, self.prefix = (
            repository_from_url(url)
        )

        self.gated = False
        self.worker = None
        self.setWindowTitle("ModelMoth · Download Workshop")
        self.resize(1000, 720)

        layout = QVBoxLayout(self)

        title = QLabel("Download Workshop")
        title.setStyleSheet(
            "font-family: Georgia;"
            "font-size: 25px;"
            "color: #31583e;"
            "font-weight: bold;"
        )
        layout.addWidget(title)

        self.repository_label = QLabel(self.repo)
        layout.addWidget(self.repository_label)

        self.status = QLabel(
            "Retrieving repository files..."
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Filter files by name, precision or component..."
        )
        layout.addWidget(self.search)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([
            "Model file", "Precision", "Component", "Size"
        ])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)

        header = self.tree.header()
        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )

        for index in (1, 2, 3):
            header.setSectionResizeMode(
                index, QHeaderView.ResizeMode.ResizeToContents
            )

        layout.addWidget(self.tree, 1)

        self.selection = QLabel("No files selected")
        layout.addWidget(self.selection)

        destination = QHBoxLayout()
        destination.addWidget(QLabel("Download to"))

        self.destination = QLineEdit()
        from pathlib import Path

        self.destination.setText(
            str(Path.home() / "Downloads")
        )

        destination.addWidget(self.destination, 1)

        browse = QPushButton("Browse")
        browse.clicked.connect(self.choose_destination)
        destination.addWidget(browse)

        layout.addLayout(destination)

        self.method = QComboBox()
        self.method.addItems([
            "curl · Public downloads",
            "Hugging Face CLI · Authenticated downloads",
        ])

        layout.addWidget(self.method)

        self.resume = QCheckBox(
            "Resume interrupted curl downloads"
        )
        self.resume.setChecked(True)
        layout.addWidget(self.resume)

        layout.addWidget(QLabel("Terminal command"))

        self.command = QPlainTextEdit()
        self.command.setReadOnly(True)
        self.command.setMaximumHeight(175)
        layout.addWidget(self.command)

        buttons = QHBoxLayout()

        self.copy = QPushButton("Copy terminal command")
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self.copy_command)

        buttons.addWidget(self.copy)
        buttons.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(close)

        layout.addLayout(buttons)

        polish_download_workshop(self)

        self.search.textChanged.connect(self.filter_files)
        self.tree.itemChanged.connect(self.update_command)
        self.destination.textChanged.connect(self.update_command)
        self.method.currentIndexChanged.connect(self.update_command)
        self.resume.toggled.connect(self.update_command)

        if start_worker:
            self.worker = RepositoryWorker(
                self.repo,
                self.revision,
                self.prefix,
                self,
            )

            self.worker.loaded.connect(self.populate)
            self.worker.failed.connect(self.failed)
            self.worker.start()

    def choose_destination(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Download destination",
            self.destination.text(),
        )

        if folder:
            self.destination.setText(folder)

    def populate(self, result):
        self.gated = result["gated"]
        self.revision = result["revision"]

        self.tree.blockSignals(True)
        self.tree.clear()

        for row in result["files"]:
            size = row["size"]

            item = QTreeWidgetItem([
                row["name"],
                row["precision"],
                row["component"],
                (
                    f"{size / 1024**3:.2f} GiB"
                    if size is not None else "Unknown"
                ),
            ])

            item.setData(
                0, Qt.ItemDataRole.UserRole, row
            )

            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )

            item.setCheckState(
                0, Qt.CheckState.Unchecked
            )

            self.tree.addTopLevelItem(item)

        self.tree.blockSignals(False)

        if self.gated:
            self.method.setCurrentIndex(1)

        self.status.setText(
            f"{len(result['files'])} weight files found."
            + (
                " Gated repository: accept the publisher's "
                "terms and authenticate before downloading."
                if self.gated else ""
            )
        )

        self.update_command()

    def failed(self, message):
        self.status.setText(
            "Repository inspection failed: " + message
        )

    def filter_files(self, query):
        query = query.casefold()

        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)

            haystack = " ".join(
                item.text(i) for i in range(4)
            ).casefold()

            item.setHidden(query not in haystack)

    def selected_files(self):
        result = []

        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)

            if item.checkState(0) == Qt.CheckState.Checked:
                result.append(item.data(
                    0, Qt.ItemDataRole.UserRole
                ))

        return result

    def update_command(self, *args):
        self.command.clear()
        self.copy.setText("Copy terminal command")
        self.copy.setEnabled(False)

        files = self.selected_files()
        destination = self.destination.text().strip()

        total = sum(
            row["size"] or 0 for row in files
        )

        unknown = any(
            row["size"] is None for row in files
        )

        self.selection.setText(
            f"{len(files)} selected · "
            f"{total / 1024**3:.2f} GiB"
            + (" + unknown sizes" if unknown else "")
        )

        if not files or not destination:
            self.command.clear()
            self.copy.setEnabled(False)
            return

        q = shlex.quote

        commands = [
            "mkdir -p " + q(destination),
            "cd " + q(destination),
        ]

        use_hf = (
            self.gated
            or self.method.currentIndex() == 1
        )

        if use_hf:
            commands.append(
                "hf download "
                + q(self.repo)
                + " "
                + " ".join(q(row["name"]) for row in files)
                + " --revision " + q(self.revision)
                + " --local-dir ."
            )

        else:
            for row in files:
                name = row["name"]

                # Preserve repository-relative paths to
                # prevent same-name component collisions.
                from pathlib import PurePosixPath

                relative = PurePosixPath(name)

                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                ):
                    self.command.clear()
                    self.copy.setEnabled(False)
                    self.status.setText(
                        "Unsafe repository filename."
                    )
                    return

                parent = str(relative.parent)

                if parent != ".":
                    commands.append(
                        "mkdir -p " + q(parent)
                    )

                url = (
                    "https://huggingface.co/"
                    + self.repo
                    + "/resolve/"
                    + quote(self.revision, safe="")
                    + "/"
                    + quote(name, safe="/")
                )

                flags = (
                    "--location --fail --retry 3 "
                    "--show-error"
                )

                if self.resume.isChecked():
                    flags += " --continue-at -"

                partial = name + ".part"

                commands.append(
                    "(if [ -e " + q(name) + " ]; then "
                    "printf '%s\\n' "
                    + q("Already exists: " + name)
                    + "; else curl " + flags
                    + " --output " + q(partial)
                    + " " + q(url)
                    + " && mv -n "
                    + q(partial) + " " + q(name)
                    + "; fi)"
                )

        self.command.setPlainText(
            " && \\\n".join(commands)
        )

        from PySide6.QtGui import QTextCursor

        self.command.moveCursor(
            QTextCursor.MoveOperation.Start
        )

        self.copy.setEnabled(True)

    def copy_command(self):
        QApplication.clipboard().setText(
            self.command.toPlainText()
        )

        self.copy.setText("Copied!")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.status.setText(
                "Please wait for repository inspection to finish."
            )
            event.ignore()
            return

        super().closeEvent(event)

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.status.setText(
                "Please wait for repository inspection to finish."
            )
            return

        super().reject()


def open_workshop(url, parent=None):
    dialog = DownloadWorkshop(url, parent)
    dialog.exec()


# MODELMOTH MULTI-REPOSITORY WORKSHOP

class SetupWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, components, parent=None):
        super().__init__(parent)
        self.components = components

    def run(self):
        try:
            from huggingface_hub import HfApi
            from workflow_recipes import installed_candidates
            from pathlib import Path
            import intake

            api = HfApi()
            paths, _ = intake.model_paths()

            repositories = {}
            rows = []
            errors = []

            for spec in self.components:
                repo = spec["repo"]

                try:
                    if repo not in repositories:
                        repositories[repo] = api.model_info(
                            repo, files_metadata=True
                        )

                    info = repositories[repo]

                    item = next(
                        (
                            f for f in info.siblings
                            if f.rfilename == spec["path"]
                        ),
                        None
                    )

                    if item is None:
                        errors.append(
                            "File unavailable: "
                            + repo + "/" + spec["path"]
                        )
                        continue

                    size = item.size

                    candidates = installed_candidates(
                        spec, paths
                    )

                    matching = [
                        str(path)
                        for path in candidates
                        if size is not None
                        and path.stat().st_size == size
                    ]

                    rows.append({
                        **spec,
                        "name": spec["path"],
                        "size": size,
                        "precision": precision(spec["path"]),
                        "component": spec["label"],
                        "revision": info.sha or "main",
                        "gated": bool(info.gated),
                        "existing": matching,
                    })

                except Exception as exc:
                    errors.append(
                        spec["label"] + ": " + str(exc)
                    )

            self.loaded.emit({
                "files": rows,
                "errors": errors,
            })

        except Exception as exc:
            self.failed.emit(str(exc))


class CompleteSetupWorkshop(DownloadWorkshop):

    def __init__(self, architecture, variant,
                 include_base, parent=None):

        from workflow_recipes import recipe

        plan = recipe(architecture, variant)

        if plan is None:
            raise ValueError(
                "No verified workflow recipe for this variant."
            )

        if include_base and not plan["base"]:
            raise ValueError(
                "Exact base variant is unknown. "
                "Select the intended base model first."
            )

        components = list(plan["dependencies"])

        if include_base:
            components = plan["base"] + (
                [] if plan["bundled"] else components
            )

        self.setup_components = components
        self.setup_errors = []

        # Reuse the existing workshop interface without
        # starting its single-repository inspection.
        super().__init__(
            "https://huggingface.co/Comfy-Org/Flux-1-Dev",
            parent,
            start_worker=False,
        )

        self.setWindowTitle(
            "ModelMoth · Complete model setup"
        )

        self.repository_label.setText(
            f"{architecture} / {variant} · "
            "Multi-repository download planner"
        )

        self.status.setText(
            f"Resolving {architecture} / {variant}..."
        )

        self.tree.setHeaderLabels([
            "Model file", "Precision", "Component", "Size"
        ])

        self.worker = SetupWorker(components, self)
        self.worker.loaded.connect(self.populate_setup)
        self.worker.failed.connect(self.failed)
        self.worker.start()

    def populate_setup(self, result):
        self.setup_errors = result["errors"]

        self.tree.blockSignals(True)
        self.tree.clear()

        for row in result["files"]:
            size = row["size"]

            item = QTreeWidgetItem([
                row["name"].rsplit("/", 1)[-1],
                row["precision"],
                row["component"],
                (
                    f"{size / 1024**3:.2f} GiB"
                    if size is not None else "Unknown"
                ),
            ])

            item.setData(
                0, Qt.ItemDataRole.UserRole, row
            )

            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )

            if row["existing"]:
                item.setCheckState(
                    0, Qt.CheckState.Unchecked
                )

                item.setText(
                    2, row["component"] + " · Local candidate"
                )

                item.setToolTip(
                    0,
                    "Filename and size match; not hash verified."
                )
            else:
                item.setCheckState(
                    0, Qt.CheckState.Checked
                )

            self.tree.addTopLevelItem(item)

        self.tree.blockSignals(False)

        if any(
            row["gated"] for row in result["files"]
        ):
            self.method.setCurrentIndex(1)

        message = (
            "Missing components selected. "
            "Local filename-and-size matches deselected."
        )

        if self.setup_errors:
            message += (
                "\n\nSetup is incomplete:\n"
                + "\n".join(self.setup_errors)
            )

        if not result["files"] and not self.setup_errors:
            message = (
                "No separate downloads required "
                "for this recipe."
            )

        self.status.setText(message)
        self.update_command()

    def update_command(self, *args):
        self.command.clear()
        self.copy.setText("Copy terminal command")
        self.copy.setEnabled(False)

        from pathlib import Path

        files = self.selected_files()
        destination = self.destination.text().strip()

        total = sum(row["size"] or 0 for row in files)

        self.selection.setText(
            f"{len(files)} selected · "
            f"{total / 1024**3:.2f} GiB"
        )

        if not files or not destination:
            self.command.clear()
            self.copy.setEnabled(False)
            return

        q = shlex.quote

        commands = [
            "mkdir -p " + q(destination),
            "cd " + q(destination),
        ]

        for row in files:
            repo = row["repo"]
            revision = row["revision"]
            name = row["name"]

            folder = (
                Path("ModelMoth-Setup")
                / repo.replace("/", "--")
                / revision
                / row["category"]
            )

            output = str(
                folder / Path(name).name
            )

            commands.append(
                "mkdir -p " + q(str(folder))
            )

            use_hf = (
                row["gated"]
                or self.method.currentIndex() == 1
            )

            if use_hf:
                cli = str(
                    Path(__file__).resolve().parent
                    / ".venv" / "bin" / "hf"
                )

                staging = str(folder / "hf-staging")

                downloaded = str(
                    Path(staging) / name
                )

                commands.append(
                    "(if [ ! -e " + q(output)
                    + " ]; then "
                    + q(cli) + " download "
                    + q(repo) + " " + q(name)
                    + " --revision " + q(revision)
                    + " --local-dir " + q(staging)
                    + " && mv -n "
                    + q(downloaded) + " " + q(output)
                    + "; fi)"
                )

            else:
                url = (
                    "https://huggingface.co/"
                    + repo + "/resolve/"
                    + quote(revision, safe="")
                    + "/" + quote(name, safe="/")
                )

                partial = output + ".part"

                flags = (
                    "--location --fail --retry 3 "
                    "--show-error"
                )

                if self.resume.isChecked():
                    flags += " --continue-at -"

                commands.append(
                    "(if [ ! -e " + q(output)
                    + " ]; then curl " + flags
                    + " --output " + q(partial)
                    + " " + q(url)
                    + " && mv -n "
                    + q(partial) + " " + q(output)
                    + "; fi)"
                )

        self.command.setPlainText(
            " && \\\n".join(commands)
        )

        from PySide6.QtGui import QTextCursor

        self.command.moveCursor(
            QTextCursor.MoveOperation.Start
        )

        self.copy.setEnabled(True)


def open_setup(architecture, variant,
               include_base, parent=None):

    dialog = CompleteSetupWorkshop(
        architecture, variant,
        include_base, parent
    )

    dialog.exec()


# MODELMOTH DOWNLOAD WORKSHOP POLISH

def polish_download_workshop(dialog):
    from pathlib import Path
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QAbstractItemView
    from PySide6.QtCore import Qt

    assets = (
        Path(__file__).resolve().parent
        / "assets" / "download"
    )

    checked = (assets / "checked.svg").as_posix()
    unchecked = (assets / "unchecked.svg").as_posix()

    dialog.layout().setContentsMargins(22, 20, 22, 20)
    dialog.layout().setSpacing(12)

    dialog.tree.setStyleSheet("""
        QTreeWidget {
            background: #fffef8;
            alternate-background-color: #f3f5ec;
            color: #344638;
            border: 1px solid #d4dfca;
            border-radius: 8px;
            outline: none;
        }

        QTreeWidget::item {
            min-height: 32px;
            padding: 5px;
            color: #344638;
        }

        QTreeWidget::item:selected {
            background: #dce9d3;
            color: #344638;
        }

        QTreeWidget::item:hover {
            background: #eaf0e2;
        }

        QHeaderView::section {
            background: #e5ecdd;
            color: #41633c;
            padding: 9px;
            border: none;
            font-weight: 600;
        }

        QTreeWidget::indicator {
            width: 16px;
            height: 16px;
        }

        QTreeWidget::indicator:unchecked {
            image: url("UNCHECKED");
        }

        QTreeWidget::indicator:checked {
            image: url("CHECKED");
        }
    """.replace(
        "UNCHECKED", unchecked
    ).replace(
        "CHECKED", checked
    ))

    dialog.tree.setSelectionMode(
        QAbstractItemView.SelectionMode.NoSelection
    )

    dialog.tree.setUniformRowHeights(True)

    header = dialog.tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(
        QHeaderView.ResizeMode.Interactive
    )
    header.setMinimumSectionSize(65)

    for column, width in enumerate((480, 115, 150, 100)):
        header.resizeSection(column, width)


    dialog.command.setStyleSheet("""
        QPlainTextEdit {
            background: #edf1e6;
            color: #304b35;
            border: 1px solid #c8d5be;
            border-radius: 8px;
            padding: 12px;
            selection-background-color: #b9d0ac;
            selection-color: #203c28;
        }
    """)

    font = QFont("Menlo")
    font.setPointSize(11)
    dialog.command.setFont(font)

    # Prioritize the model list over the command preview.
    from PySide6.QtWidgets import QPushButton, QSizePolicy

    dialog.resize(1050, 820)
    dialog.setMinimumSize(850, 700)

    dialog.tree.setMinimumHeight(220)
    dialog.tree.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Expanding,
    )

    layout = dialog.layout()
    layout.setSpacing(9)
    layout.setStretchFactor(dialog.tree, 1)

    dialog.command.setMinimumHeight(100)
    dialog.command.setMaximumHeight(150)

    preview_index = layout.indexOf(dialog.command)

    toggle = QPushButton("▸  Show terminal command")
    toggle.setCheckable(True)
    toggle.setChecked(False)

    toggle.setStyleSheet("""
        QPushButton {
            background: #e5ecdd;
            color: #41633c;
            border: 1px solid #d4dfca;
            border-radius: 7px;
            padding: 8px 12px;
            text-align: left;
        }
        QPushButton:hover {
            background: #d3e2c8;
        }
    """)

    # Replace the existing static preview heading.
    previous = layout.itemAt(preview_index - 1)

    if previous and previous.widget():
        widget = previous.widget()

        if (
            isinstance(widget, QLabel)
            and widget.text() == "Terminal command"
        ):
            widget.hide()
            layout.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()

    layout.insertWidget(
        layout.indexOf(dialog.command), toggle
    )

    def toggle_preview(visible):
        dialog.command.setVisible(visible)
        toggle.setText(
            "▾  Hide terminal command" if visible
            else "▸  Show terminal command"
        )

    toggle.toggled.connect(toggle_preview)
    dialog.command.hide()
    dialog.preview_toggle = toggle

    dialog.selection.setStyleSheet("""
        QLabel {
            background: #e5ecdd;
            color: #31583e;
            border: 1px solid #d4dfca;
            border-radius: 8px;
            padding: 12px;
            font-size: 15px;
            font-weight: 600;
        }
    """)

    dialog.copy.setStyleSheet("""
        QPushButton {
            background: #456b40;
            color: white;
            border: 1px solid #456b40;
            border-radius: 7px;
            padding: 10px 18px;
            font-weight: 600;
        }

        QPushButton:hover {
            background: #365b32;
        }

        QPushButton:disabled {
            background: #e0e5d9;
            color: #92998b;
            border-color: #d4dfca;
        }
    """)

    dialog.status.setStyleSheet("""
        QLabel {
            color: #52654c;
            background: transparent;
            padding: 4px 0;
        }
    """)

    dialog.command.setUndoRedoEnabled(False)


def open_hf_builder(parent=None):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    from urllib.parse import urlparse

    clipboard = QApplication.clipboard().text().strip()

    initial = (
        clipboard
        if urlparse(clipboard).hostname == "huggingface.co"
        else ""
    )

    url, accepted = QInputDialog.getText(
        parent,
        "Hugging Face Command Builder",
        "Paste a Hugging Face model or file URL:",
        QLineEdit.EchoMode.Normal,
        initial,
    )

    if not accepted or not url.strip():
        return

    try:
        dialog = DownloadWorkshop(url.strip(), parent)
        dialog.setWindowTitle(
            "ModelMoth · Hugging Face Command Builder"
        )
        dialog.exec()
    except Exception as exc:
        QMessageBox.warning(
            parent,
            "Hugging Face Command Builder",
            str(exc),
        )
