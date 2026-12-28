"""Generate the user-manual screenshots (docs/images/{ar,en}/) offscreen from the demo data.

    python docs/tools/make_screenshots.py [ar|en ...]            # the pictures
    python docs/tools/make_screenshots.py --samples [ar|en ...]  # docs/samples: the reports and Excel templates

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

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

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


def show_quietly(widget, show=QWidget.show) -> None:
    """No window takes the keyboard from the person at the computer, and no picture shows a focus frame."""
    if widget.isWindow() and not widget.isVisible():
        widget.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
        widget.setAttribute(Qt.WA_ShowWithoutActivating)
    show(widget)


QWidget.show = show_quietly


def pump(n: int = 4) -> None:
    for _ in range(n):
        QApplication.processEvents()


def save(widget, lang: str, name: str) -> None:
    pump()
    out = IMG / lang / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    widget.grab().save(str(out))
    print("  ", out.relative_to(ROOT))


def demo_session(lang: str) -> tuple[Session, QSettings, Path]:
    """A new database with an administrator, an analyst and a viewer, in ``lang``."""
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
    return Session(store, db, admin), QSettings(str(folder / "s.ini"), QSettings.IniFormat), path


def demo_window(session: Session, settings: QSettings, lang: str) -> MainWindow:
    w = MainWindow(session, settings)
    w.resize(1500, 860)
    w.show()
    w.db.save_many(demo_facilities(i18n.tr("demo_suffix"), lang == "ar"), "demo_load")
    w.refresh()
    pump()
    return w


def make_samples(lang: str) -> None:
    """The full report of the demo facilities and an empty Excel template: the installer's Samples folder."""
    from radriskmap.excel_io import write_workbook
    from radriskmap.gui.report import Report, save_pdf
    session, settings, _ = demo_session(lang)
    w = demo_window(session, settings, lang)
    folder = ROOT / "docs" / "samples"
    save_pdf(folder / f"report_{lang}.pdf", Report.of(w, full=True, decimals=2))
    write_workbook(folder / f"template_{lang}.xlsx", [], lang, template=True)
    print("   docs/samples:", lang)
    w._closing_for = "rebuild"
    w.close()


def shoot(lang: str) -> None:
    from radriskmap.gui import theme
    tr = i18n.tr
    session, settings, path = demo_session(lang)

    # start-up
    if lang == "en":
        splash_pixmap().save(str(IMG / "splash.png"))
    dlg = NewAccountDialog(tr("create_title"), tr("create_intro", path=r"C:\Users\...\RadRiskMap\radriskmap.rrm"))
    dlg.display.setText(tr("manual_admin_name"))
    dlg.adjustSize()
    dlg.show()
    save(dlg, lang, "create_admin")
    dlg.close()
    login = LoginDialog(secure.SecureStore.read(path))
    login.remember.setChecked(True)
    login.adjustSize()
    login.show()
    save(login, lang, "login")
    login.close()

    # main window with the demo facilities
    w = demo_window(session, settings, lang)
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
    w.db.delete_overlay(ov.id, ov.name)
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
    d.show()
    d.table.setCurrentCell(0, 0)
    save(d, lang, "inspections")
    d.close()
    d = HistoryDialog(w, mob.id)
    d.resize(1100, 420)
    d.show()
    save(d, lang, "history")
    d.close()

    # what-if
    from PySide6.QtWidgets import QTabWidget
    from radriskmap.gui.whatif_dialog import WhatIfDialog
    d = WhatIfDialog(w, first.id)
    d.show()
    save(d, lang, "whatif")
    d.findChild(QTabWidget).setCurrentIndex(1)
    save(d, lang, "whatif_ranking")
    d.close()

    # weights and methodology approval
    from radriskmap.gui.settings_dialog import SettingsDialog
    d = SettingsDialog(w)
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
    d.show()
    save(d, lang, "response_dialog")
    d.close()
    save(w.map, lang, "response_map")
    w.cordon.setCurrentIndex(0)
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
    shoot_import(w, lang)

    for cls, name, size in ((UsersDialog, "users", (860, 380)), (AuditDialog, "audit", (1060, 480)),
                            (BackupDialog, "backup", (860, 560))):
        d = cls(session, w)
        d.resize(*size)
        if name == "backup":
            d.folder.setText(r"D:\RadRiskMap Backups")  # not the folder of this computer
        d.show()
        save(d, lang, name)
        d.close()
    from radriskmap.gui.register_dialog import RegisterImportDialog
    rd = RegisterImportDialog(w)
    rd.load(ROOT / "docs" / "samples" / "RAIS_export_SAMPLE.csv")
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


