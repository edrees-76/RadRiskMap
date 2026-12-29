"""An import leaves nothing out and counts nothing twice without asking."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database
from radriskmap.excel_io import build_facilities, nuclide_code
from radriskmap.gui import i18n
from radriskmap.gui.import_dialog import ImportReviewDialog
from radriskmap.import_plan import make_plan, serial_of

BASE = dict(type="medical", setting="urban", security="partial", threat="low", incidents="no",
            unit="GBq", form="sealed", mobile="no", status="in_use", ref_date="2020-01-01")


def row(name="A", serial="SIM-1", nuclide="Cs-137", activity=5, lat=32.0, lon=13.0, **more):
    return {**BASE, "name": name, "lat": lat, "lon": lon, "nuclide": nuclide, "activity": activity,
            "serial": serial, **more}


def plan(*rows, registered=()):
    return make_plan(build_facilities(list(enumerate(rows, start=2))), registered)


def saved(p, known=(), repeats=()):
    return {f.name: [s.serial for s in f.sources] for f in p.chosen(known, repeats)}


def registered(name="A", *sources, lat=32.0, lon=13.0, fid=1):
    return Facility(name, lat, lon, notes="kept", id=fid, sources=[
        Source("Cs-137", 5, "GBq", date(2020, 1, 1), serial=n, id=i, facility_id=fid)
        for i, n in enumerate(sources, start=fid * 10)])


# ---------------------------------------------------------------- rows compared with each other
def test_a_repeated_row_is_shown_with_its_first_row_and_waits_for_approval():
    p = plan(row(serial="SIM-1"), row(serial="SIM-2"), row(serial=" sim-1 "))
    [r] = p.repeats
    assert (r.row, r.first_row, r.holder) == (4, 2, "")
    assert saved(p) == {"A": ["SIM-1", "SIM-2"]}
    assert saved(p, repeats=[0]) == {"A": ["SIM-1", "SIM-2", "sim-1"]}


def test_the_same_serial_number_at_another_facility_is_a_repeat():
    p = plan(row("A"), row("B", lat=31.0), row("B", serial="X-9", lat=31.0))
    [r] = p.repeats
    assert (r.row, r.first_row, r.facility.name) == (3, 2, "B")
    assert saved(p) == {"A": ["SIM-1"], "B": ["X-9"]}


def test_a_facility_whose_only_row_is_a_repeat_is_not_created():
    p = plan(row("A"), row("B", lat=31.0))
    assert saved(p) == {"A": ["SIM-1"]}
    assert saved(p, repeats=[0]) == {"A": ["SIM-1"], "B": ["SIM-1"]}


def test_without_a_serial_number_only_identical_rows_are_repeats():
    p = plan(row(serial=""), row(serial=""), row(serial="", status="stored"), row(serial="", activity=6),
             row("B", serial="", lat=31.0))
    assert [(r.row, r.first_row) for r in p.repeats] == [(3, 2)]


def test_placeholders_and_facility_numbering_are_not_serial_numbers():
    p = plan(row("A", serial="N/A"), row("B", serial="N/A", lat=31.0), row("A", serial="1"),
             row("B", serial="1", lat=31.0), row("A", serial="1", nuclide="Co-60"))
    assert not p.repeats
    assert [serial_of(Source("Cs-137", 1, serial=x)) for x in ("", "—", "غير معروف", "س ٧", "AB 12")] == \
        ["", "", "", "س7", "ab12"]
    assert len(plan(row(serial="7"), row(serial="7")).repeats) == 1  # twice at the same facility


# ---------------------------------------------------------------- rows compared with the register
def test_new_sources_of_a_registered_facility_wait_for_approval():
    there = registered("A", "SIM-1")
    p = plan(row("a "), row("A", serial="SIM-2"), row("C", serial="C-1", lat=30.0), registered=[there])
    [k] = p.known
    assert [(n, s.serial) for n, s in k.new] == [(3, "SIM-2")] and not p.repeats
    assert saved(p) == {"C": ["C-1"]}
    new, old = p.chosen(known=[0])
    assert new.name == "C" and (old.id, old.notes) == (1, "kept")
    assert [(s.serial, s.id) for s in old.sources] == [("SIM-1", 10), ("SIM-2", None)]
    assert [s.serial for s in there.sources] == ["SIM-1"]  # the facility on screen is untouched


def test_a_source_registered_elsewhere_is_named_with_its_facility():
    p = plan(row("B", lat=31.0), registered=[registered("A", "SIM-1")])
    [r] = p.repeats
    assert (r.row, r.first_row, r.holder) == (2, 0, "A") and saved(p) == {}
    assert saved(p, repeats=[0]) == {"B": ["SIM-1"]}


def test_importing_the_same_file_again_changes_nothing():
    rows = [row("A"), row("A", serial=""), row("A", serial="", ref_date=None), row("B", serial="B-1", lat=31.0)]
    first = plan(*rows)
    facs = first.chosen()
    for n, f in enumerate(facs, start=1):
        f.id = n
        for m, s in enumerate(f.sources, start=n * 10):
            s.id = m
            if s.ref_date == date.today():
                s.ref_date = date(2026, 1, 1)  # the date was filled in on the day of the first import
    again = plan(*rows, registered=facs)
    assert not again.new and not again.repeats and again.chosen([0, 1]) == []


def test_other_values_for_a_registered_source_are_reported_not_taken_over():
    p = plan(row(activity=7), registered=[registered("A", "SIM-1")])
    assert p.known[0].changed == [2] and not p.known[0].new and p.chosen([0]) == []


def test_two_places_with_one_registered_name_are_saved_together():
    there = registered("A", "SIM-1")
    p = plan(row("A", serial="SIM-2"), row("A", serial="SIM-3", lat=32.2), registered=[there])
    [k] = p.known
    assert k.distance > 20_000
    [f] = p.chosen([0])
    assert [s.serial for s in f.sources] == ["SIM-1", "SIM-2", "SIM-3"]


def test_the_nearest_of_two_registered_namesakes_is_meant():
    near, far = registered("A", "SIM-1", lat=32.0, fid=1), registered("A", "SIM-2", lat=30.0, fid=2)
    p = plan(row("A", serial="NEW-1", lat=30.01), registered=[near, far])
    assert p.known[0].registered is far and p.known[0].distance < 2000


def test_assumed_source_values_are_noted_at_the_registered_facility():
    p = plan(row("A", serial="SIM-2", unit=None, type=None), registered=[registered("A", "SIM-1")])
    [f] = p.chosen([0])
    kept, note = f.notes.split("\n")
    assert kept == "kept" and "2" in note and "TBq" in note
    assert i18n.enum("other") not in note  # nothing about the facility: its data did not change


def test_the_notes_leave_out_a_row_that_was_not_imported():
    p = plan(row("A", unit=None), row("A", unit=None))
    [f] = p.chosen()
    assert len(f.notes.split("\n")) == 1
    [f] = p.chosen(repeats=[0])
    assert len(f.notes.split("\n")) == 2


# ---------------------------------------------------------------- saving
def test_the_import_is_logged_and_counted(tmp_path):
    db = Database(tmp_path / "r.db", user="u")
    db.save_many([Facility("A", 32, 13, sources=[Source("Cs-137", 5, "GBq", date(2020, 1, 1), serial="SIM-1")])],
                 "import_excel", "one.xlsx")
    p = plan(row("A", serial="SIM-2"), row("B", serial="B-1", lat=31.0), row("B", serial="B-1", lat=31.0),
             registered=db.facilities())
    db.save_many(p.chosen([0], [0]), "import_excel", "two.xlsx", [("import_repeats", "two.xlsx", "4")])
    log = [(r["action"], r["target"], r["details"]) for r in db.audit()]
    assert log[0] == ("import_repeats", "two.xlsx", "4") and log[1] == ("import_excel", "1", "two.xlsx")
    assert log[2][:2] == ("facility_update", "1: A")
    counts = db.period_counts("2000-01-01", "2100-01-01")
    assert (counts["fac_created"], counts["fac_updated"], counts["src_added"]) == (2, 1, 4)
    assert {f.name: len(f.sources) for f in db.facilities()} == {"A": 2, "B": 2}


def test_history_counts_two_sources_with_one_serial_number(tmp_path):
    db = Database(tmp_path / "r.db", user="u")
    a, b = (Source("Cs-137", 5, "GBq", date(2020, 1, 1), serial="S-1") for _ in range(2))
    fac = db.save(Facility("A", 32, 13, sources=[a, b]))
    assert [e["event"] for e in db.source_events()] == ["added", "added"]
    b.status = "stored"
    db.save(fac)
    assert [e["event"] for e in db.source_events()].count("status") == 1
    fac.sources.remove(a)
    db.save(fac)
    assert [e["event"] for e in db.source_events()].count("removed") == 1


# ---------------------------------------------------------------- the window
@pytest.fixture(params=("ar", "en"))
def lang(request, qapp):
    before = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(before)


def open_dialog(qtbot, p):
    dlg = ImportReviewDialog(None, "Import", p, "register.xlsx")
    qtbot.addWidget(dlg)
    dlg.show()
    QTest.qWait(1)
    return dlg


def test_the_window_counts_what_the_choices_would_save(qtbot, lang):
    p = plan(row("A"), row("A", serial="SIM-2"), row("B", serial="B-1", lat=31.0), row("B", serial="B-1", lat=31.0),
             row("", serial="Z-1"), row("C", serial="C-1", lat=30.0, activity="1,500"),
             registered=[registered("A", "SIM-1")])
    dlg = open_dialog(qtbot, p)
    assert dlg.numbers == {"facilities": 1, "sources": 1, "left": 4, "there": 1}
    assert dlg.tabs.count() == 3  # repeated, registered, errors
    table = dlg.repeats.table
    text = table.item(0, 4).text()
    assert "4" in text and table.item(0, 1).text() == "5"
    # the mouse, anywhere in the row
    dlg.tabs.setCurrentWidget(dlg.repeats)
    at = table.visualItemRect(table.item(0, 3)).center()
    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    assert dlg.approved_rows() == [5] and dlg.repeats.all.isChecked()
    # the space bar
    QTest.keyClick(table, Qt.Key_Space)
    assert dlg.approved_rows() == []
    # all at once
    dlg.tabs.setCurrentWidget(dlg.known)
    dlg.known.all.click()
    assert dlg.numbers == {"facilities": 1, "sources": 2, "left": 3, "there": 1}
    assert [f.name for f in dlg.facilities()] == ["B", "A"]


def test_nothing_new_cannot_be_imported(qtbot, lang):
    dlg = open_dialog(qtbot, plan(row("A"), registered=[registered("A", "SIM-1")]))
    assert not dlg.go.isEnabled() and dlg.nothing.isVisible()
    assert dlg.known.all.isHidden() and dlg.known.ticked() == []


def test_a_clean_file_needs_one_click(qtbot, lang):
    dlg = open_dialog(qtbot, plan(row("A")))
    assert dlg.go.isEnabled() and dlg.tabs.count() == 0 and dlg.numbers["left"] == 0


def test_every_error_is_listed(qtbot, lang):
    dlg = open_dialog(qtbot, plan(*[row("", serial=f"S-{n}") for n in range(60)]))
    table = dlg.tabs.widget(0).table
    assert table.rowCount() == 60 and table.item(59, 0).text() == "61"


def test_the_main_window_saves_what_was_approved(window, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    res = build_facilities([(2, row("Z", serial="Z-1")), (3, row("Z", serial="Z-1"))])

    def answer(dlg):
        assert [r.row for r in dlg.plan.repeats] == [3]
        dlg.repeats.all.click()
        return True

    monkeypatch.setattr(ImportReviewDialog, "exec", answer)
    window._confirm_import(res, "Import", "import_excel", "z.xlsx")
    [(fac, _)] = window.items
    assert len(fac.sources) == 2 and "2" in told[-1]
    assert [r["action"] for r in window.db.audit(2)] == ["import_repeats", "import_excel"]
    window._confirm_import(build_facilities([]), "Import", "import_excel", "empty.xlsx")
    assert told[-1] == i18n.tr("xlsx_nothing")


# ---------------------------------------------------------------- one name at one place
def test_two_numbers_of_rais_are_two_facilities_even_with_one_name_and_place():
    p = plan(row(serial="SIM-1", rais_facility="FAC/0001"), row(serial="SIM-2", rais_facility="FAC/0002"),
             row(serial="SIM-3", rais_facility="fac/0001"))
    assert [(f.rais_no, [s.serial for s in f.sources]) for f in p.result.facilities] == [
        ("FAC/0001", ["SIM-1", "SIM-3"]), ("FAC/0002", ["SIM-2"])]


def test_a_number_given_only_in_a_later_row_is_kept():
    [f] = plan(row(serial="SIM-1"), row(serial="SIM-2", rais_facility="FAC/0001")).result.facilities
    assert f.rais_no == "FAC/0001" and len(f.sources) == 2


@pytest.mark.parametrize("text, code", [
    ("AmBe", "Am-241/Be"), ("Am/Be source", "Am-241/Be"), ("Americium-Beryllium", "Am-241/Be"),
    ("Am-241/Be", "Am-241/Be"), ("amount to be measured", None), ("ambient, to be named", None)])
def test_only_a_name_of_americium_beryllium_is_read_as_one(text, code):
    assert nuclide_code(text) == code
