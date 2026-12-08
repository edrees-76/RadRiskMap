"""Main window: ranked facility list, risk map, Farmer chart and assessment panel."""
from __future__ import annotations

import html
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSettings, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import export
from ..core.model import PENDING_ACTION, Facility, is_ranked
from ..core.risk import CORDONS, LEVEL_COLORS, FacilityRisk, assess, source_ad
from .. import secure
from ..db import Database
from ..excel_io import APPROX_MARK
from . import qt_ar
from .auth_dialogs import (Session, open_session)
from .about import AboutDialog, make_splash, splash_enabled
from .idle_lock import IdleLock
from .facility_dialog import FacilityDialog
from .farmer_chart import FarmerChart
from ..geo.population import population_within
from . import theme
from .i18n import (POP_RADII, enum, fmt_ad, fmt_pop, is_rtl, language, ltr_dates, rtl_html, rtl_tables, level, pop_label,
                   set_language, sites_summary, tr)
from .map_view import RiskMapView
from .widgets import bulk_fill

from .window_actions import WindowActions
from .session_commands import SessionCommands
from .data_commands import DataCommands

ASSETS = Path(__file__).with_name("assets")

COLS = ("col_rank", "col_name", "col_city", "col_type", "col_sources", "col_ad", "col_cat",
        "col_l", "col_c", "col_level")


def default_db_path() -> Path:
    d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    d.mkdir(parents=True, exist_ok=True)
    return d / "radriskmap.rrm"


