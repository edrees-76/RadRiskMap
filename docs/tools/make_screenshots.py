"""Generate the user-manual screenshots (docs/images/{ar,en}/) offscreen from the demo data.

    python docs/tools/make_screenshots.py [ar|en ...]

Everything runs on a throw-away encrypted database and throw-away settings in a temporary
folder: the user's real databases, backups and settings are never touched.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ["RADRISKMAP_NO_SPLASH"] = "1"
os.environ["RADRISKMAP_NO_AUTOBACKUP"] = "1"  # never write into the user's backup folder
os.environ["RADRISKMAP_NO_EXIT_CONFIRM"] = "1"  # windows are closed without asking
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="rrm_manual_"))

from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(TMP / "settings"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from radriskmap import secure  # noqa: E402
from radriskmap.backup import BackupPolicy, make_backup  # noqa: E402
from radriskmap.db import Database  # noqa: E402
from radriskmap.demo import demo_facilities  # noqa: E402
from radriskmap.gui import i18n, qt_ar  # noqa: E402

app = QApplication(["manual"])
from radriskmap.gui.about import AboutDialog, splash_pixmap  # noqa: E402
from radriskmap.gui.app import MainWindow  # noqa: E402
from radriskmap.gui.auth_dialogs import (AuditDialog, LoginDialog, NewAccountDialog, Session,  # noqa: E402
                                         UsersDialog)
from radriskmap.gui.backup_dialog import BackupDialog  # noqa: E402
from radriskmap.gui.facility_dialog import FacilityDialog  # noqa: E402
from radriskmap.gui.map_view import project  # noqa: E402

IMG = ROOT / "docs" / "images"


def pump(n: int = 4) -> None:
    for _ in range(n):
        QApplication.processEvents()


def save(widget, lang: str, name: str) -> None:
    pump()
    out = IMG / lang / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    widget.grab().save(str(out))
    print("  ", out.relative_to(ROOT))


def shoot(lang: str) -> None:
    from radriskmap.gui import theme
    theme.set_choice("light")
    theme.apply(app)
    i18n.set_language(lang)
    qt_ar.install(lang)
    app.setLayoutDirection(Qt.RightToLeft if lang == "ar" else Qt.LeftToRight)
    tr = i18n.tr
    folder = TMP / lang
    path = folder / "radriskmap.rrm"
    store, con, admin = secure.SecureStore.create(path, "admin", tr("manual_admin_name"), "admin pass 1")
    db = Database(con=con, on_change=store.save, user="admin", label=path)
    db.log("db_create")
    db.log("login")
    store.add_user("sara", "Sara" if lang == "en" else "سارة", "analyst", "analyst pw 1")
    store.add_user("omar", "Omar" if lang == "en" else "عمر", "viewer", "viewer pw 1")
    db.log("user_add", "sara", "analyst")
    db.log("user_add", "omar", "viewer")
    db.set_setting("backup_policy", BackupPolicy("weekly", str(folder / "backups"), 10).to_json())
    make_backup(path, folder / "backups")
    session = Session(store, db, admin)
    settings = QSettings(str(folder / "s.ini"), QSettings.IniFormat)

    # start-up
    if lang == "en":
        splash_pixmap().save(str(IMG / "splash.png"))
    dlg = NewAccountDialog(tr("create_title"), tr("create_intro", path=r"C:\Users\...\RadRiskMap\radriskmap.rrm"))
    dlg.display.setText(tr("manual_admin_name"))
    dlg.resize(520, dlg.sizeHint().height())
    dlg.show()
    save(dlg, lang, "create_admin")
    dlg.close()
    login = LoginDialog(secure.SecureStore.read(path))
    login.remember.setChecked(True)
    login.resize(460, login.sizeHint().height())
    login.show()
    save(login, lang, "login")
    login.close()

    # main window with the demo facilities
    w = MainWindow(session, settings)
    w.resize(1500, 860)
    w.show()
    w.db.save_many(demo_facilities(tr("demo_suffix"), lang == "ar"), "demo_load")
    w.refresh()
    pump()
    w.map.fit_country()
    first = w.items[0][0]
    w.select_facility(first.id, center=False)
    save(w, lang, "main")

    # quick search (Ctrl+F): facilities and commands in one box
    from radriskmap.gui.shell import open_palette
    pal = open_palette(w)
    pal.edit.setText(tr("act_inspections").replace("&", "")[:4])
    pump()
    save(pal, lang, "palette")
    pal.close()

    # map: cursor read-out, zoomed on the north-west
    w.map.scale(4, 4)
    w.map._view_changed()
    w.map.centerOn(project(32.55, 13.2))
    w.map._cursor = QPointF(w.map.mapFromScene(project(32.45, 13.6)))
    w.map.viewport().update()
    save(w.map, lang, "map_cursor")
    w.map._cursor = None

    # population layer
    w.map.set_layer("population", True)
    w.map.scale(1.6, 1.6)
    w.map._view_changed()
    w.map.centerOn(project(32.7, 13.15))
    save(w.map, lang, "map_population")
    w.map.set_layer("population", False)

    # sensitive sites and responders around Tripoli
    w.map.set_layer("sites", True)
    w.map.fit_country()
    w.map.scale(30, 30)
    w.map._view_changed()
    w.map.centerOn(project(32.87, 13.18))
    save(w, lang, "sites")
    w.map.set_layer("sites", False)

    # imported HotSpot-style contours (the synthetic training sample)
    from radriskmap.geo.overlay import read_file
    from radriskmap.gui.overlay_dialog import OverlayDialog
    ov = read_file(ROOT / "docs" / "samples" / "HotSpot_TEDE_SAMPLE_synthetic.kml")
    ov.name = tr("manual_overlay_name")
    w.db.save_overlay(ov)
    w.overlays.append(ov)
    w.map.set_overlays(w.overlays)
    w.map.fit_overlay(ov)
    save(w.map, lang, "overlay_map")
    od = OverlayDialog(w)
    od.resize(1050, 420)
    od.show()
    save(od, lang, "overlay_dialog")
    od.close()
    w.overlays.remove(ov)
    w.map.set_overlays(w.overlays)

    # cordon
    w.cordon.setCurrentIndex(4)
    save(w, lang, "cordon")
    w.cordon.setCurrentIndex(0)
    w.map.fit_country()

    # Farmer chart
    w.tabs.setCurrentWidget(w.farmer)
    w.farmer.resize(900, 600)
    save(w.farmer, lang, "farmer")
    w.tabs.setCurrentWidget(w.map)

    # follow-up records: inspections (one with an overdue action) and a mobile-source field location
    from datetime import date, timedelta
    insp_fac = w.items[1][0]
    w.db.save_inspection({"facility_id": first.id, "facility": first.name, "date": "2025-03-10",
                          "inspector": tr("manual_inspector"), "security_found": "partial",
                          "findings": tr("manual_findings")},
                         [{"description": tr("manual_actions"), "responsible": tr("manual_responsible"),
                           "due": (date.today() - timedelta(days=40)).isoformat(), "status": "in_progress"},
                          {"description": tr("manual_action2"), "responsible": tr("manual_responsible"),
                           "due": (date.today() - timedelta(days=90)).isoformat(), "status": "done"}])
    w.db.save_inspection({"facility_id": insp_fac.id, "facility": insp_fac.name,
                          "date": (date.today() - timedelta(days=60)).isoformat(),
                          "inspector": tr("manual_inspector"), "security_found": insp_fac.security,
                          "findings": tr("manual_findings_ok")})
    mob = next(f for f, _ in w.items if any(x.mobile for x in f.sources))
    msrc = next(x for x in mob.sources if x.mobile)
    w.db.add_location(msrc, mob, mob.lat + 0.35, mob.lon + 0.4, tr("manual_location_note"))
    w.refresh(select_id=first.id)

    # dashboard
    w.tabs.setCurrentWidget(w.dashboard)
    save(w, lang, "dashboard")
    w.tabs.setCurrentWidget(w.map)

    # inspections and source history
    from radriskmap.gui.history_dialogs import HistoryDialog, InspectionDialog
    d = InspectionDialog(w, first.id)
    d.resize(980, 600)
    d.show()
    save(d, lang, "inspections")
    d.close()
    d = HistoryDialog(w, mob.id)
    d.resize(1000, 460)
    d.show()
    save(d, lang, "history")
    d.close()

    # what-if
    from PySide6.QtWidgets import QTabWidget
    from radriskmap.gui.whatif_dialog import WhatIfDialog
    d = WhatIfDialog(w, first.id)
    d.resize(900, 620)
    d.show()
    save(d, lang, "whatif")
    d.findChild(QTabWidget).setCurrentIndex(1)
    save(d, lang, "whatif_ranking")
    d.close()

    # weights and methodology approval
    from radriskmap.gui.settings_dialog import SettingsDialog
    d = SettingsDialog(w)
    d.resize(820, 700)
    d.show()
    d.findChild(QTabWidget).setCurrentIndex(1)
    save(d, lang, "settings_weights")
    d.findChild(QTabWidget).setCurrentIndex(0)
    save(d, lang, "settings_security")
    d.close()

    # roads and the response plan (wind from the west)
    from radriskmap.gui.response_dialog import ResponseDialog
    w.select_facility(first.id, center=False)
    d = ResponseDialog(w, first)
    d.wind.setCurrentIndex(7)
    d.resize(820, 640)
    d.show()
    save(d, lang, "response_dialog")
    d.close()
    save(w.map, lang, "response_map")
    w.map.clear_plan()
    w.map.show_cordon(None, None)
    w.map.fit_country()
    w.map.scale(6, 6)
    w.map._view_changed()
    w.map.centerOn(project(32.6, 13.4))
    save(w.map, lang, "map_roads")
    w.map.fit_country()

    # facility dialog
    fac = next(f for f, _ in w.items if len(f.sources) >= 2)
    fd = FacilityDialog(fac, w.cfg, w)
    fd.show()
    save(fd, lang, "facility_dialog")
    fd.close()

    for cls, name, size in ((UsersDialog, "users", (760, 380)), (AuditDialog, "audit", (980, 420)),
                            (BackupDialog, "backup", (780, 520))):
        d = cls(session, w)
        d.resize(*size)
        d.show()
        save(d, lang, name)
        d.close()
    from radriskmap.gui.register_dialog import RegisterImportDialog
    rd = RegisterImportDialog(w)
    rd.load(ROOT / "docs" / "samples" / "RAIS_export_SAMPLE.csv")
    rd.resize(860, 640)
    rd.show()
    save(rd, lang, "register_import")
    rd.close()
    about = AboutDialog(w)
    about.show()
    save(about, lang, "about")
    about.close()
    shoot_new(w, lang, first, mob)
    w._closing_for = "rebuild"
    w.close()

    # dark mode
    theme.set_choice("dark")
    theme.apply(app)
    w2 = MainWindow(session, settings)
    w2.resize(1500, 860)
    w2.show()
    w2.refresh(select_id=first.id)
    pump()
    w2.map.fit_country()
    save(w2, lang, "main_dark")
    w2._closing_for = "rebuild"
    w2.close()
    theme.set_choice("light")
    theme.apply(app)


def shoot_new(w, lang: str, first, mob) -> None:
    """Windows added in v0.3: details, help, emergency, actions, plan, review and notes."""
    from PySide6.QtWidgets import QTabWidget
    tr = i18n.tr
    w.refresh(select_id=first.id)
    w.tabs.setCurrentWidget(w.map)
    w.map.fit_country()
    # facility details and "Why this level?"
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    d = FacilityDetailsDialog(w, first.id)
    d.resize(1250, 720)
    d.show()
    save(d, lang, "details")
    d.findChild(QTabWidget).setCurrentIndex(1)
    save(d, lang, "why")
    d.close()
    from radriskmap.gui.export_dialog import ExportOptionsDialog
    d = ExportOptionsDialog(w)
    d.show()
    save(d, lang, "export_options")
    d.close()
    # help: method, categories, calculator
    from radriskmap.gui.help_dialogs import MethodologyDialog, ReferencesDialog
    from radriskmap.gui.settings_dialog import load_approval
    d = MethodologyDialog(w.cfg, load_approval(w.db), w, nuclides=["Co-60", "Cs-137", "Ir-192"])
    d.resize(900, 720)
    d.show()
    save(d, lang, "help_method")
    d.tabs.setCurrentIndex(1)
    save(d, lang, "help_categories")
    d.tabs.setCurrentIndex(2)
    calc = d.calculator
    if hasattr(calc, "nuclide"):
        calc.nuclide.setCurrentText("Co-60")
    if hasattr(calc, "activity"):
        calc.activity.setValue(100)
    if hasattr(calc, "ref"):
        from PySide6.QtCore import QDate
        calc.ref.setDate(QDate(2021, 3, 1))
    pump()
    save(d, lang, "help_calculator")
    d.close()
    d = ReferencesDialog(w.db.path, w)
    d.resize(860, 520)
    d.show()
    save(d, lang, "references")
    d.close()
    # corrective actions tracker
    from radriskmap.gui.actions_dialogs import ActionsPage
    d = ActionsPage(w)
    d.view.setCurrentIndex(3)
    d.resize(1200, 520)
    d.show()
    save(d, lang, "actions")
    d.close()
    # inspection plan and its map rings
    from radriskmap.gui.plan_dialog import PlanPage
    d = PlanPage(w)
    d.period.setCurrentIndex(len(d.PERIODS) - 1)
    d.resize(1250, 560)
    d.show()
    save(d, lang, "plan")
    d.show_on_map()
    w.map.fit_country()
    save(w.map, lang, "plan_map")
    w.mark_due([])
    d.close()
    from radriskmap.gui.settings_dialog import SettingsDialog
    d = SettingsDialog(w)
    d.resize(820, 700)
    d.show()
    d.findChild(QTabWidget).setCurrentIndex(2)
    save(d, lang, "settings_plan")
    d.close()
    # notes and suggestions
    from radriskmap.gui.feedback_dialogs import FeedbackDialog, FeedbackRegister
    w.db.add_feedback("suggestion", "plan", "normal", tr("manual_note1"), f"RadRiskMap · {lang}")
    fid = w.db.add_feedback("problem", "reports", "high", tr("manual_note2"), f"RadRiskMap · {lang}")
    w.db.respond_feedback(fid, "review", tr("manual_note_answer"))
    d = FeedbackDialog(w, "plan")
    d.text.setPlainText(tr("manual_note1"))
    d.show()
    save(d, lang, "note_send")
    d.close()
    d = FeedbackRegister(w)
    d.view.setCurrentIndex(1)
    d.resize(1150, 600)
    d.show()
    save(d, lang, "note_register")
    d.close()
    # quarterly review
    from radriskmap.gui.review_dialog import ReviewPage
    d = ReviewPage(w)
    d.attendees.setText(tr("manual_attendees"))
    d.decisions.setPlainText(tr("manual_decisions"))
    d.resize(1300, 760)
    d.show()
    save(d, lang, "review")
    d.dirty = False
    d.close()
    # emergency: a stolen source, the register and the red banner
    from datetime import datetime
    from radriskmap.gui.incident_dialogs import IncidentsPage, ReportIncidentDialog
    d = ReportIncidentDialog(w, mob.id)
    d.resize(760, 700)
    d.show()
    save(d, lang, "incident_report")
    d.close()
    msrc = next(x for x in mob.sources if x.mobile)
    w.db.report_incident(mob, msrc, "stolen", datetime.now().replace(microsecond=0), mob.lat + 0.35, mob.lon + 0.4,
                         location_note=tr("manual_location_note"), circumstances=tr("manual_circumstances"),
                         reported_to=tr("manual_reported_to"))
    w.refresh(select_id=mob.id)
    w.map.fit_country()
    pump()
    save(w, lang, "emergency")
    d = IncidentsPage(w)
    d.resize(1150, 520)
    d.show()
    save(d, lang, "incidents")
    d.close()
    w.tabs.setCurrentWidget(w.dashboard)
    save(w, lang, "dashboard_v3")
    w.tabs.setCurrentWidget(w.map)


def main(langs) -> None:
    for lang in langs:
        print(lang)
        shoot(lang)


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a in ("ar", "en")] or ["ar", "en"])
