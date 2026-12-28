"""The number that joins a record of this register to the one in RAIS+: kept, shown, never used twice."""
from dataclasses import replace
from datetime import date

import pytest
from PySide6.QtWidgets import QMessageBox
from test_gui_smoke import window  # noqa: F401  (fixture)
from test_import_review import lang  # noqa: F401  (fixture)

from radriskmap import data_quality
from radriskmap.core.model import Facility, Source
from radriskmap.core.nuclides import UNITS, to_tbq, unit_code
from radriskmap.core.validate import ValidationError, validate_facility
from radriskmap.db import Database, RaisRecord
from radriskmap.excel_io import (
    build_facilities,
    most_dangerous,
    nuclides_in,
    read_workbook,
    write_workbook,
)
from radriskmap.gui.facility_dialog import FacilityDialog
from radriskmap.gui.i18n import STRINGS, isolated, tr
from radriskmap.gui.widgets import ActivitySpinBox
from radriskmap.import_plan import make_plan
from radriskmap.migrations import MIGRATIONS

DAY = date(2024, 5, 6)


def fac(name="Hospital A", *sources, **kw):
    return Facility(name, 32.88, 13.19, **{"city": "Tripoli", **kw}, sources=list(sources))


def cobalt(**kw):
    return Source(**{"nuclide": "Co-60", "activity": 5, "unit": "TBq", "ref_date": DAY, "serial": "S-1", **kw})


@pytest.fixture
def db():
    return Database(":memory:")


# ------------------------------------------------------------------ the database
def test_a_database_of_the_last_version_gets_the_new_fields():
    con = Database(":memory:").con
    con.execute("ALTER TABLE facilities DROP COLUMN rais_no")
    con.execute("ALTER TABLE sources DROP COLUMN rais_no")
    con.execute("DROP TABLE rais_records")
    con.execute("INSERT INTO facilities (id,name,lat,lon) VALUES (7,'A',32,13)")
    con.execute("INSERT INTO sources (id,facility_id,nuclide,activity,ref_date) VALUES (42,7,'Co-60',1,'2020-01-01')")
    con.execute(f"PRAGMA user_version={len(MIGRATIONS) - 1}")
    con.commit()
    db = Database(con=con)
    [f] = db.facilities()
    assert (f.id, f.rais_no, f.sources[0].id, f.sources[0].rais_no, db.rais_records()) == (7, "", 42, "", {})
    f.rais_no = "FAC/0001"
    db.save(f)
    assert db.facilities()[0].rais_no == "FAC/0001"
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)


def test_both_numbers_are_saved_and_their_holder_is_known(db):
    a = db.save(fac("Hospital A", cobalt(rais_no="SS/0001"), rais_no="FAC/0001"))
    assert db.facilities() == [a]
    assert db.rais_holder("fac/0001 ", False) == "Hospital A" and db.rais_holder("ss/0001", True) == "Hospital A"
    assert not db.rais_holder("FAC/0001", False, a.id) and not db.rais_holder("SS/0001", False)


def test_what_rais_said_is_kept_and_a_report_does_not_remove_an_identifier(db):
    db.save_many([], "import_rais", records=[RaisRecord("source", "SS/0001", "id-1", {"serial": "S-1"}, "2026-01-01")])
    db.save_many([], "import_rais", records=[RaisRecord("source", "SS/0001", "", {"serial": "S-2"}, "2026-02-02")])
    assert db.rais_records() == {("source", "SS/0001"): RaisRecord("source", "SS/0001", "id-1", {"serial": "S-2"}, "2026-02-02")}


def test_nothing_is_kept_when_the_save_fails(db):
    with pytest.raises(ValidationError):
        db.save_many([fac("Hospital A", cobalt(activity=-1))], "import_rais", records=[RaisRecord("source", "SS/0001")])
    assert db.rais_records() == {} and not db.facilities()


def test_an_import_counts_its_new_facilities_and_is_in_the_review_of_the_period(db):
    db.save(fac("Old"))
    db.save_many([replace(db.facilities()[0], rais_no="FAC/0001"), fac("New", cobalt())], "import_rais", "f.xlsx")
    entry = next(e for e in db.audit() if e["action"] == "import_rais")
    assert (entry["target"], entry["details"]) == ("1", "f.xlsx")
    assert db.period_counts("2000-01-01", "2100-01-01")["fac_created"] == 2