class MainWindow(WindowActions, SessionCommands, DataCommands, QMainWindow):
    languageChanged = Signal(str)
    themeChanged = Signal(str)
    fontScaleChanged = Signal(int)
    logoutRequested = Signal()

    def __init__(self, session: Session, settings: QSettings):
        super().__init__()
        self.settings = settings
        self.session: Session | None = None
        self.db: Database | None = None
        self.items: list[tuple[Facility, FacilityRisk]] = []
        self._closing_for = None  # "logout" / "rebuild": skip the logout entry on close
        self.setWindowTitle(f"{tr('app_name')} — {tr('app_subtitle')}")
        self.resize(1400, 860)
        self._build_ui()
        self._build_actions()
        self.idle = IdleLock(self)
        self._lock_timer = QTimer(self)
        self._lock_timer.timeout.connect(self._heartbeat)
        self._lock_timer.start(30 * 1000)
        self._backup_timer = QTimer(self)
        self._backup_timer.timeout.connect(self._auto_backup)
        self._backup_timer.start(60 * 60 * 1000)
        self.set_session(session)
        self.map.fit_country()

    # ================================================================ UI
    def _build_ui(self) -> None:
        from .incident_dialogs import EmergencyBanner
        central = QWidget()
        # modern shell: navigation rail | (top bar, command bar, banner, work area); the rail and
        # the top bar are added by _build_shell() once the actions exist
        self._shell_layout = QHBoxLayout(central)
        self._shell_layout.setContentsMargins(0, 0, 0, 0)
        self._shell_layout.setSpacing(0)
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        self._content_layout = cv
        self._shell_layout.addWidget(content, 1)
        self.banner = EmergencyBanner(self)
        cv.addWidget(self.banner)
        split = QSplitter(Qt.Horizontal)
        split.setContentsMargins(8, 8, 8, 8)
        cv.addWidget(split, 1)
        self.setCentralWidget(central)
        self._pick_handler = None  # set while a dialog waits for a point on the map

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("filter_placeholder"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        lv.addWidget(self.filter)
        # quick filters (also set by a click on a dashboard card)
        from PySide6.QtWidgets import QButtonGroup, QGridLayout
        self.quick = "all"
        self._due_ids: set[int] = set()
        self.chips: dict[str, QPushButton] = {}
        self._chip_group = QButtonGroup(self)
        grid = QGridLayout()
        grid.setSpacing(4)
        rows = (("all", "very_high", "high", "medium", "low", "unranked"),
                ("due", "cat12", "disused", "mobile"))
        for r, keys in enumerate(rows):
            for c, key in enumerate(keys):
                b = QPushButton(level(key) if key in LEVEL_COLORS else tr(f"chip_{key}"))
                b.setObjectName("Chip")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, k=key: self.set_quick_filter(k))
                self._chip_group.addButton(b)
                self.chips[key] = b
                grid.addWidget(b, r, c)
        self.chips["all"].setChecked(True)
        lv.addLayout(grid)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.setColumnWidth(1, 230)
        self.table.itemSelectionChanged.connect(self._on_table_selection)
        # double-click edits (zooms for a viewer); right-click offers zoom, edit, response plan ...
        self.table.doubleClicked.connect(lambda _: self.edit_facility() if self.can("edit") else self.zoom_selected())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.setToolTip(tr("table_tip"))
        # list and assessment share the height (drag the handle); the assessment scrolls
        list_split = QSplitter(Qt.Vertical)
        list_split.setChildrenCollapsible(False)
        list_split.addWidget(self.table)

        self.details = QLabel(tr("details_empty"))
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.RichText)
        self.details.setAlignment(Qt.AlignTop)
        self.details.setStyleSheet(f"QLabel{{background:{theme.css('panel_bg')};padding:8px;}}")
        details_scroll = QScrollArea()
        details_scroll.setWidget(self.details)
        details_scroll.setWidgetResizable(True)
        details_scroll.setMinimumHeight(160)
        details_scroll.setStyleSheet(f"QScrollArea{{border:1px solid {theme.css('panel_border')};border-radius:8px;"
                                     f"background:{theme.css('panel_bg')};}}")
        list_split.addWidget(details_scroll)
        list_split.setSizes([330, 420])
        lv.addWidget(list_split, 1)
        # actions on the selected facility (connected to the window's actions in _build_shell)
        self.details_button = QPushButton(tr("act_details").replace("&", ""))
        self.details_button.setToolTip(tr("details_button_tip"))
        self.details_button.clicked.connect(lambda: self.show_facility_details())
        self.fac_bar = QHBoxLayout()
        self.fac_bar.setSpacing(4)
        self.fac_bar.addWidget(self.details_button, 1)
        self.fac_buttons: list[tuple[QPushButton, object]] = []
        lv.addLayout(self.fac_bar)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("cordon_label")))
        self.cordon = QComboBox()
        self.cordon.addItem(tr("cordon_none"), None)
        for k, m in CORDONS.items():
            self.cordon.addItem(tr(f"cordon_{k}"), m)
        self.cordon.currentIndexChanged.connect(lambda _: self._show_cordon(zoom=True))
        row.addWidget(self.cordon, 1)
        lv.addLayout(row)
        split.addWidget(left)

        self.tabs = QTabWidget()
        self.map = RiskMapView()
        self.map.facilityClicked.connect(self.select_facility)
        self.map.facilityDoubleClicked.connect(self._zoom_facility)
        self.map.card_provider = self._facility_card
        self.map.facilityMenuRequested.connect(self._map_menu)
        self.map.incidentMenuRequested.connect(self._incident_menu)
        self.map.locationPicked.connect(self._on_location_picked)
        self.map.cursorMoved.connect(
            lambda lat, lon: self.coord_label.setText(tr("status_coord", lat=lat, lon=lon)))
        self.farmer = FarmerChart()
        self.farmer.facilityClicked.connect(self.select_facility)
        self.tabs.addTab(self.map, tr("tab_map"))
        self.tabs.addTab(self.farmer, tr("tab_farmer"))
        from .dashboard import Dashboard
        self.dashboard = Dashboard(self)
        self.dashboard.facilityClicked.connect(self._dashboard_select)
        self.dashboard.filterRequested.connect(self.set_quick_filter)
        self.tabs.addTab(self.dashboard, tr("tab_dashboard"))
        split.addWidget(self.tabs)
        split.setSizes([620, 780])

        self.count_label = QLabel()
        # transient messages in their own label: QStatusBar.showMessage draws over the
        # permanent widgets in a right-to-left layout
        self.msg_label = QLabel()
        self.msg_label.setStyleSheet(f"color:{theme.css('accent')};")
        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(self.msg_label.clear)
        self.coord_label = QLabel()
        self.statusBar().addWidget(self.count_label)
        self.statusBar().addWidget(self.msg_label, 1)
        self.user_label = QLabel()
        self.ro_label = QLabel(tr("read_only_badge"))
        self.ro_label.setStyleSheet("background:#fff3bf;color:#5c3c00;padding:1px 8px;border-radius:3px;")
        self.ro_label.setVisible(False)
        self.statusBar().addPermanentWidget(self.ro_label)
        self.dirty_label = QPushButton()
        self.dirty_label.clicked.connect(lambda: self._recover_save(not self.session.read_only))
        self.statusBar().addPermanentWidget(self.dirty_label)
        self.credit_label = QLabel(tr("credit_status"))
        self.credit_label.setStyleSheet(f"color:{theme.css('muted')};")
        self.feedback_button = QPushButton(tr("feedback_button"))
        self.feedback_button.setToolTip(tr("feedback_tip"))
        self.feedback_button.setFlat(True)
        self.feedback_button.setCursor(Qt.PointingHandCursor)
        self.feedback_button.clicked.connect(lambda: self.send_feedback())
        self.statusBar().addPermanentWidget(self.feedback_button)
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.user_label)
        self.statusBar().addPermanentWidget(self.credit_label)


    # ================================================================ data

























    def show_inspections(self) -> None:
        from .history_dialogs import InspectionDialog
        fid = self.selected_id()
        if fid is None:
            QMessageBox.information(self, tr("act_inspections").replace("&", "").rstrip("."), tr("select_facility_first"))
            return
        dlg = InspectionDialog(self, fid)
        dlg.exec()
        self.refresh(select_id=fid)

    def show_review(self) -> None:
        from .review_dialog import ReviewDialog
        ReviewDialog(self).show()

    def send_feedback(self) -> None:
        from .feedback_dialogs import send_feedback
        send_feedback(self)

    def show_my_feedback(self) -> None:
        from .feedback_dialogs import FeedbackRegister
        FeedbackRegister(self, mine=True).show()

    def show_feedback_register(self) -> None:
        from .feedback_dialogs import FeedbackRegister
        FeedbackRegister(self).show()

    def show_plan(self) -> None:
        from .plan_dialog import PlanDialog
        PlanDialog(self).show()

    def show_actions(self) -> None:
        from .actions_dialogs import ActionsTracker
        ActionsTracker(self).show()

    def show_history(self) -> None:
        from .history_dialogs import HistoryDialog
        HistoryDialog(self, self.selected_id()).exec()

    def show_whatif(self) -> None:
        from .whatif_dialog import WhatIfDialog
        if not self.items:
            return
        WhatIfDialog(self, self.selected_id()).exec()

    def show_response(self) -> None:
        found = self._find(self.selected_id())
        if not found:
            QMessageBox.information(self, tr("act_response").replace("&", "").rstrip("."), tr("resp_select"))
            return
        from .response_dialog import ResponseDialog
        dlg = ResponseDialog(self, found[0])
        dlg.show()

    def show_overlays(self) -> None:
        from .overlay_dialog import OverlayDialog
        OverlayDialog(self).exec()


    def flash(self, text: str, ms: int = 8000) -> None:
        self.msg_label.setText(text)
        self._msg_timer.start(ms)


    def refresh(self, select_id: int | None = None) -> None:
        facs = self.db.facilities()
        assessed = [(f, assess(f, self.cfg)) for f in facs]
        self.items = export.ranked(assessed) + [item for item in assessed if not is_ranked(item[0])]
        keep = select_id if select_id is not None else self.selected_id()
        self.table.blockSignals(True)
        with bulk_fill(self.table):
            self.table.setRowCount(len(self.items))
            for r, (f, risk) in enumerate(self.items):
                vals = [r + 1, f.name, f.city, enum(f.type), len(f.sources), fmt_ad(risk.aggregate_ad),
                        risk.category or tr("category_none"), risk.likelihood, risk.consequence,
                        level(risk.level)]
                if not is_ranked(f):
                    vals[0], vals[6], vals[7], vals[8], vals[9] = "—", tr("no_sources"), "—", "—", tr("no_sources")
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(str(v))
                    it.setData(Qt.UserRole, f.id)
                    if c not in (1, 2, 3):
                        it.setTextAlignment(Qt.AlignCenter)
                    if c == len(vals) - 1 and is_ranked(f):
                        it.setBackground(QBrush(QColor(LEVEL_COLORS[risk.level])))
                        it.setForeground(QBrush(QColor("#111111")))  # readable on the level colour in both themes
                    self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.map.set_facilities(self.items)
        self.farmer.set_data(self.items, self.cfg)
        self._refresh_incidents()
        self.dashboard.refresh()
        counts = {lv: sum(1 for f, r in self.items if is_ranked(f) and r.level == lv) for lv in LEVEL_COLORS}
        self.count_label.setText(tr("status_count", n=len(self.items), vh=counts["very_high"],
                                    h=counts["high"], m=counts["medium"], l=counts["low"]))
        empty_count = sum(not is_ranked(f) for f, _ in self.items)
        if empty_count:
            self.count_label.setText(self.count_label.text() + " · " + tr("empty_facilities_note", n=empty_count))
        self._update_counts()
        self._apply_filter(self.filter.text())
        self.select_facility(keep, center=False)

    # ================================================================ emergency
    def _refresh_incidents(self) -> None:
        from .incident_dialogs import card_html
        open_incidents = self.db.incidents(open_only=True)
        self.map.set_incidents([(i["id"], i["lat"], i["lon"], card_html(i)) for i in open_incidents])
        self.banner.update_from_db()

    def report_incident(self) -> None:
        from .incident_dialogs import ReportIncidentDialog
        ReportIncidentDialog(self, self.selected_id()).show()

    def show_incidents(self) -> None:
        from .incident_dialogs import IncidentsDialog
        IncidentsDialog(self).show()

    def show_incidents_on_map(self) -> None:
        from .incident_dialogs import show_on_map
        show_on_map(self)

    def _incident_menu(self, iid: int, global_pos) -> None:
        from .incident_dialogs import incident_menu
        incident_menu(self, iid, global_pos)

    def _dashboard_select(self, fid: int) -> None:
        self.select_facility(fid, center=False)
        f = self._find(fid)
        if f:
            self.tabs.setCurrentWidget(self.map)
            self.map.center_on(f[0])

    def _apply_filter(self, text: str | None = None) -> None:
        t = (self.filter.text() if text is None else text).strip().lower()
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 1).text().lower()
            city = self.table.item(r, 2).text().lower()
            found = self._find(self.table.item(r, 0).data(Qt.UserRole))
            hide = (bool(t) and t not in name and t not in city) or not (found and self._quick_match(*found))
            self.table.setRowHidden(r, hide)

    def _quick_match(self, f: Facility, r: FacilityRisk) -> bool:
        k = self.quick
        if k == "all":
            return True
        if k in LEVEL_COLORS:
            return is_ranked(f) and r.level == k
        if k == "unranked":
            return not is_ranked(f)
        if k == "due":
            return f.id in self._due_ids
        if k == "cat12":
            from ..core.risk import category_for
            return any(category_for(source_ad(s)) <= 2 for s in f.sources)
        if k == "disused":
            return any(s.status == "disused" for s in f.sources)
        if k == "mobile":
            return any(s.mobile for s in f.sources)
        return True

    def set_quick_filter(self, key: str) -> None:
        """Show only the facilities of ``key`` in the list (a chip or a dashboard card)."""
        self.quick = key if key in self.chips else "all"
        self.chips[self.quick].setChecked(True)
        self._apply_filter()

    def _update_counts(self) -> None:
        """Chip counts, the plan's due facilities and the badges of the side bar."""
        from datetime import date

        from .actions_dialogs import is_overdue
        from .plan_dialog import current_plan
        today = date.today()
        try:
            self._due_ids = {p.facility_id for p in current_plan(self, today) if p.due <= today}
        except Exception:  # a broken plan setting must never block the main window
            self._due_ids = set()
        for key, b in self.chips.items():
            n = sum(1 for f, r in self.items if self._quick_match_key(key, f, r))
            base = level(key) if key in LEVEL_COLORS else tr(f"chip_{key}")
            b.setText(base if key == "all" else f"{base} ({n})")
        if hasattr(self, "rail"):
            overdue = sum(1 for a in self.db.actions() if is_overdue(a, today))
            self.rail.set_badge("actions", overdue)
            self.rail.set_badge("plan", len(self._due_ids))
            self.rail.set_badge("emergency", len(self.db.incidents(open_only=True)))

    def _quick_match_key(self, key: str, f: Facility, r: FacilityRisk) -> bool:
        old, self.quick = self.quick, key
        try:
            return self._quick_match(f, r)
        finally:
            self.quick = old

    # ================================================================ selection
    def selected_id(self) -> int | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self.table.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None

    def _find(self, fid) -> tuple[Facility, FacilityRisk] | None:
        return next(((f, r) for f, r in self.items if f.id == fid), None)

    def select_facility(self, fid: int | None, center: bool = True) -> None:
        found = self._find(fid)
        self.table.blockSignals(True)
        self.table.clearSelection()
        if found:
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).data(Qt.UserRole) == fid:
                    # selectRow() is a no-op under a right-to-left layout (Qt 6.11)
                    self.table.setCurrentCell(r, 1)
                    self.table.scrollToItem(self.table.item(r, 0))
                    break
        self.table.blockSignals(False)
        if fid != self.map._selected:
            self.map.clear_plan()  # the plan belongs to the previously selected facility
        self.map.select(fid if found else None)
        self.farmer.select(fid if found else None)
        self._show_details(found)
        self._update_fac_bar()
        self._show_cordon(zoom=False)
        if found and center and self.cordon.currentData() is None:
            self.map.center_on(found[0])

    def _update_fac_bar(self) -> None:
        """The facility buttons work only with a selected facility (and the action's permission)."""
        has = self.selected_id() is not None
        self.details_button.setEnabled(has)
        for b, a in self.fac_buttons:
            b.setEnabled(has and a.isEnabled())

    def _on_table_selection(self) -> None:
        self.select_facility(self.selected_id())

    def _show_details(self, found) -> None:
        if not found:
            self.details.setText(tr("details_empty"))
            return
        self.details.setText(self._details_html(found))

    def _facility_card(self, fid: int) -> str:
        """Short card shown while the mouse rests on a facility marker."""
        found = self._find(fid)
        if not found:
            return ""
        f, r = found
        esc = html.escape
        if is_ranked(f):
            badge = (f"<span style='background:{LEVEL_COLORS[r.level]};color:#111;'>&nbsp;<b>{level(r.level)}</b>"
                     f"&nbsp;</span> &nbsp;{tr('col_cat')}: <b>{r.category or tr('category_none')}</b>")
        else:
            badge = f"<b>{tr('empty_unranked')}</b>"
        insp = self.db.inspections(f.id)
        last = tr("insp_last", d=insp[0]["date"]) if insp else tr("insp_never")
        text = (f"<b>{esc(f.name)}</b><br>{esc(f.city) or '—'} · {enum(f.type)}<br><br>{badge}<br>"
                f"{tr('col_sources')}: <b>{len(f.sources)}</b> · {tr('col_ad')}: <b>{fmt_ad(r.aggregate_ad)}</b>"
                f"<br>{last}<br><br><i>{tr('card_hint')}</i>")
        return rtl_html(text)

    def _full_card_html(self, f: Facility, width: int | None = 900, decimals: int | None = None) -> str:
        """Everything about a facility: two columns on screen (``width``), one column on paper.

        ``f`` may be a copy at rounded coordinates (``decimals``) for printing."""
        found = (f, self._find(f.id)[1])
        esc = html.escape
        d = 5 if decimals is None else decimals
        rows = [(tr("f_operator"), esc(f.operator) or "—"),
                (tr("card_coords"), f"⁦{f.lat:.{d}f}° N, {f.lon:.{d}f}° E⁩"),
                (tr("f_setting"), enum(f.setting)),
                (tr("f_security"), enum(f.security)),
                (tr("f_threat"), enum(f.threat)),
                (tr("f_incidents"), tr("yes") if f.incidents else tr("no"))]
        info = "".join(f"{k.rstrip(':')}: <b>{v}</b><br>" for k, v in rows)
        if f.notes.strip():
            info += f"{tr('f_notes').rstrip(':')}: {esc(f.notes.strip()).replace(chr(10), '<br>')}<br>"
        extra = f"<br><br><b>{tr('card_info')}</b><br>{info}"
        if f.sources:
            head = "".join(f"<th>{tr(k)}</th>" for k in ("s_nuclide", "s_activity", "s_form",
                                                           "s_status", "s_serial", "s_now"))
            body = "".join(
                f"<tr><td>{esc(src.nuclide)}</td><td>⁦{src.activity:g} {esc(src.unit)}⁩</td>"
                f"<td>{enum(src.form)}{' · ' + tr('s_mobile') if src.mobile else ''}</td>"
                f"<td>{enum(src.status)}</td><td>{esc(src.serial) or '—'}</td>"
                f"<td>{fmt_ad(source_ad(src))}</td></tr>" for src in f.sources)
            extra += (f"<br><b>{tr('card_sources')}</b><table width='100%' cellspacing='0' cellpadding='3' border='1' "
                      f"style='border-collapse:collapse'><tr>{head}</tr>{body}</table>")
        main = self._details_html(found, pop=extra)
        around = self._surroundings_html(f)
        if is_rtl():  # tables read from the right; the two-column layout below is ordered by hand
            main, around = ltr_dates(rtl_tables(main)), rtl_html(around)
        if width is None:
            return f"{main}<br>{around}"
        # two columns keep the card within the screen height: the facility, then its surroundings
        order = (around, main) if is_rtl() else (main, around)  # the facility on the reading side
        cells = [f"<td width='50%' valign='top'>{c}</td>" for c in order]
        gap = "<td width='18'></td>"
        return f"<table width='{width}' cellspacing='0'><tr>{cells[0]}{gap}{cells[1]}</tr></table>"

    def show_facility_details(self, fid: int | None = None, why: bool = False) -> None:
        """Window with everything about the facility (``why``: open on "Why this level?")."""
        fid = self.selected_id() if fid is None else fid
        if not self._find(fid):
            self.flash(tr("zoom_none"))
            return
        from .facility_details import FacilityDetailsDialog
        dialog = FacilityDetailsDialog(self, fid)
        if why:
            dialog.tabs.setCurrentIndex(1)
        dialog.exec()

    def show_methodology(self, tab: int = 0) -> None:
        """Help window: 0 = risk score, 1 = source categories, 2 = category calculator."""
        from .help_dialogs import MethodologyDialog
        from .settings_dialog import load_approval
        in_use = sorted({s.nuclide for f, _ in self.items for s in f.sources})
        MethodologyDialog(self.cfg, load_approval(self.db), self, nuclides=in_use, tab=tab).exec()

    def show_references(self) -> None:
        from .help_dialogs import ReferencesDialog
        ReferencesDialog(self.db.path, self).exec()

    def _map_menu(self, fid: int, global_pos) -> None:
        self.select_facility(fid, center=False)
        menu = QMenu(self)
        menu.addActions([self.a_details, self.a_why])
        menu.addAction(self.a_zoom)
        menu.addSeparator()
        menu.addActions([self.a_edit, self.a_delete])
        menu.addSeparator()
        menu.addAction(self.a_response)
        menu.addAction(self.a_report_incident)
        menu.exec(global_pos)

    def _details_html(self, found, pop: str | None = None) -> str:
        """Assessment text of the details panel; ``pop`` replaces the surroundings block."""
        f, r = found
        if pop is None:
            pop = "<br><br>" + self._surroundings_html(f)
        return tr(
            "details_text", name=html.escape(f.name), city=html.escape(f.city) or "—", type=enum(f.type),
            n=len(f.sources), ad=fmt_ad(r.aggregate_ad), cat=r.category or tr("no_sources"),
            c=r.consequence if is_ranked(f) else "—", l=r.likelihood if is_ranked(f) else "—",
            s=r.score if is_ranked(f) else "—", color=LEVEL_COLORS[r.level] if is_ranked(f) else "#868e96",
            level=level(r.level) if is_ranked(f) else tr("empty_unranked"), pop=pop)

    def _surroundings_html(self, f: Facility) -> str:
        """Population, last inspection, sensitive sites and nearest responders."""
        pops = [f"{pop_label(rad)}: <b>{fmt_pop(population_within(f.lat, f.lon, rad))}</b>"
                for rad in POP_RADII]
        out = f"<b>{tr('pop_title')}</b><br>" + " · ".join(pops[:4]) + "<br>" + " · ".join(pops[4:])
        site_lines, near = sites_summary(f.lat, f.lon)
        insp = self.db.inspections(f.id)
        if insp:
            open_actions = sum(a["status"] in PENDING_ACTION for a in self.db.actions(facility_id=f.id))
            out += f"<br><br><b>{tr('insp_last', d=insp[0]['date'])}</b>"
            if open_actions:
                out += f" · {tr('insp_open_actions', n=open_actions)}"
        else:
            out += f"<br><br><b>{tr('insp_never')}</b>"
        return (out + f"<br><br><b>{tr('sites_title')}</b><br>" + "<br>".join(site_lines)
                + f"<br><br><b>{tr('responders_title')}</b><br>" + "<br>".join(near))

    def show_whole_country(self) -> None:
        """Back to the default map view: all of Libya."""
        self.tabs.setCurrentWidget(self.map)
        self.map.fit_country()

    def zoom_selected(self) -> None:
        """Close view of the selected facility on the map (or of its cordon, when one is shown)."""
        found = self._find(self.selected_id())
        if not found:
            self.flash(tr("zoom_none"))
            return
        self.tabs.setCurrentWidget(self.map)
        if self.cordon.currentData() is not None:
            self._show_cordon(zoom=True)
        else:
            self.map.zoom_to(found[0])
        if APPROX_MARK in found[0].notes:
            self.flash(tr("zoom_approx"), 12000)

    def _zoom_facility(self, fid: int) -> None:
        self.select_facility(fid, center=False)
        self.zoom_selected()

    def _table_menu(self, pos) -> None:
        item = self.table.itemAt(pos)
        if item is None:
            return
        self.select_facility(self.table.item(item.row(), 0).data(Qt.UserRole))
        menu = QMenu(self)
        menu.addActions([self.a_details, self.a_why])
        menu.addAction(self.a_zoom)
        menu.addSeparator()
        menu.addActions([self.a_edit, self.a_delete])
        menu.addSeparator()
        menu.addAction(self.a_response)
        menu.addAction(self.a_report_incident)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _show_cordon(self, zoom: bool) -> None:
        found = self._find(self.selected_id())
        self.map.show_cordon(found[0] if found else None, self.cordon.currentData(), zoom=zoom)
        if zoom and found:
            self.tabs.setCurrentWidget(self.map)

    # ================================================================ editing
    def _edit(self, fac: Facility | None) -> None:
        dlg = FacilityDialog(fac, self.cfg, self)
        if dlg.exec():
            saved = self.db.save(dlg.result_facility)
            self.refresh(select_id=saved.id)

    def add_facility(self) -> None:
        self._edit(None)

    def pick_on_map(self) -> None:
        self._pick_handler = None  # a new facility
        self.tabs.setCurrentWidget(self.map)
        self.map.set_picking(True)
        self.map.setFocus()
        self.flash(tr("status_pick"), 15000)

    def start_pick(self, handler) -> None:
        """The next click on the map goes to ``handler(lat, lon)`` instead of a new facility."""
        self._pick_handler = handler
        self.tabs.setCurrentWidget(self.map)
        self.map.set_picking(True)
        self.map.setFocus()

    def cancel_pick(self) -> None:
        self._pick_handler = None
        self.map.set_picking(False)

    def _on_location_picked(self, lat: float, lon: float) -> None:
        self.statusBar().clearMessage()
        handler, self._pick_handler = self._pick_handler, None
        if handler is not None:
            handler(lat, lon)
            return
        from .. import geo
        self._edit(Facility(name="", lat=round(lat, 5), lon=round(lon, 5),
                            city=geo.nearest_city(lat, lon, language())))

    def edit_facility(self) -> None:
        found = self._find(self.selected_id())
        if found:
            self._edit(found[0])

    def delete_facility(self) -> None:
        found = self._find(self.selected_id())
        if not found:
            return
        if QMessageBox.question(self, tr("act_delete").replace("&", ""),
                                tr("confirm_delete", name=found[0].name)) == QMessageBox.Yes:
            self.db.delete(found[0].id)
            self.refresh()



    # ================================================================ Excel








    def about(self) -> None:
        AboutDialog(self).exec()



