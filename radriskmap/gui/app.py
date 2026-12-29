"""Main window: ranked facility list, risk map, Farmer chart and assessment panel."""
from __future__ import annotations

import html
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSettings, QSignalBlocker, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter, QStyleOptionViewItem, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import export
from ..core.model import PENDING_ACTION, Facility, held, is_ranked
from ..core.risk import CORDONS, LEVEL_COLORS, FacilityRisk, assess, source_ad
from ..db import Database
from ..excel_io import APPROX_MARK
from . import qt_ar
from .auth_dialogs import (Session, open_session)
from .about import AboutDialog, make_splash, splash_enabled
from .idle_lock import IdleLock
from .facility_dialog import FacilityDialog
from .farmer_chart import FarmerChart
from ..geo.population import population_within
from . import facility_panel, risk_gauge, theme
from .i18n import (POP_RADII, counted, enum, fmt_ad, fmt_pop, is_rtl, isolated, language, rtl_html, level, pop_label,
                   responders, sensitive_sites, set_language, tr)
from .database_place import find_lost
from .map_view import RiskMapView
from .pages import Page
from .shell import plain
from .widgets import allow, bulk_fill, keep_on_screen, may_save

from .window_actions import WindowActions
from .session_commands import SessionCommands
from .data_commands import DataCommands
from .rais_commands import RaisCommands

ASSETS = Path(__file__).with_name("assets")

COLS = ("col_rank", "col_name", "col_city", "col_type", "col_sources", "col_ad", "col_cat",
        "col_l", "col_c", "col_level")
LEVEL_FILTERS = ("all_levels", "very_high", "high", "medium", "low", "unranked")
STATE_FILTERS = ("all_states", "due", "cat12", "disused", "mobile")


def default_db_path() -> Path:
    d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    d.mkdir(parents=True, exist_ok=True)
    return d / "radriskmap.rrm"


