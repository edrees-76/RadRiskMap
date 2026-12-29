"""Generate the user-manual screenshots (docs/images/{ar,en}/) offscreen from the demo data.

    python docs/tools/make_screenshots.py [ar|en ...]            # the pictures
    python docs/tools/make_screenshots.py --rais [ar|en ...]     # only those of the chapter about RAIS+
    python docs/tools/make_screenshots.py --reports [ar|en ...]  # only those of the reports page
    python docs/tools/make_screenshots.py --samples [ar|en ...]  # docs/samples: the reports, the Excel templates
                                                                 # and the training files in the form of RAIS+

Everything runs on a throw-away encrypted database and throw-away settings in a temporary
folder: the user's real databases, backups and settings are never touched.
"""
from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ["RADRISKMAP_NO_SPLASH"] = "1"
os.environ["RADRISKMAP_NO_AUTOBACKUP"] = "1"  # never write into the user's backup folder
os.environ["RADRISKMAP_NO_EXIT_CONFIRM"] = "1"  # windows are closed without asking
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="rrm_manual_"))

from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(TMP / "settings"))

import rais_files  # noqa: E402  (of the tests: files as RAIS+ exports them)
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
    """No window takes the keyboard or the mouse from the person at the computer, and no picture shows a focus
    frame or the frame of a card that happens to be under the mouse."""
    if widget.isWindow() and not widget.isVisible():
        widget.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
        widget.setWindowFlag(Qt.WindowTransparentForInput)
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


def demo_session(lang: str, name: str = "") -> tuple[Session, QSettings, Path]:
    """A new database with an administrator, an analyst and a viewer, in ``lang``."""
    from radriskmap.gui import theme
    theme.set_choice("light")
    theme.apply(app)
    i18n.set_language(lang)
    qt_ar.install(lang)
    app.setLayoutDirection(Qt.RightToLeft if lang == "ar" else Qt.LeftToRight)
    tr = i18n.tr
    folder = TMP / f"{lang}{name}"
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


def training_lists(folder: Path, lang: str, later: bool = False) -> list[Path]:
    """Three fictional lists as RAIS+ exports them, to practise the import; ``later``: the same lists after
    some weeks of work in RAIS+."""
    ar = lang == "ar"

    def say(arabic: str, english: str) -> str:
        return arabic if ar else english

    hospital = say("مستشفى الأمل (عيّنة)", "Hope Hospital (SAMPLE)")
    company = say("شركة الساحل للتصوير الصناعي (عيّنة)", "Coast Radiography Company (SAMPLE)")
    plant = say("مصنع النور للإسمنت (عيّنة)", "Al Noor Cement Plant (SAMPLE)")
    lab = say("مختبر البيئة (عيّنة)", "Environment Laboratory (SAMPLE)")
    head = say("إدارة المستشفى", "Hospital management")
    number = iter(range(1, 99))

    def facility(name: str, practice: str, **more) -> dict:
        n = next(number)
        return {"RAN": f"FAC/{n:04d}", "Name": name, "FacilityStatus": "In Operation", "Practices": practice,
                "Id": rais_files.rid(n), **more}

    facilities = [
        facility(hospital, "Radiotherapy", District=say("بنغازي", "Benghazi"),
                 LegalPerson=say("قسم الفيزياء الطبية", "Medical Physics Department") if later else head),
        facility(company, "Industrial Radiography", District=say("مصراتة", "Misrata")),
        facility(plant, "Fixed Nuclear Gauges", District=say("المنطقة الصناعية", "Industrial Zone")),
        facility(lab, "Research & Teaching", Address="32.7550, 12.7278")]
    rows = (  # nuclide, activity, its date, serial number, the states: (facility, state, day)
        ("Co-60", "2.2E+02 TBq", "15/03/2021", "CO-7701", (hospital, "In Use", "20/03/2021")),
        ("Cs-137", "3.7E+00 GBq", "20/06/2016", "CS-0412", (hospital, "In Use", "21/06/2016"),
         (hospital, "Managed as Waste", "30/11/2026")),
        ("Ir-192", "3E+00 TBq", "28/09/2026", "IR-5520", (company, "In Use", "30/09/2026")),
        ("Cs-137", "1.85E+00 GBq", "14/05/2016", "LG-14", (plant, "In Use", "16/05/2016")),
        ("Am-241", "3.7E-01 GBq", "17/07/2020", "AM-205", (lab, "In Storage", "18/07/2020"),
         (plant, "In Use", "25/11/2026")))
    sources, history = [], []
    for n, (nuclide, activity, day, serial, *states) in enumerate(rows, start=1):
        sources.append({"RAN": f"SS/{n:04d}", "Nuclide": nuclide, "Activity": activity, "ActivityDate": day,
                        "SerialNumber": serial, "Id": rais_files.rid(100 + n)})
        history += [{"SealedSource": f"SS/{n:04d}", "Facility": home, "SourceStatus": status, "StatusDate": since,
                     "Id": rais_files.rid(1000 + 10 * n + i)}
                    for i, (home, status, since) in enumerate(states if later else states[:1])]
    folder.mkdir(parents=True, exist_ok=True)
    return [rais_files.facilities(folder / f"RAIS_SAMPLE_1_facilities_{lang}.xlsx", *facilities),
            rais_files.sources(folder / f"RAIS_SAMPLE_2_sources_{lang}.xlsx", *sources),
            rais_files.history(folder / f"RAIS_SAMPLE_3_history_{lang}.xlsx", *history)]


