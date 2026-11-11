"""Main-window menus, shortcuts and toolbar construction."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QToolBar
from . import theme
from .i18n import LANGUAGES, language, tr
from .manual import open_manual


class WindowActions:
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
        self.a_details = act("act_details", lambda: self.show_facility_details(), "Ctrl+D", "view")
        self.a_why = act("act_why", lambda: self.show_facility_details(why=True), perm="view")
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
        m.addActions([self.a_add, self.a_pick, self.a_edit, self.a_delete, self.a_zoom, self.a_details])
        m.addSeparator()
        m.addAction(act("act_import_xlsx", self.import_excel, "Ctrl+I", "import"))
        m.addAction(act("act_import_register", self.import_register, "Ctrl+R", "import"))
        m.addAction(act("act_import_overlay", self.import_overlay_and_show, "Ctrl+H", "import"))
        m.addSeparator()
        m.addAction(act("act_inspections", self.show_inspections, "Ctrl+J", "view"))
        m.addAction(act("act_actions", self.show_actions, "Ctrl+Shift+J", "view"))
        m.addAction(act("act_plan", self.show_plan, "Ctrl+Shift+I", "view"))
        m.addAction(act("act_review", self.show_review, perm="report"))
        m.addAction(act("act_history", self.show_history, "Ctrl+Y", "view"))
        m.addAction(act("act_whatif", self.show_whatif, "Ctrl+W", "view"))
        self.a_response = act("act_response", self.show_response, "Ctrl+G", "view")
        m.addAction(self.a_response)
        m.addAction(act("act_export_xlsx", self.export_excel, perm="export"))
        m.addAction(act("act_template_xlsx", self.save_template))
        m.addSeparator()
        m.addAction(act("act_demo", self.load_demo, perm="edit"))

        m = mb.addMenu(tr("menu_emergency"))
        self.a_report_incident = act("act_report_incident", self.report_incident, perm="edit")
        m.addAction(self.a_report_incident)
        m.addSeparator()
        m.addAction(act("act_incidents", self.show_incidents, perm="view"))
        m.addAction(act("act_incidents_map", self.show_incidents_on_map, perm="view"))

        m = mb.addMenu(tr("menu_view"))
        m.addAction(act("act_map_home", self.show_whole_country, "Ctrl+0"))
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
            a.toggled.connect(
                lambda v, n=name: (
                    self.map.set_layer(n, v),
                    self.settings.setValue(f"layers/{n}", v),
                )
            )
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
        m.addAction(act("act_feedback_register", self.show_feedback_register, perm="users"))
        self._admin_menus.append(m)

        m = mb.addMenu(tr("menu_help"))
        m.addAction(act("act_manual_ar", lambda: open_manual("ar", self)))
        m.addAction(act("act_manual_en", lambda: open_manual("en", self)))
        f1 = QAction(self)
        f1.setShortcut(QKeySequence(Qt.Key_F1))
        f1.triggered.connect(lambda: open_manual(None, self))
        self.addAction(f1)
        m.addSeparator()
        m.addAction(act("act_method", lambda: self.show_methodology(0)))
        m.addAction(act("act_categories", lambda: self.show_methodology(1)))
        m.addAction(act("act_calculator", lambda: self.show_methodology(2), "Ctrl+K"))
        m.addAction(act("act_references", self.show_references))
        m.addSeparator()
        m.addAction(act("act_feedback", self.send_feedback, "F8"))
        m.addAction(act("act_my_feedback", self.show_my_feedback))
        m.addSeparator()
        m.addAction(act("act_about", self.about))

        tb = QToolBar()
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(tb)
        for key, a in (
            ("tb_add", self.a_add),
            ("tb_pick", self.a_pick),
            ("tb_edit", self.a_edit),
            ("tb_delete", self.a_delete),
        ):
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
