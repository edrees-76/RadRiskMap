"""What RAIS+ says against the register: who changed what, what is offered, and what has to be entered there."""
from dataclasses import replace
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.db import RaisRecord
from radriskmap.gui.i18n import set_language
from radriskmap.rais.compare import area_of, compare, pending, readable, serial_key
from radriskmap.rais.reader import RaisData, RaisFacility, RaisSource

TODAY = date(2026, 12, 28)
DAY = date(2021, 3, 1)


@pytest.fixture(autouse=True)
def english():
    set_language("en")


def fac(n=1, name="City Hospital", **kw):
    return RaisFacility(f"FAC/{n:04d}", name, f"rid-f{n}", **{"status": "In Operation", "district": "Tripoli", **kw})


def src(n=1, home=1, **kw):
    values = {"nuclide": "Co-60", "activity": 220.0, "unit": "TBq", "day": DAY, "serial": f"TH-{n}", "status": "In Use",
              "since": DAY, "facility": "City Hospital", "facility_no": f"FAC/{home:04d}", "seen_in": f"s.xlsx: {n + 1}"}
    return RaisSource(f"SS/{n:04d}", f"rid-s{n}", **{**values, **kw})


def told(facilities=(), sources=(), full=True, lists=None):
    data = RaisData(all_sources=full, lists=lists or {})
    data.facilities = {f.key: f for f in facilities}
    data.sources = {s.key: s for s in sources}
    return data


def ours(name="City Hospital", *sources, **kw):
    return Facility(name, 32.88, 13.19, **{"city": "Tripoli", "id": 1, **kw}, sources=list(sources))


def held(n=1, **kw):
    return Source(**{"nuclide": "Co-60", "activity": 220, "unit": "TBq", "ref_date": DAY, "serial": f"TH-{n}", "id": n, **kw})


def joined(n=1, **kw):
    return held(n, rais_no=f"SS/{n:04d}", **kw)


def kept(*records):
    """What RAIS+ said the last time."""
    out = {}
    for r in records:
        kind = "facility" if isinstance(r, RaisFacility) else "source"
        out[kind, r.no] = RaisRecord(kind, r.no, r.rid, r.data(), "2026-01-01")
    return out


def look(data, register=(), seen=None, **kw):
    return compare(data, register, seen or {}, today=TODAY, **kw)


def found(changes):
    return [(c.what, c.side, c.wanted) for c in changes]


def everything(plan, changes=None):
    """The outcome with everything ticked."""
    return plan.outcome([f.key for f in plan.facilities], [s.key for s in plan.sources],
                        [c.key for c in plan.changes] if changes is None else changes)


# ------------------------------------------------------------------ the first import
def test_a_new_facility_gets_its_place_type_and_a_note_on_what_was_assumed():
    plan = look(told([fac(practices=["Radiotherapy"], person="Dr A")], [src()]))
    [new] = plan.facilities
    f = new.facility
    assert (new.how, new.wanted, f.type, f.city, f.operator, f.rais_no) == (
        "town", True, "medical", "Tripoli", "Dr A", "FAC/0001")
    assert "approximate" in f.notes.lower() and "FAC/0001: assumed values" in f.notes
    [s] = plan.sources
    assert (s.wanted, s.source.rais_no, s.source.status, s.source.serial, s.remarks) == (
        True, "SS/0001", "in_use", "TH-1", [])
    done = everything(plan)
    assert (done.new_facilities, done.new_sources, done.links, done.changes) == (1, 1, 0, [])
    assert [x.rais_no for x in done.facilities[0].sources] == ["SS/0001"] and f.sources == []  # a copy was filled


@pytest.mark.parametrize("values, how", [
    ({"address": "32.7550, 12.7278", "district": ""}, "address"), ({"district": "Tripoli"}, "town"),
    ({"district": "", "address": "Sebha"}, "town"), ({"district": "Industrial zone"}, ""),
    ({"district": "", "address": "12.5, 48.2"}, "")])  # not in Libya
