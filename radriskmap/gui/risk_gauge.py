"""Risk level and status labels shared by every table and card.

A risk level is shown as a four-step gauge (1 = low ... 4 = very high) followed by its name, and a
status as a tinted label, so neither depends on colour alone.  Tables mark a cell with
:func:`set_level` or :func:`set_tone` and draw it with :class:`LabelDelegate` (:func:`install`);
the cell keeps its plain text for copying, sorting and screen readers."""

from __future__ import annotations

import html

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
)

from ..core.risk import LEVEL_COLORS, LEVELS
from . import theme
from .i18n import is_rtl, level

LEVEL_ROLE = Qt.ItemDataRole.UserRole + 40
TONE_ROLE = Qt.ItemDataRole.UserRole + 41
TONES = ("danger", "warn", "info", "ok", "neutral")
STEP_W, STEP_H, STEP_GAP = 7, 14, 2
GAUGE_W = 4 * STEP_W + 3 * STEP_GAP
_GAP, _PAD = 8, 8


def steps(lv: str) -> int:
    """Filled steps of the gauge: 1 (low) to 4 (very high)."""
    return LEVELS.index(lv) + 1


def draw_gauge(p: QPainter, x: float, y: float, lv: str, rtl: bool) -> None:
    """Gauge with its top left corner at (x, y), filled from the reading side."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    for n in range(4):
        slot = 3 - n if rtl else n
        p.setBrush(theme.QColor(LEVEL_COLORS[lv]) if n < steps(lv) else theme.color("gauge_off"))
        p.drawRoundedRect(QRectF(x + slot * (STEP_W + STEP_GAP), y, STEP_W, STEP_H), 2, 2)
    p.restore()


def gauge_html(lv: str) -> str:
    """Gauge and level name for rich text (cards, tooltips and printed sheets)."""
    ratio = 4  # sharp on scaled screens and on paper
    # QImage, not QPixmap: the explanations are also written without a running GUI application
    img = QImage(GAUGE_W * ratio, STEP_H * ratio, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(ratio, ratio)
    draw_gauge(p, 0, 0, lv, is_rtl())
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    png = bytes(data.toBase64().data()).decode("ascii")
    return (
        f"<img src='data:image/png;base64,{png}' width='{GAUGE_W}' height='{STEP_H}' style='vertical-align:middle'>"
        f"&nbsp;&nbsp;<b style='color:{theme.css('lv_' + lv)}'>{html.escape(level(lv))}</b>"
    )


def set_level(item: QTableWidgetItem, lv: str) -> None:
    item.setData(LEVEL_ROLE, lv)


def set_tone(item: QTableWidgetItem, tone: str) -> None:
    if tone not in TONES:
        raise ValueError(tone)
    item.setData(TONE_ROLE, tone)


class LabelDelegate(QStyledItemDelegate):
    """Draws the cells marked with a risk level or a status tone; other cells are drawn as usual."""

    @staticmethod
    def _font(option: QStyleOptionViewItem) -> QFont:
        f = QFont(option.font)
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def paint(self, painter, option, index) -> None:
        lv, tone = index.data(LEVEL_ROLE), index.data(TONE_ROLE)
        if not lv and not tone:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        rtl = opt.direction == Qt.LayoutDirection.RightToLeft
        font = self._font(opt)
        fm = QFontMetrics(font)
        box = QRectF(opt.rect).adjusted(_PAD, 0, -_PAD, 0)
        painter.save()
        painter.setClipRect(opt.rect)
        painter.setFont(font)
        side = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        flags = int(side | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute)
        if lv:
            x = box.right() - GAUGE_W if rtl else box.left()
            draw_gauge(painter, x, box.center().y() - STEP_H / 2, lv, rtl)
            shift = GAUGE_W + _GAP
            box = box.adjusted(0, 0, -shift, 0) if rtl else box.adjusted(shift, 0, 0, 0)
            painter.setPen(theme.color("lv_" + lv))
        else:
            w = min(box.width(), fm.horizontalAdvance(text) + 2 * _PAD)
            h = min(box.height() - 2, fm.height() + 6)
            pill = QRectF(box.right() - w if rtl else box.left(), box.center().y() - h / 2, w, h)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color(f"tone_{tone}_bg"))
            painter.drawRoundedRect(pill, 6, 6)
            painter.setPen(theme.color(f"tone_{tone}"))
            box = pill.adjusted(_PAD, 0, -_PAD, 0)
        painter.drawText(
            box, flags, fm.elidedText(text, Qt.TextElideMode.ElideRight, int(box.width()) + 1)
        )
        painter.restore()

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        lv, tone = index.data(LEVEL_ROLE), index.data(TONE_ROLE)
        if not lv and not tone:
            return size
        fm = QFontMetrics(self._font(option))
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        width = fm.horizontalAdvance(text) + 2 * _PAD + (GAUGE_W + _GAP if lv else 2 * _PAD) + 4
        return QSize(max(width, size.width()), max(size.height(), fm.height() + 10))


def install(table: QTableWidget) -> None:
    table.setItemDelegate(LabelDelegate(table))
