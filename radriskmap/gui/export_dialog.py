"""Coordinate precision choice for unencrypted CSV/GeoJSON/KML exports."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QLabel, QVBoxLayout)

from .i18n import tr


class ExportOptionsDialog(QDialog):
    def __init__(self, parent=None, hint: str | None = None, ok_text: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("export_guard_title"))
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        note = QLabel(hint or tr("export_guard_hint"))
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.precision = QComboBox()
        self.precision.addItem(tr("export_rounded"), 2)
        self.precision.addItem(tr("export_exact"), None)
        form.addRow(tr("export_coordinates"), self.precision)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(ok_text or tr("tb_export"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("btn_cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def coordinate_decimals(self) -> int | None:
        return self.precision.currentData()
