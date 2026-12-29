import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QStyle, QStyleOptionButton

from radriskmap import secure
from radriskmap.core.model import Source
from radriskmap.db import Database
from radriskmap.gui import app, auth_dialogs, theme
from radriskmap.gui.auth_dialogs import Session
from radriskmap.lock import FileLock
from radriskmap.secure import SecureStore

PW = "smoke test password 2026"


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "smoke.rrm"
    store, con, admin = SecureStore.create(path, "admin", "", PW)
    db = Database(con=con, on_change=store.save, user=admin.username, label=path)
    lock = FileLock(path, admin.username, admin.display)
    assert lock.acquire() is None
    session = Session(store, db, admin, lock)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    win = app.MainWindow(session, settings)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(win.isVisible)
    yield win
    win._closing_for = "rebuild"
    win._lock_timer.stop()
    win._backup_timer.stop()
    win.idle.stop()
    win.close()
    session.close()


def test_main_window_starts_with_encrypted_temp_database(window):
    assert window.table.rowCount() == 0 and not window.items
    assert window.a_add.isEnabled() and window.a_zoom.shortcut().toString() == "Ctrl+Shift+F"
    assert window.session.path.read_bytes().startswith(secure.MAGIC)


def test_real_login_dialog_opens_writable_session(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "login.rrm"
    _, con, _ = SecureStore.create(path, "admin", "", PW)
    Database(con=con).close()
    # Drive the actual modal login via its public widgets and button signal.
    def enter_credentials():
        dialog = next(w for w in qapp.topLevelWidgets()
                      if isinstance(w, auth_dialogs.LoginDialog))
        dialog.password.setText(PW)
        box = dialog.findChild(QDialogButtonBox)
        qtbot.mouseClick(box.button(QDialogButtonBox.Ok), Qt.LeftButton)
    QTimer.singleShot(0, enter_credentials)
    session = auth_dialogs.open_session(path)
    assert session is not None and session.user.username == "admin" and not session.read_only
    assert session.lock.held and session.db.audit()[0]["action"] == "login"
    session.close()


def test_add_facility_updates_ranked_list_map_and_encrypted_store(window, qtbot):
    from radriskmap.gui.facility_dialog import FacilityDialog
    def complete_dialog():
        dialog = next(w for w in window.window().findChildren(FacilityDialog) if w.isVisible())
        dialog.name.setText("Fictional GUI facility")
        dialog.lat.setValue(32.4)
        dialog.lon.setValue(15.1)
        dialog._add_row(Source("Co-60", 1, ref_date=date(2020, 1, 1)))
        qtbot.mouseClick(dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok), Qt.LeftButton)
    QTimer.singleShot(0, complete_dialog)
    window.a_add.trigger()
    assert window.table.rowCount() == 1
    facility = window.items[0][0]
    assert window.table.item(0, 1).text() == facility.name
    assert facility.id in window.map._markers
    con, _ = SecureStore.read(window.session.path).login("admin", PW)
    assert Database(con=con).facilities()[0].name == facility.name
    con.close()


def test_read_only_disables_edit_import_and_export_actions(window):
    window.session.read_only = True
    window.db.on_change = None
    window._apply_permissions()
    window._update_title()
    assert window.ro_label.isVisible()
    assert not window.a_add.isEnabled() and not window.a_edit.isEnabled() and not window.a_delete.isEnabled()
    assert all(not a.isEnabled() for a in window._guarded if a.property("perm") in ("edit", "import", "export"))
    assert window.a_zoom.isEnabled()


def test_idle_lock_hides_main_window_and_open_dialogs(window, monkeypatch):
    from radriskmap.gui import session_commands
    seen = []
    extra = QDialog(window)
    extra.show()
    class Unlock:
        logout = False
        def __init__(self, session):
            pass
        def exec(self):
            seen.append((not window.isVisible(), not extra.isVisible()))
    monkeypatch.setattr(session_commands, "UnlockDialog", Unlock)
    window.idle.lock()
    assert seen == [(True, True)]
    assert window.isVisible() and extra.isVisible() and not window.idle.locked
    extra.close()


def test_mouse_move_reuses_cached_map_scene(window, qtbot, qapp):
    from PySide6.QtCore import QPoint
    qtbot.waitUntil(lambda: window.map._cache is not None)
    # The first coordinate readout can resize the status bar/layout. Measure
    # steady pointer movement after that initial layout has settled.
    qtbot.mouseMove(window.map.viewport(), QPoint(40, 40))
    qapp.processEvents()
    window.map.viewport().repaint()
    before = window.map._cache.cacheKey()
    qtbot.mouseMove(window.map.viewport(), QPoint(45, 45))
    window.map.viewport().repaint()
    assert window.map._cache.cacheKey() == before


def test_extracted_menu_commands_remain_connected(window, monkeypatch):
    from radriskmap.core.model import Facility
    facility = window.db.save(Facility("Fictional zoom facility", 32, 13))
    window.refresh(select_id=facility.id)
    calls = []
    monkeypatch.setattr(window.map, "zoom_to", lambda fac: calls.append(fac.id))
    window.a_zoom.trigger()
    assert calls == [facility.id]
    assert window.a_zoom.shortcut().toString() == "Ctrl+Shift+F"
    assert any(a.property("perm") == "import" for a in window._guarded)


@pytest.mark.parametrize("decimals,mode", [(2, "rounded"), (None, "exact")])
def test_extracted_export_action_writes_geojson(window, tmp_path, monkeypatch, decimals, mode):
    import json
    from radriskmap.core.model import Facility
    from radriskmap.gui import data_commands
    from radriskmap.gui.export_dialog import ExportOptionsDialog
    window.db.save(Facility("Fictional export facility", 32, 13, sources=[Source("Co-60", 1)]))
    window.refresh()
    target = tmp_path / "export.geojson"
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    monkeypatch.setattr(data_commands.QMessageBox, "information", lambda *a: None)
    def choose_precision():
        dialog = next(d for d in window.findChildren(ExportOptionsDialog) if d.isVisible())
        dialog.precision.setCurrentIndex(0 if decimals == 2 else 1)
        dialog.accept()
    QTimer.singleShot(0, choose_precision)
    window.export_actions[1].trigger()
    features = json.loads(target.read_text(encoding="utf-8"))["features"]
    assert len(features) == 1 and features[0]["geometry"]["coordinates"] == [13, 32]
    assert window.db.audit()[0]["action"] == "export_geojson"
    audit = json.loads(window.db.audit()[0]["details"])
    assert audit["coordinates"] == mode and audit["decimal_places"] == decimals


def test_cancel_export_guard_writes_nothing(window, monkeypatch):
    from radriskmap.gui import data_commands
    from radriskmap.gui.export_dialog import ExportOptionsDialog
    before = len(window.db.audit())
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: pytest.fail("cancelled export"))
    QTimer.singleShot(0, lambda: next(d for d in window.findChildren(ExportOptionsDialog) if d.isVisible()).reject())
    window.export_actions[1].trigger()
    assert len(window.db.audit()) == before


