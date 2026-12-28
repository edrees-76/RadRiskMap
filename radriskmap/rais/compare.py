"""Compare what RAIS+ says with the register, in both directions.

Facilities and sources are entered in both programs, so a difference alone does not tell which side
is right.  The database keeps what RAIS+ said the last time (:class:`..db.RaisRecord`): when RAIS+ still
says the same, the value was changed here and has to be entered there; when the register still has
that value, it was changed in RAIS+ and is offered for import; when both changed, the user decides."""

from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date

from ..core.model import MISSING_STATUS, Facility, Source
from ..core.nuclides import get_nuclide, to_tbq
from ..core.validate import ValidationError, validate_facility
from ..db import RaisRecord
from ..excel_io import APPROX_MARK, _norm, assumption_text, most_dangerous, nuclides_in
from ..geo import nearest_city
from ..gui.i18n import language, tr
from ..import_plan import rais_key as key_of
from ..import_plan import serial_of
from ..register_import import locate_city
from .lists import (
    AGREES,
    DRAFT,
    GONE,
    IN_OPERATION,
    LOST,
    OUR_NUMBER,
    STATUS,
    UNSURE,
    facility_type,
    ids_of,
    rais_nuclide,
    same_nuclide,
    status_of,
)
from .reader import Problem, RaisData, RaisFacility, RaisSource

Seen = Mapping[tuple[str, str], RaisRecord]
# key of a facility of RAIS+, or of its district (:func:`area_of`) -> the town chosen for it
Places = Mapping[str, tuple[float, float]]
Words = list[tuple[str, str]]  # message keys of the window, each with its detail
SIMILAR = 0.85  # two names this much alike may be one facility
# what is compared of a facility: its name here, and in RAIS+
_FACILITY_FIELDS = (("name", "name"), ("operator", "person"))
_TOGETHER = (
    ("activity", "unit", "day", "current"),
    ("status", "since"),
    ("facility", "facility_no"),
)
_BECQUERELS = (("TBq", 1e12), ("GBq", 1e9), ("MBq", 1e6), ("kBq", 1e3), ("Bq", 1.0))
_CURIES = (("kCi", 1e3), ("Ci", 1.0), ("mCi", 1e-3), ("\u00b5Ci", 1e-6))


# ------------------------------------------------------------------ what a comparison finds
@dataclass
class NewFacility:
    rais: RaisFacility
    facility: Facility  # its place is 0, 0 until it is known
    how: str = ""  # "address" (coordinates), "town", "chosen", or "" when the place is missing
    similar: list[Facility] = field(default_factory=list)
    remarks: list[tuple[str, str]] = field(default_factory=list)  # message key, detail
    wanted: bool = True  # ticked before the user looks at it

    @property
    def key(self) -> str:
        return self.rais.key


@dataclass
class NewSource:
    rais: RaisSource
    source: Source
    home: Facility | NewFacility
    remarks: list[tuple[str, str]] = field(default_factory=list)
    wanted: bool = True

    @property
    def key(self) -> str:
        return self.rais.key


@dataclass
class Change:
    """A registered source, or facility, that RAIS+ describes otherwise."""

    what: str  # status / amount / serial / moved / gone / lost / name / operator / removed
    rais: RaisSource | RaisFacility
    facility: Facility
    source: Source | None = None
    fresh: Source | None = None  # the source after the change
    target: Facility | NewFacility | None = None  # where RAIS+ has it
    side: str = "there"  # who changed it: "there", "here", "both", or "first" when nobody knows
    wanted: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return self.what, self.rais.key


@dataclass
class Link:
    """A registered facility or source recognised in RAIS+: from now on its number joins them."""

    rais: RaisSource | RaisFacility
    facility: Facility
    source: Source | None = None
    by: str = "name"  # name / hand / serial / amount


@dataclass
class Outcome:
    """What to save for the choices of the user."""

    facilities: list[Facility] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # one per accepted change, for the audit log
    new_facilities: int = 0
    new_sources: int = 0
    links: int = 0