def test_where_the_place_of_a_facility_comes_from(values, how):
    [new] = look(told([fac(**values)], [src()])).facilities
    assert (new.how, new.wanted) == (how, bool(how))


def test_a_facility_without_a_place_waits_for_a_town_and_takes_no_source_with_it():
    data = told([fac(district="Industrial zone")], [src()])
    plan = look(data)
    assert everything(plan).facilities == []
    for key in ("fac/0001", area_of(fac(district="Industrial zone"))):  # for the facility, or for its district
        plan = look(data, places={key: (31.2, 16.58)})
        assert plan.facilities[0].how == "chosen" and plan.facilities[0].facility.city == "Sirte"
        assert everything(plan).new_sources == 1


def test_known_facilities_and_sources_are_recognised():
    register = [ours("CITY  hospital", held(1), held(2, serial="th 2"), held(3, serial=""))]
    plan = look(told([fac()], [src(1), src(2, serial="TH/2"), src(3, serial="", activity=218.5)]), register)
    assert not plan.facilities and not plan.sources and not plan.changes and plan.same == 3
    assert [(link.by, link.rais.no) for link in plan.links] == [
        ("name", "FAC/0001"), ("serial", "SS/0001"), ("serial", "SS/0002"), ("amount", "SS/0003")]
    [f] = everything(plan).facilities
    assert f.rais_no == "FAC/0001" and [s.rais_no for s in f.sources] == ["SS/0001", "SS/0002", "SS/0003"]
    assert register[0].rais_no == "" and register[0].sources[0].rais_no == ""  # nothing is changed before the save


def test_an_activity_of_another_day_is_the_same_source():
    later = src(1, activity=101.0, day=TODAY, current=True, serial="")
    plan = look(told([fac()], [later]), [ours("City Hospital", held(1, serial=""))])
    assert [link.by for link in plan.links] == ["name", "amount"] and not plan.changes


def test_a_name_that_is_almost_the_same_is_asked_about():
    plan = look(told([fac(name="City Hospitl")], [src()]), [ours()])
    [new] = plan.facilities
    assert not new.wanted and new.remarks == [("similar", "City Hospital")]
    plan = look(told([fac(name="City Hospitl")], [src()]), [ours("City Hospital", held())], links={"fac/0001": 1})
    assert not plan.facilities and [(link.by, link.rais.no) for link in plan.links] == [
        ("hand", "FAC/0001"), ("serial", "SS/0001")]


def test_one_serial_number_at_two_facilities_is_nobody():
    register = [ours("A", held(1, serial="77-1"), id=1), ours("B", held(2, serial="77-1"), id=2)]
    plan = look(told([fac()], [src(1, serial="77-1")]), register)
    assert [s.key for s in plan.sources] == ["ss/0001"] and not plan.links
    register = [ours("A", held(1, serial="1"))]  # "1", "2": numbered anew at every facility
    assert look(told([fac()], [src(1, serial="1")]), register).sources


def test_a_mistyped_serial_number_is_pointed_out():
    plan = look(told([fac()], [src(1, serial="TH-7")]), [ours("City Hospital", held(1, serial="TH-1"))])
    [new] = plan.sources
    assert not new.wanted and new.remarks == [("like", "TH-1")]


def test_what_only_one_register_knows_is_offered_at_the_first_import():
    register = [ours("City Hospital", held(1, serial="", status="stored"), operator="")]
    plan = look(told([fac(person="Dr A")], [src(1)]), register)
    assert found(plan.changes) == [("operator", "first", True), ("status", "first", False), ("serial", "first", True)]
    done = everything(plan)
    [f] = done.facilities
    assert (f.operator, f.sources[0].status, f.sources[0].serial) == ("Dr A", "in_use", "TH-1")
    assert [(c["what"], c["from"], c["to"]) for c in done.changes] == [
        ("operator", "", "Dr A"), ("status", "stored", "in_use"), ("serial", "", "TH-1")]


