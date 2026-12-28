"""The sign that the program exchanges data with RAIS: the emblem of the IAEA, "RAIS", and its full name,
as RAIS itself shows them, on white in both themes.

The emblem belongs to the IAEA and is not part of this program's licence; it only says which program
is meant.  Without its picture (a copy of the source code does not have it) the names stand alone."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from . import theme
from .i18n import is_rtl, tr
from .pages import scaled

BLUE = "#346bcb"  # of the title in RAIS
NAME, FULL_NAME = "RAIS", "Regulatory Authority Information System"
EMBLEM = theme.ASSETS / "iaea_emblem.png"


@lru_cache(maxsize=1)
def _emblem() -> QPixmap:
    return QPixmap(str(EMBLEM))


@lru_cache(maxsize=16)
def _drawn(pixels: int) -> QPixmap:
    """The emblem at a height, reduced once and well: its lines are thin."""
    return _emblem().scaledToHeight(pixels, Qt.TransformationMode.SmoothTransformation)


class RaisBadge(QAbstractButton):
    """Draws as much as its width allows: the caption, the full name of RAIS, or only "RAIS".

    ``height``: of the white card in pixels (at normal text size); ``caption``: words beside it."""

    def __init__(self, height: int = 40, caption: str = "", clickable: bool = True):
        super().__init__()
        self.tall = scaled(height)
        self.caption = caption
        self.clickable = clickable
        self.setAccessibleName(tr("rais_supported"))
        self.setToolTip(tr("rais_badge_tip" if clickable else "rais_supported"))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        else:
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    # ---- measures, all from the height of the card
    def _fonts(self) -> tuple[QFont, QFont]:
        name, full = QFont("Segoe UI"), QFont("Segoe UI")
        name.setPixelSize(round(self.tall * 0.44))
        name.setWeight(QFont.Weight.Bold)
        full.setPixelSize(max(9, round(self.tall * 0.25)))
        return name, full

    def _measure(self) -> tuple[float, float, float, float]:
        """Widths of the emblem with its line, of RAIS, of its full name, and of the caption."""
        name, full = self._fonts()
        pm = _emblem()
        drawn = (self.tall - 2 * self._pad()) * pm.width() / pm.height() if not pm.isNull() else 0.0
        emblem = drawn + 2 * self._gap() + 1 if drawn else 0.0
        words = QFontMetricsF(self.font()).horizontalAdvance(self.caption) if self.caption else 0.0
        return (
            emblem,
            QFontMetricsF(name).horizontalAdvance(NAME),
            QFontMetricsF(full).horizontalAdvance(FULL_NAME),
            words + self._gap() if words else 0.0,
        )

    def _pad(self) -> float:
        return self.tall * 0.1

    def _gap(self) -> float:
        return self.tall * 0.2

    def forms(self) -> tuple[int, int, int]:
        """Widths of the badge with only "RAIS", with the full name, and with the caption too."""
        emblem, name, full, words = self._measure()
        sides = 2 * self._gap() + 2
        short, wide = emblem + name + sides, emblem + max(name, full) + sides
        return round(short) + 1, round(wide) + 1, round(wide + words) + 1

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.forms()[2], self.tall)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.forms()[0], self.tall)

    # ---- drawing
    def paintEvent(self, _ev) -> None:  # noqa: N802
        emblem, name_width, full_width, words = self._measure()
        short, wide, whole = self.forms()
        full = self.width() >= wide
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        card = QRectF(0.5, 0.5, (wide if full else short) - 1, self.tall - 1)
        spare = self.width() - card.width() - 1
        with_words = bool(words) and self.width() >= whole
        # the caption is read first, the card follows it; without a caption the card is centred
        if with_words:
            card.moveLeft(0.5 if is_rtl() else spare + 0.5)
        else:
            card.moveLeft(spare / 2 + 0.5)
        active = self.clickable and (self.underMouse() or self.hasFocus())
        p.setPen(QPen(QColor(BLUE) if active else theme.color("line"), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(card, 7, 7)
        x = card.left() + self._gap()
        if emblem:
            drawn = emblem - 2 * self._gap() - 1
            box = QRectF(x, card.top() + self._pad(), drawn, self.tall - 2 * self._pad())
            small = _drawn(round(box.height() * self.devicePixelRatioF()))
            p.drawPixmap(box, small, QRectF(small.rect()))
            x += drawn + self._gap()
            p.setPen(QPen(QColor("#c8d2de"), 1))
            p.drawLine(QPointF(x, card.top() + self.tall * 0.16), QPointF(x, card.bottom() - self.tall * 0.16))
            x += self._gap()
        name_font, full_font = self._fonts()
        p.setPen(QColor(BLUE))
        p.setFont(name_font)
        side = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        if full:
            upper = QRectF(x, card.top() + self.tall * 0.06, name_width + 4, self.tall * 0.54)
            p.drawText(upper, side, NAME)
            p.setFont(full_font)
            lower = QRectF(x, card.top() + self.tall * 0.57, full_width + 4, self.tall * 0.33)
            p.drawText(lower, side, FULL_NAME)
        else:
            p.drawText(QRectF(x, card.top(), name_width + 4, card.height()), side, NAME)
        if with_words:
            p.setFont(self.font())
            p.setPen(theme.color("text2"))
            room = QRectF(0, 0, spare, self.tall)
            room.moveLeft(card.right() + 1 if is_rtl() else 0)
            end = Qt.AlignmentFlag.AlignLeft if is_rtl() else Qt.AlignmentFlag.AlignRight
            gap = self._gap()
            room.adjust(gap if is_rtl() else 0, 0, 0 if is_rtl() else -gap, 0)
            p.drawText(room, end | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute, self.caption)
        p.end()

    def enterEvent(self, ev) -> None:  # noqa: N802
        super().enterEvent(ev)
        self.update()

    def leaveEvent(self, ev) -> None:  # noqa: N802
        super().leaveEvent(ev)
        self.update()