@dataclass
class Plan:
    data: RaisData
    facilities: list[NewFacility] = field(default_factory=list)
    sources: list[NewSource] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    newer_here: list[Change] = field(default_factory=list)  # to be entered in RAIS+
    lost: list[Change] = field(default_factory=list)  # to be reported in the Emergency menu
    links: list[Link] = field(default_factory=list)
    missing: list[tuple[Facility, Source]] = field(default_factory=list)  # not in the full list
    # facilities with another address in RAIS+ than before: (facility, before, now)
    elsewhere: list[tuple[Facility, str, str]] = field(default_factory=list)
    # facility of RAIS+ (its key) -> what this register called it when the two were joined
    ours: dict[str, dict[str, str]] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    left: int = 0  # new sources of RAIS+ that are at no facility any more
    same: int = 0  # registered sources with nothing to change

    def outcome(
        self,
        facilities: Collection[str],
        sources: Collection[str],
        changes: Collection[tuple[str, str]],
    ) -> Outcome:
        """What to save when these are ticked (by their keys)."""
        out = Outcome()
        copies: dict[int, tuple[Facility, Facility]] = {}  # registered facility, its copy

        def copy_of(f: Facility) -> Facility:
            if id(f) not in copies:
                copies[id(f)] = (f, replace(f, sources=[replace(s) for s in f.sources]))
            return copies[id(f)][1]

        def twin(f: Facility, s: Source) -> Source:
            return next(c for c in copy_of(f).sources if c.id == s.id)

        for link in self.links:
            f = copy_of(link.facility)
            (f if link.source is None else twin(link.facility, link.source)).rais_no = link.rais.no
            out.links += 1
        added = [n for n in self.facilities if n.key in facilities and n.how]
        made = {id(n): replace(n.facility, sources=[]) for n in added}

        def home_of(home: Facility | NewFacility | None) -> Facility | None:
            if home is None:
                return None
            return made.get(id(home)) if isinstance(home, NewFacility) else copy_of(home)

        leaving: list[Facility] = []
        # a source leaves with the values that were taken over for it
        for c in sorted(self.changes, key=lambda c: c.what in ("moved", "gone")):
            if c.key not in changes:
                continue
            if isinstance(c.rais, RaisFacility) or c.source is None:
                f = copy_of(c.facility)
                old, new = getattr(f, c.what), getattr(c.rais, dict(_FACILITY_FIELDS)[c.what])
                setattr(f, c.what, new)
            elif c.what in ("moved", "gone"):
                goal = home_of(c.target) if c.what == "moved" else None
                if c.what == "moved" and goal is None:
                    continue  # its new facility was not taken over
                f, s = copy_of(c.facility), twin(c.facility, c.source)
                f.sources.remove(s)
                leaving.append(f)
                old, new = f.name, goal.name if goal is not None else c.rais.status
                if goal is not None:
                    goal.sources.append(replace(s, id=None, facility_id=None))
            else:
                s, fresh = twin(c.facility, c.source), c.fresh or c.source
                if c.what == "status":
                    old, new, s.status = s.status, fresh.status, fresh.status
                elif c.what == "serial":
                    old, new, s.serial = s.serial, fresh.serial, fresh.serial
                else:
                    old, new = amount_text(s), amount_text(fresh)
                    s.nuclide, s.activity = fresh.nuclide, fresh.activity
                    s.unit, s.ref_date = fresh.unit, fresh.ref_date
            out.changes.append(
                {
                    "facility": c.facility.name,
                    "no": c.rais.no,
                    "what": c.what,
                    "from": old,
                    "to": new,
                }
            )
        for n in self.sources:
            goal = home_of(n.home) if n.key in sources else None
            if goal is None:
                continue
            goal.sources.append(replace(n.source))
            out.new_sources += 1
            for key, detail in n.remarks:
                if key == "several":  # what it was assessed as has to stay on record
                    line = tr("rais_several", no=n.rais.no, detail=detail)
                    goal.notes = f"{goal.notes}\n{line}".strip()
        out.new_facilities = len(added)
        # the old facility first, so that the history of the source says "moved", not "added"
        first: list[Facility] = []
        for f in leaving:
            if not any(f is g for g in first):
                first.append(f)
        rest = [c for f, c in copies.values() if c != f and not any(c is g for g in first)]
        out.facilities = [*first, *rest, *made.values()]
        return out

    def records(self, today: date | None = None) -> list[RaisRecord]:
        """What RAIS+ says now, to be kept for the next comparison."""
        seen = (today or date.today()).isoformat()
        data = self.data
        out = []
        for key, f in data.facilities.items():
            if f.no:
                ours = {"ours": self.ours[key]} if self.ours.get(key) else {}
                out.append(RaisRecord("facility", f.no, f.rid, {**f.data(), **ours}, seen))
        out += [RaisRecord("source", s.no, s.rid, s.data(), seen) for s in data.sources.values()]
        for name, values in data.lists.items():
            out += [RaisRecord(name, value, rid, {}, seen) for value, rid in values.items()]
        return out