def test_a_source_without_a_serial_number_has_its_history_by_its_number(db):
    f = db.save(fac("Hospital A", cobalt(serial="", rais_no="SS/0001")))
    f.sources[0].status = "stored"
    db.save(f)
    assert [e["event"] for e in db.source_events(serial="SS/0001")] == ["status", "added"]
    assert set(db.last_status_dates()) == {("ss/0001", "Co-60")}


@pytest.mark.parametrize("before, after, events", [
    ({"serial": ""}, {"serial": "S-9"}, ["serial"]),                                             # it had none
    ({"rais_no": "SS/0001"}, {"rais_no": "SS/0001", "serial": "S-9"}, ["serial"]),               # corrected
    ({}, {"serial": "S-9"}, ["removed", "added"]),                                               # another source
    ({"rais_no": "SS/0001"}, {"rais_no": "SS/0002", "serial": "S-9"}, ["removed", "added"])])
def test_another_serial_number_in_a_row(db, before, after, events):
    f = db.save(fac("Hospital A", cobalt(**before)))
    old = {e["id"] for e in db.source_events()}
    f.sources = [replace(f.sources[0], **after)]
    db.save(f)
    assert [e["event"] for e in reversed(db.source_events()) if e["id"] not in old] == events


def test_two_sources_of_a_facility_cannot_have_one_number():
    with pytest.raises(ValidationError) as e:
        validate_facility(fac("A", cobalt(rais_no="SS/0001"), cobalt(serial="S-2", rais_no="ss/0001")))
    assert e.value.errors == ["rais_twice:SS/0001"]


# ------------------------------------------------------------------ Excel
def test_the_numbers_go_through_an_excel_file(tmp_path, lang):  # noqa: F811
    register = [fac("Hospital A", cobalt(rais_no="SS/0001"), cobalt(serial="S-2"), rais_no="FAC/0001"),
                fac("Empty", rais_no="FAC/0002")]
    write_workbook(tmp_path / "r.xlsx", register, lang)
    back = read_workbook(tmp_path / "r.xlsx").facilities
    assert [(f.name, f.rais_no, [s.rais_no for s in f.sources]) for f in back] == [
        ("Hospital A", "FAC/0001", ["SS/0001", ""]), ("Empty", "FAC/0002", [])]


def plan_for(records, registered):
    return make_plan(build_facilities([(i, r) for i, r in enumerate(records, start=2)]), registered)


def row(name="Hospital A", **kw):
    return {"name": name, "lat": 32.88, "lon": 13.19, "nuclide": "Co-60", "activity": 5, "unit": "TBq", "ref_date": DAY, **kw}


def test_a_number_recognises_what_other_columns_do_not():
    known = fac("Hospital A", cobalt(id=1, serial="S-1", rais_no="SS/0001"), id=1, rais_no="FAC/0001")
    plan = plan_for([row("Renamed", rais_facility="fac/0001", rais_source="SS/0001", serial="S-1b")], [known])
    assert not plan.new and [k.registered for k in plan.known] == [known]
    assert not plan.known[0].new and not plan.repeats
    # two numbers tell two sources apart, whatever else they have in common
    plan = plan_for([row(rais_source="SS/0002", serial="S-1")], [known])
    assert [s.rais_no for _, s in plan.known[0].new] == ["SS/0002"]


def test_a_repeated_row_does_not_take_the_number_of_the_first():
    plan = plan_for([row(serial="S-1", rais_source="SS/0001"), row(serial="S-1", rais_source="SS/0001")], [])
    assert [r.first_row for r in plan.repeats] == [2]
    [f] = plan.chosen(repeats=[0])  # the user says that they are two sources
    assert [s.rais_no for s in f.sources] == ["SS/0001", ""]


# ------------------------------------------------------------------ what the files of other registers say
@pytest.mark.parametrize("text, found, unknown", [
    ("Cs-137, Co-60", ["Cs-137", "Co-60"], []), ("Cs137;cobalt 60", ["Cs-137", "Co-60"], []),
    ("Co-60, Co60", ["Co-60"], []), ("Co-60 + Xx-1", ["Co-60"], ["Xx-1"]), ("", [], []), (None, [], [])])
