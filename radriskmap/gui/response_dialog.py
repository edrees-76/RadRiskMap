"""Response plan for one facility: nearest hospital / fire / police station by road and candidate
staging points for responders outside the cordon, drawn on the map.

The window is not modal, so the map stays usable behind it."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialogButtonBox, QFormLayout, QGroupBox,
                               QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..core.risk import CORDONS
from .i18n import fmt_km, language, tr
from .widgets import ResizableDialog
from .map_view import site_color

DIRS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
STAGING_COLOR = "#2b8a3e"


def direction(deg: float) -> str:
    return tr("dir_" + DIRS[int((deg % 360 + 22.5) // 45) % 8])


def _table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _fill(t: QTableWidget, rows) -> None:
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            t.setItem(r, c, QTableWidgetItem(v))
    t.setMinimumHeight(min(60 + 30 * len(rows), 220))


class ResponseDialog(ResizableDialog):
    def __init__(self, window, facility):
        super().__init__(window)
        self.window = window
        self.fac = facility
        self.setWindowTitle(tr("resp_title", name=facility.name))
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(760, 640)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.cordon = QComboBox()
        for k, m in CORDONS.items():
            self.cordon.addItem(tr(f"cordon_{k}"), m)
        current = window.cordon.currentData()
        self.cordon.setCurrentIndex(max(0, self.cordon.findData(current)) if current else 2)
        form.addRow(tr("cordon_label"), self.cordon)
        self.wind = QComboBox()
        self.wind.addItem(tr("resp_wind_unknown"), None)
        for i, d in enumerate(DIRS):
            self.wind.addItem(tr("dir_" + d), i * 45.0)
        form.addRow(tr("resp_wind"), self.wind)
        lay.addLayout(form)

        g = QGroupBox(tr("resp_responders"))
        gl = QVBoxLayout(g)
        self.resp = _table([tr("resp_col_type"), tr("resp_col_name"), tr("resp_col_road"), tr("resp_col_line")])
        gl.addWidget(self.resp)
        lay.addWidget(g)
        g = QGroupBox(tr("resp_staging"))
        gl = QVBoxLayout(g)
        self.stage = _table([tr("resp_col_point"), tr("resp_col_dir"), tr("resp_col_line"), tr("resp_col_road"),
                             tr("resp_col_wind"), tr("resp_col_coord")])
        gl.addWidget(self.stage)
        lay.addWidget(g)
        note = QLabel(tr("resp_note"))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        lay.addWidget(note)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        show = QPushButton(tr("resp_show"))
        show.clicked.connect(self.show_on_map)
        copy = QPushButton(tr("resp_copy"))
        copy.clicked.connect(self.copy_text)
        bb.addButton(show, QDialogButtonBox.ActionRole)
        bb.addButton(copy, QDialogButtonBox.ActionRole)
        bb.rejected.connect(self.close)
        lay.addWidget(bb)

        self.cordon.currentIndexChanged.connect(lambda _: self.compute(draw=True))
        self.wind.currentIndexChanged.connect(lambda _: self.compute(draw=True))
        self.compute(draw=True)

    def compute(self, draw: bool) -> None:
        from ..geo import haversine_m
        from ..geo.roads import nearest_responders, network
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            f = self.fac
            self.responders = nearest_responders(round(f.lat, 6), round(f.lon, 6))
            self.points = network().staging_points(f.lat, f.lon, self.cordon.currentData(), self.wind.currentData())
        finally:
            QGuiApplication.restoreOverrideCursor()
        lang = language()
        rows = []
        for t, (site, route) in self.responders.items():
            road = ("≈ " if route.rough else "") + fmt_km(route.metres)
            rows.append([tr("near_" + t), site.name(lang) or tr("unnamed"), road,
                         fmt_km(haversine_m(f.lat, f.lon, site.lat, site.lon))])
        _fill(self.resp, rows)
        rows = []
        for i, p in enumerate(self.points, 1):
            wind = "—" if p.upwind is None else tr("resp_upwind" if p.upwind else "resp_crosswind")
            rows.append([f"S{i}", direction(p.bearing), fmt_km(p.distance_m),
                         fmt_km(p.route.metres) if p.route else "—", wind, f"{p.lat:.5f}, {p.lon:.5f}"])
        if not rows:
            rows = [["—", tr("resp_no_staging"), "", "", "", ""]]
        _fill(self.stage, rows)
        if draw:
            self.show_on_map()

    def show_on_map(self) -> None:
        m = self.window.map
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
                lines.append(" | ".join(t.item(r, c).text() for c in range(t.columnCount()) if t.item(r, c)))
        lines += ["", tr("resp_note")]
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.window.flash(tr("resp_copied"))