def _with(old: dict, new: dict) -> dict:
    """What RAIS+ said before, and says now: a file does not tell everything.  An activity stays with
    its day, and a status with its date."""
    told = {k for group in _TOGETHER for k in group if any(g in new for g in group)}
    return {**{k: v for k, v in old.items() if k not in told}, **new}


def _complete(data: RaisData, last_of: Mapping[tuple[str, str], RaisRecord]) -> RaisData:
    """The files, with what is known from earlier ones about the same facilities and sources."""
    facilities, sources = {}, {}
    for key, f in data.facilities.items():
        old = last_of.get(("facility", key_of(f.no))) if f.no else None
        facilities[key] = (
            RaisFacility.of(old.no, f.rid or old.rid, _with(old.data, f.data())) if old else f
        )
    for key, s in data.sources.items():
        old = last_of.get(("source", key))
        if old:
            s = replace(
                RaisSource.of(old.no, s.rid or old.rid, _with(old.data, s.data())),
                seen_in=s.seen_in,
            )
        sources[key] = s
    return replace(data, facilities=facilities, sources=sources)


def serial_key(s: Source) -> str:
    """The serial number for comparing the two registers: TH-9, th 9 and TH/9 are one."""
    return re.sub(r"[\W_]+", "", serial_of(s))


# ------------------------------------------------------------------ amounts
def amount_text(s: Source) -> str:
    return f"{s.nuclide} {s.activity:g} {s.unit} {s.ref_date.isoformat()}"


def readable(value: float, unit: str) -> tuple[float, str]:
    """The same activity in the unit that writes it without many zeros: 3.7E-05 TBq is 37 MBq."""
    if 0.01 <= value < 100_000 or value <= 0:
        return value, unit
    family = _CURIES if unit.endswith("Ci") else _BECQUERELS
    amount = value * dict(family)[unit]
    name, size = next(((n, s) for n, s in family if amount >= s), family[-1])
    return float(f"{amount / size:.12g}"), name


@dataclass(frozen=True)
class _Amount:
    value: float
    unit: str
    day: date
    rough: bool = False  # calculated by RAIS+ and written with two digits

    def like(self, other: _Amount, nuclide: str) -> bool:
        """Whether both are one source, each on its own day."""
        half = get_nuclide(nuclide).half_life_days
        gap = math.log2(to_tbq(self.value, self.unit) / to_tbq(other.value, other.unit))
        gap += (self.day - other.day).days / half
        rough = self.rough or other.rough
        return abs(gap) <= (0.1 + 1.5 / half if rough else 0.015)


def _amount(r: RaisSource, today: date) -> _Amount | None:
    if not r.activity or r.activity <= 0 or not r.unit:
        return None
    return _Amount(r.activity, r.unit, r.day or today, r.current)


def _ours(s: Source) -> _Amount:
    return _Amount(s.activity, s.unit, s.ref_date)


