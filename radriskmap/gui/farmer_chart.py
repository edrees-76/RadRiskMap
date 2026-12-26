"""Farmer curve (likelihood vs consequence, log-log) with every facility plotted."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.model import Facility, is_ranked
from ..core.risk import LEVEL_COLORS, FacilityRisk, RiskConfig
from . import theme
from .i18n import tr

X_DEC = (0, 5)    # severity 10^0 .. 10^5
Y_DEC = (-6, 0)   # frequency 10^-6 .. 10^0 per year
NUDGE = 10 ** 0.25
SUPS =str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


class FarmerChart(QWidget):
    facilityClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.cfg = RiskConfig()
        self._items: list[tuple[Facility, FacilityRisk]] = []
        self._selected: int | None = None
        self._bg: QImage | None = None
        self._pts: list[tuple[QPointF, int]] = []

    def set_data(self, items, cfg: RiskConfig) -> None:
        self._items, self.cfg, self._bg = [item for item in items if is_ranked(item[0])], cfg, None
        self._pts = []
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
                 for lv, t in zip(("medium", "high", "very_high"), self.cfg.thresholds)]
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
        # facilities sharing the same (L, C) cell are fanned out around it
        cells: dict[tuple[int, int], list] = {}
        for fac, risk in self._items:
            cells.setdefault((risk.likelihood, risk.consequence), []).append((fac, risk))
        self._pts = []
        for group in cells.values():
            for i, (fac, risk) in enumerate(group):
                # +1/4 decade on each axis puts the point inside its band, not on the line
                c = self._to_px(r, risk.severity * NUDGE, risk.frequency * NUDGE)
                if len(group) > 1:
                    a = 2 * math.pi * i / len(group)
                    c = QPointF(c.x() + 11 * math.cos(a), c.y() + 11 * math.sin(a))
                sel = fac.id == self._selected
                p.setPen(QPen(theme.color("marker_sel") if sel else theme.color("chart_point_pen"), 2.5 if sel else 1))
                p.setBrush(QColor(LEVEL_COLORS[risk.level]))
                rad = 8 if sel else 6
                p.drawEllipse(c, rad, rad)
                self._pts.append((c, fac.id))
                if sel:
                    # beside the point, on the side with room (AlignAbsolute: not mirrored in Arabic)
                    fits = c.x() + 270 < r.right()
                    box = QRectF(c.x() + 10 if fits else c.x() - 270, c.y() - 26, 260, 22)
                    p.drawText(box, (Qt.AlignLeft if fits else Qt.AlignRight) | Qt.AlignVCenter | Qt.AlignAbsolute,
                               fac.name)

    def _hit(self, pos) -> int | None:
        for c, fid in reversed(self._pts):
            if (c.x() - pos.x()) ** 2 + (c.y() - pos.y()) ** 2 <= 81:
                return fid
        return None

    def mousePressEvent(self, ev):  # noqa: N802
        fid = self._hit(ev.position())
        if fid is not None:
            self.facilityClicked.emit(fid)

    def mouseMoveEvent(self, ev):  # noqa: N802
        fid = self._hit(ev.position())
        self.setCursor(Qt.PointingHandCursor if fid is not None else Qt.ArrowCursor)
        if fid is not None:
            fac = next(f for f, _ in self._items if f.id == fid)
            self.setToolTip(fac.name)
        else:
            self.setToolTip("")
