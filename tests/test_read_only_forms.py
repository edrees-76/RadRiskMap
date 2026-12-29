"""A form is open when another computer takes over the lock: saving says so, and keeps what was typed."""
import inspect
import re
from datetime import date, datetime
from pathlib import Path

import pytest
from fake_rais import FakeRais
from PySide6.QtWidgets import QDialog, QFileDialog, QListWidget, QMessageBox
from test_gui_smoke import PW, window  # noqa: F401  (fixture)

import radriskmap.gui
from radriskmap.backup import make_backup
from radriskmap.core.model import Facility, Source
from radriskmap.db import Database, ReadOnlyError
from radriskmap.geo.overlay import Overlay
from radriskmap.gui import session_commands
from radriskmap.gui.backup_dialog import BackupDialog
from radriskmap.gui.facility_dialog import FacilityDialog
from radriskmap.gui.feedback_dialogs import FeedbackDialog, FeedbackRegister
from radriskmap.gui.history_dialogs import HistoryDialog, InspectionDialog, LocationDialog
from radriskmap.gui.i18n import tr
from radriskmap.gui.import_dialog import ImportReviewDialog
from radriskmap.gui.incident_dialogs import CloseIncidentDialog, ReportIncidentDialog
from radriskmap.gui.overlay_dialog import OverlayDialog
from radriskmap.gui.rais_dialog import RaisImportDialog
from radriskmap.gui.settings_dialog import SettingsDialog
from radriskmap.secure import ConcurrentModificationError, SecureStore


@pytest.fixture
def fac(window):  # noqa: F811
    f = window.db.save(Facility("Fictional lab", 32.4, 15.1, city="Fictional city",
                                sources=[Source("Ir-192", 1, ref_date=date(2026, 10, 1), serial="X1")]))
    window.refresh(select_id=f.id)
    return f


@pytest.fixture(autouse=True)
def yes(monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)


class Taken:
    """The lock file, after another computer took it over."""

    def heartbeat(self):
        return False

    def release(self):
        pass


@pytest.fixture
def lose(window, told):  # noqa: F811
    """What the clock of the program does every half minute, when the lock is gone."""
    def run():
        window.session.lock.release()
        window.session.lock = Taken()
        window._lock_timer.timeout.emit()
        assert window.session.read_only and told == [("warning", tr("err_lock_lost"))]
        told.clear()
    return run


@pytest.fixture
def refused(window, told):  # noqa: F811
    """The user was told that nothing was saved, and that is true on the screen and in the file."""
    before = []

    def same():
        con = SecureStore.read(window.session.path).login("admin", PW)[0]
        return "\n".join(con.iterdump()), "\n".join(window.db.con.iterdump())

    def check(times=1):
        assert told == [("warning", tr("not_saved_read_only"))] * times
        now = same()
        assert now[0] == now[1] == before[0][0]
        assert not window.session.store.dirty and window._allow_leave()  # leaving has nothing to ask
    check.start = lambda: before.append(same())
    return check


def once_more(monkeypatch, cls, first):
    """``exec`` of a form: ``first(form)``, then OK; when it comes back, a look at it and Cancel."""
    seen = []

    def run(form):
        seen.append(form)
        if len(seen) == 1:
            first(form)
            return QDialog.Accepted
        return QDialog.Rejected
    monkeypatch.setattr(cls, "exec", run)
    return seen


def test_a_facility(window, fac, lose, refused, monkeypatch):  # noqa: F811
    refused.start()

    def typed(form):
        form.name.setText("Changed")
        lose()
        form._accept()
    seen = once_more(monkeypatch, FacilityDialog, typed)
    window.edit_facility()
    refused()
    assert len(seen) == 2 and seen[1] is seen[0] and seen[1].name.text() == "Changed"  # to be copied
    assert [f.name for f, _ in window.items] == ["Fictional lab"]


def test_deleting_a_facility(window, fac, lose, refused, monkeypatch):  # noqa: F811
    refused.start()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: lose() or QMessageBox.Yes)
    window.delete_facility()
    refused()


def test_reporting_and_closing_an_incident(window, fac, lose, refused, told, qtbot):  # noqa: F811
    window.db.report_incident(fac, fac.sources[0], "lost", datetime(2026, 11, 1), 32.0, 13.0)
    other = window.db.save(Facility("Second lab", 32.5, 15.2, sources=[Source("Cs-137", 1, ref_date=date(2026, 1, 1))]))
    window.refresh(select_id=other.id)
    refused.start()
    window.report_incident()
    report = window.findChild(ReportIncidentDialog)
    report.kind.button(0).setChecked(True)
    report.circumstances.setPlainText("From the car")
    close = CloseIncidentDialog(window, window.db.incidents()[0])
    qtbot.addWidget(close)
    close.show()
    close.note.setPlainText("Found")
    lose()
    message = window.msg_label.text()
    report.accept()
    assert report.isVisible() and report.circumstances.toPlainText() == "From the car"
    close.accept()
    assert close.isVisible() and close.note.toPlainText() == "Found"
    refused(2)
    assert window.msg_label.text() == message  # nothing says "recorded" or "closed"