def source_of(r: RaisSource, today: date) -> tuple[Source | None, Words, Words]:
    """(the source as this register would hold it, remarks, what makes that impossible)."""
    remarks: Words = []
    wrong: Words = []
    found, unknown = nuclides_in(r.nuclide)
    if not found:
        wrong.append(("nuclide", r.nuclide or "\u2014"))
    elif unknown:
        remarks.append(("nuclide_part", ", ".join(unknown)))
    if len(found) > 1:
        remarks.append(("several", f"{', '.join(found)} \u2192 {most_dangerous(found)}"))
    if r.activity is None:
        wrong.append(("no_activity", ""))
    elif r.activity <= 0:
        wrong.append(("zero", ""))
    day = r.day or today
    if day > today:
        wrong.append(("future", day.isoformat()))
    if wrong:
        return None, remarks, wrong
    if r.current:
        remarks.append(("current", day.isoformat()))
    elif r.day is None:
        remarks.append(("no_day", day.isoformat()))
    status = status_of(r.status)
    if status == LOST:
        remarks.append(("lost", ""))
    elif status not in STATUS or status in UNSURE:
        remarks.append(("unsure", r.status or "\u2014"))
    value, unit = readable(r.activity or 0.0, r.unit)
    return (
        Source(
            nuclide=most_dangerous(found),
            activity=value,
            unit=unit,
            ref_date=day,
            serial=r.serial,
            status=STATUS.get(status or "", "in_use"),
            rais_no=r.no,
        ),
        remarks,
        [],
    )


# ------------------------------------------------------------------ facilities
def area_of(r: RaisFacility) -> str:
    """The district of a facility: the town chosen for one of its facilities serves them all."""
    return "area:" + _norm(r.district) if r.district else ""


def _new_facility(r: RaisFacility, places: Places) -> NewFacility:
    f = Facility(
        name=r.name,
        lat=0.0,
        lon=0.0,
        type=facility_type(r.practices) or "other",
        operator=r.person,
        rais_no=r.no,
    )
    new = NewFacility(r, f)
    given = r.place
    chosen = places.get(r.key) or places.get(area_of(r))
    if given and 19 <= given[0] <= 34 and 9 <= given[1] <= 26:
        new.how, (f.lat, f.lon) = "address", given
    elif chosen:
        new.how, (f.lat, f.lon) = "chosen", chosen
    else:
        spots = (locate_city(t) for t in (r.district, r.address, r.region, r.name) if t)
        hit = next((s for s in spots if s), None)
        if hit:
            new.how, (f.lat, f.lon) = "town", hit
    if new.how:
        f.city = nearest_city(f.lat, f.lon, language())
    assumed = {"setting": f.setting, "security": f.security, "threat": f.threat, "incidents": "no"}
    if f.type == "other":
        assumed = {"type": f.type, **assumed}
    lines = [tr("rais_assumptions", no=r.no or r.name, detail=assumption_text(assumed))]
    if new.how != "address":
        lines.insert(0, f"{APPROX_MARK} (city centre) - check the coordinates.")
    if r.status and r.status != IN_OPERATION:
        lines.append(tr("rais_facility_status", status=r.status))
        new.remarks.append(("facility_status", r.status))
    f.notes = "\n".join(lines)
    return new


class _Names:
    """Registered facilities without a number, to be found by a name that is almost the same."""

    def __init__(self, facilities: Iterable[Facility]):
        self.names = [(f, _norm(f.name)) for f in facilities]
        self.by_word: dict[str, list[int]] = {}
        for i, (_, name) in enumerate(self.names):
            for word in set(name.split()):
                self.by_word.setdefault(word, []).append(i)

    def like(self, name: str) -> list[Facility]:
        name = _norm(name)
        shared = Counter(i for word in set(name.split()) for i in self.by_word.get(word, ()))
        rated = []
        letters = difflib.SequenceMatcher(b=name)
        # comparing letters is slow: only names that share words, and enough letters
        for i, _ in shared.most_common(30):
            f, other = self.names[i]
            letters.set_seq1(other)
            if letters.real_quick_ratio() >= SIMILAR and letters.quick_ratio() >= SIMILAR:
                rated.append((letters.ratio(), -i, f))
        rated.sort(reverse=True, key=lambda x: x[:2])
        return [f for rate, _, f in rated if rate >= SIMILAR]


# ------------------------------------------------------------------ differences
def _side(now_is_last: bool | None, ours_is_last: bool) -> str:
    """Who changed a value since RAIS+ was read the last time (None: it never was)."""
    if now_is_last is None:
        return "first"
    if now_is_last:
        return "here"
    return "there" if ours_is_last else "both"