class MainWindow(WindowActions, SessionCommands, DataCommands, RaisCommands, QMainWindow):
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
        keep_on_screen(self)  # else the task bar of a laptop hides the status line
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
        split.setHandleWidth(1)
        cv.addWidget(split, 1)
        self.setCentralWidget(central)
        self._pick = (None, None)  # who gets the point picked on the map, and what follows Esc
        self._filtered = False  # the list and the map leave some facilities out
        # the map page: list | map | details; the other pages take the whole width (_sync_panels)
        self.list_panel = self._build_list_panel()
        split.addWidget(self.list_panel)
        centre = QWidget()
        self._centre_layout = QVBoxLayout(centre)
        self._centre_layout.setContentsMargins(0, 0, 0, 0)
        self._centre_layout.setSpacing(0)
        split.addWidget(centre)
        self.details_panel = self._build_details_panel()
        split.addWidget(self.details_panel)
        for n in range(3):
            split.setCollapsible(n, False)
            split.setStretchFactor(n, int(n == 1))
        self.panels = split
        self.cordon = QComboBox()
        self.cordon.setAccessibleName(tr("cordon_label").rstrip(":"))
        self.cordon.addItem(tr("cordon_off"), None)
        for k, m in CORDONS.items():
            self.cordon.addItem(tr(f"cordon_{k}"), m)
        self.cordon.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cordon.setMinimumContentsLength(14)
        self.cordon.setMaximumWidth(round(290 * theme.scale() / 100))  # the longest scenario with its distance
        self.cordon.view().setMinimumWidth(round(270 * theme.scale() / 100))
        self.cordon.currentTextChanged.connect(self._name_cordon)
        self._name_cordon(self.cordon.currentText())
        self.cordon.currentIndexChanged.connect(lambda _: self._cordon_chosen())

        self.tabs = QTabWidget()
        self.tabs.setObjectName("Pages")
        # the home page needs more, but it never shares the window with the side panels
        self.tabs.setMinimumWidth(420)
        # Qt adds up the tallest page, the map commands and the hidden tab bar: more than any page needs
        self.tabs.setMinimumHeight(round(360 * theme.scale() / 100))
        self.map = RiskMapView()
        self.map.facilityClicked.connect(self.select_facility)
        self.map.facilityDoubleClicked.connect(self._zoom_facility)
        self.map.card_provider = self._facility_card
        self.map.facilityMenuRequested.connect(self._map_menu)
        self.map.incidentMenuRequested.connect(self._incident_menu)
        self.map.locationPicked.connect(self._on_location_picked)
        self.map.pickingCancelled.connect(self.cancel_pick)
        self.map.cursorMoved.connect(
            lambda lat, lon: self.coord_label.setText(tr("status_coord", lat=lat, lon=lon)))
        self.farmer = FarmerChart()
        self.farmer.facilityClicked.connect(self.select_facility)
        self.tabs.addTab(self.map, tr("tab_map"))
        self.tabs.addTab(self.farmer, tr("tab_farmer"))
        from .dashboard import Dashboard
        self.dashboard = Dashboard(self)
        self.dashboard.facilityClicked.connect(self._dashboard_select)
        self.dashboard.filterRequested.connect(self._dashboard_filter)
        self.dashboard.mapRequested.connect(lambda: self.tabs.setCurrentWidget(self.map))
        self.tabs.addTab(self.dashboard, tr("tab_dashboard"))
        self.pages: dict[str, Page] = {}
        # what the map leaves out or adds, each with a button that ends it
        self.filter_strip, self.filter_label = self._build_strip(tr("filter_clear"), self.clear_filters)
        self.due_strip, self.due_label = self._build_strip(tr("due_clear"), lambda: self.mark_due([]))
        self._centre_layout.addWidget(self.filter_strip)
        self._centre_layout.addWidget(self.due_strip)
        self._centre_layout.addWidget(self.tabs, 1)
        # with large text the panels start at their smallest width and leave the rest to the map
        extra = 45 if theme.scale() == 100 else 0
        split.setSizes([self.list_panel.minimumWidth() + extra, 760, self.details_panel.minimumWidth() + extra])
        self.tabs.currentChanged.connect(self._page_changed)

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

    def _build_list_panel(self) -> QWidget:
        """Search box, filters and the ranked facilities."""
        panel = QWidget()
        panel.setObjectName("SidePanel")
        panel.setAttribute(Qt.WA_StyledBackground, True)
        panel.setMinimumWidth(round(270 * theme.scale() / 100))
        lv = QVBoxLayout(panel)
        lv.setContentsMargins(0, 10, 0, 0)
        lv.setSpacing(8)
        self.list_head = QHBoxLayout()  # the "Add" button joins it in _build_shell()
        self.list_head.setContentsMargins(12, 0, 12, 0)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("filter_placeholder"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        self.list_head.addWidget(self.filter, 1)
        lv.addLayout(self.list_head)
        # two filters that work together (also set by a click on a figure of the home page)
        self._due_ids: set[int] = set()
        self.level_filter, self.state_filter = QComboBox(), QComboBox()
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 12, 2)
        for combo, keys, name in ((self.level_filter, LEVEL_FILTERS, "filter_level_name"),
                                  (self.state_filter, STATE_FILTERS, "filter_state_name")):
            for key in keys:
                combo.addItem(self._filter_text(key), key)
            combo.setAccessibleName(tr(name))
            combo.setToolTip(tr(name))
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
            combo.currentIndexChanged.connect(lambda _: self._apply_filter())
            row.addWidget(combo, 1)
        lv.addLayout(row)
        self.table = QTableWidget(0, len(COLS))
        self.table.setObjectName("FacilityList")
        self.table.setAccessibleName(tr("dash_facilities"))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # one two-line row per facility, drawn from the name cell; the other cells keep the plain values
        header = self.table.horizontalHeader()
        header.hide()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setStretchLastSection(True)
        for c in range(len(COLS)):
            self.table.setColumnHidden(c, c != 1)
        delegate = facility_panel.FacilityRowDelegate(self.table)
        self.table.setItemDelegate(delegate)
        option = QStyleOptionViewItem()
        option.font = self.table.font()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(delegate.sizeHint(option, None).height())
        self.table.itemSelectionChanged.connect(self._on_table_selection)
        # double-click edits (zooms for a viewer); right-click offers zoom, edit, response plan ...
        self.table.doubleClicked.connect(lambda _: self.edit_facility() if self.can("edit") else self.zoom_selected())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        lv.addWidget(self.table, 1)
        self.no_match = QLabel(tr("filter_none"))
        self.no_match.setObjectName("CardTitle")
        self.no_match.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.no_match.setWordWrap(True)
        self.no_match.setVisible(False)
        lv.addWidget(self.no_match, 1)
        return panel

    def _build_details_panel(self) -> QWidget:
        """Card of the selected facility beside the map, with its commands at the bottom."""
        panel = QWidget()
        panel.setObjectName("SidePanel")
        panel.setAttribute(Qt.WA_StyledBackground, True)
        panel.setMinimumWidth(round(290 * theme.scale() / 100))
        lv = QVBoxLayout(panel)
        lv.setContentsMargins(0, 0, 0, 10)
        lv.setSpacing(8)
        self.details = QLabel(tr("details_empty"))
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.RichText)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.details.setAlignment(Qt.AlignTop)
        self.details.setContentsMargins(16, 10, 16, 10)
        scroll = QScrollArea()
        scroll.setObjectName("PanelScroll")
        scroll.setWidget(self.details)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lv.addWidget(scroll, 1)
        # commands on the selected facility (connected to the window's actions in _build_shell)
        self.details_button = QPushButton(tr("act_details").replace("&", "").rstrip("."))
        self.details_button.setObjectName("PrimaryCommand")
        self.details_button.setToolTip(tr("details_button_tip"))
        self.details_button.clicked.connect(lambda: self.show_facility_details())
        self.fac_bar = QGridLayout()
        self.fac_bar.setContentsMargins(12, 0, 12, 0)
        self.fac_bar.setSpacing(6)
        self.fac_bar.addWidget(self.details_button, 0, 0, 1, 2)
        self.fac_buttons: list[tuple[QPushButton, object]] = []
        lv.addLayout(self.fac_bar)
        return panel

    # ---- pages opened from the side bar (actions, plan, incidents, review, report)
    def page_key(self) -> str:
        """Side-bar key of the page on screen."""
        page = self.tabs.currentWidget()
        known = {"home": self.dashboard, "map": self.map, "farmer": self.farmer, **self.pages}
        return next((k for k, w in known.items() if w is page), "")

    def open_page(self, key: str, make) -> Page:
        """Show a page, made by ``make(window)`` the first time."""
        page = self.pages.get(key)
        if page is None:
            page = self.pages[key] = make(self)
            self.tabs.addTab(page, key)
        self.tabs.setCurrentWidget(page)
        return page

    def restore_pages(self, old: MainWindow) -> None:
        """After a rebuild (theme, language, text size): the same page and map, with unsaved text."""
        from .incident_dialogs import ReportIncidentDialog
        self.mark_due(old.map.due_ids())
        self.filter.setText(old.filter.text())
        self.level_filter.setCurrentIndex(old.level_filter.currentIndex())
        self.state_filter.setCurrentIndex(old.state_filter.currentIndex())
        with QSignalBlocker(self.cordon):
            self.cordon.setCurrentIndex(old.cordon.currentIndex())
        self.select_facility(old.selected_id(), center=False)
        self.map.start_like(old.map)
        report = old.findChild(ReportIncidentDialog)
        if report is not None:
            form = ReportIncidentDialog(self)
            form.continue_from(report)
            QTimer.singleShot(0, form.show)  # after this window
        openers = {"actions": self.show_actions, "plan": self.show_plan, "emergency": self.show_incidents,
                   "review": self.show_review, "report": self.show_report, "rais": self.show_rais}
        for key, page in old.pages.items():
            draft = page.draft()
            if draft:
                openers[key]()
                self.pages[key].set_draft(draft)
        key = old.page_key()
        if key in openers:
            openers[key]()
        else:
            self.tabs.setCurrentWidget({"home": self.dashboard, "farmer": self.farmer}.get(key, self.map))

    def _drop_pages(self) -> None:
        """Another database or user: the pages are made again when they are opened."""
        self.tabs.setCurrentWidget(self.map)
        for page in self.pages.values():
            self.tabs.removeTab(self.tabs.indexOf(page))
            page.deleteLater()
        self.pages.clear()
        self.mark_due([])

    def _page_changed(self, _=None) -> None:
        self._sync_panels()
        page = self.tabs.currentWidget()
        if isinstance(page, Page):
            page.opened()

    def _refresh_page(self) -> None:
        page = self.tabs.currentWidget()
        if isinstance(page, Page):
            page.refresh()

    def mark_due(self, facility_ids) -> None:
        """Ring the facilities of the inspection plan on the map; the strip above it removes the rings."""
        if facility_ids:
            self.clear_filters()  # every ring needs its facility
        self.map.set_due(facility_ids)
        self.due_label.setText(tr("due_rings", n=counted(len(self.map.due_ids()), "facility")))
        self._sync_panels()

    @staticmethod
    def _build_strip(button: str, clear) -> tuple[QFrame, QLabel]:
        """A line above the map with a button; hidden until ``_sync_panels()`` finds a reason for it."""
        strip = QFrame()
        strip.setObjectName("Notice")
        row = QHBoxLayout(strip)
        row.setContentsMargins(12, 4, 8, 4)
        label = QLabel()
        label.setWordWrap(True)
        row.addWidget(label, 1)
        b = QPushButton(button)
        b.clicked.connect(lambda: clear())
        row.addWidget(b)
        strip.hide()
        return strip, label

    def _sync_panels(self, _=None) -> None:
        """The list and the map commands belong to the map; the home page has the full width."""
        page = self.tabs.currentWidget()
        self.list_panel.setVisible(page is self.map)
        self.due_strip.setVisible(page is self.map and bool(self.map.due_ids()))
        self.filter_strip.setVisible(page is self.map and self._filtered)
        self.tabs.setMinimumWidth(max(420, page.minimumSizeHint().width() if isinstance(page, Page) else 0))
        if hasattr(self, "command_bar"):
            self.command_bar.setVisible(page is self.map)
            self.details_panel.setVisible(page is self.farmer or (page is self.map and self.a_panel.isChecked()))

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
        from .review_dialog import ReviewPage
        self.open_page("review", ReviewPage)

    def show_report(self) -> None:
        from .report_page import ReportPage
        self.open_page("report", ReportPage)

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
        from .plan_dialog import PlanPage
        self.open_page("plan", PlanPage)

    def show_actions(self) -> None:
        from .actions_dialogs import ActionsPage
        self.open_page("actions", ActionsPage)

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


    def flash(self, text: str, ms: int = 8000, tip: str = "") -> None:
        self.msg_label.setText(text)
        self.msg_label.setToolTip(tip)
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
                vals = [r + 1, f.name, f.city, enum(f.type), len(held(f.sources)), fmt_ad(risk.aggregate_ad),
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
                        risk_gauge.set_level(it, risk.level)
                    if c == 1:
                        facility_panel.fill_row(it, f, risk, is_ranked(f))
                    self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.map.set_facilities(self.items)
        self.farmer.set_data(self.items, self.cfg)
        self._refresh_incidents()
        self.dashboard.refresh()
        counts = {lv: sum(1 for f, r in self.items if is_ranked(f) and r.level == lv) for lv in LEVEL_COLORS}
        self.count_label.setText(tr("status_count", n=counted(len(self.items), "facility"), vh=counts["very_high"],
                                    h=counts["high"], m=counts["medium"], l=counts["low"]))
        empty_count = sum(not is_ranked(f) for f, _ in self.items)
        if empty_count:
            self.count_label.setText(self.count_label.text() + " · " + tr("empty_facilities_note", n=empty_count))
        self._update_counts()
        self._apply_filter(self.filter.text())
        self.select_facility(keep, center=False)
        self._refresh_page()

    # ================================================================ emergency
    def _refresh_incidents(self) -> None:
        from .incident_dialogs import card_html
        open_incidents = self.db.incidents(open_only=True)
        self.map.set_incidents([(i["id"], i["lat"], i["lon"], card_html(i)) for i in open_incidents])
        self.banner.update_from_db()

    def report_incident(self) -> None:
        from .incident_dialogs import ReportIncidentDialog
        form = self.findChild(ReportIncidentDialog)  # one at a time: what was typed is not lost
        if form is None:
            form = ReportIncidentDialog(self, self.selected_id())
        elif self.map.picking():
            self.cancel_pick()
        form.show()
        form.raise_()
        form.activateWindow()

    def show_incidents(self, select: int | None = None) -> None:
        from .incident_dialogs import IncidentsPage
        page = self.open_page("emergency", IncidentsPage)
        if select:
            page.fill(select)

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
        """The list and the map show the facilities that pass the text and the two filters."""
        t = (self.filter.text() if text is None else text).strip().lower()
        keys = self.level_filter.currentData(), self.state_filter.currentData()
        items = {f.id: (f, r) for f, r in self.items}
        shown = set()
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 1).text().lower()
            city = self.table.item(r, 2).text().lower()
            fid = self.table.item(r, 0).data(Qt.UserRole)
            hide = (bool(t) and t not in name and t not in city) or not (
                fid in items and all(self._matches(k, *items[fid]) for k in keys))
            self.table.setRowHidden(r, hide)
            if not hide:
                shown.add(fid)
        self.table.setVisible(bool(shown) or not self.items)
        self.no_match.setVisible(not shown and bool(self.items))
        self._filtered = len(shown) < len(self.items)
        self.map.show_only(shown if self._filtered else None)
        self.filter_label.setText(tr("filter_shown", n=len(shown), m=counted(len(self.items), "facility"))
                                  if shown else tr("filter_none"))
        self._sync_panels()

    def clear_filters(self) -> None:
        self.filter.clear()
        self.set_quick_filter("all")

    def _matches(self, k: str, f: Facility, r: FacilityRisk) -> bool:
        """Does the facility pass the filter ``k`` (one of LEVEL_FILTERS or STATE_FILTERS)?"""
        if k in LEVEL_COLORS:
            return is_ranked(f) and r.level == k
        if k == "unranked":
            return not is_ranked(f)
        if k == "due":
            return f.id in self._due_ids
        if k == "cat12":
            from ..core.risk import category_for
            return any(category_for(source_ad(s)) <= 2 for s in held(f.sources))
        if k == "disused":
            return any(s.status == "disused" for s in f.sources)
        if k == "mobile":
            return any(s.mobile for s in held(f.sources))
        return True

    @staticmethod
    def _filter_text(key: str, n: int | None = None) -> str:
        if key.startswith("all_"):
            return tr(f"filter_{key}")
        base = level(key) if key in LEVEL_COLORS else tr(f"chip_{key}")
        return base if n is None else f"{base} ({n})"

    def set_quick_filter(self, key: str) -> None:
        """Show only the facilities of ``key``; anything else clears both filters."""
        for combo in (self.level_filter, self.state_filter):
            combo.setCurrentIndex(max(0, combo.findData(key)))
        self._apply_filter()

    def _dashboard_filter(self, key: str) -> None:
        """A figure of the home page was clicked: its facilities in the list beside the map."""
        self.filter.clear()
        self.set_quick_filter(key)
        self.tabs.setCurrentWidget(self.map)

    def _update_counts(self) -> None:
        """Counts of the filters, the plan's due facilities and the badges of the side bar."""
        from datetime import date

        from .actions_dialogs import is_overdue
        from .plan_dialog import current_plan
        today = date.today()
        try:
            self._due_ids = {p.facility_id for p in current_plan(self, today) if p.due <= today}
        except Exception:  # a broken plan setting must never block the main window
            self._due_ids = set()
        for combo in (self.level_filter, self.state_filter):
            for i in range(combo.count()):
                key = combo.itemData(i)
                combo.setItemText(i, self._filter_text(key, sum(self._matches(key, f, r) for f, r in self.items)))
        if hasattr(self, "rail"):
            overdue = sum(1 for a in self.db.actions() if is_overdue(a, today))
            self.rail.set_badge("actions", overdue)
            self.rail.set_badge("plan", len(self._due_ids))
            self.rail.set_badge("emergency", len(self.db.incidents(open_only=True)))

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
        nothing = tr("zoom_none") if self.selected_id() is None else ""
        allow(self.details_button, nothing, tr("details_button_tip"))
        for b, a in self.fac_buttons:
            allow(b, nothing or self.why_not(a.property("perm")), plain(a.text()))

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
            badge = (f"{risk_gauge.gauge_html(r.level)}<br>{tr('col_cat')}: <b>{r.category or tr('category_none')}</b>")
        else:
            badge = f"<b>{tr('empty_unranked')}</b>"
        insp = self.db.inspections(f.id)
        last = tr("insp_last", d=insp[0]["date"]) if insp else tr("insp_never")
        text = (f"<b>{esc(f.name)}</b><br>{esc(f.city) or '—'} · {enum(f.type)}<br><br>{badge}<br>"
                f"{tr('col_sources')}: {self._sources_held(f)} · {tr('col_ad')}: <b>{fmt_ad(r.aggregate_ad)}</b>"
                f"<br>{last}<br><br><i>{tr('card_hint')}</i>")
        return rtl_html(text)

    def _full_card_html(self, f: Facility, width: int | None = 900, decimals: int | None = None) -> str:
        """Everything about a facility: two columns on screen (``width``), one column on paper.

        ``f`` may be a copy at rounded coordinates (``decimals``) for printing."""
        r = self._find(f.id)[1]
        esc = html.escape
        d = 5 if decimals is None else decimals
        info = [(tr("f_operator"), esc(f.operator) or "—"),
                *([(tr("f_rais_no"), esc(isolated(f.rais_no)))] if f.rais_no else []),
                (tr("card_coords"), f"⁦{f.lat:.{d}f}° N, {f.lon:.{d}f}° E⁩"),
                (tr("f_setting"), enum(f.setting)),
                (tr("f_security"), enum(f.security)),
                (tr("f_threat"), enum(f.threat)),
                (tr("f_incidents"), tr("yes") if f.incidents else tr("no"))]
        state = facility_panel.score(r) if is_ranked(f) else f"<p><b>{tr('empty_unranked')}</b></p>"
        main = (self._card_title(f) + state + facility_panel.rows(self._card_rows(f, r))
                + facility_panel.heading(tr("card_info")) + facility_panel.rows(info))
        if f.notes.strip():
            main += (f"<p>{facility_panel.muted(tr('f_notes').rstrip(':'))}<br>"
                     f"{esc(f.notes.strip()).replace(chr(10), '<br>')}</p>")
        if f.sources:
            side = "right" if is_rtl() else "left"
            line = f"border-bottom:1px solid {theme.css('line')}"
            numbered = ("s_rais",) if any(src.rais_no for src in f.sources) else ()
            head = "".join(f"<td align='{side}' style='{line}'>{facility_panel.muted(tr(k))}</td>" for k in (
                "s_nuclide", "s_activity", "s_form", "s_status", "s_serial", *numbered, "s_now"))
            body = "".join("<tr>" + "".join(f"<td align='{side}' style='{line}'>{v}</td>" for v in (
                f"<b>{esc(src.nuclide)}</b>", f"⁦{src.activity:g} {esc(src.unit)}⁩",
                enum(src.form) + (f" · {tr('s_mobile')}" if src.mobile else ""), enum(src.status),
                esc(src.serial) or "—", *([esc(src.rais_no) or "—"] if numbered else []),
                fmt_ad(source_ad(src)))) + "</tr>" for src in f.sources)
            main += (facility_panel.heading(tr("card_sources"))
                     + f"<table width='100%' cellspacing='0' cellpadding='4'><tr>{head}</tr>{body}</table>")
        main, around = rtl_html(main), rtl_html(self._surroundings_html(f))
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

    @staticmethod
    def _sources_held(f: Facility) -> str:
        """How many sources are at the facility, and how many are missing from it."""
        here = len(held(f.sources))
        missing = len(f.sources) - here
        return f"<b>{here}</b>" + (f" · <b style='color:{theme.css('tone_danger')}'>"
                                   f"{tr('card_missing', n=missing)}</b>" if missing else "")

    def _card_rows(self, f: Facility, r: FacilityRisk) -> list[tuple[str, str]]:
        """The figures of a facility: label, value (HTML)."""
        nuclides = ", ".join(sorted({s.nuclide for s in held(f.sources)}))
        sources = self._sources_held(f) + (f"<br>\u2066{html.escape(nuclides)}\u2069" if nuclides else "")
        insp = self.db.inspections(f.id)
        out = [(tr("card_ad"), f"<b>{fmt_ad(r.aggregate_ad)}</b>"),
               (tr("card_cat"), f"<b>{r.category or tr('category_none')}</b>" if is_ranked(f) else "—"),
               (tr("card_sources"), sources),
               (tr("card_last_insp"), f"<b>{insp[0]['date']}</b>" if insp else tr("card_none"))]
        actions = self.db.actions(facility_id=f.id)
        waiting = sum(a["status"] in PENDING_ACTION for a in actions)
        if waiting:
            from .actions_dialogs import is_overdue
            late = sum(is_overdue(a) for a in actions)
            text = f"<b>{waiting}</b>"
            if late:
                text += f" · <b style='color:{theme.css('tone_danger')}'>{tr('card_overdue', n=late)}</b>"
            out.append((tr("card_open"), text))
        return out

    @staticmethod
    def _card_title(f: Facility) -> str:
        place = " · ".join(html.escape(p) for p in (f.city or "—", enum(f.type)))
        return facility_panel.heading(f.name, 13) + facility_panel.muted(place)

    def _details_html(self, found) -> str:
        """Card of the details panel."""
        f, r = found
        state = facility_panel.score(r) if is_ranked(f) else f"<p><b>{tr('empty_unranked')}</b></p>"
        return rtl_html(self._card_title(f) + state + facility_panel.rows(self._card_rows(f, r))
                        + self._surroundings_html(f))

    def _surroundings_html(self, f: Facility) -> str:
        """Nearest responders, sensitive sites and population around a facility."""
        esc = html.escape
        near = [(kind, f"<b>{esc(isolated(name))}</b><br>{facility_panel.muted(esc(distance))}")
                for kind, name, distance in responders(f.lat, f.lon)]
        def within(r: str) -> str:
            return tr("card_within", r=r).replace(" ", "\u00a0")  # kept on one line

        sites = [(within(r), esc(text)) for r, text in sensitive_sites(f.lat, f.lon)]
        people = [(within(pop_label(rad)), f"<b>{fmt_pop(population_within(f.lat, f.lon, rad))}</b>")
                  for rad in POP_RADII]
        blocks = "".join(facility_panel.heading(tr(title)) + facility_panel.rows(block, width) for title, block, width in (
            ("card_nearest", near, 34), ("card_sites", sites, 30), ("pop_title", people, 50)) if block)
        return blocks + f"<p>{facility_panel.muted(tr('card_osm_note'))}</p>"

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

    def _name_cordon(self, scenario: str) -> None:
        """The whole scenario on hover: a narrow window cuts its end, where the distance stands."""
        self.cordon.setToolTip(f"{tr('cordon_label')} {scenario}")

    def _cordon_chosen(self) -> None:
        self.map.clear_plan()  # its staging points were worked out for another cordon
        self._show_cordon(zoom=True)

    def _show_cordon(self, zoom: bool) -> None:
        found = self._find(self.selected_id())
        self.map.show_cordon(found[0] if found else None, self.cordon.currentData(), zoom=zoom)
        if zoom and found:
            self.tabs.setCurrentWidget(self.map)

    # ================================================================ editing
    def _edit(self, fac: Facility | None) -> None:
        dlg = FacilityDialog(fac, self.cfg, self,
                             lambda number, source: self.db.rais_holder(number, source, fac and fac.id))
        while dlg.exec():
            if may_save(self.session, self):
                saved = self.db.save(dlg.result_facility)
                self.refresh(select_id=saved.id)
                return
            # the form comes back with what was typed, to be copied

    def add_facility(self) -> None:
        self._edit(None)

    def pick_on_map(self) -> None:
        self.start_pick(self._new_facility_at, tr("status_pick"))

    def start_pick(self, handler, hint: str, cancelled=None) -> None:
        """The next click on the map goes to ``handler(lat, lon)``; Esc or another page to ``cancelled()``."""
        self.cancel_pick()
        self._pick = handler, cancelled
        self.tabs.setCurrentWidget(self.map)
        self.map.set_picking(True, hint)
        self.map.setFocus()

    def cancel_pick(self) -> None:
        (_, cancelled), self._pick = self._pick, (None, None)
        self.map.set_picking(False)
        if cancelled is not None:
            cancelled()

    def _on_location_picked(self, lat: float, lon: float) -> None:
        (handler, _), self._pick = self._pick, (None, None)
        if handler is not None:
            handler(lat, lon)

    def _new_facility_at(self, lat: float, lon: float) -> None:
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
                                tr("confirm_delete", name=found[0].name)) == QMessageBox.Yes \
                and may_save(self.session, self):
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
        given, saved = pending.pop("path", None), settings.value("db/path")
        path = given or Path(str(saved or default_db_path()))
        if path.suffix == ".db" and not path.exists():
            path = default_db_path()  # an old plain database that is gone
        elif saved and not given:
            path = find_lost(path, default_db_path())
            if path is None:
                return False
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
            win.restore_pages(rebuild_from)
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
