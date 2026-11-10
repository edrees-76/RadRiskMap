"""Lost / stolen sources: the incident register in the database (fictional data only)."""
import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime

import pytest

from radriskmap.core.model import Facility, Source, held
from radriskmap.core.risk import assess, explain
from radriskmap.core.validate import validate_facility
from radriskmap.db import Database
from radriskmap.migrations import MIGRATIONS


def _setup():
    db = Database(user="tester")
    fac = db.save(Facility("Fictional clinic", 32.1, 20.1, sources=[
        Source("Co-60", 300, ref_date=date(2020, 1, 1), serial="FX-1", mobile=True),
        Source("Cs-137", 0.01, ref_date=date(2020, 1, 1), serial="FX-2")]))
    return db, fac


def _report(db, fac, kind="stolen", **kw):
    return db.report_incident(fac, fac.sources[0], kind, datetime(2026, 11, 10, 9, 30), 32.2, 20.2,
                              circumstances="Fictional break-in", reported_to="Fictional police", **kw)


def test_report_takes_the_source_out_and_starts_an_incident():
    db, fac = _setup()
    before = assess(fac)
    iid = _report(db, fac)
    f = db.facilities()[0]
    assert [s.status for s in f.sources] == ["stolen", "in_use"] and f.incidents
    assert held(f.sources) == [f.sources[1]]
    after = assess(f)
    assert after.aggregate_ad < before.aggregate_ad and after.category == 4
    # the stolen source was the mobile one: its point goes, the incident point comes
    assert after.likelihood == assess(replace(f, incidents=False)).likelihood + 1 == before.likelihood
    assert explain(f).ad == after.aggregate_ad
    inc = db.incidents(open_only=True)
    assert len(inc) == 1 and inc[0]["id"] == iid and inc[0]["state"] == "open"
    assert inc[0]["discovered"] == "2026-11-10T09:30" and inc[0]["serial"] == "FX-1"
    ev = db.source_events(serial="FX-1")[0]
    assert (ev["event"], ev["old"], ev["new"], ev["lat"]) == ("status", "in_use", "stolen", 32.2)
    entry = db.audit(1)[0]
    assert entry["action"] == "incident_report" and json.loads(entry["details"])["incident"] == iid
    with pytest.raises(ValueError):  # already missing
        _report(db, f)


def test_incident_flag_is_optional_and_kind_is_checked():
    db, fac = _setup()
    _report(db, fac, kind="lost", mark_incidents=False)
    assert not db.facilities()[0].incidents
    with pytest.raises(ValueError):
        db.report_incident(fac, fac.sources[1], "in_use", datetime.now(), 32, 20)


def test_found_source_returns_to_its_facility():
    db, fac = _setup()
    iid = _report(db, fac)
    with pytest.raises(ValueError):  # a note is required
        db.close_incident(iid, "found", "  ")
    db.close_incident(iid, "found", "Recovered by the fictional police", found_lat=32.3, found_lon=20.3,
                      status_after="stored")
    f = db.facilities()[0]
    assert f.sources[0].status == "stored" and not db.incidents(open_only=True)
    inc = db.incident(iid)
    assert inc["state"] == "found" and inc["closed_by"] == "tester" and inc["found_lat"] == 32.3
    assert db.source_events(serial="FX-1")[0]["new"] == "stored"
    assert db.audit(1)[0]["action"] == "incident_close"
    with pytest.raises(ValueError):  # closed once only
        db.close_incident(iid, "found", "again")


def test_written_off_source_stays_missing():
    db, fac = _setup()
    iid = _report(db, fac, kind="lost")
    db.close_incident(iid, "written_off", "Search ended (fictional)")
    f = db.facilities()[0]
    assert f.sources[0].status == "lost" and db.incident(iid)["state"] == "written_off"
    assert not db.incidents(open_only=True) and len(db.incidents()) == 1


def test_missing_statuses_are_valid_register_values():
    validate_facility(Facility("F", 32, 20, sources=[Source("Co-60", 1, status="stolen")]))


def test_schema_version_upgrades_and_adds_incidents():
    db = Database()
    assert db.con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS) >= 3
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA user_version=2")  # a version-2 file gains the incidents table
    Database(con=con)
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert con.execute("SELECT count(*) FROM incidents").fetchone()[0] == 0


def test_elapsed_time_text():
    from radriskmap.gui import i18n
    from radriskmap.gui.incident_dialogs import ago
    before = i18n.language()
    i18n.set_language("en")
    try:
        now = datetime(2026, 11, 10, 12, 0)
        assert ago("2026-11-10T11:15", now) == "45 min"
        assert ago("2026-11-10T09:00", now) == "3 h"
        assert ago("2026-11-07T12:00", now) == "3 days"
    finally:
        i18n.set_language(before)