def _facility_changes(f: Facility, r: RaisFacility, last: RaisRecord | None) -> list[Change]:
    """The name of a facility and of its legal person.  Two registers may call one facility
    differently, so what differed when the two were joined stays: only a later change counts."""
    out: list[Change] = []
    for what, name in _FACILITY_FIELDS:
        ours, theirs = getattr(f, what), getattr(r, name)
        if _norm(ours) == _norm(theirs):
            continue
        if last is None:
            if theirs and not ours:
                out.append(Change(what, r, f, side="first", wanted=True))
            continue
        before = last.data.get(name, "")
        there = bool(theirs) and _norm(theirs) != _norm(before)
        here = _norm(ours) not in (_norm(before), _norm(last.data.get("ours", {}).get(what, "")))
        if there or here:
            side = _side(not there, not here)
            out.append(Change(what, r, f, side=side, wanted=side == "there"))
    return out


def _where(address: str, district: str, region: str) -> str:
    return ", ".join(x for x in (address, district, region) if x)


def differences(
    f: Facility,
    s: Source,
    r: RaisSource,
    last: RaisSource | None,
    find: Callable[[RaisSource], Facility | NewFacility | None],
    today: date,
    found_again: bool = False,
) -> list[Change]:
    """What RAIS+ (``r``) says otherwise about a registered source, and who changed it.

    ``find`` gives the facility where RAIS+ has the source; ``last`` is what it said before;
    ``found_again``: its loss was reported here, and it was found."""
    out: list[Change] = []

    def add(
        what: str,
        side: str,
        fresh: Source | None = None,
        target: Facility | NewFacility | None = None,
        wanted: bool = False,
    ) -> None:
        out.append(Change(what, r, f, s, fresh, target, side, wanted or side == "there"))

    now, before = status_of(r.status), status_of(last.status) if last else None
    held = s.status not in MISSING_STATUS
    if now == LOST:
        if held:
            add("status" if found_again else "lost", "here" if found_again else "there", s)
            out[-1].wanted = False  # a loss is reported in the Emergency menu, not by an import
        return out
    if now in GONE:
        if held:
            add("gone", _side(before == now if last else None, before not in GONE))
            out[-1].wanted = False  # a source is never struck off without a look
        return out
    if now in STATUS and now not in AGREES[s.status]:
        side = _side(before == now if last else None, before in AGREES[s.status])
        # a lost source comes back only by closing its incident
        add("status", side if held else "here", replace(s, status=STATUS[now]))
    if now != DRAFT and r.home and held:
        target = find(r)
        if target is not None and target is not f:
            was = find(last) if last and last.home else None
            add(
                "moved",
                _side(last.home == r.home if last and last.home else None, was is f),
                None,
                target,
            )
    theirs, _, wrong = source_of(r, today)
    if theirs is None or wrong:
        return out
    now_a, was_a = _amount(r, today), _amount(last, today) if last else None
    if now_a is not None:
        same = same_nuclide(s.nuclide, theirs.nuclide)
        if not same or not now_a.like(_ours(s), s.nuclide):
            nuclide_was = nuclides_in(last.nuclide)[0] if last else []
            kept = bool(
                was_a and nuclide_was and same_nuclide(most_dangerous(nuclide_was), theirs.nuclide)
            )
            stayed = kept and was_a is not None and now_a.like(was_a, theirs.nuclide)
            ours = (
                was_a is not None
                and bool(nuclide_was)
                and same_nuclide(s.nuclide, most_dangerous(nuclide_was))
                and was_a.like(_ours(s), s.nuclide)
            )
            add("amount", _side(stayed if was_a else None, ours), theirs)
            if r.current:  # two digits: worth a look before they replace the certificate's activity
                out[-1].wanted = False
    if r.serial and serial_key(theirs) != serial_key(s):
        known = replace(theirs, serial=last.serial) if last else None
        same_there = serial_key(known) == serial_key(theirs) if known else None
        ours = known is not None and serial_key(known) == serial_key(s)
        empty = not s.serial.strip() and not same_there
        add("serial", _side(same_there, ours), theirs, wanted=empty)
    return out


