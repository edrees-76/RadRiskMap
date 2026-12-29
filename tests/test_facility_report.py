"""The file of a facility: what is recorded about it, what is left out, and one PDF for each facility."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from radriskmap.core.model import Source
from radriskmap.core.selection import Selection
from radriskmap.gui import audit_text, data_commands, facility_report, i18n, report, report_choice
from radriskmap.gui.report_choice import Choice
from radriskmap.gui.report_page import KINDS as KINDS_ON_PAGE
from test_gui_smoke import _three_facilities, window  # noqa: F401

TODAY = date.today()
YES, NO = data_commands.QMessageBox.StandardButton.Yes, data_commands.QMessageBox.StandardButton.No


@pytest.fixture(params=["en", "ar"])
def lang(request):
    with i18n.speaking(request.param):
        yield request.param


@pytest.fixture
def plant(window, monkeypatch):  # noqa: F811
    """A facility with something recorded of every kind."""
    monkeypatch.setattr(report, "sites_summary", lambda *a: (["SITES"], ["NEAR"]))
    big, small, _ = _three_facilities(window)
    db = window.db
    fac = replace(big, city="Tripoli", operator="OPERATOR", notes="Gate <key>", security="partial", threat="high",
                  lat=32.123456, lon=13.654321, rais_no="RA-77",
                  sources=[Source("Cs-137", 0.5, ref_date=TODAY, serial="SN-STAYS"),
                           Source("Ir-192", 2, ref_date=TODAY, serial="SN-GONE", mobile=True)])
    fac = db.save(fac)
    db.add_location(fac.sources[0], fac, 31.98765, 14.12345, "Field note")
    db.save_inspection(
        {"facility_id": fac.id, "facility": fac.name, "date": "2026-01-10", "inspector": "INSPECTOR",
         "security_found": "inadequate", "findings": "FINDING"},
        [{"description": "Repair the fence", "responsible": "RESPONSIBLE", "status": "open", "note": "EVIDENCE",
          "due": (TODAY - timedelta(days=5)).isoformat()},
         {"description": "New lock", "responsible": "RESPONSIBLE", "due": "2026-02-01", "status": "verified", "note": ""}])
    db.report_incident(fac, fac.sources[1], "stolen", discovered=datetime(TODAY.year, TODAY.month, TODAY.day, 8, 15), lat=fac.lat, lon=fac.lon,
                       location_note="LAST SEEN", circumstances="CIRCUMSTANCES", reported_to="REPORTED")
    window.refresh()
    return fac


def text(window, fac, **choice) -> str:  # noqa: F811
    chosen = Choice(i18n.language(), Selection(facilities=frozenset({fac.id})), **choice)
    return facility_report.body(facility_report.chosen(window, chosen).file(0))


def test_everything_recorded_is_in_the_file(window, plant, lang):  # noqa: F811
    out = text(window, plant)
    for word in ("OPERATOR", "RA-77", "32.12346", "Gate &lt;key&gt;", "SN-STAYS", "SN-GONE", "INSPECTOR", "FINDING",
                 "2026-01-10", "Repair the fence", "RESPONSIBLE", "EVIDENCE", "CIRCUMSTANCES", "LAST SEEN", "REPORTED",
                 "INC-0001", f"{TODAY} 08:15", "31.98765, 14.12345", "Field note", "SITES", "NEAR", "src='around'",
                 i18n.enum("stolen"), i18n.enum("inadequate"), i18n.enum("high"), i18n.counted(5, "day")):
        assert word in out, word
    assert out.count("<h2>") == 8 and "<h2>8. " in out
    assert out.index("Repair the fence") < out.index("New lock")  # what is still to be done comes first


@pytest.mark.parametrize("box, gone", [
    ("serials", ["SN-STAYS", "SN-GONE"]),
    ("location", ["32.12", "31.98", "SITES", "NEAR", "around", "LAST SEEN"]),
    ("people", ["INSPECTOR", "RESPONSIBLE", "admin"]),
    ("notes", ["Gate", "FINDING", "EVIDENCE", "CIRCUMSTANCES", "LAST SEEN", "REPORTED", "Field note"]),
    ("incidents", ["SN-GONE", "Ir-192", "INC-0001", "CIRCUMSTANCES", "stolen"]),
    ("security", ["partial", "inadequate"]), ("threat", ["high"]), ("risk", ["score"])])
def test_an_item_left_out_is_nowhere_in_the_file(window, plant, lang, box, gone):  # noqa: F811
    words = {k: i18n.enum(k) for k in ("stolen", "partial", "inadequate")} | {
        "high": f"{i18n.tr('f_threat').rstrip(':')}</b>", "score": f"{facility_report.t('risk')}</h2>"}
    body, _, end = text(window, plant, hidden=frozenset({box})).rpartition("<p><b>")
    assert not [w for w in gone if words.get(w, w) in body]
    assert report_choice.t(box) in end and "OPERATOR" in body and "Repair the fence" in body


def test_a_rounded_place_is_rounded_everywhere(window, plant, lang):  # noqa: F811
    out = text(window, plant, decimals=2)
    assert "32.12" in out and "31.99, 14.12" in out
    assert not [w for w in ("32.123", "13.654", "31.98", "14.123") if w in out]
    assert facility_report.t("map_rounded") in out


def test_the_marker_does_not_show_a_risk_that_is_left_out(window, plant, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(facility_report.RiskMapView, "set_facilities", lambda self, items: seen.append(items[0][0]))
    for hidden in ((), ("risk",)):
        chosen = Choice("en", Selection(facilities=frozenset({plant.id})), frozenset(hidden))
        assert "around" in facility_report.pictures(facility_report.chosen(window, chosen).file(0))
    assert len(seen[0].sources) == 2 and seen[1].sources == []


def test_a_source_that_is_gone_leaves_no_trace_under_its_older_number():
    def event(event, serial, old="", new="", nuclide="Ir-192"):
        return {"event": event, "serial": serial, "nuclide": nuclide, "old": old, "new": new, "lat": None}

    class Plant:
        sources = ()

    events = [event("removed", "B", "lost"), event("status", "B", "in_use", "lost"), event("serial", "B", "A", "B"),
              event("added", "A"), event("added", "C")]
    file = facility_report.File(Plant(), None, Choice("en", hidden=frozenset({"incidents"})), events=events)
    assert [e["serial"] for e, _, _ in facility_report._events(file)] == ["C"]
    file.choice = Choice("en")
    assert len(facility_report._events(file)) == 5


def test_a_facility_with_nothing_recorded(window, lang):  # noqa: F811
    empty = _three_facilities(window)[2]
    out = text(window, empty)
    for key in ("no_sources", "no_visits", "no_actions", "no_incidents", "no_history", "never"):
        assert facility_report.t(key) in out, key


# ------------------------------------------------------------------ saving and printing
def test_file_names_are_safe_and_all_different():
    names = data_commands.file_names(["A/B: c", "a_b_ C", "مستشفى 1", "...", "x" * 200], "ar")
    assert names[:3] == ["A_B_ c_ar.pdf", "a_b_ C (2)_ar.pdf", "مستشفى 1_ar.pdf"]
    assert len({n.casefold() for n in names}) == 5 and max(map(len, names)) < 100
    assert not set('\\/:*?"<>|') & set("".join(names))


@pytest.fixture
def boxes(monkeypatch):
    """The questions and messages of the program; every question is answered with yes."""
    said, box = [], data_commands.QMessageBox
    monkeypatch.setattr(box, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(box, "critical", lambda *a: said.append(a[2]))
    monkeypatch.setattr(box, "question", lambda *a: said.append(a[2]) or YES)
    return said


def test_every_facility_gets_a_pdf_of_its_own(window, tmp_path, monkeypatch, boxes):  # noqa: F811
    _three_facilities(window)
    window.refresh()
    monkeypatch.setattr(data_commands.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    choice = Choice("en")
    window.save_chosen_report("facility", choice)
    made = sorted(tmp_path.glob("*_en.pdf"))
    assert len(made) == 3 and all(p.read_bytes().startswith(b"%PDF") for p in made) and len(boxes) == 1
    entry = window.db.audit(1)[0]
    assert entry["action"] == "report_pdf" and entry["target"] == tmp_path.name
    assert json.loads(entry["details"])["facilities"] == 3 and "facility" not in json.loads(entry["details"])

    monkeypatch.setattr(data_commands.QMessageBox, "question", lambda *a: boxes.append(a[2]) or NO)
    count = len(window.db.audit(100))
    window.save_chosen_report("facility", choice)  # the files are there: nothing is replaced without a yes
    assert i18n.counted(3, "file") in boxes[-1] and len(window.db.audit(100)) == count
    monkeypatch.setattr(data_commands, "MANY", 2)
    monkeypatch.setattr(data_commands.QFileDialog, "getExistingDirectory", lambda *a: pytest.fail("asked for a folder"))
    window.save_chosen_report("facility", choice)
    assert boxes[-1] == i18n.tr("each_many", n=i18n.counted(3, "file"))


@pytest.mark.parametrize("error, word", [(data_commands.Cancelled(), "each_stopped"), (OSError(28, "full"), "each_stopped")])
def test_what_was_written_before_a_stop_is_logged(window, tmp_path, monkeypatch, boxes, error, word):  # noqa: F811
    _three_facilities(window)
    window.refresh()
    monkeypatch.setattr(data_commands.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    save = facility_report.save_one

    def stops(path, files, i, step=None):
        if i == 1:
            raise error
        save(path, files, i, step)

    monkeypatch.setattr(facility_report, "save_one", stops)
    window.save_chosen_report("facility", Choice("en"))
    assert len(list(tmp_path.glob("*.pdf"))) == 1 and i18n.counted(1, "file") in boxes[-1]
    assert json.loads(window.db.audit(1)[0]["details"])["facilities"] == 1


def test_one_facility_is_saved_and_printed_by_name(window, plant, tmp_path, monkeypatch, boxes, qtbot):  # noqa: F811
    from radriskmap.gui import paper
    names = []
    out = tmp_path / "one.pdf"
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: names.append(a[2]) or (str(out), ""))
    monkeypatch.setattr(paper, "preview", lambda *a, **kw: names.append(a[2]) or "Office printer")
    window.show_report()
    page = window.pages["report"]
    page.kinds.setCurrentIndex(KINDS_ON_PAGE.index("facility"))
    assert not page.b_print.isEnabled() and page.b_save.isEnabled()  # three facilities: a PDF for each
    page.part.set_selection(Selection(facilities=frozenset({plant.id})))
    page._changed()
    assert page.b_print.isEnabled() and all(box.isVisible() for box in page.boxes.values())
    page.b_save.click()
    page.b_print.click()
    assert out.read_bytes().startswith(b"%PDF") and plant.name in names[0] and plant.name in names[1]
    for entry in window.db.audit(2):
        assert json.loads(entry["details"])["facility"] == plant.name
        assert plant.name in audit_text.details_text(entry["action"], entry["target"], entry["details"])
    page.part.set_selection(Selection(cities=frozenset({"Tripoli"}), facilities=frozenset({plant.id + 1})))
    page._changed()
    assert not page.b_save.isEnabled() and not page.b_print.isEnabled()
    page.kinds.setCurrentIndex(0)
    assert page.b_save.isEnabled() and page.b_print.isEnabled()