def test_names_that_differed_when_the_two_were_joined_stay():
    register = [ours("Tripoli Hospital", held(1), operator="Dr B")]
    data = told([fac(person="Dr A")], [src(1)])
    plan = look(data, register, links={"fac/0001": 1})
    assert not plan.changes
    seen = {(r.kind, r.no): r for r in plan.records(TODAY)}
    register = everything(plan).facilities
    assert not look(data, register, seen).changes and not pending(register, seen, TODAY).corrections
    register[0].operator = "Dr C"  # changed here afterwards
    assert [c.what for c in pending(register, seen, TODAY).corrections] == ["operator"]
    changed = look(told([fac(name="City Hospital 2", person="Dr A")], [src(1)]), everything(plan).facilities, seen)
    assert found(changed.changes) == [("name", "there", True)]


# ------------------------------------------------------------------ sources with a question
def test_a_source_reported_lost_is_never_imported_or_changed_unseen():
    plan = look(told([fac()], [src(1, status="Lost / Theft"), src(2, status="Lost / Theft")]),
                [ours("City Hospital", held(1))])
    assert [c.source.id for c in plan.lost] == [1] and not plan.changes
    [new] = plan.sources
    assert not new.wanted and new.remarks == [("lost", "")]
    assert everything(plan, []).facilities[0].sources[0].status == "in_use"


def test_a_source_that_left_its_facility():
    gone = "Returned to Supplier Manufacturer"
    plan = look(told([fac()], [src(1, status=gone), src(2, status=gone)]), [ours("City Hospital", held(1), held(3))])
    assert plan.left == 1 and not plan.sources
    assert found(plan.changes) == [("gone", "first", False)]  # never struck off without a look
    done = everything(plan)
    assert [s.id for s in done.facilities[0].sources] == [3]
    assert [(c["what"], c["to"]) for c in done.changes] == [("gone", gone)]


def test_states_that_say_nothing_are_marked():
    plan = look(told([fac()], [src(1, status="Unknown"), src(2, status=""), src(3, status="Managed as Waste")]))
    assert [(s.source.status, s.remarks) for s in plan.sources] == [
        ("in_use", [("unsure", "Unknown")]), ("in_use", [("unsure", "\u2014")]), ("disused", [])]


def test_several_radionuclides_are_assessed_by_the_most_dangerous_one():
    plan = look(told([fac()], [src(1, nuclide="Cs-137, Co-60")]))
    assert plan.sources[0].source.nuclide == "Co-60"
    assert plan.sources[0].remarks == [("several", "Cs-137, Co-60 \u2192 Co-60")]
    assert "Cs-137, Co-60" in everything(plan).facilities[0].notes  # stays on record


def test_a_calculated_activity_is_marked():
    plan = look(told([fac()], [src(1, activity=101.0, day=TODAY, current=True)]))
    assert plan.sources[0].remarks == [("current", "2026-12-28")]


@pytest.mark.parametrize("values, key", [
    ({"nuclide": "Xx-999"}, "nuclide"), ({"activity": None, "day": None}, "no_activity"), ({"activity": 0.0}, "zero"),
    ({"day": date(2027, 1, 5)}, "future"), ({"status": "Draft"}, "draft"),
    ({"facility": "", "facility_no": ""}, "no_facility")])
def test_sources_that_cannot_be_imported_are_named(values, key):
    plan = look(told([fac()], [src(1, **values), src(2)]))
    assert [(p.where, p.key) for p in plan.problems] == [("s.xlsx: 2", key)]
    assert plan.problems[0].detail.startswith("SS/0001") and [s.key for s in plan.sources] == ["ss/0002"]


def test_an_empty_facility_is_offered_but_not_ticked():
    [new] = look(told([fac()], [src(1, home=2, facility="Elsewhere")])).facilities[:1]
    assert not new.wanted and new.remarks == [("no_sources", "")]
    [alone] = look(told([fac()])).facilities  # the list of facilities alone says nothing about sources
    assert alone.wanted


def test_a_facility_that_is_not_in_operation_is_noted():
    [new] = look(told([fac(status="Suspended")], [src()])).facilities
    assert new.remarks == [("facility_status", "Suspended")] and "Suspended" in new.facility.notes


