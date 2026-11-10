"""Main window: ranked facility list, risk map, Farmer chart and assessment panel."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSettings, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QIcon, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
                               QTabWidget, QToolBar, QVBoxLayout, QWidget)

from .. import excel_io, export
from ..core.model import Facility
from ..core.risk import CORDONS, LEVEL_COLORS, FacilityRisk, assess
from .. import backup, secure
from ..db import Database
from ..demo import demo_facilities
from ..excel_io import APPROX_MARK
from . import qt_ar
from .auth_dialogs import (AuditDialog, ChangePasswordDialog, Session, UsersDialog, open_session,
                           role_name)
from .about import AboutDialog, make_splash, splash_enabled
from .manual import open_manual
from .backup_dialog import BackupDialog, load_policy
from .idle_lock import IdleLock, UnlockDialog
from .facility_dialog import FacilityDialog
from .farmer_chart import FarmerChart
from ..geo.population import population_within
from . import theme
from .i18n import (LANGUAGES, POP_RADII, enum, fmt_ad, fmt_pop, is_rtl, language, level, pop_label,
                   set_language, sites_summary, tr)
from .map_view import RiskMapView

ASSETS = Path(__file__).with_name("assets")

COLS = ("col_rank", "col_name", "col_city", "col_type", "col_sources", "col_ad", "col_cat",
        "col_l", "col_c", "col_level")


def default_db_path() -> Path:
    d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    d.mkdir(parents=True, exist_ok=True)
    return d / "radriskmap.rrm"


class MainWindow(QMainWindow):
    languageChanged = Signal(str)
    themeChanged = Signal(str)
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
        split = QSplitter(Qt.Horizontal)
        self.setCentralWidget(split)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("filter_placeholder"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        lv.addWidget(self.filter)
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
        lv.addWidget(self.table, 1)

        self.details = QLabel(tr("details_empty"))
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.RichText)
        self.details.setAlignment(Qt.AlignTop)
        self.details.setStyleSheet(f"QLabel{{background:{theme.css('panel_bg')};border:1px solid {theme.css('panel_border')};padding:8px;}}")
        self.details.setMinimumHeight(230)
        lv.addWidget(self.details)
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
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.user_label)
        self.statusBar().addPermanentWidget(self.credit_label)

    def _build_actions(self) -> None:
        self._guarded: list[QAction] = []
        self._admin_menus = []

        def act(key, slot, shortcut=None, perm=None):
            a = QAction(tr(key), self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if perm:
                a.setProperty("perm", perm)
                self._guarded.append(a)
            return a

        self.a_add = act("act_add", self.add_facility, "Ctrl+N", "edit")
        self.a_edit = act("act_edit", self.edit_facility, "Ctrl+E", "edit")
        self.a_delete = act("act_delete", self.delete_facility, QKeySequence.Delete, "edit")
        self.a_zoom = act("act_zoom_fac", self.zoom_selected, "Ctrl+Shift+F", "view")
        self.a_pick = act("act_pick", self.pick_on_map, "Ctrl+M", "edit")

        mb = self.menuBar()
        m = mb.addMenu(tr("menu_file"))
        m.addAction(act("act_new_db", self.new_db))
        m.addAction(act("act_open_db", self.choose_db, "Ctrl+O"))
        m.addSeparator()
        m.addAction(act("act_report", self.make_report, "Ctrl+P", "report"))
        m.addSeparator()
        self.export_actions = [
            act("act_export_csv", lambda: self.export("csv"), perm="export"),
            act("act_export_geojson", lambda: self.export("geojson"), perm="export"),
            act("act_export_kml", lambda: self.export("kml"), perm="export"),
        ]
        m.addActions(self.export_actions)
        m.addSeparator()
        m.addAction(act("act_password", self.change_password))
        m.addAction(act("act_lock_now", self.lock_screen, "Ctrl+Shift+L"))
        m.addAction(act("act_logout", self.request_logout, "Ctrl+L"))
        m.addAction(act("act_exit", self.close, "Ctrl+Q"))

        m = mb.addMenu(tr("menu_data"))
        m.addActions([self.a_add, self.a_pick, self.a_edit, self.a_delete, self.a_zoom])
        m.addSeparator()
        m.addAction(act("act_import_xlsx", self.import_excel, "Ctrl+I", "import"))
        m.addAction(act("act_import_register", self.import_register, "Ctrl+R", "import"))
        m.addAction(act("act_import_overlay", self.import_overlay_and_show, "Ctrl+H", "import"))
        m.addSeparator()
        m.addAction(act("act_inspections", self.show_inspections, "Ctrl+J", "view"))
        m.addAction(act("act_history", self.show_history, "Ctrl+Y", "view"))
        m.addAction(act("act_whatif", self.show_whatif, "Ctrl+W", "view"))
        self.a_response = act("act_response", self.show_response, "Ctrl+G", "view")
        m.addAction(self.a_response)
        m.addAction(act("act_export_xlsx", self.export_excel, perm="export"))
        m.addAction(act("act_template_xlsx", self.save_template))
        m.addSeparator()
        m.addAction(act("act_demo", self.load_demo, perm="edit"))

        m = mb.addMenu(tr("menu_view"))
        m.addAction(act("act_overlays", self.show_overlays, "Ctrl+Shift+H"))
        m.addAction(act("act_clear_plan", self.map.clear_plan))
        m.addSeparator()
        tm = m.addMenu(tr("menu_theme"))
        tgrp = QActionGroup(self)
        for name in theme.CHOICES:
            a = QAction(tr(f"theme_{name}"), self, checkable=True, checked=name == theme.choice())
            a.triggered.connect(lambda _=False, n=name: self.themeChanged.emit(n))
            tgrp.addAction(a)
            tm.addAction(a)
        m.addSeparator()
        for name in ("cities", "grid", "roads", "population", "sites", "mobile"):
            default = "false" if name in ("population", "sites") else "true"
            on = str(self.settings.value(f"layers/{name}", default)).lower() == "true"
            self.map.set_layer(name, on)
            a = QAction(tr(f"layer_{name}"), self, checkable=True, checked=on)
            a.toggled.connect(lambda v, n=name: (self.map.set_layer(n, v),
                                                  self.settings.setValue(f"layers/{n}", v)))
            m.addAction(a)

        m = mb.addMenu(tr("menu_language"))
        grp = QActionGroup(self)
        for code, name in LANGUAGES.items():
            a = QAction(name, self, checkable=True, checked=code == language())
            a.triggered.connect(lambda _=False, c=code: self.languageChanged.emit(c))
            grp.addAction(a)
            m.addAction(a)

        m = mb.addMenu(tr("menu_admin"))
        m.addAction(act("act_users", self.manage_users, perm="users"))
        m.addAction(act("act_audit", self.show_audit, perm="audit"))
        m.addAction(act("act_verify_audit", self.verify_audit, perm="audit"))
        m.addAction(act("act_backup", self.backup_settings, perm="users"))
        m.addAction(act("act_settings", self.security_settings, perm="users"))
        self._admin_menus.append(m)

        m = mb.addMenu(tr("menu_help"))
        m.addAction(act("act_manual_ar", lambda: open_manual("ar", self)))
        m.addAction(act("act_manual_en", lambda: open_manual("en", self)))
        f1 = QAction(self)
        f1.setShortcut(QKeySequence(Qt.Key_F1))
        f1.triggered.connect(lambda: open_manual(None, self))
        self.addAction(f1)
        m.addSeparator()
        m.addAction(act("act_method", lambda: QMessageBox.information(
            self, tr("act_method").replace("&", ""), tr("method_text"))))
        m.addAction(act("act_about", self.about))

        tb = QToolBar()
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(tb)
        for key, a in (("tb_add", self.a_add), ("tb_pick", self.a_pick), ("tb_edit", self.a_edit),
                       ("tb_delete", self.a_delete)):
            b = QAction(tr(key), self)
            b.triggered.connect(a.trigger)
            a.enabledChanged.connect(b.setEnabled)
            tb.addAction(b)
        tb.addSeparator()
        zoom = QAction(tr("tb_zoom"), self)
        zoom.triggered.connect(self.a_zoom.trigger)
        zoom.setToolTip(tr("act_zoom_fac").replace("&", "") + " (Ctrl+Shift+F)")
        tb.addAction(zoom)
        fit = QAction(tr("tb_fit"), self)
        fit.triggered.connect(self.map.fit_country)
        tb.addAction(fit)
        tb.addSeparator()
        exp = QAction(tr("tb_export"), self)
        exp.triggered.connect(lambda: self.export("geojson"))
        exp.setProperty("perm", "export")
        self._guarded.append(exp)
        tb.addAction(exp)

    # ================================================================ data
    def config_path(self) -> Path:
        return self.db.path.with_name("risk_config.json")

    def set_session(self, session: Session) -> None:
        if self.session and self.session is not session:
            self.session.db.log("logout")
            if not self._allow_leave():
                session.close()
                return
            self.session.close()
        self.session, self.db = session, session.db
        if not session.read_only:
            session.db.on_change = self._guarded_save
        path = session.path
        from .settings_dialog import load_config
        self.cfg = load_config(session.db, self.config_path())
        self.settings.setValue("db/path", str(path))
        self.count_label.setToolTip(tr("status_db", path=path))
        u = session.user
        self.user_label.setText(tr("status_user", name=u.display, role=role_name(u.role)))
        self._update_title()
        self._apply_permissions()
        self.overlays = self.db.overlays()
        self.map.set_overlays(self.overlays)
        self.map.set_mobile_locations(self.db.last_locations())
        self.refresh()
        self._auto_backup()
        self.idle.restart()

    def can(self, permission: str) -> bool:
        return self.session is not None and self.session.can(permission)

    def _update_title(self) -> None:
        self.dirty_label.setText(tr("unsaved_badge") if self.session.store.dirty else "")
        self.dirty_label.setVisible(self.session.store.dirty)
        ro = f"  — {tr('read_only_title')}" if self.session.read_only else ""
        self.setWindowTitle(f"{tr('app_name')} — {tr('app_subtitle')}  [{self.session.path.name}]{ro}")
        self.ro_label.setVisible(self.session.read_only)

    def _go_read_only(self, message: str) -> None:
        """Stop writing: the file belongs to someone else now (or changed under us)."""
        s = self.session
        s.read_only = True
        s.db.on_change = None
        if s.lock:
            s.lock.release()
        self._apply_permissions()
        self._update_title()
        QMessageBox.warning(self, tr("lock_title"), message)

    def _guarded_save(self, con) -> None:
        try:
            self.session.store.save(con)
        except secure.ConcurrentModificationError:
            self._go_read_only(tr("err_concurrent"))
            self._recover_save(False)
        except OSError as e:  # network folder unreachable, disk full ...
            QMessageBox.critical(self, tr("lock_title"), tr("err_save_failed", err=e))
            self._recover_save(True)
        self._update_title()

    def _recover_save(self, retry: bool, leaving: bool = False) -> None:
        """Unsaved edits: retry, save an encrypted copy, or (when leaving) discard them."""
        self._update_title()
        box = QMessageBox(QMessageBox.Warning, tr("lock_title"), tr("unsaved_warning"), parent=self)
        again = box.addButton(tr("retry_save"), QMessageBox.AcceptRole) if retry else None
        copy = box.addButton(tr("save_copy"), QMessageBox.ActionRole)
        discard = box.addButton(tr("discard_changes"), QMessageBox.DestructiveRole) if leaving else None
        cancel = box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        if again is not None and box.clickedButton() is again:
            self._guarded_save(self.db.con)
        elif box.clickedButton() is copy:
            self._save_copy()
        elif discard is not None and box.clickedButton() is discard and self._ask(
                "discard_changes", "confirm_discard", "discard_changes"):
            # only offered when the session is ending: its in-memory edits go with it, and nothing
            # more is written (no audit entry either: it could not be saved)
            self.session.store.dirty = False
            self.db.on_change = None
            self._update_title()

    def _save_copy(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("save_copy"),
                                           str(self.session.path.with_stem(self.session.path.stem + "-copy")),
                                           "RadRiskMap (*.rrm)")
        if p:
            try:
                self.session.store.save_copy(self.db.con, Path(p).with_suffix(".rrm"))
            except OSError as e:
                QMessageBox.critical(self, tr("lock_title"), tr("err_save_failed", err=e))
        self._update_title()

    def _allow_leave(self, discard: bool = False) -> bool:
        """True when the session holds no unsaved edits (after retry / copy / discard).
        ``discard`` offers dropping them: only when the session is certainly ending."""
        if not self.session.store.dirty:
            return True
        self._recover_save(not self.session.read_only, leaving=discard)
        return not self.session.store.dirty

    def lock_screen(self) -> None:
        """Hide the data and ask for the password again (automatic lock)."""
        self.db.log("screen_lock")
        hidden = [w for w in QApplication.topLevelWidgets()   # open dialogs too
                  if w is not self and w.isVisible() and w.isWindow()]
        for w in hidden:
            w.hide()
        self.hide()
        dlg = UnlockDialog(self.session)
        dlg.exec()
        if dlg.logout:
            for w in hidden:
                w.close()
            self.logout()
            return
        self.db.log("screen_unlock")
        self.show()
        for w in hidden:  # a dialog that was open goes on where it was
            w.show()

    def security_settings(self) -> None:
        from .settings_dialog import SettingsDialog
        dlg = SettingsDialog(self)
        if dlg.exec():
            self.idle.restart()
            self.cfg = dlg.saved_config or self.cfg
            self.refresh()

    def _heartbeat(self) -> None:
        s = self.session
        if s and not s.read_only and s.lock and not s.lock.heartbeat():
            self._go_read_only(tr("err_lock_lost"))

    def _apply_permissions(self) -> None:
        for a in self._guarded:
            a.setEnabled(self.can(a.property("perm")))
        for m in self._admin_menus:
            m.menuAction().setVisible(self.can("users"))

    def _switch(self, path: Path) -> None:
        if not self._allow_leave():
            return
        session = open_session(path, self)
        if session:
            self.set_session(session)
            self.map.fit_country()

    def new_db(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("act_new_db").replace("&", ""),
                                           str(self.db.path.parent), "RadRiskMap (*.rrm)")
        if p:
            path = Path(p).with_suffix(".rrm")
            if path.exists():
                QMessageBox.warning(self, tr("create_title"), tr("err_target_exists", path=path))
                return
            self._switch(path)

    def choose_db(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, tr("act_open_db").replace("&", ""),
                                           str(self.db.path.parent),
                                           "RadRiskMap (*.rrm);;" + tr("filter_old_db") + " (*.db)")
        if p:
            self._switch(Path(p))

    def _ask(self, title_key: str, text_key: str, yes_key: str) -> bool:
        """Yes / Cancel question whose safe answer (Cancel) is the default."""
        box = QMessageBox(QMessageBox.Question, tr(title_key).replace("&", ""), tr(text_key), parent=self)
        yes = box.addButton(tr(yes_key).replace("&", ""), QMessageBox.AcceptRole)
        no = box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def request_logout(self) -> None:
        """File > Log Out: confirm, then go back to the log-in screen."""
        if self._ask("act_logout", "confirm_logout", "act_logout"):
            self.logout()

    def logout(self) -> None:
        if not self._allow_leave(discard=True):
            self.show()
            return
        self.idle.stop()
        self._closing_for = "logout"
        self.session.db.log("logout")
        if not self._allow_leave():
            self._closing_for = None
            self.idle.restart()
            return
        self.logoutRequested.emit()

    def change_password(self) -> None:
        if ChangePasswordDialog(self.session, self).exec():
            QMessageBox.information(self, tr("act_password").replace("&", "").rstrip("."), tr("password_changed"))

    def manage_users(self) -> None:
        UsersDialog(self.session, self).exec()

    def show_audit(self) -> None:
        AuditDialog(self.session, self).exec()

    def verify_audit(self) -> None:
        if not self.can("audit"):
            return
        broken = self.db.verify_audit()
        if broken is None:
            QMessageBox.information(self, tr("act_verify_audit"), tr("audit_chain_ok"))
        else:
            QMessageBox.warning(self, tr("act_verify_audit"), tr("audit_chain_broken", row=broken))

    def import_overlay(self):
        """Read a HotSpot / KML / KMZ / GeoJSON file into a new layer; returns it or None."""
        p, _ = QFileDialog.getOpenFileName(self, tr("act_import_overlay").replace("&", "").rstrip("."),
                                           str(self.db.path.parent), tr("ov_filter") + " (*.kml *.kmz *.geojson *.json)")
        if not p:
            return None
        from ..geo.overlay import read_file
        try:
            ov = read_file(Path(p))
        except Exception as e:  # malformed XML / JSON, empty file ...
            QMessageBox.critical(self, tr("act_import_overlay").replace("&", "").rstrip("."),
                                 tr("ov_unreadable", err=e))
            return None
        self.db.save_overlay(ov, f"{Path(p).name} · {len(ov.shapes)}")
        self.overlays.append(ov)
        self.map.set_overlays(self.overlays)
        self.map.fit_overlay(ov)
        self.tabs.setCurrentWidget(self.map)
        return ov

    def import_overlay_and_show(self) -> None:
        if self.import_overlay() is not None:
            self.show_overlays()

    def show_inspections(self) -> None:
        from .history_dialogs import InspectionDialog
        fid = self.selected_id()
        if fid is None:
            QMessageBox.information(self, tr("act_inspections").replace("&", "").rstrip("."), tr("select_facility_first"))
            return
        dlg = InspectionDialog(self, fid)
        dlg.exec()
        self.refresh(select_id=fid)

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

    def backup_settings(self) -> None:
        dlg = BackupDialog(self.session, self)
        dlg.exec()
        if dlg.restored:  # the file on disk changed: log in again to the restored copy
            self._closing_for = "logout"
            self.logoutRequested.emit()

    def flash(self, text: str, ms: int = 8000) -> None:
        self.msg_label.setText(text)
        self._msg_timer.start(ms)

    def _auto_backup(self) -> None:
        """Scheduled backup, checked at log-in and then every hour."""
        if not self.session or self.session.read_only or os.environ.get("RADRISKMAP_NO_AUTOBACKUP"):
            return  # the variable is set by test and screenshot scripts
        pol = load_policy(self.session.db)
        try:
            if backup.is_due(pol, self.session.path):
                self.session.db.log("backup_auto", pol.frequency, pol.folder)
                path = backup.make_backup(self.session.path, Path(pol.folder))
                backup.prune(Path(pol.folder), self.session.path.stem, pol.keep)
                self.flash(tr("backup_auto_done", path=path), 10000)
        except OSError as e:
            self.flash(tr("err_backup", err=e), 15000)

    def refresh(self, select_id: int | None = None) -> None:
        facs = self.db.facilities()
        self.items = export.ranked([(f, assess(f, self.cfg)) for f in facs])
        keep = select_id if select_id is not None else self.selected_id()
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.items))
        for r, (f, risk) in enumerate(self.items):
            vals = [r + 1, f.name, f.city, enum(f.type), len(f.sources), fmt_ad(risk.aggregate_ad),
                    risk.category or tr("category_none"), risk.likelihood, risk.consequence,
                    level(risk.level)]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                it.setData(Qt.UserRole, f.id)
                if c not in (1, 2, 3):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == len(vals) - 1:
                    it.setBackground(QBrush(QColor(LEVEL_COLORS[risk.level])))
                    it.setForeground(QBrush(QColor("#111111")))  # readable on the level colour in both themes
                self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.map.set_facilities(self.items)
        self.farmer.set_data(self.items, self.cfg)
        self.dashboard.refresh()
        counts = {lv: sum(1 for _, r in self.items if r.level == lv) for lv in LEVEL_COLORS}
        self.count_label.setText(tr("status_count", n=len(self.items), vh=counts["very_high"],
                                    h=counts["high"], m=counts["medium"], l=counts["low"]))
        self._apply_filter(self.filter.text())
        self.select_facility(keep, center=False)

    def _dashboard_select(self, fid: int) -> None:
        self.select_facility(fid, center=False)
        f = self._find(fid)
        if f:
            self.tabs.setCurrentWidget(self.map)
            self.map.center_on(f[0])

    def _apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 1).text().lower()
            city = self.table.item(r, 2).text().lower()
            self.table.setRowHidden(r, bool(t) and t not in name and t not in city)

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
        self._show_cordon(zoom=False)
        if found and center and self.cordon.currentData() is None:
            self.map.center_on(found[0])

    def _on_table_selection(self) -> None:
        self.select_facility(self.selected_id())

    def _show_details(self, found) -> None:
        if not found:
            self.details.setText(tr("details_empty"))
            return
        f, r = found
        pops = [f"{pop_label(rad)}: <b>{fmt_pop(population_within(f.lat, f.lon, rad))}</b>"
                for rad in POP_RADII]
        pop = (f"<br><br><b>{tr('pop_title')}</b><br>" + " · ".join(pops[:4]) + "<br>"
               + " · ".join(pops[4:]))
        site_lines, near = sites_summary(f.lat, f.lon)
        insp = self.db.inspections(f.id)
        if insp:
            open_actions = sum(1 for i in insp if i["actions"] and not i["closed"])
            pop += f"<br><br><b>{tr('insp_last', d=insp[0]['date'])}</b>"
            if open_actions:
                pop += f" · {tr('insp_open_actions', n=open_actions)}"
        else:
            pop += f"<br><br><b>{tr('insp_never')}</b>"
        pop += (f"<br><br><b>{tr('sites_title')}</b><br>" + "<br>".join(site_lines)
                + f"<br><br><b>{tr('responders_title')}</b><br>" + "<br>".join(near))
        self.details.setText(tr(
            "details_text", name=f.name, city=f.city or "—", type=enum(f.type), n=len(f.sources),
            ad=fmt_ad(r.aggregate_ad), cat=r.category or tr("category_none"), c=r.consequence,
            l=r.likelihood, s=r.score, color=LEVEL_COLORS[r.level], level=level(r.level), pop=pop))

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
        menu.addAction(self.a_zoom)
        menu.addSeparator()
        menu.addActions([self.a_edit, self.a_delete])
        menu.addSeparator()
        menu.addAction(self.a_response)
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
        self.tabs.setCurrentWidget(self.map)
        self.map.set_picking(True)
        self.map.setFocus()
        self.flash(tr("status_pick"), 15000)

    def _on_location_picked(self, lat: float, lon: float) -> None:
        self.statusBar().clearMessage()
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

    def load_demo(self) -> None:
        demo_names = {f.name for ar in (True, False) for f in demo_facilities("", ar)}
        if any(f.name.startswith(n) for f, _ in self.items for n in demo_names):
            QMessageBox.information(self, tr("act_demo").replace("&", ""), tr("demo_exists"))
            return
        if QMessageBox.question(self, tr("act_demo").replace("&", ""), tr("confirm_demo")) != QMessageBox.Yes:
            return
        self.db.save_many(demo_facilities(tr("demo_suffix"), language() == "ar"), "demo_load")
        self.refresh()
        self.map.fit_country()

    def make_report(self) -> None:
        p, _ = QFileDialog.getSaveFileName(
            self, tr("act_report").replace("&", "").rstrip("."),
            str(self.db.path.with_name(f"radriskmap_report_{language()}.pdf")), "PDF (*.pdf)")
        if not p:
            return
        from .report import save_pdf
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            from .settings_dialog import load_approval
            save_pdf(Path(p), self.items, self.cfg, self.db.path.name, self.overlays, load_approval(self.db))
            self.db.log("report_pdf", Path(p).name, str(len(self.items)))
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(self, tr("act_report").replace("&", "").rstrip("."), tr("rep_saved", path=p))

    # ================================================================ Excel
    def _xlsx_path(self, save: bool, name: str) -> Path | None:
        if save:
            p, _ = QFileDialog.getSaveFileName(self, tr("tb_export"), str(self.db.path.with_name(name)),
                                               "Excel (*.xlsx)")
        else:
            p, _ = QFileDialog.getOpenFileName(self, tr("act_import_xlsx").replace("&", ""),
                                               str(self.db.path.parent), "Excel (*.xlsx *.xlsm)")
        return Path(p) if p else None

    def save_template(self) -> None:
        p = self._xlsx_path(True, tr("xlsx_template_name"))
        if p:
            excel_io.write_workbook(p, [], language(), template=True)
            QMessageBox.information(self, tr("act_template_xlsx").replace("&", ""),
                                    tr("xlsx_template_saved", path=p))

    def export_excel(self) -> None:
        p = self._xlsx_path(True, "radriskmap_register.xlsx")
        if p:
            facs = [f for f, _ in self.items]
            excel_io.write_workbook(p, facs, language())
            self.db.log("export_xlsx", p.name, str(len(facs)))
            QMessageBox.information(self, tr("tb_export"), tr("exported", n=len(facs), path=p))

    def import_excel(self) -> None:
        p = self._xlsx_path(False, "")
        if not p:
            return
        title = tr("act_import_xlsx").replace("&", "").rstrip(".")
        try:
            res = excel_io.read_workbook(p)
        except Exception as e:  # unreadable / not an Excel file
            QMessageBox.critical(self, title, tr("xlsx_unreadable", err=e))
            return
        self._confirm_import(res, title, "import_excel", p.name)

    def import_register(self) -> None:
        """External register (RAIS+ export, any Excel / CSV) through the column-mapping dialog."""
        from .register_dialog import RegisterImportDialog
        dlg = RegisterImportDialog(self, str(self.db.path.parent))
        if dlg.exec() and dlg.result is not None:
            self._confirm_import(dlg.result, dlg.windowTitle(), "import_register", dlg.path.name)

    def _confirm_import(self, res, title: str, action: str, filename: str) -> None:
        """Summary (new / skipped / rows with errors), confirmation, then one audited save."""
        existing = {f.name.strip().lower() for f, _ in self.items}
        new = [f for f in res.facilities if f.name.strip().lower() not in existing]
        dup = [f.name for f in res.facilities if f.name.strip().lower() in existing]
        lines = [tr("xlsx_summary", rows=res.rows, facs=len(new), srcs=sum(len(f.sources) for f in new))]
        lines.extend(res.review_lines())
        if res.approximate:
            lines.append(tr("reg_approx_note", n=res.approximate))
        if dup:
            lines.append(tr("xlsx_dups", n=len(dup), names="، ".join(dup[:10]) if is_rtl() else ", ".join(dup[:10])))
        if res.errors:
            lines.append(tr("xlsx_errors", n=len(res.errors)))
            lines += [f"  • {tr('xlsx_row', row=r)}: {self._xlsx_error(e)}" for r, e in res.errors[:25]]
            if len(res.errors) > 25:
                lines.append("  …")
        if not new:
            QMessageBox.warning(self, title, "\n".join(lines + ["", tr("xlsx_nothing")]))
            return
        box = QMessageBox(QMessageBox.Question, title, "\n".join(lines + ["", tr("xlsx_confirm")]),
                          QMessageBox.Yes | QMessageBox.No, self)
        if box.exec() != QMessageBox.Yes:
            return
        self.db.save_many(new, action, filename)
        self.refresh()
        self.map.fit_country()

    @staticmethod
    def _xlsx_error(e: str) -> str:
        key, _, detail = e.partition(":")
        return tr(f"xlsx_err_{key}", detail=detail)

    def export(self, kind: str) -> None:
        filters = {"csv": "CSV (*.csv)", "geojson": "GeoJSON (*.geojson)", "kml": "KML (*.kml)"}
        p, _ = QFileDialog.getSaveFileName(self, tr("tb_export"),
                                           str(self.db.path.with_name(f"radriskmap.{kind}")),
                                           filters[kind])
        if not p:
            return
        getattr(export, f"to_{kind}")(self.items, Path(p))
        self.db.log(f"export_{kind}", Path(p).name, str(len(self.items)))
        QMessageBox.information(self, tr("tb_export"), tr("exported", n=len(self.items), path=p))

    def about(self) -> None:
        AboutDialog(self).exec()

    def closeEvent(self, ev):  # noqa: N802
        # the window's X button or File > Exit: ask first (not when logging out or rebuilding),
        # then deal with unsaved edits (retry / copy / discard)
        if self._closing_for is None and not os.environ.get("RADRISKMAP_NO_EXIT_CONFIRM") \
                and not self._ask("act_exit", "confirm_exit", "act_exit"):
            ev.ignore()
            return
        if self._closing_for is None and not self._allow_leave(discard=True):
            ev.ignore()
            return
        if self._closing_for != "logout":
            self.idle.stop()
        if self.session and self._closing_for is None:
            self.session.db.log("logout")
            if not self._allow_leave():
                self.idle.restart()
                ev.ignore()
                return
            self.session.close()
        super().closeEvent(ev)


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
        theme.apply(app)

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