# ------------------------------------------------------------------ the comparison
def compare(
    data: RaisData,
    register: Iterable[Facility],
    seen: Seen,
    links: Mapping[str, int] | None = None,
    places: Places | None = None,
    today: date | None = None,
    found_again: Collection[int] = (),
) -> Plan:
    """Everything that a file from RAIS+ would change.  ``links`` joins facilities of RAIS+ (by key) to
    registered ones (by id) as the user said; ``places`` gives a town to those that have none;
    ``found_again`` are the ids of lost sources that were found."""
    register = list(register)
    today = today or date.today()
    by_hand, places = links or {}, places or {}
    last_of = {
        (kind, key_of(no)): record
        for (kind, no), record in seen.items()
        if kind in ("facility", "source")
    }
    data = _complete(data, last_of)
    plan = Plan(data, problems=list(data.problems))

    # facilities: by number, by the user's word, by name
    numbered = {key_of(f.rais_no): f for f in register if f.rais_no}
    by_id = {f.id: f for f in register}
    by_name: dict[str, list[Facility]] = {}
    for f in register:
        if not f.rais_no:
            by_name.setdefault(_norm(f.name), []).append(f)
    homes: dict[str, Facility | NewFacility] = {}
    used: set[int] = set()
    unknown: list[RaisFacility] = []
    for rf in data.facilities.values():
        known, by = numbered.get(key_of(rf.no)) if rf.no else None, "number"
        if known is None and rf.key in by_hand:
            known, by = by_id.get(by_hand[rf.key]), "hand"
        if known is None:
            alike = [x for x in by_name.get(_norm(rf.name), []) if id(x) not in used]
            known, by = (alike[0], "name") if len(alike) == 1 else (None, "")
        if known is None:
            unknown.append(rf)
            continue
        homes[rf.key] = known
        used.add(id(known))
        if rf.no and not known.rais_no:
            plan.links.append(Link(rf, known, by=by))
        record = last_of.get(("facility", key_of(rf.no))) if rf.no else None
        for change in _facility_changes(known, rf, record):
            (plan.newer_here if change.side == "here" else plan.changes).append(change)
        if record is None:
            other = {w: getattr(known, w) for w, n in _FACILITY_FIELDS if getattr(known, w)}
            plan.ours[rf.key] = {
                w: v
                for w, v in other.items()
                if _norm(v) != _norm(getattr(rf, dict(_FACILITY_FIELDS)[w]))
            }
            continue
        plan.ours[rf.key] = record.data.get("ours", {})
        lay = _where(*(record.data.get(k, "") for k in ("address", "district", "region")))
        lies = _where(rf.address, rf.district, rf.region)
        if lay and _norm(lay) != _norm(lies):
            plan.elsewhere.append((known, lay, lies))
    names = _Names(f for f in register if not f.rais_no and id(f) not in used)
    for rf in unknown:
        new = _new_facility(rf, places)
        new.similar = names.like(rf.name)
        homes[rf.key] = new
        plan.facilities.append(new)

    def find(r: RaisSource) -> Facility | NewFacility | None:
        home = homes.get(r.home)
        if home is None and r.facility_no:
            home = numbered.get(key_of(r.facility_no))
        if home is None and r.facility:
            same = by_name.get(_norm(r.facility), [])
            home = same[0] if len(same) == 1 else None
        return home

    # sources: by number, then by serial number, then by what they are at the same facility
    held = [(f, s) for f in register for s in f.sources]
    with_no = {key_of(s.rais_no): (f, s) for f, s in held if s.rais_no}
    matched: dict[str, tuple[Facility, Source]] = {
        k: with_no[k] for k in data.sources if k in with_no
    }
    free = {id(s): (f, s) for f, s in held if not s.rais_no}
    fresh = {k: source_of(r, today) for k, r in data.sources.items()}

    def nuclide(name: str) -> str:
        return rais_nuclide(name) or name

    serials: dict[tuple[str, str], list[tuple[Facility, Source]]] = {}
    at_home: dict[int, list[tuple[Facility, Source]]] = {}
    for f, s in free.values():
        at_home.setdefault(id(f), []).append((f, s))
        if serial_key(s):
            serials.setdefault((nuclide(s.nuclide), serial_key(s)), []).append((f, s))
    like_ours: dict[str, str] = {}
    for by in ("serial", "amount"):
        for k, r in data.sources.items():
            theirs = fresh[k][0]
            if k in matched or theirs is None:
                continue
            home = find(r)
            if by == "serial":
                rows = serials.get((nuclide(theirs.nuclide), serial_key(theirs)), [])
                rows = [(f, s) for f, s in rows if id(s) in free]
                here = [(f, s) for f, s in rows if f is home]
                short = len(serial_key(theirs)) < 3  # "1", "2": numbered anew at every facility
                rows = here or ([] if short else rows)
                hit = rows[0] if len(rows) == 1 or here else None
            else:
                now = _amount(r, today)
                rows = [
                    (f, s)
                    for f, s in at_home.get(id(home), ())
                    if id(s) in free
                    and same_nuclide(s.nuclide, theirs.nuclide)
                    and now is not None
                    and now.like(_ours(s), s.nuclide)
                ]
                hit = next(
                    ((f, s) for f, s in rows if not (serial_key(s) and serial_key(theirs))), None
                )
                if rows and not hit:  # one of the two serial numbers may be mistyped
                    like_ours[k] = rows[0][1].serial
            if hit:
                matched[k] = hit
                del free[id(hit[1])]
                plan.links.append(Link(r, hit[0], hit[1], by))

    for k, r in data.sources.items():
        record = last_of.get(("source", k))
        if k in matched:
            f, s = matched[k]
            last = RaisSource.of(r.no, record.rid, record.data) if record else None
            found = differences(f, s, r, last, find, today, s.id in found_again)
            plan.lost += [c for c in found if c.what == "lost"]
            plan.newer_here += [c for c in found if c.what != "lost" and c.side == "here"]
            offered = [c for c in found if c.what != "lost" and c.side != "here"]
            plan.changes += offered
            plan.same += not found
            continue
        _add_new(plan, r, fresh[k], find(r), record is not None, like_ours.get(k, ""), today)

    full = {id(n.home) for n in plan.sources}
    for n in plan.facilities:
        if key_of(n.rais.no) and ("facility", key_of(n.rais.no)) in last_of:
            n.remarks.append(("dropped", ""))
            n.wanted = False
        if n.similar:
            n.remarks.append(("similar", n.similar[0].name))
            n.wanted = False
        if data.sources and id(n) not in full:
            n.remarks.append(("no_sources", ""))
            n.wanted = False
        if not n.how:
            n.wanted = False
    if data.all_sources:
        plan.missing = [
            (f, s)
            for k, (f, s) in with_no.items()
            if ("source", k) in last_of and k not in data.sources and k not in data.refused
        ]
    return plan


