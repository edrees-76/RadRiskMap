from datetime import date

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database

D = date(2024, 1, 1)


def test_source_history_events(tmp_path):
    db = Database(tmp_path / "h.db", user="sara")
    a = db.save(Facility("A", 32.0, 13.0, sources=[Source("Ir-192", 2, "TBq", D, serial="IR-1", mobile=True),
                                                   Source("Cs-137", 1, "TBq", D)]))
    b = db.save(Facility("B", 30.4, 19.6))
    # status and activity changes
    a.sources[0].status = "stored"
    a.sources[1].activity = 0.9
    db.save(a)
    ev = [r["event"] for r in db.source_events(a.id)]
    assert ev[:2] == ["activity", "status"]
    assert ev.count("added") == 2 and "removed" not in ev
    # move IR-1 from A to B (removed from A, added to B with the same serial)
    moved = a.sources.pop(0)
    db.save(a)
    b.sources.append(moved)
    db.save(b)
    last = db.source_events(serial="IR-1")[0]
    assert last["event"] == "moved" and last["old"] == "A" and last["new"] == "B"
    # field location of the mobile source
    db.add_location(moved, b, 30.42, 19.61, "well X-7")
    [loc] = db.last_locations()
    assert loc["lat"] == 30.42 and loc["note"] == "well X-7"
    # deleting a facility records its sources as removed
    db.delete(b.id)
    assert db.source_events(serial="IR-1")[0]["event"] == "removed"


def test_unchanged_save_adds_no_events(tmp_path):
    db = Database(tmp_path / "h.db")
    f = db.save(Facility("A", 32.0, 13.0, sources=[Source("Co-60", 5, "TBq", D)]))
    n = len(db.source_events())
    db.save(f)
    assert len(db.source_events()) == n


def test_serialless_sources_keep_distinct_ids_across_edits(tmp_path):
    db = Database(tmp_path / "h.db")
    f = db.save(Facility("A", 32, 13, sources=[Source("Co-60", 1, ref_date=D),
                                               Source("Co-60", 1, ref_date=D)]))
    ids = [s.id for s in f.sources]
    assert len(set(ids)) == 2
    [f] = db.facilities()
    f.sources[0].activity = 2
    f.sources[0].ref_date = date(2023, 1, 1)
    f.sources[1].status = "stored"
    db.save(f)
    assert [s.id for s in db.facilities()[0].sources] == ids
    assert [r["event"] for r in db.source_events()][:2] == ["status", "activity"]
    f.sources.pop(0)
    db.save(f)
    assert db.source_events()[0]["event"] == "removed"
    assert db.facilities()[0].sources[0].id == ids[1]


def test_inspections(tmp_path):
    db = Database(tmp_path / "i.db", user="omar")
    f = db.save(Facility("A", 32.0, 13.0))
    i1 = db.save_inspection({"facility_id": f.id, "facility": "A", "date": "2025-03-01", "inspector": "x",
                             "security_found": "partial", "actions": "fix fence", "due": "2025-06-01"})
    db.save_inspection({"facility_id": f.id, "facility": "A", "date": "2026-02-01", "security_found": "adequate",
                        "closed": True})
    assert [r["date"] for r in db.inspections(f.id)] == ["2026-02-01", "2025-03-01"]
    assert db.last_inspection_dates() == {f.id: "2026-02-01"}
    db.save_inspection({"id": i1, "facility_id": f.id, "facility": "A", "date": "2025-03-01", "closed": True})
    assert all(r["closed"] for r in db.inspections(f.id))
    db.delete_inspection(i1, "A")
    assert len(db.inspections()) == 1
