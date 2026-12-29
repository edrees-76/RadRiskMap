"""Offline vector map of Libya with risk-coloured facilities and cordon circles.

Scene units are metres on an equirectangular projection centred on 27°N, so a
cordon radius in metres can be drawn directly (with a cos(lat) correction).
"""
from __future__ import annotations

import math
import time

from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QTransform)
from PySide6.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsPixmapItem,
                               QGraphicsRectItem,
                               QGraphicsPolygonItem,
                               QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QLabel, QToolButton,
                               QToolTip)

from .. import geo
from ..core.model import Facility, is_ranked
from ..core.risk import LEVEL_COLORS, LEVELS, FacilityRisk
from . import road_layer, theme
from .i18n import language, level, pop_label, tr

M_PER_DEG = 111_320.0
LAT0 = 27.0
COS0 = math.cos(math.radians(LAT0))

MARKER_PX = 14
HIT_PX = 30  # the mouse catches a facility within this diameter (the dot stays MARKER_PX)
LAYERS = ("cities", "grid", "roads", "population", "sites", "mobile")
ZOOM_STEP = 1.25  # one notch of the wheel, or one click on + / -
SCALE_RANGE = (1e-5, 5.0)  # whole country ... ~0.2 m per pixel
SETTLE_MS = 70  # the map is drawn again this long after the last zoom or drag step
ZOOM_RADIUS_M = 1000  # zoom to a facility: about 1 km around it (the population radius)
# road classes (geo/roads.CLASSES order): colour, width, smallest scale (scene px per metre) shown.
# Only the coarsest level of detail (road_layer) ignores the width and draws them 1 px wide.
ROAD_STYLE = (("#e8590c", 2.2, 0), ("#f08c00", 1.8, 0), ("#f59f00", 1.4, 0),
              ("#fab005", 1.1, 0.0004), ("#adb5bd", 0.9, 0.002), ("#adb5bd", 0.8, 0.002))
ROAD_STYLE_DARK = (("#ff922b", 2.2, 0), ("#ffa94d", 1.8, 0), ("#ffc078", 1.4, 0),
                   ("#ffd8a8", 1.1, 0.0004), ("#868e96", 0.9, 0.002), ("#868e96", 0.8, 0.002))
SITE_COLORS = {"school": "#1c7ed6", "kindergarten": "#1c7ed6", "university": "#1864ab", "college": "#1864ab",
               "hospital": "#9c36b5", "clinic": "#cc5de8", "police": "#343a40", "fire_station": "#c2255c"}
SITE_LEGEND = (("site_school", "#1c7ed6"), ("site_university", "#1864ab"), ("site_hospital", "#9c36b5"),
               ("site_clinic", "#cc5de8"), ("site_police", "#343a40"), ("site_fire_station", "#c2255c"))
def site_color(kind: str) -> QColor:
    if kind == "police" and theme.is_dark():
        return QColor("#ced4da")  # the near-black police colour disappears on the dark map
    return QColor(SITE_COLORS[kind])


SITE_MIN_SCALE = 0.002  # scene px per metre: sites appear from ~500 m per pixel
POP_BLOCK = 20  # WorldPop cells (100 m) per density pixel, ~2 km
GRID_PX = 90  # minimum spacing between graticule lines, in pixels
GRID_STEPS = (10, 5, 2, 1, 0.5, 0.25, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001,
              0.0005, 0.0002, 0.0001)


def project(lat: float, lon: float) -> QPointF:
    return QPointF(lon * M_PER_DEG * COS0, -lat * M_PER_DEG)


def unproject(p: QPointF) -> tuple[float, float]:
    return -p.y() / M_PER_DEG, p.x() / (M_PER_DEG * COS0)


def _decimals(step: float) -> int:
    t = f"{step:g}"
    return len(t.split(".")[1]) if "." in t else 0


def dms(v: float) -> str:
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    sec = ((v - d) * 60 - m) * 60
    return f"{d}°{m:02d}′{sec:04.1f}″"


