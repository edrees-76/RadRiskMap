"""Small shared widgets: a password field with a show/hide eye, and a resizable dialog base."""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QDateTimeEdit, QDialog, QDoubleSpinBox, QHeaderView, QLineEdit, QSpinBox, QTableWidget

from . import theme
from .i18n import tr


@contextmanager
def bulk_fill(table: QTableWidget) -> Iterator[None]:
    """Fill a large table quickly.

    A column set to fit its contents is measured again over every row each time a cell changes,
    so filling hundreds of rows grows with the square of the row count and freezes the window
    (606 facilities: minutes). While filling, the columns keep their width; they are fitted once
    at the end, and each column gets back its own resize mode."""
    hdr = table.horizontalHeader()
    modes = [hdr.sectionResizeMode(c) for c in range(hdr.count())]
    stretch = hdr.stretchLastSection()
    table.setUpdatesEnabled(False)
    for c in range(hdr.count()):
        hdr.setSectionResizeMode(c, QHeaderView.Interactive)
    try:
        yield
    finally:
        for c, m in enumerate(modes[: hdr.count()]):
            hdr.setSectionResizeMode(c, m)
        hdr.setStretchLastSection(stretch)
        table.setUpdatesEnabled(True)


_DATE_SECTION = re.compile(r"(yyyy|MM|dd|HH|mm|ss)")


class SpinBox(QSpinBox):
    """Number field whose text keeps clear of the frame: Qt ignores the style sheet's padding
    in a left-to-right spin box."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lineEdit().setTextMargins(6, 0, 6, 0)


class DoubleSpinBox(QDoubleSpinBox):
    """Decimal :class:`SpinBox`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lineEdit().setTextMargins(6, 0, 6, 0)


def set_date_format(edit: QDateTimeEdit, fmt: str = "yyyy-MM-dd") -> None:
    """Show a date (and time) in reading order, e.g. 2026-11-11 11:30, in the Arabic interface too.

    Qt reverses the sections of a date-edit format while the application is right to left
    ("30:11 11-11-2026"), whatever the widget's own direction; it is given the format reversed so
    the two reversals cancel, for display and for typing alike."""
    if QGuiApplication.isRightToLeft():
        fmt = "".join(reversed([p for p in _DATE_SECTION.split(fmt) if p]))
    edit.setDisplayFormat(fmt)
    edit.setLayoutDirection(Qt.LeftToRight)


def align_text(edit) -> None:
    """Start the lines of a plain text field on the reading side: Qt puts Arabic text on the left."""
    option = edit.document().defaultTextOption()
    rtl = QGuiApplication.isRightToLeft()
    option.setTextDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    option.setAlignment((Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute)
    edit.document().setDefaultTextOption(option)


def _eye_icon(crossed: bool) -> QIcon:
    """An eye drawn in code (no image files), in the text colour of the current theme."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    colour = QColor("#c9ced6") if theme.is_dark() else QColor("#4a525c")
    p.setPen(QPen(colour, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    outline = QPainterPath()
    outline.moveTo(6, 32)
    outline.quadTo(32, 6, 58, 32)
    outline.quadTo(32, 58, 6, 32)
    p.drawPath(outline)
    p.setBrush(colour)
    p.drawEllipse(QPointF(32, 32), 8, 8)
    if crossed:
        p.drawLine(QPointF(12, 54), QPointF(52, 10))
    p.end()
    return QIcon(pm)


class PasswordEdit(QLineEdit):
    """Masked line edit with an eye button that shows the typed password.

    The password is hidden again whenever the field is cleared or hidden, so it is
    never left readable on screen (after a failed attempt, when a dialog closes, or
    when the idle lock comes back)."""

    def __init__(self, parent=None, answer: bool = False):
        super().__init__(parent)
        self._tips = ("answer_show", "answer_hide") if answer else ("pw_show", "pw_hide")
        self.setEchoMode(QLineEdit.Password)
        self.reveal = QAction(self)
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self._show)
        self.addAction(self.reveal, QLineEdit.TrailingPosition)
        self._show(False)

    def _show(self, on: bool) -> None:
        self.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        self.reveal.setIcon(_eye_icon(crossed=on))
        tip = tr(self._tips[on])
        self.reveal.setToolTip(tip)
        self.reveal.setText(tip)

    def conceal(self) -> None:
        self.reveal.setChecked(False)

    def clear(self) -> None:  # noqa: D102 - also hides the text again
        self.conceal()
        super().clear()

    def hideEvent(self, ev):  # noqa: N802
        self.conceal()
        super().hideEvent(ev)


class ResizableDialog(QDialog):
    """Dialog with a maximize button in its title bar (tables, maps and long forms)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setSizeGripEnabled(True)


def cover_rect(image_w: int, image_h: int, target: QRectF) -> QRectF:
    """Part of an image that fills ``target`` without distortion (CSS ``cover``)."""
    scale = max(target.width() / image_w, target.height() / image_h)
    w, h = target.width() / scale, target.height() / scale
    return QRectF((image_w - w) / 2, (image_h - h) / 2, w, h)
