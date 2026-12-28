"""Both registers kept side by side: what is entered here goes to RAIS+, what is entered there comes back, and
in the end neither has anything that the other lacks.  RAIS+ is played by :mod:`fake_rais`."""
from datetime import date, datetime, timedelta

import pytest
from fake_rais import FakeRais

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database
from radriskmap.gui.i18n import set_language
from radriskmap.rais import writer
from radriskmap.rais.compare import compare, pending
from radriskmap.rais.reader import read

TODAY = date(2026, 12, 28)
LATER = datetime.now() + timedelta(days=1)  # after the day on which the sources were entered here


@pytest.fixture(autouse=True)
def english():
    set_language("en")


@pytest.fixture
def db():
    d = Database(":memory:")
    d.save(Facility("Hospital A", 32.88, 13.19, "medical", "Dr Ali", "Tripoli", sources=[
        Source("Co-60", 222, "TBq", date(2021, 3, 1), serial="CO-77"),
        Source("Cs-137", 3.7, "GBq", date(2016, 6, 10), serial="CS-1", status="stored")]))
    d.save(Facility("Well Base B", 30.41, 19.57, "oil_gas", city="Brega", sources=[
        Source("Am-241/Be", 740, "GBq", date(2012, 3, 15), serial="AB-1", status="disused"),
        Source("Cs-137", 7.4e-7, "TBq", date(2020, 1, 31)),
        Source("Kr-87", 1, "GBq", date(2026, 12, 1), serial="KR-1")]))
    return d


@pytest.fixture
def there(tmp_path):
    return FakeRais(tmp_path)


def at(db, name):
    [f] = [f for f in db.facilities() if f.name == name]
    return f


def names(pairs):
    return [(f.name, s.nuclide) for f, s in pairs]


def todo(db):
    return pending(db.facilities(), db.rais_records(), TODAY, db.found_sources())


def bring(db, files, day_first=None):
    """Import files of RAIS+ with what is ticked before the user looks at it; what the comparison found."""
    plan = compare(read(files, day_first), db.facilities(), db.rais_records(), today=TODAY,
                   found_again=db.found_sources())
    done = plan.outcome([f.key for f in plan.facilities if f.wanted], [s.key for s in plan.sources if s.wanted],
                        [c.key for c in plan.changes if c.wanted])
    db.save_many(done.facilities, "import_rais", records=plan.records(TODAY))
    return plan


def nothing_to_do(plan):
    return not any((plan.facilities, plan.sources, plan.changes, plan.newer_here, plan.lost, plan.missing,
                    plan.elsewhere, plan.problems))


def send(db, there, tmp_path):
    """The two files of the page «RAIS+», each imported in RAIS+, as its texts tell the user to do."""
    p = todo(db)
    numbered = writer.number(db.facilities(), {f.id for f in p.facilities}, set())
    db.save_many(numbered, "rais_numbers")
    path = tmp_path / "RAIS_Facility.xlsx"
    writer.write_facilities(path, todo(db).facilities, writer.ids_of(db.rais_records()))
    assert there.take("Facility", path) == len(p.facilities) and not there.failed
    plan = bring(db, [there.facilities()])
    assert not plan.links and not plan.changes and not plan.problems

    p = todo(db)
    assert not p.facilities and not p.waiting
    db.save_many(writer.number(db.facilities(), set(), {s.id for _, s in p.sources}), "rais_numbers")
    path = tmp_path / "RAIS_SealedSource.xlsx"
    writer.write_sources(path, todo(db).sources, db.rais_records(), db.last_status_dates(), TODAY)
    assert there.take("SealedSource", path) == len(p.sources) and not there.failed


def test_a_register_entered_here_goes_to_rais_and_is_recognised_when_it_comes_back(db, there, tmp_path):
    p = todo(db)
    assert [f.name for f in p.facilities] == ["Hospital A", "Well Base B"]
    assert not p.sources and len(p.waiting) == 4 and names(p.unknown) == [("Well Base B", "Kr-87")]
    send(db, there, tmp_path)

    assert [(r["RAN"], r["Name"], r["FacilityStatus"], r.get("LegalPerson"), r.get("Practices"), r["Address"])
            for r in there.records["Facility"]] == [
        ("RRM-FAC/0001", "Hospital A", "In Operation", "Dr Ali", None, "Tripoli"),
        ("RRM-FAC/0002", "Well Base B", "In Operation", None, "Well Logging", "Brega")]
    assert [(r["RAN"], r["Nuclide"], f"{r['Activity'][0]} {r['Activity'][1]}", r["ActivityDate"].date().isoformat(),
             r.get("SerialNumber")) for r in there.records["SealedSource"]] == [
        ("RRM-SS/0001", "Co-60", "222 TBq", "2021-03-01", "CO-77"),
        ("RRM-SS/0002", "Cs-137", "3700 MBq", "2016-06-10", "CS-1"),
        ("RRM-SS/0003", "Am-241", "740 GBq", "2012-03-15", "AB-1"),
        ("RRM-SS/0004", "Cs-137", "740 kBq", "2020-01-31", None)]
    assert [(r["SealedSource"], r["Facility"], r["SourceStatus"], r.get("Comments"))
            for r in there.records["History"]] == [
        ("RRM-SS/0001", "Hospital A", "In Use", None),
        ("RRM-SS/0002", "Hospital A", "In Storage", None),
        ("RRM-SS/0003", "Well Base B", "In Storage", "Disused - Am-241/Be (RadRiskMap)"),
        ("RRM-SS/0004", "Well Base B", "In Use", None)]

    before = db.facilities()
    plan = bring(db, there.export())
    assert nothing_to_do(plan) and plan.same == 4 and not plan.links
    assert db.facilities() == before
    p = todo(db)
    assert not any((p.facilities, p.sources, p.waiting, p.corrections, p.unread)) and len(p.unknown) == 1