# ------------------------------------------------------------------ later imports: who changed it
STORED = {"status": "In Storage", "since": date(2026, 11, 1)}


@pytest.mark.parametrize("here, before, now, side", [
    ("in_use", {}, STORED, "there"),        # changed in RAIS+
    ("stored", {}, {}, "here"),             # changed here
    ("disused", {}, {}, "here"),
    ("in_use", STORED, STORED, "here"),
    ("disused", {}, STORED, None),          # RAIS+ has no better word for it
    ("in_use", {}, {"status": "Unknown"}, None),
    ("stored", {"status": "Managed as Waste"}, {}, "both")])
def test_a_status_that_differs(here, before, now, side):
    register = [ours("City Hospital", joined(1, status=here), rais_no="FAC/0001")]
    plan = look(told([fac()], [src(1, **now)]), register, kept(fac(), src(1, **before)))
    shown = plan.newer_here if side == "here" else plan.changes
    assert [(c.what, c.side) for c in shown] == ([("status", side)] if side else [])
    assert len(plan.changes) + len(plan.newer_here) == bool(side)
    if side:
        assert shown[0].wanted is (side == "there")  # only what is certain is ticked


@pytest.mark.parametrize("here, there, side", [
    ({}, {"activity": 111.0}, "there"), ({"activity": 111}, {}, "here"),
    ({"activity": 111}, {"activity": 55.0}, "both"), ({"nuclide": "Cs-137"}, {}, "here"),
    ({}, {"nuclide": "Cs-137"}, "there"), ({"activity": 220_000, "unit": "GBq"}, {}, None),
    ({"activity": 221}, {}, None)])  # rounded
def test_an_amount_that_differs(here, there, side):
    register = [ours("City Hospital", joined(1, **here), rais_no="FAC/0001")]
    plan = look(told([fac()], [src(1, **there)]), register, kept(fac(), src(1)))
    changes = plan.changes + plan.newer_here
    assert [(c.what, c.side) for c in changes] == ([("amount", side)] if side else [])
    if side == "there":
        [f] = everything(plan).facilities
        assert (f.sources[0].nuclide, f.sources[0].activity) == (there.get("nuclide", "Co-60"), there.get("activity", 220))


def test_a_calculated_activity_never_replaces_the_certificate_unseen():
    register = [ours("City Hospital", joined(1), rais_no="FAC/0001")]
    plan = look(told([fac()], [src(1, activity=50.0, day=TODAY, current=True)]), register, kept(fac(), src(1)))
    assert found(plan.changes) == [("amount", "there", False)]


def test_a_source_that_moved():
    register = [ours("City Hospital", joined(1), rais_no="FAC/0001"),
                Facility("Second Hospital", 32.1, 20.1, id=2, rais_no="FAC/0002", sources=[held(5, serial="Z-5")])]
    seen = kept(fac(), fac(2, "Second Hospital"), src(1))
    data = told([fac(), fac(2, "Second Hospital")], [src(1, home=2, facility="Second Hospital")])
    plan = look(data, register, seen)
    assert found(plan.changes) == [("moved", "there", True)]
    done = everything(plan)
    assert [f.name for f in done.facilities] == ["City Hospital", "Second Hospital"]  # the old one is saved first
    assert [[s.serial for s in f.sources] for f in done.facilities] == [[], ["Z-5", "TH-1"]]
    assert done.facilities[1].sources[1].id is None
    # to a facility that is new here: it moves only when that one is imported
    plan = look(told([fac(), fac(3, "New Lab")], [src(1, home=3, facility="New Lab")]), register, seen)
    assert not plan.outcome([], [], [("moved", "ss/0001")]).facilities
    assert [f.name for f in everything(plan).facilities] == ["City Hospital", "New Lab"]