def main(argv=None) -> int:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("RadRiskMap")
    app.setOrganizationName("RadRiskMap")
    app.setWindowIcon(QIcon(str(ASSETS / "radriskmap.ico")))
    if sys.platform == "win32":  # own taskbar icon instead of python.exe's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RadRiskMap.RadRiskMap")
    settings = QSettings("RadRiskMap", "RadRiskMap")
    state = {"win": None, "session": None}

    def apply_theme(name: str) -> None:
        theme.set_choice(name)
        settings.setValue("ui/theme", name)
        theme.set_scale(settings.value("ui/font_scale", 100))
        theme.apply(app)

    def change_font_scale(pct: int) -> None:
        settings.setValue("ui/font_scale", pct)
        apply_theme(theme.choice())
        rebuild()

    def change_theme(name: str) -> None:
        apply_theme(name)
        rebuild()

    def apply_language(lang: str) -> None:
        set_language(lang)
        settings.setValue("ui/language", lang)
        qt_ar.install(lang)
        app.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)

    # a database given on the command line (double-click on a .rrm file) wins once
    args = [Path(a) for a in (argv or sys.argv)[1:] if a.lower().endswith((".rrm", ".db"))]
    pending = {"path": args[0] if args else None}

    def start_session() -> bool:
        path = pending.pop("path", None) or Path(settings.value("db/path", str(default_db_path())))
        if secure.kind(path) == "missing" and path.suffix == ".db":
            path = default_db_path()  # an old plain database that is gone
        while True:
            session = open_session(path)
            if session:
                state["session"] = session
                return True
            # cancelled: offer another database file instead of quitting
            box = QMessageBox(QMessageBox.Question, tr("login_title"), tr("login_cancelled"))
            other = box.addButton(tr("btn_other_db"), QMessageBox.AcceptRole)
            box.addButton(tr("act_exit").replace("&", ""), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not other:
                return False
            p, _ = QFileDialog.getOpenFileName(None, tr("act_open_db").replace("&", ""), str(path.parent),
                                               "RadRiskMap (*.rrm);;" + tr("filter_old_db") + " (*.db)")
            if p:
                path = Path(p)

    def show_window(rebuild_from=None) -> None:
        win = MainWindow(state["session"], settings)
        win.languageChanged.connect(change_language)
        win.themeChanged.connect(change_theme)
        win.fontScaleChanged.connect(change_font_scale)
        win.logoutRequested.connect(logout)
        if rebuild_from is not None:
            win.setGeometry(rebuild_from.geometry())
        state["win"] = win
        win.show()

    def change_language(lang: str) -> None:
        apply_language(lang)
        rebuild()

    def rebuild() -> None:
        """New main window on the same session (language or theme changed)."""
        old = state["win"]
        old._closing_for = "rebuild"
        state["session"] = old.session
        show_window(old)
        old.close()
        old.deleteLater()

    def logout() -> None:
        app.setQuitOnLastWindowClosed(False)
        old = state["win"]
        old.session.close()
        old.close()
        old.deleteLater()
        state["win"] = None
        if start_session():
            show_window()
            app.setQuitOnLastWindowClosed(True)
        else:
            app.quit()

    apply_theme(str(settings.value("ui/theme", "system")))
    apply_language(str(settings.value("ui/language", "ar")))
    app.setQuitOnLastWindowClosed(False)  # between logout and the next login no window is open
    if splash_enabled():
        splash = make_splash()
        splash.show()
        t = QElapsedTimer()
        t.start()
        while t.elapsed() < 1800 and splash.isVisible():
            app.processEvents()
        splash.close()
    if not start_session():
        return 0
    show_window()
    app.setQuitOnLastWindowClosed(True)
    return app.exec()