def shoot_import(w, lang: str) -> None:
    """The import window with one row of every kind (fictional rows)."""
    from radriskmap.excel_io import build_facilities
    from radriskmap.gui.import_dialog import ImportReviewDialog
    from radriskmap.import_plan import make_plan
    known = w.items[-1][0]
    lab, plant = (("مختبر المعايرة (عيّنة)", "مصنع الإسمنت (عيّنة)") if lang == "ar"
                  else ("Calibration laboratory (SAMPLE)", "Cement plant (SAMPLE)"))
    base = {"type": "industrial", "setting": "urban", "security": "partial", "threat": "low", "incidents": "no",
            "form": "sealed", "mobile": "no", "status": "in_use", "unit": "GBq", "ref_date": "2022-05-01"}
    rows = [{**base, "name": name, "lat": lat, "lon": lon, "nuclide": nuclide, "activity": activity,
             "serial": serial, **more} for name, lat, lon, nuclide, activity, serial, more in (
        (lab, 32.85, 13.10, "Cs-137", 3.7, "S-1001", {}),
        (lab, 32.85, 13.10, "Co-60", 0.4, "S-1002", {}),
        (lab, 32.85, 13.10, "Cs-137", 3.7, "S-1001", {}),  # typed twice
        (known.name, known.lat, known.lon, "Cs-137", 0.02, "S-2001", {}),
        (plant, 32.60, 14.30, "Cs-137", "", "S-3001", {}),  # no activity
        (plant, 32.60, 14.30, "Cs-137", 1.85, "S-3002", {"ref_date": ""}))]
    plan = make_plan(build_facilities(list(enumerate(rows, start=2))), [f for f, _ in w.items])
    d = ImportReviewDialog(w, i18n.tr("act_import_xlsx").replace("&", "").rstrip("."), plan, "facilities.xlsx")
    d.resize(860, 520)
    d.show()
    save(d, lang, "import_review")
    d.close()


def shoot_new(w, lang: str, first, mob) -> None:
    """Windows added in v0.3: details, help, emergency, actions, plan, review and notes."""
    from datetime import date, timedelta

    from PySide6.QtWidgets import QTabWidget
    tr = i18n.tr
    w.refresh(select_id=first.id)
    w.tabs.setCurrentWidget(w.map)
    w.map.fit_country()
    # facility details and "Why this level?"
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    d = FacilityDetailsDialog(w, first.id)
    d.resize(1250, 760)
    d.show()
    save(d, lang, "details")
    d.findChild(QTabWidget).setCurrentIndex(1)
    save(d, lang, "why")
    d.close()
    from radriskmap.gui.export_dialog import ExportOptionsDialog
    d = ExportOptionsDialog(w, hint=tr("details_print_hint"), ok_text=tr("details_continue"))
    d.show()
    save(d, lang, "export_options")
    d.close()
    # help: method, categories, calculator
    from radriskmap.gui.help_dialogs import MethodologyDialog, ReferencesDialog
    from radriskmap.gui.settings_dialog import load_approval
    d = MethodologyDialog(w.cfg, load_approval(w.db), w, nuclides=["Co-60", "Cs-137", "Ir-192"])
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
    d = ReferencesDialog(Path(r"D:\RadRiskMap\radriskmap.rrm"), w)
    d.show()
    save(d, lang, "references")
    d.close()
    # corrective actions tracker
    from radriskmap.gui.actions_dialogs import ActionsPage
    d = w.open_page("actions", ActionsPage)
    d.view.setCurrentIndex(3)
    save(w, lang, "actions")
    # inspection plan and its map rings
    from radriskmap.gui.plan_dialog import PlanPage
    d = w.open_page("plan", PlanPage)
    d.period.setCurrentIndex(len(d.PERIODS) - 1)
    save(w, lang, "plan")
    d.show_on_map()
    w.map.fit_country()
    save(w.map, lang, "plan_map")
    w.mark_due([])
    from radriskmap.gui.settings_dialog import SettingsDialog
    d = SettingsDialog(w)
    d.show()
    d.findChild(QTabWidget).setCurrentIndex(2)
    save(d, lang, "settings_plan")
    d.findChild(QTabWidget).setCurrentIndex(3)
    names = ("الشرطة", "الدفاع المدني", "الإسعاف") if lang == "ar" else ("Police", "Civil defence", "Ambulance")
    for (name, number), who in zip(d.calls, names, strict=False):
        name.setText(who)
        number.setText("+000 00 000 0000")  # never a real number in the manual
    save(d, lang, "settings_calls")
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
    d.show()
    save(d, lang, "note_register")
    d.close()
    # report page
    w.show_report()
    save(w, lang, "report_page")
    from radriskmap.gui.export_dialog import ReportOptionsDialog
    d = ReportOptionsDialog(w)
    d.content.setCurrentIndex(1)
    d.show()
    save(d, lang, "report_options")
    d.close()
    # quarterly review
    from radriskmap.gui.review_dialog import ReviewPage
    d = w.open_page("review", ReviewPage)
    d.attendees.setText(tr("manual_attendees"))
    d.decisions.setPlainText(tr("manual_decisions", a=date.today() + timedelta(days=45),
                                b=date.today() + timedelta(days=14)))
    save(w, lang, "review")
    d.dirty = False
    w.tabs.setCurrentWidget(w.map)
    # emergency: a stolen source, the register and the red banner
    from datetime import datetime
    from radriskmap.gui.incident_dialogs import IncidentsPage, ReportIncidentDialog
    d = ReportIncidentDialog(w, mob.id)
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
    w.open_page("emergency", IncidentsPage)
    save(w, lang, "incidents")
    w.tabs.setCurrentWidget(w.dashboard)
    save(w, lang, "dashboard_v3")
    w.tabs.setCurrentWidget(w.map)


def main(langs, make=shoot) -> None:
    for lang in langs:
        print(lang)
        make(lang)


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a in ("ar", "en")] or ["ar", "en"],
         make_samples if "--samples" in sys.argv else shoot)