def test_an_inspection(window, fac, lose, refused, qtbot):  # noqa: F811
    iid = window.db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": "2026-11-01",
                                     "inspector": "A", "security_found": "adequate", "findings": "None"}, [])
    refused.start()
    dlg = InspectionDialog(window, fac.id, select=iid)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.findings.setPlainText("Broken fence")
    lose()
    assert dlg._save() is False
    dlg._delete()
    refused(2)
    assert dlg.findings.toPlainText() == "Broken fence" and dlg.done_note.text() == ""


def test_a_new_place_of_a_source(window, fac, lose, refused, monkeypatch, qtbot):  # noqa: F811
    refused.start()
    history = HistoryDialog(window, fac.id)
    qtbot.addWidget(history)
    seen = once_more(monkeypatch, LocationDialog, lambda form: (form.note.setText("Well 5"), lose()))
    history._add_location()
    refused()
    assert len(seen) == 2 and seen[1].note.text() == "Well 5"


def test_settings_notes_and_answers(window, lose, refused, qtbot):  # noqa: F811
    window.db.add_feedback("problem", "map", "normal", "A note", "")
    refused.start()
    settings, note, register = SettingsDialog(window), FeedbackDialog(window), FeedbackRegister(window)
    for d in (settings, note, register):
        qtbot.addWidget(d)
        d.show()
    settings.lock.setValue(settings.lock.value() + 1)
    note.text.setPlainText("Another note")
    register.response.setPlainText("Done")
    lose()
    settings._save()
    note.send()
    register.save_answer()
    refused(3)
    assert settings.isVisible() and note.isVisible() and register.response.toPlainText() == "Done"


def test_backups(window, fac, lose, refused, tmp_path, monkeypatch, qtbot):  # noqa: F811
    """To restore would replace the file of the person who edits it now."""
    old = make_backup(window.session.path, tmp_path / "copies")
    window.db.delete(fac.id)
    window.refresh()
    refused.start()
    dlg = BackupDialog(window.session, window)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.folder.setText(str(tmp_path / "other"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(old), ""))
    lose()
    dlg._save()
    dlg._backup_now()
    said = QMessageBox.warning
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *more:
                        QMessageBox.Yes if more else said(parent, title, text))
    dlg._restore()
    refused(3)
    assert not dlg.restored and not (tmp_path / "other").exists()


KML = ('<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>1 mSv</name>'
       '<Polygon><outerBoundaryIs><LinearRing><coordinates>13,32 13.1,32 13.1,32.1 13,32</coordinates></LinearRing>'
       '</outerBoundaryIs></Polygon></Placemark></Document></kml>')


def test_layers(window, lose, refused, tmp_path, monkeypatch, qtbot):  # noqa: F811
    path = tmp_path / "plume.kml"
    path.write_text(KML, encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    layer = window.import_overlay()
    assert isinstance(layer, Overlay)
    refused.start()
    dlg = OverlayDialog(window)
    qtbot.addWidget(dlg)
    dlg.show()
    lose()
    assert window.import_overlay() is None
    dlg._delete()
    refused(2)
    [box] = [w.item(0) for w in dlg.findChildren(QListWidget)]
    was = layer.visible
    box.setCheckState(box.checkState().__class__(0 if was else 2))  # to look at the map stays possible
    assert layer.visible is not was
    refused(2)


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    rais = FakeRais(folder)
    rais.add_source(rais.add_facility("City Hospital", District="Tripoli"), Nuclide="Co-60", Activity=(5, "TBq"),
                    ActivityDate=datetime(2024, 5, 26), SerialNumber="T-1")
    return rais.export()


def test_imports(window, fac, lose, refused, files, tmp_path, monkeypatch):  # noqa: F811
    from radriskmap import excel_io
    book = tmp_path / "register.xlsx"
    excel_io.write_workbook(book, [Facility("New lab", 32.6, 15.3, sources=[
        Source("Cs-137", 1, ref_date=date(2026, 1, 1))])], "en")
    refused.start()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(book), ""))
    open_first = []
    for form in (ImportReviewDialog, RaisImportDialog):
        monkeypatch.setattr(form, "exec", lambda self: (open_first.append(self), lose() if len(open_first) == 1 else None,
                                                        QDialog.Accepted)[-1])
    window.import_excel()
    monkeypatch.setattr(window, "can", lambda permission: True)  # as if it were lost during this import
    window.import_rais(files)
    refused(2)
    assert len(open_first) == 2


def test_the_example_data(window, lose, refused, monkeypatch):  # noqa: F811
    refused.start()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: lose() or QMessageBox.Yes)
    window.load_demo()
    refused()