def test_a_source_moved_here_has_to_be_moved_there():
    register = [ours("City Hospital", rais_no="FAC/0001"),
                Facility("Second Hospital", 32.1, 20.1, id=2, rais_no="FAC/0002", sources=[joined(1)])]
    seen = kept(fac(), fac(2, "Second Hospital"), src(1))
    plan = look(told([fac(), fac(2, "Second Hospital")], [src(1)]), register, seen)
    assert not plan.changes and found(plan.newer_here) == [("moved", "here", False)]
    [c] = pending(register, seen, TODAY).corrections
    assert (c.what, c.facility.name) == ("moved", "Second Hospital")


def test_what_was_left_out_before_is_not_ticked_again():
    seen = kept(fac(), src(1))
    plan = look(told([fac()], [src(1), src(2)]), [], seen)
    assert (plan.facilities[0].wanted, plan.facilities[0].remarks) == (False, [("dropped", "")])
    assert [(s.key, s.wanted) for s in plan.sources] == [("ss/0001", False), ("ss/0002", True)]


def test_one_list_alone_neither_loses_nor_falsifies_what_is_known():
    seen = kept(fac(person="Dr A"), src(1))
    register = [ours("City Hospital", joined(1), rais_no="FAC/0001", operator="Dr A")]
    only_state = RaisSource("SS/0001", "", status="In Use", since=DAY, facility="City Hospital", facility_no="FAC/0001")
    only_amount = replace(src(1), status="", since=None, facility="", facility_no="")
    for data in (told([], [only_state], full=False), told([], [only_amount]), told([fac(person="")], full=False)):
        plan = look(data, register, seen)
        assert not plan.changes and not plan.newer_here and not plan.missing
        for r in plan.records(TODAY):
            assert (r.rid, r.data) == (seen[r.kind, r.no].rid, seen[r.kind, r.no].data)


def test_a_source_that_rais_does_not_list_any_more():
    register = [ours("City Hospital", joined(1), joined(2), rais_no="FAC/0001")]
    seen = kept(fac(), src(1), src(2))
    plan = look(told([fac()], [src(1)]), register, seen)
    assert [s.rais_no for _, s in plan.missing] == ["SS/0002"]
    assert not look(told([fac()], [src(1)], full=False), register, seen).missing  # a report about some
    refused = told([fac()], [src(1)])
    refused.refused = {"ss/0002"}
    assert not look(refused, register, seen).missing  # it is there, but its row could not be read


def test_an_address_that_changed_there():
    register = [ours("City Hospital", rais_no="FAC/0001")]
    plan = look(told([fac(address="Harbour Road")]), register, kept(fac(address="Airport Road")))
    assert [(f.name, was, now) for f, was, now in plan.elsewhere] == [
        ("City Hospital", "Airport Road, Tripoli", "Harbour Road, Tripoli")]
    assert not look(told([fac(address="Harbour Road")]), register, kept(fac(district=""))).elsewhere


def test_a_source_found_again_here_has_to_be_corrected_there():
    register = [ours("City Hospital", joined(1), rais_no="FAC/0001")]
    lost = src(1, status="Lost / Theft")
    plan = look(told([fac()], [lost]), register, kept(fac(), lost), found_again={1})
    assert not plan.lost and [(c.what, c.side, c.wanted) for c in plan.newer_here] == [("status", "here", False)]
    assert len(look(told([fac()], [lost]), register, kept(fac(), lost)).lost) == 1


# ------------------------------------------------------------------ what has to be entered in RAIS+
def test_what_rais_does_not_have_yet():
    register = [
        ours("City Hospital", joined(1), held(2), held(3, nuclide="Kr-87"), rais_no="FAC/0001", id=1),
        ours("New Lab", held(4, serial="N-4"), id=2),
        ours("Numbered here", joined(5), rais_no="RRM-FAC/0001", id=3),
        ours("Typed in", held(6, rais_no="SS/0099"), rais_no="FAC/0077", id=4)]
    register[2].sources[0].rais_no = "RRM-SS/0005"
    p = pending(register, kept(fac(), src(1)), TODAY)
    assert [f.name for f in p.facilities] == ["New Lab", "Numbered here"]
    assert [s.id for _, s in p.sources] == [2] and [s.id for _, s in p.unknown] == [3]
    assert [s.id for _, s in p.waiting] == [4, 5]
    assert [(f.name, s and s.rais_no) for f, s in p.unread] == [("Typed in", None), ("Typed in", "SS/0099")]
    assert not p.corrections