@pytest.mark.parametrize("day_first", [True, False])
def test_both_date_settings_of_rais_give_the_same_days(db, tmp_path, day_first):
    there = FakeRais(tmp_path, day_first)
    send(db, there, tmp_path)
    assert nothing_to_do(bring(db, there.export()))


def test_a_change_made_here_waits_until_it_is_entered_there(db, there, tmp_path):
    send(db, there, tmp_path)
    bring(db, there.export())
    hospital = at(db, "Hospital A")
    hospital.sources[0].status = "stored"
    hospital.sources[1].serial = "CS-1A"
    hospital.operator = "Dr Salem"
    db.save(hospital)
    assert [(c.what, c.rais.no, c.side) for c in todo(db).corrections] == [
        ("operator", "RRM-FAC/0001", "here"), ("status", "RRM-SS/0001", "here"), ("serial", "RRM-SS/0002", "here")]

    plan = bring(db, there.export())  # nothing was entered there: the values here stay
    assert not plan.changes and [c.what for c in plan.newer_here] == ["operator", "status", "serial"]
    assert at(db, "Hospital A").sources[0].status == "stored" and len(todo(db).corrections) == 3

    home = there.find("Facility", "RRM-FAC/0001")
    home["LegalPerson"] = "Dr Salem"
    there.set_state(there.find("SealedSource", "RRM-SS/0001"), home, "In Storage", LATER)
    there.find("SealedSource", "RRM-SS/0002")["SerialNumber"] = "CS-1A"
    assert nothing_to_do(bring(db, there.export())) and not todo(db).corrections


def test_what_is_entered_or_changed_there_comes_here(db, there, tmp_path):
    send(db, there, tmp_path)
    bring(db, there.export())
    lab = there.add_facility("Food Lab", District="Tripoli", Practices="Research & Teaching")
    there.add_source(lab, Nuclide="Cs-137", Activity=(37, "MBq"), ActivityDate=datetime(2022, 2, 25), SerialNumber="F-1")
    there.set_state(there.find("SealedSource", "RRM-SS/0002"), lab, "In Use", LATER)
    there.find("SealedSource", "RRM-SS/0004")["SerialNumber"] = "NEW-4"

    plan = bring(db, there.export())
    assert [f.facility.name for f in plan.facilities] == ["Food Lab"]
    assert [(c.what, c.side) for c in plan.changes] == [("status", "there"), ("moved", "there"), ("serial", "there")]
    new = at(db, "Food Lab")
    assert (new.rais_no, new.city, new.type) == ("FAC/0001", "Tripoli", "research")
    assert sorted((s.rais_no, s.serial, s.status) for s in new.sources) == [
        ("RRM-SS/0002", "CS-1", "in_use"), ("SS/0001", "F-1", "in_use")]
    assert [s.rais_no for s in at(db, "Hospital A").sources] == ["RRM-SS/0001"]
    assert [s.serial for s in at(db, "Well Base B").sources if s.rais_no == "RRM-SS/0004"] == ["NEW-4"]
    assert nothing_to_do(bring(db, there.export())) and not todo(db).corrections
    last = db.source_events(serial="CS-1")[0]  # not "added", as if another source had come
    assert (last["event"], last["old"], last["new"]) == ("moved", "Hospital A", "Food Lab")


def test_a_source_sent_twice_is_refused_by_rais_and_does_no_harm(db, there, tmp_path):
    send(db, there, tmp_path)
    path = tmp_path / "RAIS_SealedSource.xlsx"
    assert there.take("SealedSource", path) == 0 and len(there.failed) == 8  # four sources, and their states
    assert len(there.records["SealedSource"]) == 4


def test_the_registers_grow_on_both_sides_without_a_number_used_twice(db, there, tmp_path):
    send(db, there, tmp_path)
    bring(db, there.export())
    there.add_facility("Entered there", District="Brega")
    plan = bring(db, there.export())
    [new] = plan.facilities
    assert not new.wanted and ("no_sources", "") in new.remarks  # an empty one is offered, not ticked
    db.save(Facility("Entered here", 32.1, 20.1, "research", city="Benghazi", sources=[
        Source("Co-60", 5, "MBq", date(2025, 4, 4), serial="E-1")]))
    send(db, there, tmp_path)
    numbers = [r["RAN"] for r in there.records["Facility"]]
    assert numbers == ["RRM-FAC/0001", "RRM-FAC/0002", "FAC/0001", "RRM-FAC/0003"]
    bring(db, there.export())
    assert not todo(db).sources and {f.name for f in db.facilities()} == {"Hospital A", "Well Base B", "Entered here"}
