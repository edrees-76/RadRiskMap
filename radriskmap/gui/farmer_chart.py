"""Farmer curve (likelihood vs consequence, log-log) with every facility plotted.

Every facility stands at one of the 25 places given by its L and its C.  A few facilities at the same
place are drawn side by side; more of them become one bubble with their number."""
from __future__ import annotations

import math
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QMenu, QWidget

from ..core.model import Facility, is_ranked
from ..core.risk import LEVEL_COLORS, FacilityRisk, RiskConfig
from . import theme
from .i18n import counted, tr

X_DEC = (0, 5)    # severity 10^0 .. 10^5
Y_DEC = (-6, 0)   # frequency 10^-6 .. 10^0 per year
NUDGE = 10 ** 0.25
SUPS = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
CROWD = 6  # more facilities than this at one place: a bubble with their number


class Spot(NamedTuple):
    """Something to click on: one facility, or a bubble that stands for several."""

    centre: QPointF
    radius: float
    facilities: list[tuple[Facility, FacilityRisk]]


class FarmerChart(QWidget):
    facilityClicked = Signal(int)

    def __init__(self, parent=None, numbers: bool = False):
        """``numbers``: a bubble at every place, for paper, where nothing can be clicked."""
        super().__init__(parent)
        self._crowd = 0 if numbers else CROWD
        self.menu: QMenu | None = None  # the names behind the bubble that was clicked
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.cfg = RiskConfig()
        self._items: list[tuple[Facility, FacilityRisk]] = []
        self._selected: int | None = None
        self._bg: QImage | None = None
        self._spots: list[Spot] = []

    def set_data(self, items, cfg: RiskConfig) -> None:
        self._items, self.cfg, self._bg = [item for item in items if is_ranked(item[0])], cfg, None
        self._spots = []
        self.update()

    def select(self, facility_id: int | None) -> None:
        self._selected = facility_id
        self.update()

    # --------------------------------------------------------------- geometry
    def _plot_rect(self) -> QRectF:
        return QRectF(90, 20, self.width() - 115, self.height() - 75)

    def _to_px(self, r: QRectF, sev: float, freq: float) -> QPointF:
        fx = (math.log10(sev) - X_DEC[0]) / (X_DEC[1] - X_DEC[0])
        fy = (math.log10(freq) - Y_DEC[0]) / (Y_DEC[1] - Y_DEC[0])
        return QPointF(r.left() + fx * r.width(), r.bottom() - fy * r.height())

    def _background(self, r: QRectF) -> QImage:
        """Risk bands: continuous L + C = log f + log c + 7 classified with the config thresholds."""
        w, h = max(1, int(r.width())), max(1, int(r.height()))
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(theme.band(QColor(LEVEL_COLORS["low"])))
        p = QPainter(img)
        ydec = Y_DEC[1] - Y_DEC[0]
        # band k starts where floor(lf + lc + 7) >= threshold k, i.e. lf >= t - 7 - lc
        bands = [(theme.band(QColor(LEVEL_COLORS[lv])), t)
                 for lv, t in zip(("medium", "high", "very_high"), self.cfg.thresholds, strict=True)]
        for px in range(w):
            lc = X_DEC[0] + (px + 0.5) / w * (X_DEC[1] - X_DEC[0])
            for color, t in bands:
                lf = t - 7 - lc
                y = (Y_DEC[1] - lf) / ydec * h
                if y > 0:
                    p.fillRect(QRectF(px, 0, 1, min(y, h)), color)
        p.end()
        return img

    # --------------------------------------------------------------- painting
    def resizeEvent(self, ev):  # noqa: N802
        self._bg = None
        super().resizeEvent(ev)

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), theme.color("chart_bg"))
        r = self._plot_rect()
        if r.width() < 20 or r.height() < 20:
            return
        if self._bg is None or self._bg.width() != int(r.width()):
            self._bg = self._background(r)
        p.drawImage(r.topLeft(), self._bg)

        grid = QPen(theme.color("chart_grid"))
        p.setPen(grid)
        for d in range(X_DEC[0], X_DEC[1] + 1):
            x = self._to_px(r, 10.0 ** d, 1e-3).x()
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        for d in range(Y_DEC[0], Y_DEC[1] + 1):
            y = self._to_px(r, 1, 10.0 ** d).y()
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.setPen(QPen(theme.color("chart_axis"), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        for d in range(X_DEC[0], X_DEC[1] + 1):
            x = self._to_px(r, 10.0 ** d, 1e-3).x()
            p.drawText(QRectF(x - 25, r.bottom() + 4, 50, 18), Qt.AlignCenter, f"10{str(d).translate(SUPS)}")
        for d in range(Y_DEC[0], Y_DEC[1] + 1):
            y = self._to_px(r, 1, 10.0 ** d).y()
            p.drawText(QRectF(r.left() - 52, y - 9, 46, 18), Qt.AlignRight | Qt.AlignVCenter | Qt.AlignAbsolute,
                       f"10{str(d).translate(SUPS)}")
        p.drawText(QRectF(r.left(), r.bottom() + 24, r.width(), 20), Qt.AlignCenter, tr("farmer_x"))
        p.save()
        p.translate(16, r.center().y())
        p.rotate(-90)
        p.drawText(QRectF(-r.height() / 2, -10, r.height(), 20), Qt.AlignCenter, tr("farmer_y"))
        p.restore()

        if not self._items:
            p.drawText(r, Qt.AlignCenter, tr("farmer_empty"))
            return
        self._spots = self._places(r)
        for spot in self._spots:
            self._draw_spot(p, r, spot)

    def _places(self, r: QRectF) -> list[Spot]:
        """What is drawn: facilities with the same L and C stand around the same point."""
        cells: dict[tuple[int, int], list] = {}
        for fac, risk in self._items:
            cells.setdefault((risk.likelihood, risk.consequence), []).append((fac, risk))
        most = 0.4 * min(r.width() / (X_DEC[1] - X_DEC[0]), r.height() / (Y_DEC[1] - Y_DEC[0]))
        spots = []
        for group in cells.values():
            # +1/4 decade on each axis puts the point inside its band, not on the line
            c = self._to_px(r, group[0][1].severity * NUDGE, group[0][1].frequency * NUDGE)
            if len(group) > self._crowd:
                spots.append(Spot(c, max(11.0, min(most, 32.0, 10 + 2 * math.sqrt(len(group)))), group))
                continue
            for i, item in enumerate(group):
                a, away = 2 * math.pi * i / len(group), 11 if len(group) > 1 else 0
                spots.append(Spot(QPointF(c.x() + away * math.cos(a), c.y() + away * math.sin(a)), 6.0, [item]))
        return spots

    def _draw_spot(self, p: QPainter, r: QRectF, spot: Spot) -> None:
        chosen = next((f for f, _ in spot.facilities if f.id == self._selected), None)
        c, radius = spot.centre, spot.radius + (2 if chosen else 0)
        p.setPen(QPen(theme.color("marker_sel") if chosen else theme.color("chart_point_pen"), 2.5 if chosen else 1))
        name = spot.facilities[0][1].level
        p.setBrush(QColor(LEVEL_COLORS[name]))
        p.drawEllipse(c, radius, radius)
        if len(spot.facilities) > max(1, self._crowd) or self._crowd == 0:
            p.save()
            font = p.font()
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor("white" if name == "very_high" else "#111111"))
            p.drawText(QRectF(c.x() - radius, c.y() - radius, 2 * radius, 2 * radius), Qt.AlignCenter,
                       str(len(spot.facilities)))
            p.restore()
        if chosen:
            # beside the point, on the side with room (AlignAbsolute: not mirrored in Arabic)
            fits = c.x() + radius + 265 < r.right()
            box = QRectF(c.x() + radius + 3 if fits else c.x() - radius - 263, c.y() - radius - 19, 260, 22)
            p.drawText(box, (Qt.AlignLeft if fits else Qt.AlignRight) | Qt.AlignVCenter | Qt.AlignAbsolute, chosen.name)

    # --------------------------------------------------------------- mouse
    def _hit(self, pos) -> Spot | None:
        for spot in reversed(self._spots):
            if math.hypot(spot.centre.x() - pos.x(), spot.centre.y() - pos.y()) <= spot.radius + 3:
                return spot
        return None

    def mousePressEvent(self, ev):  # noqa: N802
        spot = self._hit(ev.position())
        if spot is None:
            return
        if len(spot.facilities) == 1:
            self.facilityClicked.emit(spot.facilities[0][0].id)
            return
        self.menu = QMenu(self)
        for fac, _ in sorted(spot.facilities, key=lambda item: -item[1].aggregate_ad):
            self.menu.addAction(fac.name.replace("&", "&&"), lambda fid=fac.id: self.facilityClicked.emit(fid))
        self.menu.popup(ev.globalPosition().toPoint())

    def mouseMoveEvent(self, ev):  # noqa: N802
        spot = self._hit(ev.position())
        self.setCursor(Qt.PointingHandCursor if spot else Qt.ArrowCursor)
        if spot is None:
            self.setToolTip("")
        elif len(spot.facilities) == 1:
            self.setToolTip(spot.facilities[0][0].name)
        else:
            risk = spot.facilities[0][1]
            self.setToolTip(tr("farmer_spot", n=counted(len(spot.facilities), "facility"), l=risk.likelihood,
                               c=risk.consequence))