def _add_new(
    plan: Plan,
    r: RaisSource,
    made: tuple[Source | None, Words, Words],
    home: Facility | NewFacility | None,
    dropped: bool,
    like: str,
    today: date,
) -> None:
    status = status_of(r.status)
    if status in GONE:
        plan.left += 1
        return
    source, remarks, wrong = made
    if status == DRAFT:
        wrong = [("draft", "")]
    elif home is None:
        wrong = [*wrong, ("no_facility", r.facility)]
    if wrong or source is None or home is None:
        plan.problems += [
            Problem(r.seen_in, key, f"{r.no}: {detail}" if detail else r.no)
            for key, detail in wrong
        ]
        return
    try:
        at = Facility(name="x", lat=32.0, lon=13.0, sources=[source])
        validate_facility(at, today)
    except ValidationError as e:
        plan.problems += [Problem(r.seen_in, "invalid", f"{r.no}: {why}") for why in e.errors]
        return
    new = NewSource(r, source, home, remarks)
    if like:
        new.remarks.insert(0, ("like", like))
    if dropped:
        new.remarks.insert(0, ("dropped", ""))
    new.wanted = not dropped and not like and status != LOST
    plan.sources.append(new)


# ------------------------------------------------------------------ what RAIS+ does not have yet
@dataclass
class Pending:
    """What was entered or changed here since RAIS+ was read the last time."""

    facilities: list[Facility] = field(default_factory=list)  # not in RAIS+ yet
    # sources that are not in RAIS+ yet: ready for its import page ...
    sources: list[tuple[Facility, Source]] = field(default_factory=list)
    # ... or waiting until their facility is there and RAIS+ gave its identifier ...
    waiting: list[tuple[Facility, Source]] = field(default_factory=list)
    # ... or to be entered by hand: a radionuclide that the list of RAIS+ does not have ...
    unknown: list[tuple[Facility, Source]] = field(default_factory=list)
    # ... or not sealed: RAIS+ has another list for these, with other fields
    unsealed: list[tuple[Facility, Source]] = field(default_factory=list)
    corrections: list[Change] = field(default_factory=list)  # to be changed by hand there
    # with a number that RAIS+ gave (typed in here), but its list was not read yet
    unread: list[tuple[Facility, Source | None]] = field(default_factory=list)

    @property
    def by_hand(self) -> int:
        return len(self.corrections) + len(self.unknown) + len(self.unsealed)

    def __len__(self) -> int:
        filed = len(self.facilities) + len(self.sources) + len(self.waiting)
        return filed + self.by_hand + len(self.unread)


