"""Main-window menus, shortcuts and toolbar construction."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QPushButton, QToolBar
from . import theme
from .i18n import LANGUAGES, language, tr
from .manual import open_manual
from .shell import icon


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

        # menus by task (v0.4): file, facilities, follow-up, analysis, emergency, import / export, view,
        # administration, help; every action keeps its key, shortcut and permission
        mb = self.menuBar()
        m = mb.addMenu(tr("menu_file"))
        m.addAction(act("act_new_db", self.new_db))
        m.addAction(act("act_open_db", self.choose_db, "Ctrl+O"))
        m.addSeparator()
        self.a_password = act("act_password", self.change_password)
        self.a_recovery = act("act_recovery", self.recovery_question)
        self.a_lock = act("act_lock_now", self.lock_screen, "Ctrl+Shift+L")
        self.a_logout = act("act_logout", self.request_logout, "Ctrl+L")
        self.a_exit = act("act_exit", self.close, "Ctrl+Q")
        m.addActions([self.a_password, self.a_recovery, self.a_lock, self.a_logout, self.a_exit])

        m = mb.addMenu(tr("menu_facilities"))
        m.addActions([self.a_add, self.a_pick, self.a_edit, self.a_delete])
        m.addSeparator()
        m.addActions([self.a_details, self.a_why, self.a_zoom])
        m.addSeparator()
        m.addAction(act("act_history", self.show_history, "Ctrl+Y", "view"))

        m = mb.addMenu(tr("menu_followup"))
        self.a_inspections = act("act_inspections", self.show_inspections, "Ctrl+J", "view")
        self.a_actions = act("act_actions", self.show_actions, "Ctrl+Shift+J", "view")
        self.a_plan = act("act_plan", self.show_plan, "Ctrl+Shift+I", "view")
        self.a_review = act("act_review", self.show_review, perm="report")
        m.addActions([self.a_inspections, self.a_actions, self.a_plan])
        m.addSeparator()
        m.addAction(self.a_review)

        m = mb.addMenu(tr("menu_analysis"))
        m.addAction(act("act_whatif", self.show_whatif, "Ctrl+W", "view"))
        self.a_response = act("act_response", self.show_response, "Ctrl+G", "view")
        m.addAction(self.a_response)

        m = mb.addMenu(tr("menu_emergency"))
        self.a_report_incident = act("act_report_incident", self.report_incident, perm="edit")
        m.addAction(self.a_report_incident)
        m.addSeparator()
        self.a_incidents = act("act_incidents", self.show_incidents, perm="view")
        m.addAction(self.a_incidents)
        m.addAction(act("act_incidents_map", self.show_incidents_on_map, perm="view"))

        m = mb.addMenu(tr("menu_io"))
        m.addAction(act("act_import_xlsx", self.import_excel, "Ctrl+I", "import"))
        m.addAction(act("act_import_register", self.import_register, "Ctrl+R", "import"))
        m.addAction(act("act_import_overlay", self.import_overlay_and_show, "Ctrl+H", "import"))
        m.addSeparator()
        self.a_report = act("act_report", self.make_report, "Ctrl+P", "report")
        m.addAction(self.a_report)
        self.export_actions = [
            act("act_export_csv", lambda: self.export("csv"), perm="export"),
            act("act_export_geojson", lambda: self.export("geojson"), perm="export"),
            act("act_export_kml", lambda: self.export("kml"), perm="export"),
        ]
        m.addActions(self.export_actions)
        m.addSeparator()
        m.addAction(act("act_export_xlsx", self.export_excel, perm="export"))
        m.addAction(act("act_template_xlsx", self.save_template))

        m = mb.addMenu(tr("menu_view"))
        m.addAction(act("act_map_home", self.show_whole_country, "Ctrl+0"))
        m.addAction(act("act_overlays", self.show_overlays, "Ctrl+Shift+H"))
        m.addAction(act("act_clear_plan", self.map.clear_plan))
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
        m.addSeparator()
        tm = m.addMenu(tr("menu_theme"))
        tgrp = QActionGroup(self)
        for name in theme.CHOICES:
            a = QAction(tr(f"theme_{name}"), self, checkable=True, checked=name == theme.choice())
            a.triggered.connect(lambda _=False, n=name: self.themeChanged.emit(n))
            tgrp.addAction(a)
            tm.addAction(a)
        fm = m.addMenu(tr("menu_font"))
        fgrp = QActionGroup(self)
        for pct in theme.SCALES:
            a = QAction(tr(f"font_{pct}"), self, checkable=True, checked=pct == theme.scale())
            a.triggered.connect(lambda _=False, v=pct: self.fontScaleChanged.emit(v))
            fgrp.addAction(a)
            fm.addAction(a)
        lm = m.addMenu(tr("menu_language"))
        grp = QActionGroup(self)
        for code, name in LANGUAGES.items():
            a = QAction(name, self, checkable=True, checked=code == language())
            a.triggered.connect(lambda _=False, c=code: self.languageChanged.emit(c))
            grp.addAction(a)
            lm.addAction(a)

        m = mb.addMenu(tr("menu_admin"))
        self.admin_menu = m
        m.addAction(act("act_users", self.manage_users, perm="users"))
        m.addAction(act("act_audit", self.show_audit, perm="audit"))
        m.addAction(act("act_verify_audit", self.verify_audit, perm="audit"))
        m.addAction(act("act_backup", self.backup_settings, perm="users"))
        m.addAction(act("act_settings", self.security_settings, perm="users"))
        m.addAction(act("act_feedback_register", self.show_feedback_register, perm="users"))
        m.addSeparator()
        # fictional training data: administrators only, and only into an empty database
        self.a_demo = act("act_demo", self.load_demo, perm="users")
        m.addAction(self.a_demo)
        self._admin_menus.append(m)

        m = mb.addMenu(tr("menu_help"))
        self.help_menu = m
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
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(16, 16))
        self.command_bar = tb  # placed under the top bar by _build_shell()
        for key, a in (
            ("tb_add", self.a_add),
            ("tb_pick", self.a_pick),
            ("tb_edit", self.a_edit),
            ("tb_delete", self.a_delete),
        ):
            glyph = {"tb_add": "add", "tb_pick": "pin", "tb_edit": "edit", "tb_delete": "delete"}[key]
            b = QAction(icon(glyph, "on_primary" if key == "tb_add" else "text", 16), tr(key), self)
            b.triggered.connect(a.trigger)
            a.enabledChanged.connect(b.setEnabled)
            tb.addAction(b)
            if key == "tb_add":
                tb.widgetForAction(b).setObjectName("PrimaryCommand")
        tb.addSeparator()
        zoom = QAction(icon("zoom", "text", 16), tr("tb_zoom"), self)
        zoom.triggered.connect(self.a_zoom.trigger)
        zoom.setToolTip(tr("act_zoom_fac").replace("&", "") + " (Ctrl+Shift+F)")
        tb.addAction(zoom)
        fit = QAction(icon("fit", "text", 16), tr("tb_fit"), self)
        fit.triggered.connect(self.map.fit_country)
        tb.addAction(fit)
        tb.addSeparator()
        exp = QAction(icon("export", "text", 16), tr("tb_export"), self)
        exp.triggered.connect(lambda: self.export("geojson"))
        exp.setProperty("perm", "export")
        self._guarded.append(exp)
        tb.addAction(exp)
        self._build_shell()

    def _build_shell(self) -> None:
        """Navigation rail and top bar around the work area; the classic menu bar is hidden."""
        from .shell import NavRail, TopBar, menu_actions, open_palette, sub_menus

        mb = self.menuBar()
        menus = {m.menuAction(): m for m in sub_menus(mb)}
        self.classic_menus = [menus[a] for a in mb.actions() if a in menus]
        # shortcuts of actions in a hidden menu bar would stop working: the window owns them too
        for a in menu_actions(self.classic_menus):
            if a not in self.actions():
                self.addAction(a)
        mb.hide()
        self.a_search = QAction(tr("search_hint").split("   ")[0], self)
        self.a_search.setShortcut(QKeySequence("Ctrl+F"))
        self.a_search.triggered.connect(lambda: open_palette(self))
        self.addAction(self.a_search)

        self.rail = NavRail()
        self.rail.add_page("home", tr("nav_home"), tr("nav_home_tip"),
                           lambda: self.tabs.setCurrentWidget(self.dashboard))
        self.rail.add_page("map", tr("nav_map"), tr("nav_map_tip"), lambda: self.tabs.setCurrentWidget(self.map))
        self.rail.add_page("farmer", tr("nav_farmer"), tr("nav_farmer_tip"),
                           lambda: self.tabs.setCurrentWidget(self.farmer))
        self.rail.lay.addSpacing(10)
        self.rail.add_action("actions", tr("nav_actions"), self.a_actions)
        self.rail.add_action("plan", tr("nav_plan"), self.a_plan)
        self.rail.add_action("emergency", tr("nav_emergency"), self.a_incidents)
        self.rail.add_action("review", tr("nav_review"), self.a_review)
        self.rail.add_action("report", tr("nav_report"), self.a_report)
        self.rail.add_menu("admin", tr("nav_admin"), self.admin_menu)
        self.rail.add_menu("help", tr("nav_help"), self.help_menu)
        self._shell_layout.insertWidget(0, self.rail)
        self.rail.compactChanged = lambda c: self.settings.setValue("ui/rail_compact", c)
        if str(self.settings.value("ui/rail_compact", "false")).lower() == "true":
            self.rail.set_compact(True)
        pages = {self.dashboard: "home", self.map: "map", self.farmer: "farmer"}
        self.tabs.currentChanged.connect(lambda _: self.rail.check(pages.get(self.tabs.currentWidget(), "")))
        self.tabs.tabBar().hide()
        self.rail.check(pages.get(self.tabs.currentWidget(), ""))

        self.top_bar = TopBar(self, self.classic_menus,
                              [self.a_password, self.a_recovery, self.a_lock, None, self.a_logout, self.a_exit],
                              self.a_report_incident)
        self._content_layout.insertWidget(0, self.top_bar)

        def page_title(_=None) -> None:
            key = pages.get(self.tabs.currentWidget())
            self.top_bar.set_page(tr(f"nav_{key}") if key else "")

        self.tabs.currentChanged.connect(page_title)
        page_title()
        self._content_layout.insertWidget(1, self.command_bar)
        # buttons for the selected facility, next to "Facility Details"
        for key, a in (("fb_why", self.a_why), ("fb_insp", self.a_inspections), ("fb_response", self.a_response),
                       ("fb_report", self.a_report_incident)):
            b = QPushButton(tr(key))
            b.setToolTip(a.text().replace("&", "").rstrip("."))
            b.clicked.connect(a.trigger)
            a.enabledChanged.connect(lambda _=False: self._update_fac_bar())
            self.fac_bar.addWidget(b)
            self.fac_buttons.append((b, a))
        self._update_fac_bar()
