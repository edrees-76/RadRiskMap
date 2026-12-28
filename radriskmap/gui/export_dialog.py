"""What a file that leaves the program may hold: coordinate precision, and which report."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox

from .forms import Field, form_layout
from .i18n import tr
from .pages import muted_label, scaled


def _precision_box() -> QComboBox:
    box = QComboBox()
    box.addItem(tr("export_rounded"), 2)
    box.addItem(tr("export_exact"), None)
    return box


def _buttons(dialog: QDialog, ok_text: str) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(ok_text)
    buttons.button(QDialogButtonBox.Cancel).setText(tr("btn_cancel"))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


class ExportOptionsDialog(QDialog):
    """Coordinate precision of an unencrypted CSV / GeoJSON / KML file or of a printed sheet."""

    def __init__(self, parent=None, hint: str | None = None, ok_text: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("export_guard_title"))
        self.setMinimumWidth(scaled(460))
        layout = form_layout(self, self.windowTitle(), hint or tr("export_guard_hint"))
        self.precision = _precision_box()
        layout.addWidget(Field(tr("export_coordinates"), self.precision))
        layout.addWidget(_buttons(self, ok_text or tr("tb_export")))

    @property
    def coordinate_decimals(self) -> int | None:
        return self.precision.currentData()


class ReportOptionsDialog(QDialog):
    """The summary for the leadership or the full report, and how exact its coordinates are."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("report_guard_title"))
        self.setMinimumWidth(scaled(480))
        layout = form_layout(self, self.windowTitle())
        self.content = QComboBox()
        self.content.addItem(tr("report_short"), False)
        self.content.addItem(tr("report_full"), True)
        layout.addWidget(Field(tr("report_content"), self.content))
        self.hint = muted_label()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.precision = _precision_box()
        self.precision_field = Field(tr("export_coordinates"), self.precision)
        layout.addWidget(self.precision_field)
        layout.addWidget(_buttons(self, tr("report_go")))
        self.content.currentIndexChanged.connect(self._show_choice)
        self._show_choice()

    def _show_choice(self) -> None:
        self.hint.setText(tr("report_full_hint" if self.full else "report_short_hint"))
        self.precision_field.setEnabled(self.full)  # the summary holds no coordinates

    @property
    def full(self) -> bool:
        return self.content.currentData()

    @property
    def coordinate_decimals(self) -> int | None:
        return self.precision.currentData()
