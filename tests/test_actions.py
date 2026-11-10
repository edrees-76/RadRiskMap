"""Corrective actions from inspections (fictional data only)."""
import json
import sqlite3
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database
from radriskmap.gui.actions_dialogs import days_late, is_overdue, summary


def _db():
    db = Database(user="inspector1")
    fac = db.save(Facility("Fictional lab", 32.1, 20.1, sources=[Source("Cs-137", 1)]))
    return db, fac


def _rec(fac, **kw):
    return {"facility_id": fac.id, "facility": fac.name, "date": "2026-10-01", **kw}


def test_actions_are_saved_with_their_inspection_and_stamped():
    db, fac = _db()
    iid = db.save_inspection(_rec(fac), [
        {"description": "Fit a second lock", "responsible": "Fictional RPO", "due": "2026-12-01"},
        {"description": "Train guards", "due": "2026-11-01", "status": "done"},
        {"description": "   "},  # empty rows are ignored
    ])
    rows = db.actions(inspection_id=iid)
    assert [r["description"] for r in rows] == ["Train guards", "Fit a second lock"]  # by due date
    assert rows[0]["done_date"] == date.today().isoformat() and rows[1]["status"] == "open"
    assert rows[0]["inspection_date"] == "2026-10-01"
    # edit: verify the done one, drop the other
    db.save_inspection(_rec(fac, id=iid), [{**dict(rows[0]), "status": "verified"}])
    rows = db.actions(inspection_id=iid)
    assert len(rows) == 1 and rows[0]["verified_by"] == "inspector1"
    assert rows[0]["done_date"] == date.today().isoformat()
    with pytest.raises(ValueError):
        db.save_inspection(_rec(fac, id=iid), [{"description": "x", "status": "maybe"}])


def test_quick_status_change_is_audited_and_going_back_clears_stamps():
    db, fac = _db()
    iid = db.save_inspection(_rec(fac), [{"description": "Repair alarm", "due": "2026-01-01"}])
    aid = db.actions(inspection_id=iid)[0]["id"]
    db.set_action_status(aid, "verified", note="Seen working (fictional)")
    a = db.actions()[0]
    assert (a["status"], a["verified_by"], a["note"]) == ("verified", "inspector1", "Seen working (fictional)")
    entry = db.audit(1)[0]
    assert entry["action"] == "action_status" and json.loads(entry["details"])["to"] == "verified"
    db.set_action_status(aid, "open")
    a = db.actions()[0]
    assert a["done_date"] == a["verified_date"] == a["verified_by"] == ""


def test_deleting_an_inspection_deletes_its_actions():
    db, fac = _db()
    iid = db.save_inspection(_rec(fac), [{"description": "A"}])
    db.delete_inspection(iid, fac.name)
    assert db.actions() == []


def test_old_single_action_text_becomes_one_action():
    con = sqlite3.connect(":memory:")
    db = Database(con=con, user="u")
    fac = db.save(Facility("Fictional", 32, 20))
    db.save_inspection(_rec(fac, actions="Old action text", due="2026-01-15", closed=True))
    db.save_inspection(_rec(fac, date="2026-02-01", actions="Still open", due="2026-03-01"))
    db.save_inspection(_rec(fac, date="2026-03-01"))  # nothing to migrate
    con.execute("PRAGMA user_version=3")
    Database(con=con)
    rows = {r["description"]: r for r in db.actions()}
    assert rows["Old action text"]["status"] == "done" and rows["Old action text"]["due"] == "2026-01-15"
    assert rows["Still open"]["status"] == "open" and len(rows) == 2
    assert all(i["actions"] == "" for i in db.inspections())


def test_overdue_and_summaries():
    today = date(2026, 11, 10)
    late = {"status": "in_progress", "due": "2026-11-01"}
    assert is_overdue(late, today) and days_late(late, today) == 9
    assert not is_overdue({"status": "done", "due": "2026-01-01"}, today)
    assert not is_overdue({"status": "open", "due": ""}, today)
    from radriskmap.gui import i18n
    before = i18n.language()
    i18n.set_language("en")
    try:
        assert summary([late, {"status": "open", "due": "2027-01-01"}], today) == "2 (2 open, 1 overdue)"
        assert summary([{"status": "done", "due": ""}], today) == "1 awaiting verification"
        assert summary([{"status": "verified", "due": ""}], today) == "all verified"
        assert summary([], today) == "—"
    finally:
        i18n.set_language(before)