def test_an_export_that_cannot_be_logged_is_not_written(window, fac, lose, refused, tmp_path, monkeypatch):  # noqa: F811
    refused.start()
    target = tmp_path / "out.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (lose(), (str(target), ""))[1])
    assert window._write("Export", "out.csv", "CSV (*.csv)", lambda path, step: path.write_text("x")) is None
    refused()
    assert not target.exists()


# ------------------------------------------------------------------ the database itself
def test_a_read_only_database_takes_nothing_in():
    db = Database()
    f = db.save(Facility("A", 32, 13, sources=[Source("Cs-137", 1, ref_date=date(2026, 1, 1))]))
    before = "\n".join(db.con.iterdump())
    db.read_only = True
    for write in (lambda: db.save(f), lambda: db.save_many([f], "import_excel"), lambda: db.delete(f.id),
                  lambda: db.set_setting("a", "b"), lambda: db.save_overlay(Overlay("a", "b", [])),
                  lambda: db.delete_overlay(1), lambda: db.add_feedback("problem", "map", "normal", "x", ""),
                  lambda: db.add_location(f.sources[0], f, 32, 13, ""),
                  lambda: db.report_incident(f, f.sources[0], "lost", datetime(2026, 1, 1), 32, 13)):
        with pytest.raises(ReadOnlyError):
            write()
    db.log("screen_lock")  # the lock screen works in this mode too, and has nothing to write
    assert "\n".join(db.con.iterdump()) == before


def test_every_window_that_writes_asks_first():
    """A new form that saves without asking would close and lose what was typed."""
    writes = re.compile(r"\bdb\.(save|save_\w+|delete|delete_\w+|add_\w+|set_\w+|report_incident|close_incident|respond_\w+)\(")
    asks = re.compile(r"may_save\(|\.can\(\"|_why_not\(|read_only")
    found = 0
    for path in Path(inspect.getfile(radriskmap.gui)).parent.glob("*.py"):
        for part in re.split(r"\n(?=    def |def |class )", path.read_text("utf-8")):
            if writes.search(part):
                found += 1
                assert asks.search(part), f"{path.name}: {part.splitlines()[0]}"
    assert found >= 18


def test_edits_of_a_failed_save_stay_and_nothing_says_that_they_are_saved(window, fac, told, boxes, monkeypatch, qtbot):  # noqa: F811
    """The file was changed by someone else: this last change is in memory only, to be saved as a copy."""
    def newer(store, con):
        store.dirty = True
        raise ConcurrentModificationError
    monkeypatch.setattr(SecureStore, "save", newer)
    boxes.answers += [tr("btn_cancel")]
    window.report_incident()
    report = window.findChild(ReportIncidentDialog)
    report.kind.button(0).setChecked(True)
    before = window.msg_label.text()
    report.accept()
    assert told == [("warning", tr("err_concurrent"))] and window.msg_label.text() == before
    assert window.session.store.dirty and len(window.db.incidents()) == 1 and not window.db.read_only
    boxes.answers += [tr("btn_cancel")]
    assert not window._allow_leave()  # leaving asks about it
    window.session.store.dirty = False


# ------------------------------------------------------------------ smaller faults
def test_a_place_outside_the_country_is_not_moved_into_it(window, fac, told):  # noqa: F811
    window.report_incident()
    dlg = window.findChild(ReportIncidentDialog)
    for lat, lon in ((34.9, 14.0), (32.0, 8.5)):
        dlg.start_pick()
        window._on_location_picked(lat, lon)
        assert told == [("warning", tr("err_coords"))] and dlg.isVisible()
        told.clear()
        assert (dlg.lat.value(), dlg.lon.value()) == (fac.lat, fac.lon)
    dlg.start_pick()
    window._on_location_picked(33.9, 14.0)
    assert not told and (dlg.lat.value(), dlg.lon.value()) == (33.9, 14.0)


@pytest.mark.parametrize("way", ["switch", "logout", "close"])
def test_the_log_says_when_the_user_stayed(window, told, boxes, monkeypatch, way):  # noqa: F811
    """The disk is full when the end of the session is written, and the user goes back to work."""
    full = [True]
    save = SecureStore.save

    def guarded(store, con):
        if full[0]:
            store.dirty = True
            raise OSError("disk full")
        save(store, con)
    monkeypatch.setattr(SecureStore, "save", guarded)
    boxes.answers += [tr("btn_cancel"), tr("btn_cancel")]  # after the failed save, and when leaving
    if way == "switch":
        class Other:
            closed = False

            def close(self):
                self.closed = True
        window.set_session(other := Other())
        assert other.closed
    elif way == "logout":
        assert not window.logout()
    else:
        window.close()
    assert window.isVisible()
    assert [a["action"] for a in window.db.audit()][:2] == ["logout_cancelled", "logout"]
    assert tr("audit_logout_cancelled") != "audit_logout_cancelled" and window.db.verify_audit() is None
    full[0] = False
    window.db.set_setting("a", "b")  # the next save takes both entries along
    assert not window.session.store.dirty and window.db.on_change == window._guarded_save
    assert session_commands.SessionCommands._allow_leave(window)
