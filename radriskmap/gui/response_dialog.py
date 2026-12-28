"""Response plan for one facility: nearest hospital / fire / police station by road and candidate
staging points for responders outside the cordon, drawn on the map.

The window is not modal, so the map stays usable behind it."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..core.risk import CORDONS
from .forms import Field, FormScroll, close_button, field_grid, form_card, form_layout
from .i18n import fmt_km, language, tr
from .pages import heading_label, muted_label, plain_table, scaled, strong
from .widgets import ResizableDialog
from .map_view import site_color

DIRS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
STAGING_COLOR = "#2b8a3e"


def direction(deg: float) -> str:
    return tr("dir_" + DIRS[int((deg % 360 + 22.5) // 45) % 8])


def _fill(t: QTableWidget, rows) -> None:
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            it = QTableWidgetItem(v)
            if c == 0:
                strong(it, t)
            t.setItem(r, c, it)
    # every row in view, whatever the size of the text
    head = t.horizontalHeader()
    head.ensurePolished()
    t.setFixedHeight(head.sizeHint().height() + t.verticalHeader().length() + 2 * t.frameWidth())


class ResponseDialog(ResizableDialog):
    def __init__(self, window, facility):
        super().__init__(window)
        self.window = window
        self.fac = facility
        self.setWindowTitle(tr("resp_title", name=facility.name))
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(scaled(980), scaled(760))
        outer = form_layout(self, self.windowTitle())
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        outer.addWidget(FormScroll(body), 1)
        card, box = form_card()
        self.cordon = QComboBox()
        for k, m in CORDONS.items():
            self.cordon.addItem(tr(f"cordon_{k}"), m)
        current = window.cordon.currentData()
        self.cordon.setCurrentIndex(max(0, self.cordon.findData(current)) if current else 2)
        self.wind = QComboBox()
        self.wind.addItem(tr("resp_wind_unknown"), None)
        for i, d in enumerate(DIRS):
            self.wind.addItem(tr("dir_" + d), i * 45.0)
        box.addLayout(field_grid([[(Field(tr("cordon_label"), self.cordon), 1),
                                   (Field(tr("resp_wind"), self.wind), 1)]], 2))
        lay.addWidget(card)

        card, box = form_card()
        box.addWidget(heading_label(tr("resp_responders")))
        self.resp = plain_table([tr("resp_col_type"), tr("resp_col_name"), tr("resp_col_road"),
                                 tr("resp_col_line")], stretch=1)
        self.resp.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # as high as its rows
        box.addWidget(self.resp)
        lay.addWidget(card)
        card, box = form_card()
        box.addWidget(heading_label(tr("resp_staging")))
        self.stage = plain_table([tr("resp_col_point"), tr("resp_col_dir"), tr("resp_col_line"), tr("resp_col_road"),
                                  tr("resp_col_wind"), tr("resp_col_coord")], stretch=5)
        self.stage.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.stage)
        lay.addWidget(card)
        lay.addStretch()
        lay.addWidget(muted_label(tr("resp_note")))

        row = QHBoxLayout()
        show = QPushButton(tr("resp_show"))
        show.setObjectName("PrimaryCommand")
        show.clicked.connect(self.show_on_map)
        copy = QPushButton(tr("resp_copy"))
        copy.clicked.connect(self.copy_text)
        for b in (show, copy):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch()
        row.addWidget(close_button(self))
        outer.addLayout(row)

        self.cordon.currentIndexChanged.connect(lambda _: self.compute(draw=True))
        self.wind.currentIndexChanged.connect(lambda _: self.compute(draw=True))
        self.compute(draw=True)

    def compute(self, draw: bool) -> None:
        from ..geo import haversine_m
        from ..geo.roads import nearest_responders, network
        from ..geo.sites import RESPONDERS, index
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            f = self.fac
            self.responders = nearest_responders(round(f.lat, 6), round(f.lon, 6))
            self.points = network().staging_points(f.lat, f.lon, self.cordon.currentData(), self.wind.currentData())
        finally:
            QGuiApplication.restoreOverrideCursor()
        lang = language()
        rows = []
        for t in RESPONDERS:
            if t in self.responders:
                site, route = self.responders[t]
                road = ("≈ " if route.rough else "") + fmt_km(route.metres)
                straight = haversine_m(f.lat, f.lon, site.lat, site.lon)
            else:  # the main roads do not lead there: the nearest in a straight line
                hit = index().nearest(f.lat, f.lon, t)
                if not hit:
                    continue
                (site, straight), road = hit, "—"
            rows.append([tr("near_" + t), site.name(lang), road, fmt_km(straight)])
            nearer = index().nearer_unnamed(f.lat, f.lon, t, straight)
            if nearer:
                rows.append(["", tr("unnamed_check"), "—", fmt_km(nearer[1])])
        _fill(self.resp, rows)
        rows = []
        for i, p in enumerate(self.points, 1):
            wind = "—" if p.upwind is None else tr("resp_upwind" if p.upwind else "resp_crosswind")
            rows.append([f"S{i}", direction(p.bearing), fmt_km(p.distance_m),
                         fmt_km(p.route.metres) if p.route else "—", wind, f"\u2066{p.lat:.5f}, {p.lon:.5f}\u2069"])
        if not rows:
            rows = [["—", tr("resp_no_staging"), "", "", "", ""]]
        _fill(self.stage, rows)
        if draw:
            self.show_on_map()

    def show_on_map(self) -> None:
        m = self.window.map
        chosen = self.window.cordon  # the list above the map tells which cordon is drawn
        with QSignalBlocker(chosen):
            chosen.setCurrentIndex(chosen.findData(self.cordon.currentData()))
        m.show_cordon(self.fac, self.cordon.currentData(), zoom=False)
        routes = [(route.path, site_color(t).name(), False) for t, (_, route) in self.responders.items()]
        routes += [(p.route.path, STAGING_COLOR, True) for p in self.points if p.route]
        pts = [(p.lat, p.lon, f"S{i}", STAGING_COLOR) for i, p in enumerate(self.points, 1)]
        m.show_plan(routes, pts)
        self.window.tabs.setCurrentWidget(m)

    def copy_text(self) -> None:
        lines = [self.windowTitle(), f"{tr('cordon_label')} {self.cordon.currentText()}",
                 f"{tr('resp_wind')} {self.wind.currentText()}", "", tr("resp_responders")]
        for t in (self.resp, self.stage):
            if t is self.stage:
                lines += ["", tr("resp_staging")]
            for r in range(t.rowCount()):
                lines.append(" | ".join(t.item(r, c).text().strip("\u2066\u2069") for c in range(t.columnCount()) if t.item(r, c)))
        lines += ["", tr("resp_note")]
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.window.flash(tr("resp_copied"))