def test_empty_facility_stays_editable_and_neutral_but_unranked(window, qtbot):
    from radriskmap.core.model import Facility
    from radriskmap.gui.dashboard import alerts
    from radriskmap.gui.facility_dialog import FacilityDialog
    from radriskmap.gui.i18n import tr
    from radriskmap.gui.whatif_dialog import WhatIfDialog
    empty = window.db.save(Facility("Fictional empty facility", 32, 13, security="inadequate", threat="high", incidents=True))
    occupied = window.db.save(Facility("Fictional occupied facility", 32, 13, sources=[Source("Co-60", 1)]))
    window.refresh(select_id=empty.id)
    assert window.table.rowCount() == 2
    assert window.table.item(0, 0).text() == "1" and window.table.item(1, 0).text() == "—"
    assert window.table.item(1, 9).text() == tr("no_sources")
    assert window.table.item(1, 7).text() == window.table.item(1, 8).text() == "—"
    assert window.map._markers[empty.id].brush().color().name() == "#868e96"
    assert tr("empty_unranked") in window.map._markers[empty.id].toolTip()
    assert [fac.id for fac, _ in window.farmer._items] == [occupied.id]
    assert not any(key == "al_very_high" and fid == empty.id for key, fid, _ in alerts(window))
    assert window.a_edit.isEnabled() and window.selected_id() == empty.id
    assert tr("empty_unranked") in window.details.text()
    editor = FacilityDialog(empty, window.cfg, window)
    qtbot.addWidget(editor)
    assert editor.preview.text() == tr("empty_unranked")
    scenario = WhatIfDialog(window, empty.id)
    qtbot.addWidget(scenario)
    assert [result.facility.id for result in scenario.ranked] == [occupied.id]


def test_data_quality_card_updates_for_notes_sources_and_inspections(window):
    from radriskmap.core.model import Facility
    from radriskmap.excel_io import APPROX_MARK
    from radriskmap.gui.i18n import STRINGS
    note = APPROX_MARK + "\n" + STRINGS["en"]["import_assumptions"].format(row=2, detail="date")
    facility = window.db.save(Facility("Fictional quality facility", 32, 13, notes=note,
                                      sources=[Source("F-18", 1, ref_date=date(2020, 1, 1))]))
    window.refresh()
    values = window.dashboard.quality_values
    assert window.dashboard.quality_heading.text()
    assert [values[key].text() for key in ("dq_approximate", "dq_assumed", "dq_inspections", "dq_old_sources")] == ["1", "1", "1", "1"]
    window.db.save_inspection({"facility_id": facility.id, "date": date.today().isoformat()})
    window.refresh()
    assert values["dq_inspections"].text() == "0"
    assert window.db.facilities()[0].notes == note


def _card_facility(window):
    from radriskmap.core.model import Facility
    fac = window.db.save(Facility("Fictional <card> facility", 32.876543, 13.187654, operator="Fictional operator",
                                  notes="fictional note", sources=[Source("Cs-137", 2, serial="SN-9")]))
    window.refresh(select_id=fac.id)
    return fac


def test_hover_card_is_short_and_points_to_details(window):
    from radriskmap.gui.i18n import tr
    fac = _card_facility(window)
    card = window.map.card_provider(fac.id)
    assert "Fictional &lt;card&gt; facility" in card and tr("card_hint") in card
    assert "SN-9" not in card and "Fictional operator" not in card
    assert window.map.card_provider(-1) == ""


def test_full_card_and_details_window_show_everything(window, qtbot):
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    fac = _card_facility(window)
    dialog = FacilityDetailsDialog(window, fac.id)
    qtbot.addWidget(dialog)
    text = dialog.view.toPlainText()
    for part in ("Fictional <card> facility", "Fictional operator", "32.87654", "13.18765",
                 "Cs-137", "SN-9", "fictional note"):
        assert part in text
    assert dialog.windowFlags() & Qt.WindowMaximizeButtonHint
    assert dialog.print_button.isEnabled() and dialog.pdf_button.isEnabled()


def test_map_right_click_on_facility_requests_menu(window, qtbot):
    fac = _card_facility(window)
    got = []
    window.map.facilityMenuRequested.disconnect()
    window.map.facilityMenuRequested.connect(lambda fid, pos: got.append(fid))
    window.map.zoom_to(fac)
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QContextMenuEvent
    pos = window.map.mapFromScene(window.map._markers[fac.id].pos())
    window.map.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pos, window.map.mapToGlobal(pos)))
    assert got == [fac.id]
    assert window.a_details.shortcut().toString() == "Ctrl+D"
    assert isinstance(pos, QPoint)


