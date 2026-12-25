"""ModelMoth settings dialog."""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QFormLayout, QLabel, QLineEdit,
    QPushButton, QFileDialog, QCheckBox,
    QDialogButtonBox, QScrollArea, QWidget,
    QMessageBox, QGroupBox
)

import moth_settings as settings
import intake


class SettingsDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("ModelMoth Settings")
        self.resize(780, 720)

        self.original = settings.load()
        self.fields = {}

        layout = QVBoxLayout(self)

        heading = QLabel("Settings")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        description = QLabel(
            "Choose where ModelMoth discovers, "
            "catalogues and installs your models."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        content = QWidget()
        body = QVBoxLayout(content)

        locations = QGroupBox("ComfyUI locations")
        form = QFormLayout(locations)

        self.root = self.path_field(
            form,
            "Model directory",
            self.original.get("models_root", ""),
            "Automatic detection"
        )

        self.config = self.path_field(
            form,
            "Extra model paths YAML",
            self.original.get("config", ""),
            "Automatic detection",
            file=True
        )

        self.downloads = self.path_field(
            form,
            "Downloads directory",
            self.original.get(
                "downloads", str(settings.downloads())
            )
        )

        hint = QLabel(
            "Leave the model directory blank to use "
            "ComfyUI's detected configuration. "
            "Otherwise select the models folder itself, "
            "not its parent installation folder."
        )
        hint.setWordWrap(True)
        form.addRow(hint)

        body.addWidget(locations)

        destinations = QGroupBox(
            "Individual model destinations"
        )
        form = QFormLayout(destinations)

        try:
            _, detected = intake.model_paths()
        except Exception:
            detected = {}

        overrides = self.original.get("overrides", {})

        for category in settings.categories():
            self.fields[category] = self.path_field(
                form,
                category.replace("_", " ").title(),
                overrides.get(category, ""),
                str(detected.get(category, "Automatic"))
            )

        body.addWidget(destinations)

        installation = QGroupBox("Installation")
        options = QVBoxLayout(installation)

        self.organise = QCheckBox(
            "Organise LoRAs and hypernetworks "
            "into architecture subfolders"
        )
        self.organise.setChecked(
            self.original.get("organise_family", True)
        )
        options.addWidget(self.organise)

        self.remove = QCheckBox(
            "Remove source after verified installation"
        )
        self.remove.setChecked(
            self.original.get("remove_source", True)
        )
        options.addWidget(self.remove)

        body.addWidget(installation)
        body.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )

        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        buttons.button(
            QDialogButtonBox.StandardButton.RestoreDefaults
        ).clicked.connect(self.reset)

        layout.addWidget(buttons)

    def path_field(
        self, form, label, value,
        placeholder="", file=False
    ):
        row = QHBoxLayout()

        edit = QLineEdit(value)
        edit.setPlaceholderText(placeholder)

        browse = QPushButton("Browse…")

        def choose():
            start = edit.text() or str(
                settings.downloads()
            )

            if file:
                selected, _ = QFileDialog.getOpenFileName(
                    self, label, start,
                    "YAML configuration (*.yaml *.yml)"
                )
            else:
                selected = QFileDialog.getExistingDirectory(
                    self, label, start
                )

            if selected:
                edit.setText(selected)

        browse.clicked.connect(choose)

        row.addWidget(edit, 1)
        row.addWidget(browse)

        form.addRow(label, row)
        return edit

    def reset(self):
        self.root.clear()
        self.config.clear()
        self.downloads.setText(
            str(settings.Path.home() / "Downloads")
        )

        for field in self.fields.values():
            field.clear()

        self.organise.setChecked(True)
        self.remove.setChecked(True)

    def save(self):
        values = {
            **self.original,
            "models_root": self.root.text().strip(),
            "config": self.config.text().strip(),
            "downloads": self.downloads.text().strip(),
            "overrides": {
                category: field.text().strip()
                for category, field in self.fields.items()
                if field.text().strip()
            },
            "organise_family": self.organise.isChecked(),
            "remove_source": self.remove.isChecked()
        }

        try:
            for key in ("models_root", "downloads"):
                value = values[key]

                if value and not settings.expand(value).is_dir():
                    raise ValueError(
                        f"Directory does not exist: {value}"
                    )

            if values["config"]:
                if not settings.expand(
                    values["config"]
                ).is_file():
                    raise ValueError(
                        "YAML configuration does not exist"
                    )

            for category, value in values["overrides"].items():
                path = settings.expand(value)

                if path.exists() and not path.is_dir():
                    raise ValueError(
                        f"{category}: destination is not a directory"
                    )

            settings.save(values)

        except Exception as exc:
            QMessageBox.warning(
                self, "Invalid settings", str(exc)
            )
            return

        self.accept()


def attach(window):
    from PySide6.QtGui import QAction, QKeySequence

    action = QAction("Settings…", window)
    action.setShortcut(QKeySequence("Ctrl+,"))

    def open_settings():
        if window.busy():
            return

        dialog = SettingsDialog(window)

        if dialog.exec():
            window.statusBar().showMessage(
                "Settings saved. Rescan to update "
                "installed model locations."
            )

    action.triggered.connect(open_settings)

    window.addAction(action)

    menus = [
        a.menu()
        for a in window.menuBar().actions()
        if a.menu() is not None
    ]

    library = next(
        (
            menu for menu in menus
            if "library" in menu.title().lower()
        ),
        None
    )

    if library is None:
        library = window.menuBar().addMenu("Library")

    library.addSeparator()
    library.addAction(action)

    window._moth_settings_action = action