def make_samples(lang: str) -> None:
    """The full report of the demo facilities, an empty Excel template and the training files for RAIS+: the
    installer's Samples folder."""
    from radriskmap.excel_io import write_workbook
    from radriskmap.gui.report import Report, save_pdf
    session, settings, _ = demo_session(lang)
    w = demo_window(session, settings, lang)
    folder = ROOT / "docs" / "samples"
    save_pdf(folder / f"report_{lang}.pdf", Report.of(w, full=True, decimals=2))
    write_workbook(folder / f"template_{lang}.xlsx", [], lang, template=True)
    training_lists(folder, lang)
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
    shown = Path(r"C:\Users\Public\Documents\RadRiskMap\radriskmap.rrm")  # never the one of this computer
    dlg = NewAccountDialog(tr("create_title"), tr("create_intro"), place=shown)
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
    d.findChild(QTabWidget).setCurrentWidget(d.place)
    d.place.row.set_path(shown)
    save(d, lang, "settings_place")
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
    fac = replace(fac, rais_no="FAC/0012",
                  sources=[replace(s, rais_no=f"SS/{n:04d}") for n, s in enumerate(fac.sources, start=31)])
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
    rd.load(ROOT / "docs" / "samples" / "Register_SAMPLE.csv")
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
    # what Ctrl+P asks (the reports page itself: shoot_reports)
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


def shoot_rais(lang: str) -> None:
    """The page «RAIS+» and its import window: the first import, and one after changes on both sides."""
    from PySide6.QtWidgets import QMessageBox

    from radriskmap.gui.rais_dialog import ChoiceDialog, RaisImportDialog
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)  # nobody is there to close it
    session, settings, _ = demo_session(lang, "_rais")
    w = demo_window(session, settings, lang)
    steps = []

    def run(dialog) -> bool:
        """In place of exec(): the next step of the list, then "Import"."""
        dialog.show()
        pump()
        steps.pop(0)(dialog)
        dialog.close()
        return True

    RaisImportDialog.exec = ChoiceDialog.exec = run

    def all_rows(window, table) -> None:
        """The window as high as the rows of the table need."""
        pump()
        hidden = table.verticalHeader().length() + 8 - table.viewport().height()
        window.resize(window.width(), window.height() + hidden)
        pump()

    def town(d) -> None:
        d.box.setCurrentIndex(d.box.findText("الخمس" if lang == "ar" else "Al Khums"))
        save(d, lang, "rais_town")

    def first_import(d) -> None:
        d.resize(1080, 640)
        all_rows(d, d.facilities.table)
        d.facilities.table.setCurrentCell(next(i for i, n in enumerate(d.plan.facilities) if not n.how), 1)
        save(d, lang, "rais_import")
        steps.insert(0, town)
        d.b_town.click()

    def second_import(d) -> None:
        d.resize(1080, 600)
        d.tabs.setCurrentWidget(d.changes)
        all_rows(d, d.changes.table)
        save(d, lang, "rais_changes")

    steps.append(first_import)
    w.import_rais(training_lists(TMP / f"{lang}_lists", lang))
    w.show_rais()
    save(w, lang, "rais_page")
    known = {f.rais_no: f for f, _ in w.items if f.rais_no}
    known["FAC/0001"].operator = "إدارة الخدمات الطبية" if lang == "ar" else "Medical Services Office"
    known["FAC/0002"].sources[0].serial = "IR-5521"
    for no in ("FAC/0001", "FAC/0002"):
        w.db.save(known[no])
    w.refresh()
    steps.append(second_import)
    w.import_rais(training_lists(TMP / f"{lang}_later", lang, later=True))
    page = w.pages["rais"]
    page.which.setCurrentIndex(2)
    w.resize(1500, 760)
    all_rows(w, page.table)
    save(page.table.parentWidget(), lang, "rais_by_hand")
    w._closing_for = "rebuild"
    w.close()