def test_sources_that_are_not_sealed_are_entered_there_by_hand():
    register = [ours("City Hospital", held(1), held(2, form="dispersible"),
                     held(3, form="dispersible", rais_no="US/0001"), rais_no="FAC/0001")]
    p = pending(register, kept(fac()), TODAY)
    assert [s.id for _, s in p.sources] == [1] and [s.id for _, s in p.unsealed] == [2]
    assert not p.unread and p.by_hand == 1 and len(p) == 2
    # its number is not one of the sealed sources, so an import says nothing about it
    assert not look(told([fac()]), register, kept(fac())).missing


def test_a_radionuclide_that_was_added_to_the_list_of_rais():
    register = [ours("City Hospital", held(1, nuclide="Kr-87"), held(2, nuclide="Am-241/Be"), rais_no="FAC/0001")]
    seen = kept(fac())
    assert [s.id for _, s in pending(register, seen, TODAY).unknown] == [1]
    seen["Nuclide", "Kr-87"] = RaisRecord("Nuclide", "Kr-87", "rid-kr", {})
    p = pending(register, seen, TODAY)
    assert not p.unknown and [s.id for _, s in p.sources] == [1, 2]
    from radriskmap.rais.lists import ids_of
    assert ids_of(seen).nuclide("Kr-87") == ("Kr-87", "rid-kr")
    assert ids_of(seen).nuclide("Am-241/Be")[0] == "Am-241"
    seen["Nuclide", "Am-241/Be"] = RaisRecord("Nuclide", "Am-241/Be", "rid-ambe", {})
    assert ids_of(seen).nuclide("Am-241/Be") == ("Am-241/Be", "rid-ambe")


def test_a_facility_known_only_from_a_report_has_no_identifier_yet():
    known = kept(replace(fac(), rid=""))
    p = pending([ours("City Hospital", held(1), rais_no="FAC/0001")], known, TODAY)
    assert not p.sources and [s.id for _, s in p.waiting] == [1]


def test_a_loss_and_a_removal_here_have_to_be_entered_there():
    register = [ours("City Hospital", joined(1, status="stolen"), rais_no="FAC/0001")]
    p = pending(register, kept(fac(), src(1), src(2), src(3, status="Exported")), TODAY)
    assert [(c.what, c.rais.no) for c in p.corrections] == [("status", "SS/0001"), ("removed", "SS/0002")]


def test_equal_registers_have_nothing_to_do():
    register = [ours("City Hospital", joined(1), rais_no="fac / 0001")]
    register[0].sources[0].rais_no = "ss/0001"  # typed in otherwise
    p = pending(register, kept(fac(), src(1)), TODAY)
    assert not any(vars(p).values())
    plan = look(told([fac()], [src(1)]), register, kept(fac(), src(1)))
    assert not plan.changes and not plan.links and plan.same == 1 and not everything(plan).facilities


# ------------------------------------------------------------------ small parts
@pytest.mark.parametrize("value, unit, text", [
    (3.7e-5, "TBq", (37.0, "MBq")), (2.2e8, "MBq", (220.0, "TBq")), (5e-8, "TBq", (50.0, "kBq")),
    (220.0, "TBq", (220.0, "TBq")), (3e-6, "Ci", (3.0, "\u00b5Ci")), (0.0, "TBq", (0.0, "TBq")),
    (1e-13, "TBq", (0.1, "Bq"))])
def test_an_activity_is_written_in_the_unit_without_many_zeros(value, unit, text):
    assert readable(value, unit) == text


def test_serial_numbers_are_compared_without_their_signs():
    assert len({serial_key(held(serial=s)) for s in ("TH-9", "th 9", "TH/9", " Th_9 ")}) == 1
    assert serial_key(held(serial="N/A")) == ""