def test_facility_pdf_is_guarded_rounded_and_audited(window, qtbot, tmp_path, monkeypatch):
    import json

    from radriskmap.gui import paper
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    fac = _card_facility(window)
    dialog = FacilityDetailsDialog(window, fac.id)
    qtbot.addWidget(dialog)
    doc = dialog.document(2)
    printed = doc.toPlainText()
    assert "32.88° N, 13.19° E" in printed and "32.87654" not in printed
    assert window.session.user.username in printed
    assert "32.87654" in dialog.document(None).toPlainText()
    out = tmp_path / "card.pdf"
    monkeypatch.setattr(dialog, "_ask_precision", lambda: 2)
    monkeypatch.setattr(paper.QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    monkeypatch.setattr(paper.QMessageBox, "information", lambda *a, **k: None)
    dialog.save_pdf()
    assert out.read_bytes().startswith(b"%PDF")
    entry = window.db.audit(1)[0]
    assert entry["action"] == "facility_pdf"
    assert json.loads(entry["details"])["coordinates"] == "rounded"
    monkeypatch.setattr(dialog, "_ask_precision", lambda: False)  # cancelled: nothing written
    out.unlink()
    dialog.save_pdf()
    assert not out.exists()


def test_printing_needs_export_permission(window, qtbot):
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    fac = _card_facility(window)
    window.session.read_only = True
    window.db.on_change = None
    dialog = FacilityDetailsDialog(window, fac.id)
    qtbot.addWidget(dialog)
    assert not dialog.print_button.isEnabled() and not dialog.pdf_button.isEnabled()
    assert dialog.view.toPlainText()  # viewing is still allowed


def test_home_button_and_ctrl_0_restore_whole_country_view(window, qtbot):
    window.map.fit_country()
    home = window.map.transform().m11()
    window.map.scale(8, 8)
    qtbot.mouseClick(window.map.home_button, Qt.LeftButton)
    assert window.map.transform().m11() == home
    assert window.map.home_button.isVisible()
    window.map.scale(0.5, 0.5)
    action = next(a for a in window.findChildren(type(window.a_zoom)) if a.shortcut().toString() == "Ctrl+0")
    action.trigger()
    assert window.map.transform().m11() == home and window.tabs.currentWidget() is window.map


def test_facility_is_caught_near_its_dot_not_only_on_it(window):
    from PySide6.QtCore import QPoint

    from radriskmap.gui.map_view import HIT_PX, MARKER_PX, _Marker
    fac = _card_facility(window)
    window.map.zoom_to(fac)
    centre = window.map.mapFromScene(window.map._markers[fac.id].pos())
    near = centre + QPoint(MARKER_PX // 2 + 5, 0)  # outside the drawn dot, inside the catch circle
    assert isinstance(window.map.itemAt(near), _Marker)
    assert not isinstance(window.map.itemAt(centre + QPoint(HIT_PX, HIT_PX)), _Marker)


def test_help_menu_and_why_tab(window, qtbot, monkeypatch):
    from radriskmap.gui import help_dialogs
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    from radriskmap.gui.i18n import tr
    opened = []
    monkeypatch.setattr(help_dialogs.MethodologyDialog, "exec", lambda self: opened.append("method"))
    monkeypatch.setattr(help_dialogs.ReferencesDialog, "exec", lambda self: opened.append("refs"))
    actions = {a.text(): a for a in window.findChildren(type(window.a_zoom))}
    actions[tr("act_method")].trigger()
    actions[tr("act_references")].trigger()
    assert opened == ["method", "refs"]
    fac = _card_facility(window)
    seen = []
    monkeypatch.setattr(FacilityDetailsDialog, "exec", lambda self: seen.append(self.tabs.currentIndex()))
    window.a_why.trigger()
    window.a_details.trigger()
    assert seen == [1, 0]
    dialog = FacilityDetailsDialog(window, fac.id)
    qtbot.addWidget(dialog)
    assert dialog.why.toPlainText() and dialog.why.toPlainText() in dialog.document(2).toPlainText()


def test_help_category_and_calculator_menu_open_their_tabs(window, monkeypatch):
    from radriskmap.gui import help_dialogs
    from radriskmap.gui.i18n import tr
    seen = []
    monkeypatch.setattr(help_dialogs.MethodologyDialog, "exec", lambda self: seen.append(self.tabs.currentIndex()))
    actions = {a.text(): a for a in window.findChildren(type(window.a_zoom))}
    for key in ("act_method", "act_categories", "act_calculator"):
        actions[tr(key)].trigger()
    assert seen == [0, 1, 2]


def _report_fictional_theft(window):
    from datetime import datetime

    from radriskmap.core.model import Facility
    fac = window.db.save(Facility("Fictional depot", 32.876543, 13.187654, sources=[
        Source("Co-60", 8000, unit="Ci", ref_date=date(2002, 10, 4), serial="FX-77")]))
    window.refresh(select_id=fac.id)
    iid = window.db.report_incident(fac, fac.sources[0], "stolen", datetime(2026, 11, 10, 9, 30),
                                    32.876543, 13.187654, circumstances="Fictional theft")
    window.refresh()
    return fac, iid


def test_report_dialog_starts_emergency_mode(window, qtbot):
    from radriskmap.core.model import Facility
    from radriskmap.gui.incident_dialogs import ReportIncidentDialog
    fac = window.db.save(Facility("Fictional site", 32.5, 13.5, sources=[
        Source("Ir-192", 1, ref_date=date(2026, 10, 1), serial="FX-9", mobile=True)]))
    window.db.add_location(fac.sources[0], fac, 32.6, 13.6, "fictional field job")
    window.refresh(select_id=fac.id)
    assert window.banner.isHidden() and not window.map._incidents
    dialog = ReportIncidentDialog(window, fac.id)
    qtbot.addWidget(dialog)
    assert dialog.where.currentIndex() == 1 and dialog.lat.value() == 32.6  # last field location
    dialog.set_location(32.7, 13.7)  # as if picked on the map
    assert not dialog.lat.isHidden() and dialog.lat.isEnabled() and dialog.lat.value() == 32.7
    dialog.accept()
    assert not window.db.incidents(open_only=True)  # nobody said yet what happened
    dialog.kind.button(0).setChecked(True)
    dialog.accept()
    assert window.db.incidents(open_only=True)[0]["lat"] == 32.7
    assert not window.banner.isHidden() and "FX-9" in window.banner.label.text()
    assert window.map.incident_ids() and window.map._pulse_timer.isActive()
    from radriskmap.gui.dashboard import alerts
    assert alerts(window)[0][0] == "al_emergency"
    assert window.items[0][1].category is None or window.items[0][1].aggregate_ad == 0  # the source is gone


def test_incident_sheet_pdf_is_guarded_rounded_and_audited(window, tmp_path):
    import json

    from radriskmap.gui.incident_dialogs import save_sheet_pdf, sheet_html
    _, iid = _report_fictional_theft(window)
    inc = window.db.incident(iid)
    html = sheet_html(window, inc, 2)
    assert "32.88° N, 13.19° E" in html and "32.87654" not in html and "FX-77" in html
    assert "<b>2</b>" in html  # Co-60 from 2002: category 2 in 2026
    out = tmp_path / "sheet.pdf"
    save_sheet_pdf(window, window, inc, path=out, decimals=2)
    assert out.read_bytes().startswith(b"%PDF")
    entry = window.db.audit(1)[0]
    assert entry["action"] == "incident_pdf" and json.loads(entry["details"])["decimal_places"] == 2


def test_register_and_closing_end_emergency_mode(window, qtbot, monkeypatch):
    from radriskmap.gui import incident_dialogs
    from radriskmap.gui.incident_dialogs import CloseIncidentDialog, IncidentsPage
    fac, iid = _report_fictional_theft(window)
    reg = IncidentsPage(window, iid)
    qtbot.addWidget(reg)
    assert reg.table.rowCount() == 1 and reg.b_close.isEnabled()
    dialog = CloseIncidentDialog(window, window.db.incident(iid))
    qtbot.addWidget(dialog)
    monkeypatch.setattr(incident_dialogs.QMessageBox, "warning", lambda *a, **k: None)
    dialog.accept()  # no note: stays open
    assert window.db.incident(iid)["state"] == "open"
    dialog.note.setPlainText("Recovered (fictional)")
    dialog.accept()
    assert window.db.incident(iid)["state"] == "found" and window.banner.isHidden()
    assert not window.map._incidents and not window.map._pulse_timer.isActive()
    assert window._find(fac.id)[0].sources[0].status == "stored"


def test_home_page_and_filters_leave_out_a_stolen_source(window):
    """The report and the review counted the sources held, the home page also the missing ones."""
    figures = window.dashboard.values
    fac, iid = _report_fictional_theft(window)
    assert (figures["facilities"].text(), figures["sources"].text(), figures["cat12"].text()) == ("1", "0", "0")
    window.set_quick_filter("cat12")
    assert visible(window) == set()
    from radriskmap.export import _row
    from radriskmap.gui.i18n import tr
    f, r = window._find(fac.id)
    missing = tr("card_missing", n=1)
    assert _row(f, r)["n_sources"] == 0
    assert missing in window._facility_card(f.id) and missing in dict(window._card_rows(f, r))[tr("card_sources")]
    window.db.close_incident(iid, "found", "Recovered (fictional)")
    window.refresh()
    assert missing not in dict(window._card_rows(*window._find(fac.id)))[tr("card_sources")]
    assert figures["sources"].text() == "1" and visible(window) == {fac.name}


def test_only_admins_close_incidents():
    from radriskmap.secure import PERMISSIONS
    assert "close_incident" in PERMISSIONS["admin"]
    assert "close_incident" not in PERMISSIONS["analyst"] | PERMISSIONS["viewer"]
    assert "edit" in PERMISSIONS["analyst"]  # analysts can report


def test_lost_source_status_is_locked_in_the_facility_dialog(window, qtbot):
    from radriskmap.gui.facility_dialog import FacilityDialog
    fac, _ = _report_fictional_theft(window)
    dialog = FacilityDialog(window._find(fac.id)[0], window.cfg, window)
    qtbot.addWidget(dialog)
    status = dialog.table.cellWidget(0, 7)
    assert status.currentData() == "stolen" and not status.isEnabled()
    assert dialog._sources()[0].status == "stolen"


def test_inspection_window_edits_actions_and_tracker_follows_them(window, qtbot, tmp_path):
    import json

    from PySide6.QtCore import QDate

    from radriskmap.core.model import Facility
    from radriskmap.gui.actions_dialogs import ActionsPage
    from radriskmap.gui.dashboard import alerts
    from radriskmap.gui.history_dialogs import InspectionDialog
    fac = window.db.save(Facility("Fictional workshop", 32.4, 15.1, city="Fictional city",
                                  sources=[Source("Ir-192", 1, ref_date=date(2026, 10, 1))]))
    window.refresh(select_id=fac.id)
    dlg = InspectionDialog(window, fac.id)
    qtbot.addWidget(dlg)
    dlg.findings.setPlainText("Fictional findings")
    dlg.editor.add_row({"description": "Fix the fence", "responsible": "Fictional manager"})
    dlg.editor.add_row()
    dlg.editor.table.cellWidget(1, 0).setText("Replace lock")
    dlg.editor.table.cellWidget(1, 2).setDate(QDate.currentDate().addDays(-5))  # already late
    dlg._save()
    assert len(window.db.actions(facility_id=fac.id)) == 2 and dlg.editor.actions() == []
    assert "1 overdue" in dlg.table.item(0, 4).text() or "1 متأخر" in dlg.table.item(0, 4).text()
    dlg.table.selectRow(0)
    assert [a["description"] for a in dlg.editor.actions()] == ["Replace lock", "Fix the fence"]
    window.refresh(select_id=fac.id)
    assert any(k == "al_overdue" and fid == fac.id for k, fid, _ in alerts(window))

    tracker = ActionsPage(window)
    qtbot.addWidget(tracker)
    assert tracker.table.rowCount() == 2 and tracker.current()["description"] == "Replace lock"  # most late first
    assert tracker.table.item(0, 7).text() == "5"
    tracker.set_status("done")
    assert not any(k == "al_overdue" and fid == fac.id for k, fid, _ in alerts(window))
    assert any(k == "al_unverified" and fid == fac.id for k, fid, _ in alerts(window))
    assert tracker.table.rowCount() == 1  # the pending view no longer lists it
    tracker.view.setCurrentIndex(tracker.VIEWS.index("t_waiting"))
    assert tracker.table.rowCount() == 1 and tracker.b_status["verified"].isEnabled()
    tracker.set_status("verified")
    assert tracker.table.rowCount() == 0
    tracker.view.setCurrentIndex(tracker.VIEWS.index("t_all"))
    tracker.filter.setText("fictional city")
    assert tracker.table.rowCount() == 2
    out = tmp_path / "actions.pdf"
    tracker.save_pdf(out)
    assert out.read_bytes().startswith(b"%PDF")
    entry = window.db.audit(1)[0]
    assert entry["action"] == "actions_pdf" and json.loads(entry["details"])["rows"] == 2


def test_inspection_plan_window_rings_due_facilities_and_prints(window, qtbot, tmp_path):
    import json

    from radriskmap.core.model import Facility
    from radriskmap.gui.dashboard import alerts
    from radriskmap.gui.plan_dialog import PlanPage, current_plan
    old = window.db.save(Facility("Fictional old", 32.4, 15.1, city="Fictional A",
                                  sources=[Source("Co-60", 100, ref_date=date(2025, 1, 1))]))
    fresh = window.db.save(Facility("Fictional fresh", 32.5, 15.2, city="Fictional B",
                                    sources=[Source("Cs-137", 0.0001, ref_date=date(2025, 1, 1))]))
    window.db.save_inspection({"facility_id": old.id, "facility": old.name, "date": "2024-01-01"})
    window.db.save_inspection({"facility_id": fresh.id, "facility": fresh.name, "date": date.today().isoformat()})
    window.refresh()
    p = {x.facility_id: x for x in current_plan(window)}
    assert p[old.id].due < date.today() < p[fresh.id].due
    assert any(k == "al_old_inspection" and fid == old.id for k, fid, _ in alerts(window))
    dlg = PlanPage(window)
    qtbot.addWidget(dlg)
    assert [r.facility_id for r in dlg.rows] == [old.id]  # within 90 days: only the overdue one
    dlg.period.setCurrentIndex(len(dlg.PERIODS) - 1)
    assert len(dlg.rows) == 2
    dlg.show_on_map()
    assert set(window.map.due_ids()) == {old.id, fresh.id}
    out = tmp_path / "plan.pdf"
    dlg.save_pdf(out)
    assert out.read_bytes().startswith(b"%PDF")
    assert json.loads(window.db.audit(1)[0]["details"])["rows"] == 2
    assert window.due_strip.isVisible()
    window.due_strip.findChild(QPushButton).click()
    assert window.map.due_ids() == [] and window.due_strip.isHidden()


def test_settings_save_inspection_intervals_and_clear_approval(window, qtbot, monkeypatch):
    import json

    from radriskmap.gui import settings_dialog
    from radriskmap.gui.plan_dialog import load_plan_config
    from radriskmap.gui.settings_dialog import APPROVAL_KEY, SettingsDialog
    window.db.set_setting(APPROVAL_KEY, json.dumps({"ref": "FX-1", "by": "Fictional", "date": "2026-01-01"}))
    monkeypatch.setattr(settings_dialog.QMessageBox, "information", lambda *a, **k: None)
    dlg = SettingsDialog(window)
    qtbot.addWidget(dlg)
    dlg.plan_months["very_high"].setValue(3)
    dlg._save()
    assert load_plan_config(window.db).months["very_high"] == 3
    assert json.loads(window.db.get_setting(APPROVAL_KEY))["ref"] == ""  # approval covered the old values


def test_feedback_sent_from_status_bar_and_answered_by_admin(window, qtbot, tmp_path, monkeypatch):
    from radriskmap.core.model import Facility
    from radriskmap.gui import feedback_dialogs
    from radriskmap.gui.feedback_dialogs import FeedbackDialog, FeedbackRegister
    monkeypatch.setattr(feedback_dialogs.QMessageBox, "information", lambda *a, **k: None)
    fac = window.db.save(Facility("Fictional note", 32.4, 15.1))
    window.refresh(select_id=fac.id)
    dlg = FeedbackDialog(window, area="plan")
    qtbot.addWidget(dlg)
    assert dlg.area.currentData() == "plan" and dlg.facility == "Fictional note"
    dlg.text.setPlainText("Please add a filter")
    dlg.attach.setChecked(True)
    dlg.send()
    note = window.db.feedback()[0]
    assert note["id"] == dlg.saved_id and note["area"] == "plan" and "Fictional note" in note["context"]
    reg = FeedbackRegister(window)
    qtbot.addWidget(reg)
    assert reg.admin and len(reg.rows) == 1
    reg.status.setCurrentIndex(2)  # done
    reg.response.setPlainText("Added")
    reg.save_answer()
    assert window.db.feedback()[0]["status"] == "done" and reg.rows == []  # left the "open" view
    reg.view.setCurrentIndex(1)  # all
    out = tmp_path / "notes.pdf"
    reg.save_pdf(out)
    assert out.read_bytes().startswith(b"%PDF") and window.db.audit(1)[0]["action"] == "feedback_pdf"
    mine = FeedbackRegister(window, mine=True)
    qtbot.addWidget(mine)
    assert not mine.admin and not mine.box.isVisible() and len(mine.rows) == 1
    assert window.feedback_button.isVisible()


def test_feedback_refused_when_read_only(window, monkeypatch):
    from radriskmap.gui import feedback_dialogs
    shown = []
    monkeypatch.setattr(feedback_dialogs.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    window.session.read_only = True
    try:
        window.send_feedback()
    finally:
        window.session.read_only = False
    assert shown and window.db.feedback() == []


def test_quarterly_review_figures_saved_reloaded_and_printed(window, qtbot, tmp_path, monkeypatch):
    import json

    from radriskmap.core.model import Facility
    from radriskmap.gui import review_dialog
    from radriskmap.gui.review_dialog import ReviewPage, proposals
    fac = window.db.save(Facility("Fictional review", 32.4, 15.1, security="inadequate",
                                  sources=[Source("Co-60", 100, ref_date=date(2025, 1, 1))]))
    window.db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": "2026-08-01"},
                              [{"description": "Fictional fix", "due": "2026-08-15"}])
    window.refresh()
    dlg = ReviewPage(window, today=date(2026, 11, 11))
    qtbot.addWidget(dlg)
    assert dlg._period == (2026, 3) and dlg.saved is None
    s = dlg.snapshot
    assert s["counts"]["inspections"] == 1 and s["now"]["actions_overdue"] == 1
    assert any("1" in p for p in proposals(s)) and "Fictional review" in dlg.view.toPlainText()
    dlg.decisions.setPlainText("Inspect Fictional review again")
    assert dlg.dirty
    dlg.save()
    assert not dlg.dirty and window.db.review(2026, 3)["decisions"] == "Inspect Fictional review again"
    out = tmp_path / "review.pdf"
    dlg.save_pdf(out)
    assert out.read_bytes().startswith(b"%PDF") and window.db.audit(1)[0]["details"] == "2026-Q3"
    dlg.quarter.setCurrentIndex(3)  # Q4: not saved, its "previous review" is Q3
    assert dlg.saved is None and dlg.snapshot["previous"]["decisions"] == "Inspect Fictional review again"
    dlg.quarter.setCurrentIndex(2)
    assert dlg.decisions.toPlainText() == "Inspect Fictional review again"
    assert json.loads(window.db.review(2026, 3)["snapshot"]) == dlg.snapshot  # figures kept as saved
    dlg.decisions.setPlainText("changed")
    monkeypatch.setattr(review_dialog.QMessageBox, "question", lambda *a, **k: review_dialog.QMessageBox.No)
    dlg.quarter.setCurrentIndex(0)
    assert dlg._period == (2026, 3) and dlg.quarter.currentData() == 3  # kept: changes not discarded
    assert not dlg.may_leave()  # the text stays, the session too


def test_review_offers_no_future_quarter_and_asks_before_an_empty_record(window, qtbot, monkeypatch):
    """Found in the simulation: an empty review of a quarter a year ahead was saved without a word."""
    from radriskmap.gui import review_dialog
    from radriskmap.gui.review_dialog import ReviewPage
    dlg = ReviewPage(window, today=date(2026, 5, 3))
    qtbot.addWidget(dlg)
    assert dlg.year.maximum() == 2026 and [dlg.quarter.itemData(i) for i in range(dlg.quarter.count())] == [1, 2]
    dlg.year.setValue(2025)
    dlg.quarter.setCurrentIndex(3)
    assert dlg._period == (2025, 4)
    dlg.year.setValue(2026)  # there is no fourth quarter yet
    assert dlg._period == (2026, 2) and dlg.quarter.currentData() == 2

    asked = []
    answer = {"is": review_dialog.QMessageBox.No}
    monkeypatch.setattr(review_dialog.QMessageBox, "question", lambda *a: asked.append(a[2]) or answer["is"])
    dlg.save()
    assert asked == [review_dialog.t("empty")] and window.db.review(2026, 2) is None
    answer["is"] = review_dialog.QMessageBox.Yes
    dlg.save()
    assert window.db.review(2026, 2) is not None
    dlg.attendees.setText("Fictional committee")
    dlg.save()
    assert len(asked) == 2 and window.db.review(2026, 2)["attendees"] == "Fictional committee"


def test_modern_shell_keeps_every_shortcut_and_command(window, qtbot):
    from radriskmap.gui.shell import menu_actions
    assert window.menuBar().isHidden()
    commands = menu_actions(window.classic_menus)
    # shortcuts keep working with the menu bar hidden: the window owns every command
    owned = window.actions()
    assert all(a in owned for a in commands if not a.shortcut().isEmpty())
    assert {a.shortcut().toString() for a in commands} >= {"Ctrl+D", "Ctrl+Shift+F", "Ctrl+0", "Ctrl+K",
                                                          "Ctrl+Shift+J", "Ctrl+Shift+I", "F8", "Ctrl+P"}
    assert window.a_search.shortcut().toString() == "Ctrl+F"
    # every menu stays reachable from the top bar
    assert [m for m in window.top_bar.all_menus.actions()] == [m.menuAction() for m in window.classic_menus]
    # rail pages switch the work area and follow it
    qtbot.mouseClick(window.rail.buttons["home"], Qt.LeftButton)
    assert window.tabs.currentWidget() is window.dashboard
    window.show_whole_country()
    assert window.rail.buttons["map"].isChecked()


def test_rail_folds_and_remembers_it(window):
    rail = window.rail
    assert rail.width() == rail.WIDTH and not rail.logo.pixmap().isNull()
    rail.toggle.click()
    assert rail.compact and rail.width() == rail.COMPACT_WIDTH
    assert rail.buttons["map"].toolButtonStyle() == Qt.ToolButtonIconOnly
    assert str(window.settings.value("ui/rail_compact")).lower() == "true"
    rail.toggle.click()
    assert not rail.compact and rail.width() == rail.WIDTH


def test_rail_and_emergency_button_follow_permissions(window):
    assert window.rail.buttons["admin"].isVisible() and window.top_bar.emergency.isEnabled()
    window.session.read_only = True
    window._apply_permissions()
    # reporting a source needs editing; viewing and reports stay open in read-only mode
    assert not window.top_bar.emergency.isEnabled()
    assert window.rail.buttons["report"].isEnabled() and window.rail.buttons["actions"].isEnabled()
    window.session.read_only = False
    window._apply_permissions()


def test_quick_search_finds_facilities_and_commands(window, qtbot):
    from radriskmap.core.model import Facility
    from radriskmap.gui.shell import CommandPalette
    window.db.save(Facility("Fictional palette site", 32.1, 20.1, city="Fictional city",
                            sources=[Source("Cs-137", 1, ref_date=date(2020, 1, 1))]))
    window.refresh()
    p = CommandPalette(window)
    qtbot.addWidget(p)
    p.edit.setText("palette site")
    assert p.list.currentItem().data(Qt.UserRole)[0] == "facility"
    p.run_current()
    assert window.tabs.currentWidget() is window.map and window.selected_id() == window.items[0][0].id
    p = CommandPalette(window)
    qtbot.addWidget(p)
    p.edit.setText("zzz no such thing")
    assert p.list.currentItem() is None or not p.list.currentItem().data(Qt.UserRole)


def test_menus_are_grouped_by_task_and_demo_data_needs_an_empty_database(window, monkeypatch):
    from radriskmap.core.model import Facility
    from radriskmap.gui.i18n import tr
    titles = [m.title() for m in window.classic_menus]
    assert titles == [tr(k) for k in ("menu_file", "menu_facilities", "menu_followup", "menu_analysis",
                                      "menu_emergency", "menu_io", "menu_view", "menu_admin", "menu_help")]
    assert window.a_demo in window.admin_menu.actions() and window.a_demo.property("perm") == "users"
    window.db.save(Facility("Fictional real-register site", 32, 13))
    window.refresh()
    shown = []
    monkeypatch.setattr(app.QMessageBox, "information", lambda *a: shown.append(a[2]))
    window.a_demo.trigger()
    assert shown == [tr("demo_only_empty")] and len(window.items) == 1


def _three_facilities(window):
    from radriskmap.core.model import Facility
    db = window.db
    big = db.save(Facility("Fictional big", 32.1, 13.1, setting="urban", security="inadequate", threat="high",
                           sources=[Source("Co-60", 500, ref_date=date(2024, 1, 1))]))
    small = db.save(Facility("Fictional small", 31, 14, setting="remote", security="adequate",
                             sources=[Source("Cs-137", 0.0001, ref_date=date(2024, 1, 1), status="disused")]))
    empty = db.save(Facility("Fictional empty", 30, 15))
    window.refresh()
    return big, small, empty


def visible(window):
    return {window.table.item(r, 1).text() for r in range(window.table.rowCount()) if not window.table.isRowHidden(r)}


def test_quick_filters_and_home_figures_filter_the_list(window, qtbot):
    _three_facilities(window)
    window.set_quick_filter("unranked")
    assert visible(window) == {"Fictional empty"} and window.level_filter.currentData() == "unranked"
    assert "(1)" in window.level_filter.currentText()
    window.set_quick_filter("disused")  # replaces the filter before it
    assert visible(window) == {"Fictional small"} and window.level_filter.currentData() == "all_levels"
    # the two filters and the text work together
    window.level_filter.setCurrentIndex(window.level_filter.findData("unranked"))
    assert visible(window) == set() and not window.no_match.isHidden()
    window.set_quick_filter("all")
    window.filter.setText("big")
    assert visible(window) == {"Fictional big"} and window.no_match.isHidden()
    # a click on the very-high figure of the home page opens the map with those facilities listed
    window.tabs.setCurrentWidget(window.dashboard)
    window.dashboard.filterRequested.emit("very_high")
    assert window.tabs.currentWidget() is window.map and not window.filter.text()
    assert visible(window) == {f.name for f, r in window.items if f.sources and r.level == "very_high"}
    window.set_quick_filter("no such key")
    assert len(visible(window)) == 3


def test_home_has_the_whole_width_and_the_map_its_side_panels(window, qtbot):
    window.tabs.setCurrentWidget(window.dashboard)
    assert window.list_panel.isHidden() and window.details_panel.isHidden() and window.command_bar.isHidden()
    window.tabs.setCurrentWidget(window.map)
    assert not (window.list_panel.isHidden() or window.details_panel.isHidden() or window.command_bar.isHidden())
    window.a_panel.trigger()  # the details panel can be put away, and that is remembered
    assert window.details_panel.isHidden() and not window.list_panel.isHidden()
    assert str(window.settings.value("ui/details_panel")).lower() == "false"
    window.tabs.setCurrentWidget(window.farmer)  # a click on the chart shows the facility here
    assert not window.details_panel.isHidden() and window.list_panel.isHidden()
    window.a_panel.trigger()


def test_home_lists_each_facility_once_with_its_reasons(window, qtbot):
    big, small, _ = _three_facilities(window)
    window.db.save_inspection({"facility_id": small.id, "facility": small.name, "date": "2025-01-01"},
                              [{"description": "Fictional overdue", "due": "2025-02-01", "status": "open"}])
    window.refresh()
    home = window.dashboard
    names = [home.table.item(r, 0).text() for r in range(home.table.rowCount())]
    assert sorted(names) == ["Fictional big", "Fictional empty", "Fictional small"]
    assert names[0] == "Fictional small" and "2025-02-01" in home.table.item(0, 2).text()  # late actions first
    home.reason.setCurrentIndex(home.reason.findData("al_disused"))
    assert home.table.rowCount() == 1
    window.tabs.setCurrentWidget(home)
    home.table.itemClicked.emit(home.table.item(0, 0))
    assert window.tabs.currentWidget() is window.map and window.selected_id() == small.id


def test_home_figures_work_from_the_keyboard(window, qtbot):
    from radriskmap.gui.dashboard import _ClickFrame
    _three_facilities(window)
    window.tabs.setCurrentWidget(window.dashboard)
    frame = window.dashboard.values["disused"].parent()
    assert isinstance(frame, _ClickFrame)
    qtbot.keyClick(frame, Qt.Key_Return)
    assert window.state_filter.currentData() == "disused" and window.tabs.currentWidget() is window.map


def test_list_row_tells_a_screen_reader_place_and_level(window):
    from radriskmap.gui.i18n import level
    _three_facilities(window)
    text = window.table.item(0, 1).data(Qt.AccessibleTextRole)
    assert window.items[0][0].name in text and level(window.items[0][1].level) in text


def test_whole_country_view_follows_the_size_but_a_chosen_view_stays(window):
    fac = _card_facility(window)
    view = window.map
    view.fit_country()
    before = view.transform().m11()
    window.a_panel.setChecked(False)
    window.resize(window.width() + 200, window.height() + 200)
    app.QApplication.processEvents()
    assert view.transform().m11() > before
    view.zoom_to(fac)
    zoomed = view.transform().m11()
    window.a_panel.setChecked(True)
    app.QApplication.processEvents()
    assert view.transform().m11() == zoomed


def test_map_legend_grows_with_the_text_size(window):
    from radriskmap.gui import theme
    normal = window.map._legend_rect().height()
    theme.set_scale(130)
    try:
        assert window.map._legend_rect().height() == pytest.approx(normal * 1.3, abs=1)
    finally:
        theme.set_scale(100)


def test_rail_badges_count_overdue_actions_due_plan_and_incidents(window):
    big, _, _ = _three_facilities(window)
    window.db.save_inspection({"facility_id": big.id, "facility": big.name, "date": "2025-01-01"},
                              [{"description": "Fictional overdue", "due": "2025-02-01", "status": "open"}])
    window.refresh()
    assert window.rail.buttons["actions"].property("badge") == 1
    assert window.rail.buttons["plan"].property("badge") == len(window._due_ids) >= 1
    assert window.rail.buttons["emergency"].property("badge") == 0
    assert "— 1" in window.rail.buttons["actions"].toolTip()


def test_facility_buttons_need_a_selection_and_follow_permissions(window):
    big, _, _ = _three_facilities(window)
    window.select_facility(None)
    assert not window.details_button.isEnabled() and not any(b.isEnabled() for b, _ in window.fac_buttons)
    window.select_facility(big.id)
    assert window.details_button.isEnabled() and all(b.isEnabled() for b, _ in window.fac_buttons)
    window.session.read_only = True
    window._apply_permissions()
    report = next(b for b, a in window.fac_buttons if a is window.a_report_incident)
    assert not report.isEnabled() and window.details_button.isEnabled()
    window.session.read_only = False
    window._apply_permissions()


def test_text_size_scales_the_font_and_style_sheet():
    from radriskmap.gui import theme
    try:
        theme.set_scale(130)
        assert theme.scale() == 130 and "19.5pt" in theme.style_sheet()
        theme.set_scale("nonsense")
        assert theme.scale() == 100 and "15.0pt" in theme.style_sheet()
    finally:
        theme.set_scale(100)


@pytest.mark.skipif(sys.platform != "win32", reason="the small fonts come from Windows")
def test_text_size_reaches_tables_and_menus_from_the_first_start():
    """Found while 0.5.1 was prepared: Windows gave tables, menus and tips its own 9 pt font again, so the
    text size of the settings did not reach them after a start. Only the real Windows platform does this,
    hence a process of its own (it shows no window)."""
    code = ("from PySide6.QtWidgets import QApplication\n"
            "from radriskmap.gui import theme\n"
            "app = QApplication([])\n"
            "theme.set_scale(130)\n"
            "theme.apply(app)\n"
            "print(*(QApplication.font(k).pointSizeF() for k in\n"
            "        ('QAbstractItemView', 'QMenu', 'QTipLabel', 'QLabel')), flush=True)\n")
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ, "QT_QPA_PLATFORM": "windows"}, capture_output=True, text=True, timeout=60)
    assert result.stdout.split() == ["13.0"] * 4, result.stdout + result.stderr