def _map_icon(kind: str) -> QIcon:
    """"home": four corner brackets around a dot (the whole country); "in" / "out": plus / minus."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    colour = QColor("#c9ced6") if theme.is_dark() else QColor("#2b3440")
    p.setPen(QPen(colour, 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if kind != "home":
        p.drawLine(12, 32, 52, 32)
        if kind == "in":
            p.drawLine(32, 12, 32, 52)
        p.end()
        return QIcon(pm)
    for x0, y0, dx, dy in ((8, 8, 1, 1), (56, 8, -1, 1), (8, 56, 1, -1), (56, 56, -1, -1)):
        p.drawPolyline([QPointF(x0, y0 + 16 * dy), QPointF(x0, y0), QPointF(x0 + 16 * dx, y0)])
    p.setBrush(colour)
    p.drawEllipse(QPointF(32, 32), 7, 7)
    p.end()
    return QIcon(pm)


# a 14 px dot is hard to hit: hover, click and right-click use a wider circle around it
_HIT_RECT = QRectF(-HIT_PX / 2, -HIT_PX / 2, HIT_PX, HIT_PX)
_HIT_SHAPE = QPainterPath()
_HIT_SHAPE.addEllipse(_HIT_RECT)


class _RoadItem(QGraphicsPathItem):
    """Roads are never clicked: without a shape, looking for the item under the mouse skips them
    (outlining the network for that took ~0.3 s per mouse move)."""

    def __init__(self, path: QPainterPath, margin_m: float):
        super().__init__(path)
        self._bounds = path.controlPointRect().adjusted(-margin_m, -margin_m, margin_m, margin_m)

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds  # Qt would take it from the shape

    def shape(self) -> QPainterPath:
        return QPainterPath()


class _Marker(QGraphicsEllipseItem):
    def __init__(self, fac: Facility, risk: FacilityRisk):
        h = MARKER_PX / 2
        super().__init__(-h, -h, MARKER_PX, MARKER_PX)
        self.facility_id = fac.id
        self.setPos(project(fac.lat, fac.lon))
        self.setBrush(QColor(LEVEL_COLORS[risk.level] if is_ranked(fac) else "#868e96"))
        self.setPen(QPen(theme.color("marker_pen"), 1.2))
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setZValue(10 + LEVELS.index(risk.level) if is_ranked(fac) else 9)
        self.setCursor(Qt.PointingHandCursor)
        cat = risk.category if risk.category else tr("category_none")
        self.setToolTip(f"<b>{fac.name}</b><br>{fac.city}<br>{tr('col_cat')}: {cat}<br>"
                        f"{tr('col_level')}: {level(risk.level)}")
        if not is_ranked(fac):
            self.setToolTip(f"<b>{fac.name}</b><br>{fac.city}<br>{tr('empty_unranked')}")

    def set_selected(self, on: bool) -> None:
        self.setPen(QPen(theme.color("marker_sel"), 3.0) if on else QPen(theme.color("marker_pen"), 1.2))

    def boundingRect(self) -> QRectF:  # noqa: N802
        return _HIT_RECT  # larger than the dot and its outline

    def shape(self) -> QPainterPath:
        return _HIT_SHAPE


INCIDENT_COLOR = "#e03131"
INCIDENT_PX = 18


class _IncidentMarker(QGraphicsEllipseItem):
    """Last known location of a lost / stolen source (open incident); pulses in the foreground."""

    def __init__(self, incident_id: int, lat: float, lon: float, card: str):
        r = INCIDENT_PX / 2
        super().__init__(-r, -r, INCIDENT_PX, INCIDENT_PX)
        self.incident_id = incident_id
        self.card = card
        self.setBrush(QColor(INCIDENT_COLOR))
        pen = QPen(QColor("#ffffff"), 3)
        self.setPen(pen)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setPos(project(lat, lon))
        self.setZValue(40)  # above every facility

    def boundingRect(self) -> QRectF:  # noqa: N802
        return _HIT_RECT

    def shape(self) -> QPainterPath:
        return _HIT_SHAPE


class RiskMapView(QGraphicsView):
    facilityClicked = Signal(int)
    facilityDoubleClicked = Signal(int)  # zoom to that facility
    facilityMenuRequested = Signal(int, QPoint)  # right-click on a facility: details, zoom, edit ...
    locationPicked = Signal(float, float)
    pickingCancelled = Signal()
    incidentMenuRequested = Signal(int, QPoint)  # right-click on an open incident
    cursorMoved = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setInteractive(False)  # clicks, cards and the cursor are handled here, not by the items
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # moved by dragging
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)  # see _zoom_step
        self.setBackgroundBrush(theme.color("sea"))
        self.setMouseTracking(True)
        # the legend / scale bar are drawn in viewport pixels; partial blits would smear them
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self._markers: dict[int, _Marker] = {}
        self._home_view: tuple[float, int, int] | None = None  # set while the whole country is shown
        self._unseen = True  # not drawn yet since the map was last shown: it may still get another size
        # for another size of the map: what brought the present view, what only keeps its middle, and that view
        self._again: Callable[[], None] | None = None
        self._stay: Callable[[], None] | None = None
        self._aimed: tuple[float, int, int] | None = None
        self._has_empty_facilities = False
        self.legend = True  # the meaning of the colours, in a corner of the map
        self._cordons: list[QGraphicsItem] = []
        self._selected: int | None = None
        self._shown: set[int] | None = None  # the facilities that pass the filters of the list
        self._picking = False
        self._labels: list[QGraphicsSimpleTextItem] = []
        self._declutter_scale: float | None = None
        self._cursor: QPointF | None = None
        self._grid_lats: list[float] = []
        self._grid_lons: list[float] = []
        self._grid_step = 1.0
        self._layers = {k: True for k in LAYERS}
        self._city_dots: list[QGraphicsEllipseItem] = []
        self._land_rect = QRectF()
        # the scene is drawn once into a pixmap per view position; mouse moves only redraw the
        # crosshair / legend on top of it
        self._cache: QPixmap | None = None
        self._cache_key = None
        self._cache_dirty = False  # the scene changed since the pixmap was drawn
        self._cache_transform = QTransform()  # scene -> viewport when it was drawn
        self._cache_time = 0.0  # when it was drawn, and how long that took (seconds)
        self._cache_cost = 0.0
        # while zooming or dragging, that pixmap is moved and stretched to follow the mouse at once;
        # the map is drawn again when the movement pauses
        self._moving = False
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settle)
        self._no_foreground = False
        # full facility card shown on hover; set by the main window (it knows inspections etc.)
        self.card_provider: Callable[[int], str] | None = None
        self._hover_fid: object = None  # facility id, or ("incident", id)
        self._incidents: list[_IncidentMarker] = []
        self._due: list[int] = []  # facilities ringed by the inspection plan
        self._pulse = 0
        # the pulse is painted over the cached scene: no scene change, no slow redraw
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(350)
        self._pulse_timer.timeout.connect(self._next_pulse)
        self.home_button = self._map_button("home", self.fit_country)
        self.zoom_in_button = self._map_button("in", lambda: self.zoom_by(ZOOM_STEP))
        self.zoom_out_button = self._map_button("out", lambda: self.zoom_by(1 / ZOOM_STEP))
        for b in (self.zoom_in_button, self.zoom_out_button):
            b.setAutoRepeat(True)  # keep it pressed to go on
        self.hint = QLabel(self)  # what to click on, while a place is picked
        self.hint.setObjectName("MapHint")
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hint.hide()
        self.scene().changed.connect(self._invalidate_cache)
        self._draw_base()
        self.setSceneRect(self.scene().itemsBoundingRect().adjusted(-300_000, -300_000, 300_000, 300_000))

    def _map_button(self, kind: str, slot) -> QToolButton:
        b = QToolButton(self)
        b.setObjectName(f"map_{kind}")
        b.setIcon(_map_icon(kind))
        b.setIconSize(b.iconSize() * 1.3)
        b.setStyleSheet(
            f"QToolButton {{ background: {theme.css('legend_bg')}; padding: 4px;"
            f" border: 1px solid {theme.css('legend_border')}; border-radius: 6px; }}"
            f"QToolButton:hover {{ border-color: {theme.css('marker_sel')}; }}")
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b.setToolTip(tr(f"map_{kind}_tip"))
        b.setAccessibleName(tr(f"map_{kind}_tip"))
        b.clicked.connect(slot)
        return b

    # ---------------------------------------------------------------- base map
    def _draw_base(self) -> None:
        sc = self.scene()
        pen = QPen(theme.color("border"), 0.8)
        pen.setCosmetic(True)
        for ring in geo.outline():
            item = QGraphicsPolygonItem(QPolygonF([project(lat, lon) for lon, lat in ring]))
            item.setPen(pen)
            item.setBrush(theme.color("land"))
            item.setZValue(0)
            sc.addItem(item)
            self._land_rect = self._land_rect.united(item.boundingRect())
        # labels are placed in list order, so main cities win over towns
        main_font, town_font = QFont(), QFont()
        main_font.setPointSizeF(9 * theme.scale() / 100)
        main_font.setBold(True)
        town_font.setPointSizeF(8 * theme.scale() / 100)
        for pl in geo.places():
            main = pl.rank == 1
            r = 3.0 if main else 2.0
            dot = QGraphicsEllipseItem(-r, -r, 2 * r, 2 * r)
            dot.setBrush(theme.color("city_dot" if main else "town_dot"))
            dot.setPen(Qt.NoPen)
            dot.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            dot.setPos(project(pl.lat, pl.lon))
            dot.setZValue(2)
            sc.addItem(dot)
            self._city_dots.append(dot)
            t = QGraphicsSimpleTextItem(pl.name(language()))
            t.setFont(main_font if main else town_font)
            t.setBrush(theme.color("city" if main else "town"))
            t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            t.setPos(project(pl.lat, pl.lon))
            t.setZValue(3)
            sc.addItem(t)
            self._labels.append(t)
        # graticule: above the land fill, below every label and marker
        self._grid = QGraphicsPathItem()
        gpen = QPen(theme.color("grid"), 0.8)
        gpen.setCosmetic(True)
        self._grid.setPen(gpen)
        self._grid.setZValue(0.5)
        sc.addItem(self._grid)
        self._pop_item: QGraphicsPixmapItem | None = None  # built on first use
        self._site_items: list[QGraphicsRectItem] | None = None
        self._overlay_items: list[QGraphicsItem] = []
        self._mobile_items: list[QGraphicsItem] = []
        self._road_levels: dict[int, list[_RoadItem]] = {}  # tiles per level of detail, built on first use
        self._marker_xy = np.empty((0, 2))  # scene positions of the facilities and incidents
        self._plan_items: list[QGraphicsItem] = []

    def set_overlays(self, overlays) -> None:
        """Imported layers (HotSpot contours ...): translucent areas, lines and points, with labels."""
        for it in self._overlay_items:
            self.scene().removeItem(it)
        self._overlay_items = []
        label_font = QFont()
        label_font.setPointSize(8)
        label_font.setBold(True)
        for ov in overlays:
            if not ov.visible:
                continue
            for s in ov.shapes:
                color = QColor(s.color or "#e03131")
                pen = QPen(color, 2)
                pen.setCosmetic(True)
                if s.kind == "point":
                    lon, lat = s.parts[0][0]
                    it = QGraphicsEllipseItem(-5, -5, 10, 10)
                    it.setFlag(QGraphicsItem.ItemIgnoresTransformations)
                    it.setPos(project(lat, lon))
                    it.setBrush(color)
                    it.setPen(QPen(QColor("#ffffff"), 1))
                    anchor = project(lat, lon)
                else:
                    path = QPainterPath()
                    for part in s.parts:
                        pts = [project(lat, lon) for lon, lat in part]
                        path.moveTo(pts[0])
                        for p in pts[1:]:
                            path.lineTo(p)
                        if s.is_area:
                            path.closeSubpath()
                    it = QGraphicsPathItem(path)
                    it.setPen(pen)
                    fill = QColor(color)
                    fill.setAlpha(45 if s.is_area else 0)
                    it.setBrush(fill if s.is_area else Qt.NoBrush)
                    top = min((p for part in s.parts for p in part), key=lambda p: -p[1])
                    anchor = project(top[1], top[0])
                it.setZValue(0.7)
                it.setToolTip(f"<b>{s.name or ov.name}</b><br>{ov.name}")
                self.scene().addItem(it)
                self._overlay_items.append(it)
                if s.name:
                    t = QGraphicsSimpleTextItem(s.name)
                    t.setFont(label_font)
                    t.setBrush(color.lighter(130) if theme.is_dark() else color.darker(130))
                    t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
                    t.setPos(anchor)
                    br = t.boundingRect()
                    t.setTransform(QTransform.fromTranslate(-br.width() / 2, -br.height() - 2))
                    t.setZValue(6)
                    self.scene().addItem(t)
                    self._overlay_items.append(t)

    def set_mobile_locations(self, rows) -> None:
        """Latest field location of each mobile source (triangles), from the source history."""
        for it in self._mobile_items:
            self.scene().removeItem(it)
        self._mobile_items = []
        tri = QPolygonF([QPointF(0, -7), QPointF(6.5, 5), QPointF(-6.5, 5)])
        for r in rows:
            if r["lat"] is None:
                continue
            it = QGraphicsPolygonItem(tri)
            it.setBrush(QColor("#e8590c"))
            it.setPen(QPen(theme.color("marker_pen"), 1))
            it.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            it.setPos(project(r["lat"], r["lon"]))
            it.setZValue(9)
            it.setToolTip(f"<b>{r['nuclide']} {r['serial']}</b><br>{r['facility']}<br>{r['ts'][:16].replace('T', ' ')}"
                          + (f"<br>{r['note']}" if r["note"] else ""))
            it.setVisible(self._layers["mobile"])
            self.scene().addItem(it)
            self._mobile_items.append(it)

    def set_incidents(self, rows) -> None:
        """Open incidents: (incident id, lat, lon, hover card html)."""
        for it in self._incidents:
            self.scene().removeItem(it)
        self._incidents = []
        for iid, lat, lon, card in rows:
            it = _IncidentMarker(iid, lat, lon, card)
            self.scene().addItem(it)
            self._incidents.append(it)
        self._index_markers()
        if self._incidents:
            self._pulse_timer.start()
        else:
            self._pulse_timer.stop()

    def _index_markers(self) -> None:
        points = [m.pos() for m in (*self._markers.values(), *self._incidents)]
        self._marker_xy = np.array([(p.x(), p.y()) for p in points]).reshape(-1, 2)

    def _marker_at(self, pos: QPoint) -> _Marker | _IncidentMarker | None:
        """Facility or incident under the mouse. Asked on every mouse move, so the scene is searched
        only when one of them is close enough."""
        p = self.mapToScene(pos)
        reach = (HIT_PX / 2 + 1) / self.transform().m11()
        if not (np.abs(self._marker_xy - (p.x(), p.y())).max(axis=1) <= reach).any():
            return None
        item = self.itemAt(pos)
        return item if isinstance(item, (_Marker, _IncidentMarker)) else None

    def set_due(self, facility_ids) -> None:
        """Ring these facilities (inspection plan); drawn over the cached scene."""
        self._due = [fid for fid in facility_ids if fid in self._markers]
        self.viewport().update()

    def due_ids(self) -> list[int]:
        return list(self._due)

    def _draw_due(self, painter: QPainter) -> None:
        if not self._due:
            return
        pen = QPen(QColor("#1c7ed6"), 3, Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        for fid in self._due:
            if fid not in self._markers:  # deleted meanwhile
                continue
            if self._markers[fid].isVisible():
                c = QPointF(self.mapFromScene(self._markers[fid].pos()))
                painter.drawEllipse(c, MARKER_PX, MARKER_PX)

    def fit_incidents(self) -> None:
        """All open incidents in view (a close view for a single one)."""
        if not self._incidents:
            return
        if len(self._incidents) == 1:
            lat, lon = unproject(self._incidents[0].pos())
            self.zoom_to(Facility(name="", lat=lat, lon=lon), 3000)
            return
        r = QRectF(self._incidents[0].pos(), self._incidents[0].pos())
        for it in self._incidents[1:]:
            r = r.united(QRectF(it.pos(), it.pos()))
        self._fit(r, 30_000)

    def fit_facilities(self, facility_ids) -> None:
        """These facilities in view; the whole country when they are spread over much of it."""
        points = [self._markers[fid].pos() for fid in facility_ids if fid in self._markers]
        if not points:
            return
        r = QPolygonF(points).boundingRect()
        size = max(r.width(), r.height())
        if size > self._land_rect.width() / 2:
            self.fit_country()
        else:
            self._fit(r, size * 0.15 + 3000)

    def _fit(self, rect: QRectF, margin: float) -> None:
        """Bring a part of the map into view beside the legend, so that nothing in it is under it."""
        rect = rect.adjusted(-margin, -margin, margin, margin)

        def fit() -> None:
            legend = self._legend_rect().width() + 20
            free = max(self.viewport().width() - legend, 100)
            room = legend * max(rect.width() / free, rect.height() / self.viewport().height())
            self.fitInView(rect.adjusted(*((0, 0, room, 0) if language() == "ar" else (-room, 0, 0, 0))),
                           Qt.KeepAspectRatio)

        self._aim(fit, all_of_it=True)
        self._view_changed()

    def _aim(self, view: Callable[[], None], all_of_it: bool = False) -> None:
        """Move the view, and follow the size of the map until the view is moved otherwise: another page
        was shown and gets its size only then, or a panel opens. Once drawn, a view keeps its scale and
        its middle; with ``all_of_it`` everything in it stays in view."""
        view()
        middle = self.mapToScene(self.viewport().rect().center())
        self._again = view
        self._stay = None if all_of_it else lambda: self.centerOn(middle)
        self._aimed = self._view_key()

    def incident_ids(self) -> list[int]:
        return [it.incident_id for it in self._incidents]

    def _next_pulse(self) -> None:
        self._pulse = (self._pulse + 1) % 4
        self.viewport().update()

    def _draw_pulse(self, painter: QPainter) -> None:
        for it in self._incidents:
            c = QPointF(self.mapFromScene(it.pos()))
            for k in range(2):
                step = (self._pulse + 2 * k) % 4
                color = QColor(INCIDENT_COLOR)
                color.setAlpha(220 - 50 * step)
                painter.setPen(QPen(color, 2.5))
                painter.setBrush(Qt.NoBrush)
                r = INCIDENT_PX / 2 + 5 + 5 * step
                painter.drawEllipse(c, r, r)

    def fit_overlay(self, ov) -> None:
        b = ov.bounds()
        if not b:
            return
        lo_lon, lo_lat, hi_lon, hi_lat = b
        r = QRectF(project(hi_lat, lo_lon), project(lo_lat, hi_lon)).normalized()
        self._fit(r, max(r.width(), r.height()) * 0.25 + 500)

    def _sites_items(self) -> list[QGraphicsRectItem]:
        """Small squares for the OpenStreetMap sites, coloured by type (built on first use)."""
        if self._site_items is None:
            from ..geo.sites import index
            idx = index()
            pen = QPen(QColor("#ffffff"), 1)
            self._site_items = []
            for i in range(len(idx)):
                s = idx.site(i)
                it = QGraphicsRectItem(-3.5, -3.5, 7, 7)
                it.setBrush(site_color(s.type))
                it.setPen(pen)
                it.setFlag(QGraphicsItem.ItemIgnoresTransformations)
                it.setPos(project(s.lat, s.lon))
                it.setZValue(4)
                it.setToolTip(f"<b>{s.name(language()) or tr('unnamed')}</b><br>{tr('site_' + s.type)}")
                self.scene().addItem(it)
                self._site_items.append(it)
        return self._site_items

    def _road_tiles(self, detail: int) -> list[_RoadItem]:
        """The roads at one level of detail (road_layer.DETAILS), built on first use."""
        if detail not in self._road_levels:
            from ..geo.roads import network
            net = network()
            x = net.lon.astype(float) * (M_PER_DEG * COS0)
            y = -net.lat.astype(float) * M_PER_DEG
            style = ROAD_STYLE_DARK if theme.is_dark() else ROAD_STYLE
            pens = []
            for colour, width, _min_scale in style:
                pen = QPen(QColor(colour), width if detail else 1.0)
                pen.setCosmetic(True)
                pen.setCapStyle(Qt.FlatCap)  # round ends and joins take three times as long
                pen.setJoinStyle(Qt.BevelJoin)
                pens.append(pen)
            # room for the line width (2 px) where this level is shown the smallest
            margin = 2 / (road_layer.DETAILS[detail - 1].max_scale if detail else SCALE_RANGE[0])
            items = []
            for c, path in road_layer.tiles(x, y, net.edge_start, net.edge_class, road_layer.DETAILS[detail]):
                it = _RoadItem(path, margin)
                it.setPen(pens[c])
                it.setZValue(0.4 - c * 0.01)  # main roads over minor ones
                it.setData(0, style[c][2])
                it.setVisible(False)
                self.scene().addItem(it)
                items.append(it)
            self._road_levels[detail] = items
        return self._road_levels[detail]

    def _update_roads(self) -> None:
        scale = self.transform().m11()
        detail = road_layer.detail_for(scale) if self._layers["roads"] else None
        if detail is not None:
            self._road_tiles(detail)
        for d, items in self._road_levels.items():
            for it in items:
                it.setVisible(d == detail and scale >= it.data(0))

    def clear_plan(self) -> None:
        for it in self._plan_items:
            self.scene().removeItem(it)
        self._plan_items = []

    def show_plan(self, routes, points, fit: bool = True) -> None:
        """Response plan: routes [(path [(lat, lon)], colour, dashed)] and points [(lat, lon, label, colour)]."""
        self.clear_plan()
        rect = QRectF()
        for path_pts, color, dashed in routes:
            path = QPainterPath()
            pts = [project(la, lo) for la, lo in path_pts]
            path.moveTo(pts[0])
            for p in pts[1:]:
                path.lineTo(p)
            halo = QGraphicsPathItem(path)
            hp = QPen(theme.color("panel_bg"), 6)
            hp.setCosmetic(True)
            halo.setPen(hp)
            halo.setZValue(7)
            it = QGraphicsPathItem(path)
            pen = QPen(QColor(color), 3, Qt.DashLine if dashed else Qt.SolidLine)
            pen.setCosmetic(True)
            it.setPen(pen)
            it.setZValue(7.1)
            for x in (halo, it):
                self.scene().addItem(x)
                self._plan_items.append(x)
            rect = rect.united(path.boundingRect())
        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        for lat, lon, label, color in points:
            dot = QGraphicsEllipseItem(-7, -7, 14, 14)
            dot.setBrush(QColor(color))
            dot.setPen(QPen(QColor("#ffffff"), 2))
            dot.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            dot.setPos(project(lat, lon))
            dot.setZValue(11)
            dot.setToolTip(label)
            t = QGraphicsSimpleTextItem(label)
            t.setFont(font)
            t.setBrush(theme.color("legend_fg"))
            t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            t.setPos(project(lat, lon))
            t.setTransform(QTransform.fromTranslate(9, -8))
            t.setZValue(11)
            for x in (dot, t):
                self.scene().addItem(x)
                self._plan_items.append(x)
            p = project(lat, lon)
            rect = rect.united(QRectF(p.x() - 1, p.y() - 1, 2, 2))
        if fit and not rect.isNull():
            self._fit(rect, max(rect.width(), rect.height()) * 0.15 + 300)

    def _update_sites(self) -> None:
        if not self._layers["sites"] and self._site_items is None:
            return
        show = self._layers["sites"] and self.transform().m11() >= SITE_MIN_SCALE
        if show or self._site_items is not None:
            for it in self._sites_items():
                it.setVisible(show)

    def _population_item(self) -> QGraphicsPixmapItem:
        """Density overlay: people per km², log colour scale, transparent where empty."""
        if self._pop_item is None:
            from ..geo.population import grid
            g, x0, y0, res = grid().density_grid(POP_BLOCK)
            km2 = (res * M_PER_DEG / 1000) ** 2 * math.cos(math.radians(27))
            dens = g / km2
            t = np.clip(np.log10(np.maximum(dens, 1e-9)) / 4.0, 0, 1)  # 1 .. 10 000 people/km²
            rgba = np.zeros(g.shape + (4,), np.uint8)
            rgba[..., 0] = (120 + 120 * t).astype(np.uint8)
            rgba[..., 1] = (60 * (1 - t)).astype(np.uint8)
            rgba[..., 2] = (200 - 120 * t).astype(np.uint8)
            rgba[..., 3] = np.where(dens >= 1, (90 + 140 * t), 0).astype(np.uint8)
            h, w = g.shape
            img = QImage(rgba.tobytes(), w, h, 4 * w, QImage.Format_RGBA8888).copy()
            item = QGraphicsPixmapItem(QPixmap.fromImage(img))
            item.setTransformationMode(Qt.FastTransformation)
            item.setPos(project(y0, x0))
            item.setTransform(QTransform.fromScale(res * M_PER_DEG * COS0, res * M_PER_DEG))
            item.setZValue(0.3)
            self.scene().addItem(item)
            self._pop_item = item
        return self._pop_item

    def set_layer(self, name: str, on: bool) -> None:
        self._layers[name] = on
        for d in self._city_dots:
            d.setVisible(self._layers["cities"])
        self._grid.setVisible(self._layers["grid"])
        for it in self._mobile_items:
            it.setVisible(self._layers["mobile"])
        if self._layers["population"] or self._pop_item is not None:
            self._population_item().setVisible(self._layers["population"])
        self._update_sites()
        self._update_roads()
        self._declutter_scale = None
        self._declutter()
        self.viewport().update()

    def layer(self, name: str) -> bool:
        return self._layers[name]

    def _view_changed(self) -> None:
        self._moving = False
        self._settle_timer.stop()
        self._declutter()
        self._update_grid()
        self._update_sites()
        self._update_roads()

    def _update_grid(self) -> None:
        """Rebuild the latitude / longitude lines for the visible area."""
        deg_per_px = 1.0 / (self.transform().m11() * M_PER_DEG)
        step = next((s for s in reversed(GRID_STEPS) if s / deg_per_px >= GRID_PX), GRID_STEPS[0])
        r = self.mapToScene(self.viewport().rect()).boundingRect()
        lat_top, lon_left = unproject(r.topLeft())
        lat_bot, lon_right = unproject(r.bottomRight())
        lats = [i * step for i in range(math.ceil(lat_bot / step), math.floor(lat_top / step) + 1)]
        lons = [i * step for i in range(math.ceil(lon_left / step), math.floor(lon_right / step) + 1)]
        path = QPainterPath()
        for lon in lons:
            path.moveTo(project(lat_top, lon))
            path.lineTo(project(lat_bot, lon))
        for lat in lats:
            path.moveTo(project(lat, lon_left))
            path.lineTo(project(lat, lon_right))
        self._grid.setPath(path)
        self._grid_lats, self._grid_lons, self._grid_step = lats, lons, step

    def _declutter(self) -> None:
        """Hide labels that collide with a more important label or a facility marker.

        Labels ignore the view transform, so collisions depend only on the zoom
        level, not on panning: rerun only when the scale changes.
        """
        scale = self.transform().m11()
        if scale == self._declutter_scale:
            return
        self._declutter_scale = scale
        h = MARKER_PX / 2 + 1
        placed = []
        for m in self._markers.values():
            c = self.mapFromScene(m.pos())
            placed.append(QRectF(c.x() - h, c.y() - h, 2 * h, 2 * h))
        placed += self._overlay_rects()
        for t in self._labels:
            c = self.mapFromScene(t.pos())
            br = t.boundingRect()
            w, ht = br.width(), br.height()
            t.setVisible(False)
            if not self._layers["cities"]:
                continue
            # beside the dot: right, left, above, below; then further out, clear of
            # a facility marker drawn on top of the city
            offsets = [(5, -ht / 2), (-w - 5, -ht / 2), (-w / 2, -ht - 3), (-w / 2, 3),
                       (MARKER_PX - 2, -ht / 2), (-w - MARKER_PX + 2, -ht / 2),
                       (-w / 2, -ht - MARKER_PX / 2 - 2), (-w / 2, MARKER_PX / 2 + 2)]
            for dx, dy in offsets:
                r = QRectF(c.x() + dx - 3, c.y() + dy - 2, w + 6, ht + 4)
                if not any(r.intersects(p) for p in placed):
                    t.setTransform(QTransform.fromTranslate(dx, dy))
                    t.setVisible(True)
                    placed.append(r)
                    break

    def _legend_rect(self) -> QRectF:
        if not self.legend:
            return QRectF()
        w, h, pad = 170, 28 + 20 * (len(LEVELS) + self._has_empty_facilities), 10
        k = theme.scale() / 100
        if self._layers["population"]:
            h += 52
        if self._layers["sites"]:
            h += 22 + 18 * len(SITE_LEGEND)
        w, h = round(w * k), round(h * k)
        # as wide as its longest line, whatever the language and the text size
        if self._has_empty_facilities:
            w = max(w, math.ceil(QFontMetricsF(self.font()).horizontalAdvance(tr("no_sources")) + 42 * k))
        if self._layers["sites"]:
            font = QFont(self.font())
            font.setPointSizeF(8 * k)
            font.setBold(True)
            w = max(w, math.ceil(QFontMetricsF(font).horizontalAdvance(self._sites_title())) + 20)
        x = pad if language() != "ar" else self.viewport().width() - w - pad
        return QRectF(x, self.viewport().height() - h - pad, w, h)

    def _sites_title(self) -> str:
        hint = " — " + tr("sites_zoom_hint") if self.transform().m11() < SITE_MIN_SCALE else ""
        return tr("sites_legend") + hint

    def _overlay_rects(self) -> list[QRectF]:
        """Viewport areas covered by the legend and the scale bar."""
        vw, vh = self.viewport().width(), self.viewport().height()
        bar = QRectF(vw - 280, vh - 50, 280, 50) if language() != "ar" else QRectF(0, vh - 50, 280, 50)
        return [self._legend_rect(), bar]

    def _place_buttons(self) -> None:
        """Top corner away from the latitude labels (left in Arabic, right otherwise)."""
        vp = self.viewport().geometry()
        y = vp.top() + 26
        for b in (self.home_button, self.zoom_in_button, self.zoom_out_button):
            b.adjustSize()
            b.move(vp.left() + 8 if language() == "ar" else vp.right() - b.width() - 8, y)
            b.raise_()
            y += b.height() + 4
        # the hint keeps clear of the coast (most facilities are there), the legend and the scale bar
        self.hint.adjustSize()
        legend, bar = self._overlay_rects()
        left, right = (0, legend.left()) if language() == "ar" else (legend.right(), vp.width())
        x = min(max(8, round((left + right - self.hint.width()) / 2)), vp.width() - self.hint.width() - 8)
        self.hint.move(vp.left() + x, vp.bottom() - round(bar.height()) - self.hint.height() - 8)
        self.hint.raise_()

    def resizeEvent(self, ev):  # noqa: N802
        whole = self._home_view is not None and self._home_view == self._view_key()
        again = None
        if self._aimed == self._view_key():
            again = self._again if self._unseen else self._stay or self._again
        super().resizeEvent(ev)
        self._place_buttons()
        if whole:  # the whole country keeps filling the map when the window or a panel changes size
            self.fit_country()
        elif again:
            again()
            self._aimed = self._view_key()
        self._declutter_scale = None
        self._view_changed()

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        super().scrollContentsBy(dx, dy)
        if not self._moving:  # else when the movement pauses
            self._update_grid()

    # ---------------------------------------------------------------- data
    def set_facilities(self, items: list[tuple[Facility, FacilityRisk]]) -> None:
        self._has_empty_facilities = any(not is_ranked(fac) for fac, _ in items)
        for m in self._markers.values():
            self.scene().removeItem(m)
        self._markers.clear()
        for fac, risk in items:
            m = _Marker(fac, risk)
            m.setVisible(self._is_shown(fac.id))
            self.scene().addItem(m)
            self._markers[fac.id] = m
        self._index_markers()
        self._declutter_scale = None
        self._declutter()
        if self._selected not in self._markers:
            self._selected = None
        elif self._selected is not None:
            self._markers[self._selected].set_selected(True)

    def show_only(self, facility_ids: set[int] | None) -> None:
        """These facilities alone (``None``: all of them), and always the selected one."""
        self._shown = facility_ids
        for fid, m in self._markers.items():
            m.setVisible(self._is_shown(fid))

    def _is_shown(self, fid: int) -> bool:
        return self._shown is None or fid in self._shown or fid == self._selected

    def select(self, facility_id: int | None) -> None:
        before, self._selected = self._selected, facility_id
        for fid in (before, facility_id):
            if fid in self._markers:
                self._markers[fid].set_selected(fid == facility_id)
                self._markers[fid].setVisible(self._is_shown(fid))

    def show_cordon(self, fac: Facility | None, radius_m: float | None, zoom: bool = True) -> None:
        for it in self._cordons:
            self.scene().removeItem(it)
        self._cordons.clear()
        if fac is None or not radius_m:
            return
        c = project(fac.lat, fac.lon)
        rx = radius_m * COS0 / math.cos(math.radians(fac.lat))
        ry = radius_m
        pen = QPen(QColor("#c92a2a"), 2, Qt.DashLine)
        pen.setCosmetic(True)
        circle = QGraphicsEllipseItem(QRectF(c.x() - rx, c.y() - ry, 2 * rx, 2 * ry))
        circle.setPen(pen)
        circle.setBrush(QColor(224, 49, 49, 45))
        circle.setZValue(5)
        self.scene().addItem(circle)
        self._cordons.append(circle)
        lbl = QGraphicsSimpleTextItem(pop_label(int(radius_m)))
        lbl.setBrush(QColor("#c92a2a"))
        lbl.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        lbl.setPos(QPointF(c.x(), c.y() - ry))
        lbl.setZValue(6)
        self.scene().addItem(lbl)
        self._cordons.append(lbl)
        if zoom:
            around = circle.rect().adjusted(-3 * rx, -3 * ry, 3 * rx, 3 * ry)
            self._aim(lambda: self.fitInView(around, Qt.KeepAspectRatio))
            self._view_changed()

    def center_on(self, fac: Facility) -> None:
        self._aim(lambda: self.centerOn(project(fac.lat, fac.lon)))

    def zoom_to(self, fac: Facility, radius_m: float = ZOOM_RADIUS_M) -> None:
        """Close view of a facility: about ``radius_m`` around it fills the map."""
        c = project(fac.lat, fac.lon)
        rx = radius_m * COS0 / math.cos(math.radians(fac.lat))
        around = QRectF(c.x() - rx, c.y() - radius_m, 2 * rx, 2 * radius_m)
        self._aim(lambda: self.fitInView(around, Qt.KeepAspectRatio))
        self._view_changed()

    def start_like(self, other: RiskMapView) -> None:
        """Open with the part of the map that ``other`` shows (the whole country is where a map opens)."""
        if other._home_view != other._view_key():
            scale, centre = other.transform(), other.mapToScene(other.viewport().rect().center())
            self._aim(lambda: (self.setTransform(scale), self.centerOn(centre)))

    def fit_country(self) -> None:
        # the national outline only: the graticule path grows with the view
        r = self._land_rect.adjusted(-40_000, -40_000, 40_000, 40_000)
        self._again = None
        self.fitInView(r, Qt.KeepAspectRatio)
        self._view_changed()
        self._home_view = self._view_key()

    def picking(self) -> bool:
        return self._picking

    def _stop_picking(self) -> None:
        self.set_picking(False)
        self.pickingCancelled.emit()

    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._unseen = True
        if self._picking and self.window().isVisible():  # another page (not the screen lock)
            self._stop_picking()

    def _view_key(self) -> tuple[float, int, int]:
        return self.transform().m11(), self.horizontalScrollBar().value(), self.verticalScrollBar().value()

    def set_picking(self, on: bool, hint: str = "") -> None:
        """Wait for a click on a place; ``hint`` stays over the map until then."""
        self._picking = on
        self.hint.setText(hint)
        self.hint.setVisible(on)
        self._place_buttons()
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.viewport().setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)

    # ---------------------------------------------------------------- events
    def wheelEvent(self, ev):  # noqa: N802
        delta = ev.angleDelta().y()
        if delta:  # a wheel notch is 120; touch pads send many small steps
            self._zoom_step(ZOOM_STEP ** (max(-240, min(240, delta)) / 120), ev.position())
        ev.accept()

    def _zoom_step(self, factor: float, at: QPointF) -> None:
        """Zoom, keeping the place at this point of the viewport where it is."""
        scale = self.transform().m11()
        target = max(SCALE_RANGE[0], min(SCALE_RANGE[1], scale * factor))
        if target != scale:
            self._again = None
            self._start_moving()
            place = self.viewportTransform().inverted()[0].map(at)
            self.scale(target / scale, target / scale)
            off = self.viewportTransform().map(place) - at
            across, down = self.horizontalScrollBar(), self.verticalScrollBar()
            # the horizontal bar runs the other way in a right-to-left window
            across.setValue(across.value() + round(-off.x() if self.isRightToLeft() else off.x()))
            down.setValue(down.value() + round(off.y()))
            self.viewport().update()

    def zoom_by(self, factor: float) -> None:
        """Zoom around the centre of the map (the + / - buttons and keys)."""
        self._zoom_step(factor, QRectF(self.viewport().rect()).center())

    def _start_moving(self) -> None:
        """The view is about to be zoomed or dragged: follow with the last picture of the map, and
        draw it again after a pause. A long movement gets a new picture from time to time."""
        if self._cache is None:
            return
        age = time.monotonic() - self._cache_time
        if self._moving and age > max(0.15, 5 * self._cache_cost):
            self._view_changed()
            self._render_scene()
        self._moving = True
        self._settle_timer.start()

    def _settle(self) -> None:
        self._view_changed()
        self.viewport().update()

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            if self._picking:
                lat, lon = unproject(self.mapToScene(ev.position().toPoint()))
                self.set_picking(False)
                self.locationPicked.emit(lat, lon)
                return
            item = self._marker_at(ev.position().toPoint())
            if isinstance(item, _Marker):
                self.facilityClicked.emit(item.facility_id)
                return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and not self._picking:
            item = self._marker_at(ev.position().toPoint())
            if isinstance(item, _Marker):
                self.facilityDoubleClicked.emit(item.facility_id)
                return
        super().mouseDoubleClickEvent(ev)

    def viewportEvent(self, ev):  # noqa: N802
        if ev.type() == QEvent.ToolTip and self.card_provider is not None:
            item = self._marker_at(ev.pos())
            html = ""
            if isinstance(item, _IncidentMarker):
                html = item.card
            elif isinstance(item, _Marker):
                html = self.card_provider(item.facility_id)
            if html:
                QToolTip.showText(ev.globalPos(), html, self.viewport())
                return True
        return super().viewportEvent(ev)

    def contextMenuEvent(self, ev):  # noqa: N802
        item = self._marker_at(ev.pos())
        if isinstance(item, _IncidentMarker) and not self._picking:
            self.incidentMenuRequested.emit(item.incident_id, ev.globalPos())
            return
        if isinstance(item, _Marker) and not self._picking:
            self.facilityMenuRequested.emit(item.facility_id, ev.globalPos())
            return
        super().contextMenuEvent(ev)

    def mouseMoveEvent(self, ev):  # noqa: N802
        lat, lon = unproject(self.mapToScene(ev.position().toPoint()))
        self.cursorMoved.emit(lat, lon)
        self._cursor = ev.position()
        self._hover_card(ev)
        self.viewport().update()
        if ev.buttons() & Qt.LeftButton and self.dragMode() == QGraphicsView.ScrollHandDrag:
            self._start_moving()
        super().mouseMoveEvent(ev)

    def _hover_card(self, ev) -> None:
        """Show the facility card as soon as the mouse reaches a facility (no tooltip delay)."""
        item = None if ev.buttons() else self._marker_at(ev.position().toPoint())
        key: object = None
        if not ev.buttons():
            if isinstance(item, _IncidentMarker):
                key = ("incident", item.incident_id)
            elif isinstance(item, _Marker):
                key = item.facility_id
        if key == self._hover_fid:
            return
        self._hover_fid = key
        if not ev.buttons() and not self._picking:
            self.viewport().setCursor(Qt.OpenHandCursor if key is None else Qt.PointingHandCursor)
        html = ""
        if isinstance(item, _IncidentMarker) and key is not None:
            html = item.card
        elif isinstance(key, int) and self.card_provider is not None:
            html = self.card_provider(key)
        if html:
            QToolTip.showText(ev.globalPosition().toPoint(), html, self.viewport())
        else:
            QToolTip.hideText()

    def leaveEvent(self, ev):  # noqa: N802
        self._cursor = None
        self._hover_fid = None
        self.viewport().update()
        super().leaveEvent(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() == Qt.Key_Escape and self._picking:
            self._stop_picking()
            return
        if ev.key() in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus) and not ev.modifiers() & Qt.ControlModifier:
            self.zoom_by(1 / ZOOM_STEP if ev.key() == Qt.Key_Minus else ZOOM_STEP)
            return
        super().keyPressEvent(ev)

    # ---------------------------------------------------------------- drawing
    def _invalidate_cache(self, *_):
        self._cache_dirty = True
        self.viewport().update()

    def _view_position(self) -> tuple:
        t, vp = self.viewportTransform(), self.viewport()
        return (t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy(), vp.width(), vp.height(), vp.devicePixelRatioF())

    def _render_scene(self) -> None:
        """Draw the scene into the pixmap for the present view."""
        # the scene reports its changes a little later; take the report now, or the labels and
        # roads just switched for this view would have it drawn a second time
        QCoreApplication.sendPostedEvents(self.scene(), QEvent.MetaCall)
        began = time.monotonic()
        vp = self.viewport()
        dpr = vp.devicePixelRatioF()
        pm = QPixmap(max(1, round(vp.width() * dpr)), max(1, round(vp.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(self.renderHints())
        self._no_foreground = True
        try:
            self.render(p, QRectF(0, 0, vp.width(), vp.height()), vp.rect())
        finally:
            self._no_foreground = False
            p.end()
        self._cache, self._cache_key, self._cache_dirty = pm, self._view_position(), False
        self._cache_transform = self.viewportTransform()
        self._cache_time = time.monotonic()
        self._cache_cost = self._cache_time - began

    def _draw_moved_scene(self, painter: QPainter) -> None:
        """The last pixmap, moved and stretched to where the view is now."""
        moved = self._cache_transform.inverted()[0] * self.viewportTransform()
        painter.fillRect(self.viewport().rect(), self.backgroundBrush())
        painter.save()
        if abs(moved.m11() - 1) < 1e-9:  # dragged: whole device pixels keep it sharp
            dpr = self.viewport().devicePixelRatioF()
            moved = QTransform.fromTranslate(round(moved.dx() * dpr) / dpr, round(moved.dy() * dpr) / dpr)
        painter.setTransform(moved, True)
        painter.drawPixmap(0, 0, self._cache)
        painter.restore()

    def paintEvent(self, ev):  # noqa: N802
        """Scene from the cached pixmap (redrawn only when the view or the scene changed), then
        the legend, scale bar and crosshair on top."""
        self._unseen = False
        if self._cache is None or (not self._moving
                                   and (self._cache_dirty or self._cache_key != self._view_position())):
            self._render_scene()
        p = QPainter(self.viewport())
        if self._moving:
            self._draw_moved_scene(p)
        else:
            p.drawPixmap(0, 0, self._cache)
        p.setRenderHints(self.renderHints())
        self.drawForeground(p, QRectF(self.viewport().rect()))
        p.end()

    def drawForeground(self, painter: QPainter, rect) -> None:  # noqa: N802
        """What lies over the map (legend, scale, coordinates, pulse), in viewport pixels."""
        if self._no_foreground:
            return
        painter.save()
        painter.resetTransform()
        rtl = language() == "ar"
        if self.legend:
            self._draw_legend(painter, rtl)
        self._draw_scale_bar(painter, rtl)
        if self._layers["grid"]:
            self._draw_grid_labels(painter, rtl)
        self._draw_cursor(painter, rtl)
        self._draw_due(painter)
        self._draw_pulse(painter)
        painter.restore()

    def _draw_legend(self, painter: QPainter, rtl: bool) -> None:
        """In the bottom corner, on the side where the text starts."""
        k = theme.scale() / 100  # the boxes grow with the text
        lr = self._legend_rect()
        x, y, w, h, row = lr.x(), lr.y(), lr.width(), lr.height(), round(20 * k)
        painter.setPen(QPen(theme.color("legend_border")))
        painter.setBrush(theme.color("legend_bg"))
        painter.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
        painter.setPen(theme.color("legend_fg"))
        f = painter.font()
        f.setBold(True)
        painter.setFont(f)
        # AlignAbsolute: the text stays beside its symbol, whatever the direction of the window
        flags = Qt.AlignVCenter | Qt.AlignAbsolute | (Qt.AlignRight if rtl else Qt.AlignLeft)
        painter.drawText(QRectF(x + 8, y + 4 * k, w - 16, 18 * k), flags, tr("legend_title"))
        f.setBold(False)
        painter.setFont(f)
        entries = [(level(lv), LEVEL_COLORS[lv]) for lv in reversed(LEVELS)]
        if self._has_empty_facilities:
            entries.append((tr("no_sources"), "#868e96"))
        for i, (label, color) in enumerate(entries):
            yy = y + 24 * k + i * row
            sx = x + 10 if not rtl else x + w - 10 - 13 * k
            painter.setBrush(QColor(color))
            painter.setPen(QPen(theme.color("legend_border")))
            painter.drawEllipse(QRectF(sx, yy + 2 * k, 13 * k, 13 * k))
            painter.setPen(theme.color("legend_fg"))
            tx = QRectF(x + (30 * k if not rtl else 8), yy, w - 30 * k - 8, 18 * k)
            painter.drawText(tx, flags, label)
        if self._layers["population"]:
            yy = y + 24 * k + len(entries) * row + 4
            f.setBold(True)
            painter.setFont(f)
            painter.drawText(QRectF(x + 8, yy, w - 16, 16 * k), flags, tr("pop_legend"))
            f.setBold(False)
            painter.setFont(f)
            bar = QRectF(x + 10, yy + 18 * k, w - 20, 9)
            grad = QLinearGradient(bar.topLeft(), bar.topRight())
            lo, hi = QColor(120, 60, 200, 90), QColor(240, 0, 80, 230)
            grad.setColorAt(0, lo)
            grad.setColorAt(1, hi)
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawRect(bar)
            painter.setPen(theme.color("legend_fg"))
            small = QFont(f)
            small.setPointSizeF(7 * k)
            painter.setFont(small)
            # AlignAbsolute: the bar is not mirrored in RTL, so neither are its end labels
            lab = QRectF(bar.left(), bar.bottom() + 1, bar.width(), 12 * k)
            painter.drawText(lab, Qt.AlignLeft | Qt.AlignAbsolute, "1")
            painter.drawText(lab, Qt.AlignRight | Qt.AlignAbsolute, "10,000")
            painter.setFont(f)
        if self._layers["sites"]:
            yy = y + 24 * k + len(entries) * row + (56 * k if self._layers["population"] else 0)
            f.setBold(True)
            painter.setFont(f)
            small = QFont(f)
            small.setPointSizeF(8 * k)
            painter.setFont(small)
            painter.setPen(theme.color("legend_fg"))
            painter.drawText(QRectF(x + 8, yy, w - 16, 16 * k), flags, self._sites_title())
            for i, (key, _color) in enumerate(SITE_LEGEND):
                ry = yy + (18 + i * 18) * k
                sx = x + 12 if not rtl else x + w - 13 - 9 * k
                painter.setPen(QPen(QColor("#ffffff")))
                painter.setBrush(site_color(key[5:]))
                painter.drawRect(QRectF(sx, ry + 4 * k, 9 * k, 9 * k))
                painter.setPen(theme.color("legend_fg"))
                tx = QRectF(x + (30 * k if not rtl else 8), ry, w - 30 * k - 8, 16 * k)
                painter.drawText(tx, flags, tr(key))
            f.setBold(False)
            painter.setFont(f)

    def _tag(self, painter: QPainter, x: float, y: float, text: str, align: str) -> None:
        """Small white tag; ``x`` is its left edge, centre or right edge per ``align``."""
        fm = QFontMetricsF(painter.font())
        w, h = fm.horizontalAdvance(text) + 8, fm.height() + 2
        if align == "center":
            x -= w / 2
        elif align == "right":
            x -= w
        r = QRectF(x, y, w, h)
        whole = QRectF(self.viewport().rect()).contains(r)  # a number cut by the edge reads as another one
        if not whole or any(r.intersects(o) for o in self._overlay_rects()):
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("tag_bg"))
        painter.drawRoundedRect(r, 3, 3)
        painter.setPen(theme.color("tag_fg"))
        painter.drawText(r, Qt.AlignCenter, text)

    def _draw_grid_labels(self, painter: QPainter, rtl: bool) -> None:
        f = painter.font()
        f.setPointSizeF(8 * theme.scale() / 100)
        painter.setFont(f)
        dec = _decimals(self._grid_step)
        mid_lat, _ = unproject(self.mapToScene(self.viewport().rect().center()))
        for lon in self._grid_lons:
            x = self.mapFromScene(project(mid_lat, lon)).x()
            self._tag(painter, x, 2, f"{lon:.{dec}f}°E", "center")
        vw = self.viewport().width()
        for lat in self._grid_lats:
            y = self.mapFromScene(project(lat, 0)).y()
            if rtl:
                self._tag(painter, vw - 2, y - 8, f"{lat:.{dec}f}°N", "right")
            else:
                self._tag(painter, 2, y - 8, f"{lat:.{dec}f}°N", "left")

    def _draw_cursor(self, painter: QPainter, rtl: bool) -> None:
        """Crosshair and coordinate read-out under the mouse."""
        if self._cursor is None:
            return
        c = self._cursor
        vw, vh = self.viewport().width(), self.viewport().height()
        painter.setPen(QPen(theme.color("cross"), 1, Qt.DashLine))
        painter.drawLine(QPointF(0, c.y()), QPointF(vw, c.y()))
        painter.drawLine(QPointF(c.x(), 0), QPointF(c.x(), vh))

        if self._marker_at(c.toPoint()) is not None:
            return  # the facility card is shown instead; the read-out would sit underneath it
        scene_pt = self.mapToScene(c.toPoint())
        lat, lon = unproject(scene_pt)
        # LRI ... PDI keeps the Latin DMS run intact inside Arabic text
        lines = [f"{tr('cur_lat')}: {lat:.5f}° {tr('hemi_n')}   (⁦{dms(lat)}⁩)",
                 f"{tr('cur_lon')}: {lon:.5f}° {tr('hemi_e')}   (⁦{dms(lon)}⁩)"]
        place, dist = geo.nearest_place(lat, lon)
        km = f"{dist / 1000:.1f}" if dist < 10_000 else f"{dist / 1000:.0f}"
        lines.append(tr("cur_nearest", name=place.name(language()), km=km))
        f = painter.font()
        f.setPointSize(9)
        painter.setFont(f)
        fm = QFontMetricsF(f)
        w = max(fm.horizontalAdvance(t) for t in lines) + 16
        h = fm.height() * len(lines) + 10
        x = c.x() + 16 if c.x() + 16 + w < vw else c.x() - 16 - w
        y = c.y() + 16 if c.y() + 16 + h < vh else c.y() - 16 - h
        painter.setPen(QPen(theme.color("badge_border")))
        painter.setBrush(theme.color("badge_bg"))
        painter.drawRoundedRect(QRectF(x, y, w, h), 5, 5)
        painter.setPen(theme.color("badge_fg"))
        flags = Qt.AlignVCenter | (Qt.AlignRight if rtl else Qt.AlignLeft)
        for i, t in enumerate(lines):
            painter.drawText(QRectF(x + 8, y + 5 + i * fm.height(), w - 16, fm.height()), flags, t)

    def _draw_scale_bar(self, painter: QPainter, rtl: bool) -> None:
        # scene metres per pixel; true ground scale at the view centre's latitude
        lat, _ = unproject(self.mapToScene(self.viewport().rect().center()))
        m_per_px = math.cos(math.radians(lat)) / COS0 / self.transform().m11()
        target = 120 * m_per_px
        nice = 10 ** math.floor(math.log10(target))
        for k in (5, 2, 1):
            if k * nice <= target:
                nice *= k
                break
        px = nice / m_per_px
        text = pop_label(round(nice))
        x0 = self.viewport().width() - px - 20 if not rtl else 20
        y0 = self.viewport().height() - 20
        painter.setPen(QPen(theme.color("scale"), 2))
        painter.drawLine(QPointF(x0, y0), QPointF(x0 + px, y0))
        painter.drawLine(QPointF(x0, y0 - 5), QPointF(x0, y0 + 2))
        painter.drawLine(QPointF(x0 + px, y0 - 5), QPointF(x0 + px, y0 + 2))
        w = max(px, QFontMetricsF(painter.font()).horizontalAdvance(text) + 4)
        left = min(max(4.0, x0 + (px - w) / 2), self.viewport().width() - w - 4)
        painter.drawText(QRectF(left, y0 - 24, w, 20), Qt.AlignCenter, text)