def reports_register(w, lang: str) -> None:
    """A little history for the reports (all of it invented): serial numbers, inspections, how the register
    was at the end of the last quarter, and what changed since."""
    import json
    from dataclasses import asdict
    from datetime import date, timedelta

    from radriskmap.core.months import month_figures
    from radriskmap.core.period import compared, period
    tr, db, today = i18n.tr, w.db, date.today()
    this = period("quarter", today)
    before = compared("previous", this)
    n = 0
    for f, _ in w.items:
        own = []
        for s in f.sources:
            n += 1
            own.append(replace(s, serial=f"SAMPLE-{n:02d}"))
        db.save(replace(f, sources=own))
    w.refresh()
    old = f"{before.start - timedelta(days=30)}T09:00:00"
    db.con.execute("DELETE FROM audit WHERE action='facility_update'")
    db.con.execute("DELETE FROM source_events WHERE event<>'added'")
    db.con.execute("UPDATE audit SET ts=?", (old,))
    db.con.execute("UPDATE source_events SET ts=?", (old,))
    figures = month_figures(w.items)
    figures = [replace(m, level="medium" if m.level == "high" else m.level) if i % 3 == 0 else m
               for i, m in enumerate(figures)]
    db.keep_month(f"{before.end:%Y-%m}", figures, json.dumps(asdict(w.cfg), sort_keys=True))
    db.con.execute("UPDATE months SET taken=? WHERE month=?", (before.end.isoformat(), f"{before.end:%Y-%m}"))

    known = [f for f, _ in w.items]
    team, who = tr("manual_inspector"), tr("manual_responsible")
    for i, (f, day, found) in enumerate(((known[0], this.start, "partial"), (known[2], this.start, "adequate"),
                                         (known[1], before.start, "inadequate"), (known[4], before.end, "adequate"))):
        poor = found != "adequate"
        db.save_inspection({"facility_id": f.id, "facility": f.name, "date": day.isoformat(), "inspector": team,
                            "security_found": found, "findings": tr("manual_findings" if poor else "manual_findings_ok")},
                           [{"description": tr("manual_actions"), "responsible": who, "status": "in_progress",
                             "due": (today - timedelta(days=20)).isoformat()},
                            {"description": tr("manual_action2"), "responsible": who, "status": "done" if i else "verified",
                             "due": today.isoformat(), "done_date": today.isoformat()}] if poor else [])
    giver, taker = next(f for f in known if len(f.sources) > 2), known[0]
    db.save(replace(giver, sources=giver.sources[1:]))
    db.save(replace(taker, sources=[*taker.sources, replace(giver.sources[0], id=None)]))
    ar = lang == "ar"
    db.save(replace(known[2], id=None, name="مختبر المعايرة (عيّنة)" if ar else "Calibration laboratory (SAMPLE)",
                    city="مصراتة" if ar else "Misrata",
                    sources=[replace(known[2].sources[0], id=None, serial="SAMPLE-90")]))
    w.refresh()


def shoot_reports(lang: str) -> None:
    """The reports page with each of its reports."""
    from radriskmap.core.selection import Selection
    from radriskmap.gui.report_page import KINDS
    session, settings, _ = demo_session(lang, "_reports")
    w = demo_window(session, settings, lang)
    reports_register(w, lang)
    w.show_report()
    page = w.pages["report"]

    def show(kind: str, name: str, spot: float = 0) -> None:
        page.kinds.setCurrentIndex(KINDS.index(kind))
        pump()
        page._preview()  # without the short wait
        pump()
        bar = page.view.verticalScrollBar()
        bar.setValue(round(bar.maximum() * spot))
        save(w, lang, name)

    show("national", "report_page")
    page.part.set_selection(Selection(types=frozenset({"medical"})))
    show("inventory", "report_inventory")
    page.part.set_selection(Selection())
    show("inspections", "report_inspections")
    show("changes", "report_changes")
    page.part.set_selection(Selection(facilities=frozenset({w.items[0][0].id})))
    show("facility", "report_facility")
    w._closing_for = "rebuild"
    w.close()


def main(langs, *jobs) -> None:
    for lang in langs:
        print(lang)
        for make in jobs:
            make(lang)


if __name__ == "__main__":
    chosen = [a for a in sys.argv[1:] if a in ("ar", "en")] or ["ar", "en"]
    if "--samples" in sys.argv:
        main(chosen, make_samples)
    elif "--rais" in sys.argv:
        main(chosen, shoot_rais)
    elif "--reports" in sys.argv:
        main(chosen, shoot_reports)
    else:
        main(chosen, shoot, shoot_rais, shoot_reports)
