import json
import sqlite3
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.review import default_quarter, next_quarter, previous_quarter, quarter_bounds, quarter_of
from radriskmap.db import Database
from radriskmap.migrations import MIGRATIONS


def test_quarters():
    assert quarter_bounds(2026, 1) == (date(2026, 1, 1), date(2026, 3, 31))
    assert quarter_bounds(2026, 4) == (date(2026, 10, 1), date(2026, 12, 31))
    assert quarter_of(date(2026, 11, 11)) == (2026, 4)
    assert previous_quarter(2026, 1) == (2025, 4) and next_quarter(2026, 4) == (2027, 1)
    assert default_quarter(date(2026, 11, 11)) == (2026, 3)  # the quarter just ended
    assert default_quarter(date(2026, 12, 15)) == (2026, 4)  # meeting in the quarter's last month
    with pytest.raises(ValueError):
        quarter_bounds(2026, 5)


def test_feedback_is_kept_answered_and_audited():
    db = Database(user="analyst1")
    fid = db.add_feedback("suggestion", "plan", "high", "  Add a filter by type  ", "RadRiskMap test")
    with pytest.raises(ValueError):
        db.add_feedback("praise", "plan", "normal", "x")
    with pytest.raises(ValueError):
        db.add_feedback("problem", "map", "normal", "   ")
    db.user = "admin"
    db.add_feedback("problem", "map", "normal", "Admin's own note")
    assert [f["id"] for f in db.feedback(user="analyst1")] == [fid]
    assert len(db.feedback()) == 2
    db.respond_feedback(fid, "done", "Added in the next version")
    f = db.feedback(user="analyst1")[0]
    assert (f["text"], f["status"], f["response"], f["responded_by"]) == (
        "Add a filter by type", "done", "Added in the next version", "admin")
    with pytest.raises(ValueError):
        db.respond_feedback(fid, "closed", "")
    with pytest.raises(ValueError):
        db.respond_feedback(999, "done", "")
    actions = [a["action"] for a in db.audit()]
    assert actions.count("feedback_add") == 2 and "feedback_status" in actions
    assert db.verify_audit() is None


def test_review_saved_once_per_quarter_and_period_counts():
    db = Database(user="admin")
    fac = db.save(Facility("Fictional", 32, 20, sources=[Source("Cs-137", 1, ref_date=date(2020, 1, 1))]))
    db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": "2026-08-01"},
                       [{"description": "Fix the lock", "due": "2026-09-01", "status": "done"}])
    db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": "2026-05-01"})
    c = db.period_counts("2026-07-01", "2026-09-30")
    assert c["inspections"] == 1 and c["inspected_facilities"] == 1 and c["actions_new"] == 1
    today = date.today().isoformat()
    now = db.period_counts(today, today)
    assert now["fac_created"] == 1 and now["src_added"] == 1 and now["actions_done"] == 1
    rec = {"year": 2026, "quarter": 3, "period_start": "2026-07-01", "period_end": "2026-09-30",
           "snapshot": json.dumps({"counts": c}), "decisions": "Inspect A"}
    rid = db.save_review(rec)
    assert db.save_review({**rec, "decisions": "Inspect A and B"}) == rid
    saved = db.review(2026, 3)
    assert saved["decisions"] == "Inspect A and B" and json.loads(saved["snapshot"])["counts"] == c
    assert len(db.reviews()) == 1 and db.review(2026, 2) is None
    with pytest.raises(ValueError):
        db.save_review({**rec, "quarter": 0})
    assert [a["details"] for a in db.audit() if a["action"] == "quarterly_review"] == ["updated", "created"]


def test_version_4_file_gains_feedback_and_reviews():
    con = sqlite3.connect(":memory:")
    Database(con=con)
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS) >= 5
    con.execute("DROP TABLE feedback")
    con.execute("DROP TABLE reviews")
    con.execute("PRAGMA user_version=4")
    db = Database(con=con, user="u")
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert db.feedback() == [] and db.reviews() == []