def test_main_window_opens_inside_the_screen(window):
    """Found while the built 0.5.1 was tried: on a laptop at 125 % the status line lay under the task bar."""
    assert window.height() <= window.screen().availableSize().height()  # the test screen is too narrow to ask for the width


def test_red_button_keeps_the_room_of_its_text_with_the_focus(window):
    """Found while the built 0.5.1 was tried: the frame of the focus cut the lower edge of the text."""
    button = window.top_bar.emergency
    button.setStyleSheet(theme.style_sheet())
    opt = QStyleOptionButton()
    button.initStyleOption(opt)
    rooms = []
    for state in (opt.state & ~QStyle.State_HasFocus, opt.state | QStyle.State_HasFocus):
        opt.state = state
        rooms.append(button.style().subElementRect(QStyle.SE_PushButtonContents, opt, button))
    assert rooms[0] == rooms[1]


def test_logout_from_the_lock_screen_leaves_the_auto_lock_stopped(window, monkeypatch):
    """Found in the simulation: after "Log out" on the lock screen the timer restarted, read the
    closed database and raised "Cannot operate on a closed database"."""
    from radriskmap.gui import session_commands

    class Unlock:
        logout = True

        def __init__(self, session):
            pass

        def exec(self):
            pass

    monkeypatch.setattr(session_commands, "UnlockDialog", Unlock)
    window._allow_leave = lambda *a, **k: True
    # what main() does on logoutRequested: the session (and its database) is closed at once
    window.logoutRequested.connect(lambda: window.session.db.close())
    window.idle.lock()  # must not raise
    assert window.idle.stopped and not window.idle.timer.isActive()


