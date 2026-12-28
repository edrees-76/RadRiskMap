"""Two-line rows of the facility list, and the building blocks of the facility card.

The list shows each facility as name and place beside its risk gauge and A/D.  The card (side panel,
details window and printed sheet) is a set of headed blocks of "label ... value" rows."""

from __future__ import annotations

import html
from collections.abc import Iterable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidgetItem,
)

from . import risk_gauge, theme
from .i18n import enum, fmt_ad, is_rtl, isolated, level, tr

PLACE_ROLE = Qt.ItemDataRole.UserRole + 50
FIGURE_ROLE = Qt.ItemDataRole.UserRole + 51
_PAD, _GAP = 14, 10
_LINE_GAP, _MARGIN = 3, 9


def fill_row(item: QTableWidgetItem, fac, risk, ranked: bool) -> None:
    """Give the name cell of the list what its two-line row shows, and what a screen reader says."""
    place = " · ".join(p for p in (fac.city, enum(fac.type)) if p)
    figure = f"\u2066{fmt_ad(risk.aggregate_ad)} A/D\u2069" if ranked else tr("no_sources")
    item.setData(PLACE_ROLE, place)
    item.setData(FIGURE_ROLE, figure)
    if ranked:
        risk_gauge.set_level(item, risk.level)
    state = level(risk.level) if ranked else tr("empty_unranked")
    item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{fac.name}, {place}, {state}")
    item.setToolTip(f"{fac.name}\n{state}\n\n{tr('table_tip')}")


class FacilityRowDelegate(QStyledItemDelegate):
    """Name over place on the reading side, gauge over A/D on the other."""

    @staticmethod
    def _fonts(option: QStyleOptionViewItem) -> tuple[QFont, QFont]:
        name, small = QFont(option.font), QFont(option.font)
        name.setWeight(QFont.Weight.DemiBold)
        small.setPointSizeF(max(1.0, option.font.pointSizeF() * 0.9))
        return name, small

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        rtl = opt.direction == Qt.LayoutDirection.RightToLeft
        name_font, small_font = self._fonts(opt)
        fm, fs = QFontMetrics(name_font), QFontMetrics(small_font)
        lv = index.data(risk_gauge.LEVEL_ROLE)
        figure = str(index.data(FIGURE_ROLE) or "")
        rect = QRectF(opt.rect)
        painter.save()
        painter.setClipRect(opt.rect)
        if opt.state & QStyle.StateFlag.State_Selected:  # a bar as well as the tint
            x = rect.right() - 3 if rtl else rect.left()
            painter.fillRect(QRectF(x, rect.top(), 4, rect.height()), theme.color("primary"))
        box = rect.adjusted(_PAD, 0, -_PAD, 0)
        top = rect.center().y() - (fm.height() + fs.height() + _LINE_GAP) / 2
        second = top + fm.height() + _LINE_GAP
        side_w = max(risk_gauge.GAUGE_W, fs.horizontalAdvance(figure)) + 1
        side_x = box.left() if rtl else box.right() - side_w
        far = Qt.AlignmentFlag.AlignLeft if rtl else Qt.AlignmentFlag.AlignRight
        near = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        fixed = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        if lv:
            gx = side_x if rtl else box.right() - risk_gauge.GAUGE_W
            risk_gauge.draw_gauge(painter, gx, top + (fm.height() - risk_gauge.STEP_H) / 2, lv, rtl)
        painter.setFont(small_font)
        painter.setPen(theme.color("text2"))
        painter.drawText(QRectF(side_x, second, side_w, fs.height()), int(far | fixed), figure)
        width = box.width() - side_w - _GAP
        text_x = box.right() - width if rtl else box.left()
        elide = Qt.TextElideMode.ElideRight
        place = str(index.data(PLACE_ROLE) or "")
        painter.drawText(
            QRectF(text_x, second, width, fs.height()),
            int(near | fixed),
            isolated(fs.elidedText(place, elide, int(width))),
        )
        painter.setFont(name_font)
        painter.setPen(theme.color("text"))
        painter.drawText(
            QRectF(text_x, top, width, fm.height()),
            int(near | fixed),
            isolated(fm.elidedText(text, elide, int(width))),  # the "…" where the name stops
        )
        painter.fillRect(
            QRectF(rect.left(), rect.bottom() - 1, rect.width(), 1), theme.color("line")
        )
        painter.restore()

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        name, small = self._fonts(option)
        height = (
            QFontMetrics(name).height() + QFontMetrics(small).height() + _LINE_GAP + 2 * _MARGIN
        )
        return QSize(220, height)


# ---------------------------------------------------------------- card blocks (rich text)
def heading(text: str, size: float = 11) -> str:
    return (
        f"<p style='margin-top:12px;margin-bottom:4px'><span style=\"font-family:'{theme.heading_font()}';"
        f'font-weight:800;font-size:{theme.pt(size)}">{html.escape(text)}</span></p>'
    )


def muted(text: str) -> str:
    return f"<span style='color:{theme.css('text2')}'>{text}</span>"


def rows(pairs: Iterable[tuple[str, str]], label_width: int = 50) -> str:
    """Rows of "label ... value" (ready HTML); ``label_width`` in percent.  ``rtl_html`` mirrors them."""
    far, near = ("left", "right") if is_rtl() else ("right", "left")
    body = "".join(
        f"<tr><td align='{near}' width='{label_width}%'>{muted(html.escape(k.rstrip(': ')))}</td><td align='{far}'>{v}</td></tr>"
        for k, v in pairs
    )
    return f"<table width='100%' cellspacing='0' cellpadding='3'>{body}</table>"


def score(risk) -> str:
    """The level as a gauge, then how it is made: consequence + likelihood."""
    return (
        f"<p style='margin-top:10px;margin-bottom:0'>{risk_gauge.gauge_html(risk.level)}<br>"
        + muted(tr("card_score", c=risk.consequence, l=risk.likelihood, s=risk.score))
        + "</p><p style='margin:0;font-size:4pt'>&nbsp;</p>"
    )
