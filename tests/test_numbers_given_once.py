"""A new facility or source never takes over the number, and so the records, of a deleted one."""
from datetime import datetime

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database


def facility(name, *serials):
    return Facility(name, 32.8, 13.1, sources=[Source("Cs-137", 1.0, serial=n) for n in serials])


@pytest.fixture
def path(tmp_path):
    return tmp_path / "numbers.db"


@pytest.mark.parametrize("reopened", [False, True])
def test_a_new_facility_has_no_records_of_the_deleted_one(path, reopened):
    db = Database(path)
    old = db.save(facility("Old", "X1"))
    db.save_inspection({"facility_id": old.id, "facility": "Old", "date": "2026-10-01", "inspector": "i",
                        "findings": "bad"}, [{"description": "fix the door", "due": "2026-11-01"}])
    db.delete(old.id)
    if reopened:
        db.close()
        db = Database(path)
    new = db.save(facility("New", "Y9"))
    assert new.id != old.id
    assert db.inspections(new.id) == [] and db.actions(new.id) == []
    assert new.id not in db.last_inspection_dates()
    assert [e["facility"] for e in db.source_events(new.id)] == ["New"]
    assert [i["facility"] for i in db.inspections(old.id)] == ["Old"]  # the old visit stays on record


def test_a_deleted_facility_without_any_record_keeps_its_number(path):
    """The figures of a month and the audit log know a facility by its number too."""
    db = Database(path)
    old = db.save(Facility("Empty", 32.8, 13.1))
    db.delete(old.id)
    db.close()
    assert Database(path).save(Facility("Next", 32.8, 13.1)).id == old.id + 1


def test_an_import_numbers_its_facilities_in_order(path):
    db = Database(path)
    old = db.save(facility("Old"))
    db.delete(old.id)
    new = [facility("A", "1a"), facility("B", "2b"), facility("C")]
    db.save_many(new, "import_excel")
    assert [f.id for f in new] == [old.id + 1, old.id + 2, old.id + 3]
    assert {f.name: [s.facility_id for s in f.sources] for f in db.facilities()} == {
        "A": [new[0].id], "B": [new[1].id], "C": []}


def test_closing_an_incident_never_changes_another_source(path):
    """The lost source was removed from the register; the next one is lost too, in its own incident."""
    db = Database(path)
    fac = db.save(facility("A", "X1"))
    first = db.report_incident(fac, fac.sources[0], "lost", datetime(2026, 10, 2), 32.8, 13.1)
    fac = db.facilities()[0]
    for sources in ([], [Source("Co-60", 1.0, serial="Y9")]):
        fac.sources = sources
        db.save(fac)
    db.report_incident(fac, fac.sources[0], "lost", datetime(2026, 10, 3), 32.8, 13.1)
    db.close_incident(first, "found", "behind the store")
    [kept] = db.facilities()[0].sources
    assert (kept.serial, kept.status) == ("Y9", "lost")


def test_every_write_takes_part_in_a_larger_one(path):
    """A setting saved inside a larger change is undone with it."""
    db = Database(path)
    with pytest.raises(RuntimeError):
        with db._transaction():
            db.set_setting("k", "v")
            raise RuntimeError
    assert db.get_setting("k") is None