def test_several_radionuclides_in_one_cell(text, found, unknown):
    assert nuclides_in(text) == (found, unknown)


def test_the_most_dangerous_radionuclide_has_the_smallest_d_value():
    assert most_dangerous(["Cs-137", "Co-60"]) == "Co-60" and most_dangerous(["Ir-192", "Am-241"]) == "Am-241"


@pytest.mark.parametrize("text, unit", [("kbq", "kBq"), ("BQ", "Bq"), ("uCi", "\u00b5Ci"), ("\u03bcCi", "\u00b5Ci"),
                                        ("KCI", "kCi"), ("mci", "mCi"), ("parsec", None), ("", None), (None, None)])
def test_units_in_any_spelling(text, unit):
    assert unit_code(text) == unit


def test_every_unit_has_its_size():
    sizes = {u: to_tbq(1, u) for u in UNITS}
    assert sizes == pytest.approx({"TBq": 1, "GBq": 1e-3, "MBq": 1e-6, "kBq": 1e-9, "Bq": 1e-12, "kCi": 37, "Ci": 0.037,
                                   "mCi": 3.7e-5, "\u00b5Ci": 3.7e-8})


def test_practices_and_states_of_rais_in_another_register():
    [f] = build_facilities([(2, row(type="Radiotherapy, Dental Xray", status="Managed as Waste"))]).facilities
    assert (f.type, f.sources[0].status) == ("medical", "disused")


def test_a_note_on_assumed_values_counts_in_both_languages():
    notes = [STRINGS[x]["rais_assumptions"].format(no="FAC/0001", detail="setting = urban") for x in ("en", "ar")]
    result = data_quality.summarize([fac("A", notes=notes[0]), fac("B", notes=notes[1]), fac("C", notes="RAIS+ FAC/1")],
                                    {}, date(2026, 12, 28))
    assert result.assumed_facilities == 2


# ------------------------------------------------------------------ the form of a facility
def test_the_form_keeps_both_numbers(window, qtbot):  # noqa: F811
    f = window.db.save(fac("Joined", cobalt(rais_no="SS/0001"), rais_no="FAC/0001"))
    dlg = FacilityDialog(f, window.cfg, window)
    qtbot.addWidget(dlg)
    assert (dlg.rais_no.text(), dlg.table.cellWidget(0, 9).text()) == ("FAC/0001", "SS/0001")
    dlg.rais_no.setText(" FAC/0002 ")
    dlg.table.cellWidget(0, 9).setText("SS/0009")
    dlg._accept()
    assert (dlg.result_facility.rais_no, dlg.result_facility.sources[0].rais_no) == ("FAC/0002", "SS/0009")


def test_a_number_that_is_used_elsewhere_is_refused(window, qtbot, told, monkeypatch):  # noqa: F811
    window.db.save(fac("First", cobalt(rais_no="SS/0001"), rais_no="FAC/0001"))
    f = window.db.save(fac("Second", cobalt(serial="S-2")))
    window.refresh()
    seen = []

    def filled(dlg):
        qtbot.addWidget(dlg)
        dlg.rais_no.setText("fac/0001")
        dlg._accept()
        seen.append(dlg.result())
        dlg.rais_no.setText("")
        dlg.table.cellWidget(0, 9).setText("SS/0001")
        dlg._accept()
        seen.append(dlg.result())
        dlg.table.cellWidget(0, 9).setText("SS/0002")
        dlg._accept()
        return dlg.result()

    monkeypatch.setattr(FacilityDialog, "exec", filled)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    window._edit(window._find(f.id)[0])
    assert told == [("warning", tr("fd_rais_taken", no=isolated(n), name=isolated("First"))) for n in ("fac/0001", "SS/0001")]
    assert seen == [0, 0]
    assert [s.rais_no for s in window._find(f.id)[0].sources] == ["SS/0002"]


@pytest.mark.parametrize("value, text", [(3.7e-5, "0.000037"), (220, "220"), (0.1, "0.1"), (1.5e-12, "0.0000000000015"),
                                         (123456.789, "123456.789"), (0, "0")])
def test_an_activity_is_shown_with_the_digits_it_has(qtbot, value, text):
    box = ActivitySpinBox()
    qtbot.addWidget(box)
    box.setValue(value)
    assert box.text() == text and box.value() == value