def test_a_window_left_by_log_out_does_not_watch_its_lock(window, monkeypatch):
    """Found in the simulation: half a minute after logging out, "another user took over the editing
    lock" covered the log-in screen; nobody had, the program itself had given the lock back."""
    from radriskmap.gui import session_commands

    class GivenBack:
        def heartbeat(self):
            return False

        def release(self):
            pass

    said = []
    monkeypatch.setattr(session_commands.QMessageBox, "warning", lambda *a: said.append(a[2]))
    window.session.lock = GivenBack()
    window.logout(ask=False)
    window._lock_timer.timeout.emit()
    assert said == [] and not window.session.read_only
    window._closing_for = None  # a session in use still hears about it
    window._lock_timer.timeout.emit()
    assert said == [session_commands.tr("err_lock_lost")] and window.session.read_only


def test_cancelled_logout_watches_activity_again(window, qtbot):
    """A log-out kept back (unsaved changes) restarts the lock; keyboard and mouse activity must
    postpone it again, or the screen locks while the user is working."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    window.session.db.set_setting("auto_lock_minutes", "15")
    window.idle.stop()
    window.idle.restart()
    assert window.idle.timer.isActive() and not window.idle.stopped
    window.idle.timer.start(5_000)  # pretend most of the time has passed
    qtbot.wait(30)
    ev = QMouseEvent(QEvent.MouseMove, QPointF(5, 5), QPointF(5, 5), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(window, ev)
    assert window.idle.timer.remainingTime() > 4_990  # activity restarted the countdown


def test_main_window_refresh_stays_fast_with_a_national_size_register(window):
    """606 facilities froze the window for minutes on every save: the table columns were measured
    again over every row for each cell written (found in the national simulation)."""
    import time

    from PySide6.QtWidgets import QHeaderView

    from radriskmap.core.model import Facility
    facs = [Facility(f"Sim facility {i:03d}", 32.0 + (i % 50) * 0.01, 13.0 + (i // 50) * 0.01, "industrial",
                     city="Tripoli", sources=[Source("Cs-137", 1 + i % 9, "GBq", date(2020, 1, 1))])
            for i in range(300)]
    window.db.save_many(facs, "demo_load")
    window.refresh()
    start = time.perf_counter()
    window.refresh()
    assert time.perf_counter() - start < 15
    assert window.table.rowCount() == 300
    hdr = window.table.horizontalHeader()
    assert hdr.sectionResizeMode(0) == QHeaderView.ResizeToContents
    assert hdr.sectionResizeMode(1) == QHeaderView.Interactive


def test_password_change_refused_when_read_only(window, qtbot, monkeypatch):
    """Found in a review: read-only, the new password stayed in memory only, the file kept the old
    one, yet "Your password has been changed" was shown."""
    from radriskmap.gui import auth_dialogs, session_commands
    from PySide6.QtWidgets import QDialog

    from radriskmap.gui.auth_dialogs import ChangePasswordDialog

    shown, opened = [], []
    monkeypatch.setattr(session_commands.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))

    class Dialog:
        def __init__(self, *a, **k):
            opened.append(True)

        def exec(self):
            return True

    monkeypatch.setattr(session_commands, "ChangePasswordDialog", Dialog)
    window.session.read_only = True
    window._apply_permissions()
    try:
        assert not window.a_password.isEnabled()
        window.change_password()
        assert not opened and shown == [auth_dialogs.tr("err_password_read_only")]
        # the dialog itself refuses too, if it is ever reached
        dlg = ChangePasswordDialog(window.session, window)
        qtbot.addWidget(dlg)
        dlg.old.setText(PW)
        dlg.pw1.setText("Another-long-pass-9")
        dlg.pw2.setText("Another-long-pass-9")
        before = window.session.store.user("admin").salt
        dlg._ok()
        assert dlg.result() != QDialog.Accepted
        assert dlg.error.text() == auth_dialogs.tr("err_password_read_only")
        assert window.session.store.user("admin").salt == before
    finally:
        window.session.read_only = False
        window._apply_permissions()
    assert window.a_password.isEnabled()


def test_settings_window_opens_when_the_register_has_facilities(window, qtbot):
    """Found while preparing the manual: a missing import made it fail as soon as one existed."""
    from radriskmap.core.model import Facility
    from radriskmap.gui.settings_dialog import SettingsDialog

    window.db.save_many([Facility("Fictional settings facility", 32.0, 13.0, sources=[Source("Co-60", 1)])],
                        "demo_load")
    window.refresh()
    dlg = SettingsDialog(window)
    qtbot.addWidget(dlg)
    dlg._update_preview()


def test_side_bar_opens_pages_inside_the_main_window(window):
    _three_facilities(window)
    tops = len([w for w in app.QApplication.topLevelWidgets() if w.isVisible()])
    for key in ("actions", "plan", "emergency", "review", "report"):
        window.rail.buttons[key].click()
        app.QApplication.processEvents()
        assert window.page_key() == key and window.rail.buttons[key].isChecked()
        assert window.pages[key].isVisible() and not window.list_panel.isVisible()
        assert not window.command_bar.isVisible() and window.tabs.currentWidget() is window.pages[key]
    assert len([w for w in app.QApplication.topLevelWidgets() if w.isVisible()]) == tops  # no new window
    first = window.pages["plan"]
    window.rail.buttons["map"].click()
    window.rail.buttons["plan"].click()
    assert window.pages["plan"] is first and len(window.pages) == 5  # kept, not made again


def test_main_window_fits_a_low_screen(window):
    for key in ("home", "map", "actions", "plan", "emergency", "review", "report"):
        window.rail.buttons[key].click()
        app.QApplication.processEvents()
        # no page makes the window taller than its side bar needs (627 px with the program's own font,
        # so it fits 1366 x 768; the exact figure depends on the fonts of the test machine)
        side_bar = window.rail.minimumSizeHint().height() + window.statusBar().minimumSizeHint().height()
        assert window.minimumSizeHint().height() <= side_bar, key
        page = window.pages.get(key)
        if page is not None:
            assert page.width() >= page.minimumSizeHint().width()
            assert window.minimumSizeHint().width() > page.minimumSizeHint().width()


def test_open_page_follows_the_register_and_permissions(window):
    big, _, _ = _three_facilities(window)
    window.show_actions()
    page = window.pages["actions"]
    assert page.table.rowCount() == 0 and page.empty.isVisible() and not page.b_open.isEnabled()
    window.db.save_inspection({"facility_id": big.id, "facility": big.name, "date": "2025-01-01"},
                              [{"description": "Fictional long text", "due": "2025-02-01", "status": "open"}])
    window.refresh()
    assert page.table.rowCount() == 1 and page.empty.isHidden()
    assert "Fictional long text" in page.side.text.text() and page.b_status["done"].isEnabled()
    page.set_status("done")
    assert page.table.rowCount() == 0  # no longer in the list of open actions
    page.view.setCurrentIndex(page.VIEWS.index("t_waiting"))
    assert page.table.rowCount() == 1 and page.current()["status"] == "done"
    assert window.rail.buttons["actions"].property("badge") == 0
    window.session.read_only = True
    window._apply_permissions()
    assert not page.b_status["verified"].isEnabled()
    window.session.read_only = False
    window._apply_permissions()
    assert page.b_status["verified"].isEnabled()


def test_unsaved_review_moves_to_the_rebuilt_window(window, qtbot):
    window.show_review()
    page = window.pages["review"]
    page.decisions.setPlainText("Fictional decision")
    page.attendees.setText("Fictional member")
    window.refresh()
    assert page.decisions.toPlainText() == "Fictional decision"  # new data does not clear the text
    window.show_plan()
    new = app.MainWindow(window.session, window.settings)
    new._closing_for = "rebuild"
    qtbot.addWidget(new)
    new.restore_pages(window)
    try:
        moved = new.pages["review"]
        assert moved.dirty and moved.decisions.toPlainText() == "Fictional decision"
        assert moved.attendees.text() == "Fictional member" and moved._period == page._period
        assert moved.snapshot == page.snapshot and new.page_key() == "plan"
    finally:
        new.idle.stop()
        new.pages["review"].dirty = page.dirty = False


def test_leaving_the_session_asks_about_an_unsaved_review(window, monkeypatch):
    from radriskmap.gui import review_dialog
    left = []
    window.logoutRequested.connect(lambda: left.append(1))
    window.show_review()
    window.pages["review"].decisions.setPlainText("Fictional decision")
    window.show_plan()
    monkeypatch.setattr(review_dialog.QMessageBox, "question", lambda *a, **k: review_dialog.QMessageBox.No)
    window.logout()
    assert not left and window.page_key() == "review"  # shows what the question is about
    window._drop_pages()
    assert window.pages == {} and window.page_key() == "map" and window.tabs.count() == 3


def test_report_page_previews_and_follows_permissions(window, qtbot):
    _three_facilities(window)
    window.show_report()
    page = window.pages["report"]
    qtbot.waitUntil(lambda: page._shown is not None, timeout=10000)
    name = window.items[0][0].name
    assert name in page.view.toPlainText()
    first = page._shown
    window.show_plan()
    window.show_report()
    app.QApplication.processEvents()
    assert page._shown is first  # nothing changed: not drawn again
    assert window.can("export") and page.b_save.isEnabled() and window.a_report.isEnabled()
    window.session.read_only = True  # what a viewer may do: read the report, not take it away
    window._apply_permissions()
    assert window.can("report") and window.a_report_page.isEnabled()
    assert not any(b.isEnabled() for b in (page.b_save, page.b_print, page.b_export)) and not window.a_report.isEnabled()
    assert page.b_save.toolTip()
    window.session.read_only = False
    window._apply_permissions()


def test_arabic_counts_use_the_right_word_form(monkeypatch):
    from radriskmap.gui import i18n
    monkeypatch.setattr(i18n, "is_rtl", lambda: True)
    assert [i18n.counted(n, "month") for n in (1, 2, 6, 12, 100)] == [
        "شهر", "شهرين", "6 أشهر", "12 شهراً", "100 شهر"]
    assert [i18n.counted(n, "day") for n in (1, 2, 10, 17, 103)] == ["يوم", "يومين", "10 أيام", "17 يوماً", "103 أيام"]
    assert i18n.counted(2, "open_incident") == "حادثتان مفتوحتان"