def pending(
    register: Iterable[Facility],
    seen: Seen,
    today: date | None = None,
    found_again: Collection[int] = (),
) -> Pending:
    """What has to be entered in RAIS+ to make both registers equal."""
    register = list(register)
    today = today or date.today()
    out = Pending()
    ids = ids_of(seen)
    records = {(kind, key_of(no)): r for (kind, no), r in seen.items()}
    numbered = {key_of(f.rais_no): f for f in register if f.rais_no}
    by_name: dict[str, list[Facility]] = {}
    for f in register:
        by_name.setdefault(_norm(f.name), []).append(f)

    def find(r: RaisSource) -> Facility | None:
        same = by_name.get(_norm(r.facility), [])
        return numbered.get(key_of(r.facility_no)) or (same[0] if len(same) == 1 else None)

    here: set[str] = set()
    for f in register:
        home = records.get(("facility", key_of(f.rais_no))) if f.rais_no else None
        if home is not None:
            there = RaisFacility.of(home.no, home.rid, home.data)
            out.corrections += _facility_changes(f, there, home)
        elif f.rais_no and not OUR_NUMBER.fullmatch(key_of(f.rais_no)):
            out.unread.append((f, None))
        else:
            out.facilities.append(f)
        for s in f.sources:
            here.add(key_of(s.rais_no))
            record = records.get(("source", key_of(s.rais_no))) if s.rais_no else None
            if record is not None:
                last = RaisSource.of(record.no, record.rid, record.data)
                found = differences(f, s, last, last, find, today, s.id in found_again)
                if s.status in MISSING_STATUS and status_of(last.status) != LOST:
                    found = [Change("status", last, f, s, s, side="here")]
                if find(last) is None and last.home and status_of(last.status) not in GONE:
                    found.append(Change("moved", last, f, s, side="here"))
                out.corrections += [c for c in found if c.what != "lost"]
            elif s.form != "sealed":
                # that list is not read, so the number written here says that it was entered there
                if not s.rais_no:
                    out.unsealed.append((f, s))
            elif s.rais_no and not OUR_NUMBER.fullmatch(key_of(s.rais_no)):
                out.unread.append((f, s))
            elif ids.nuclide(s.nuclide) is None:
                out.unknown.append((f, s))
            elif home is None or not home.rid:
                out.waiting.append((f, s))
            else:
                out.sources.append((f, s))
    for (kind, key), kept in records.items():
        if kind == "source" and key not in here:
            last = RaisSource.of(kept.no, kept.rid, kept.data)
            place = find(last)
            if place is not None and status_of(last.status) in STATUS:  # struck off here, not there
                out.corrections.append(Change("removed", last, place, side="here"))
    return out
