"""What an import would do to the register, worked out before anything is saved.

A row of the file is one source.  It belongs to a new facility, or adds a source to a facility that
is registered already, or repeats a source: one named in an earlier row, or one registered at another
facility.  Sources of registered facilities and repeated rows are saved only when the user chooses
them (gui/import_dialog.py), so nothing is left out or counted twice without a word."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace

from .core.model import Facility, Source
from .core.nuclides import to_tbq
from .excel_io import SOURCE_FIELDS, ImportResult, _norm, assumption_note
from .geo import haversine_m


@dataclass
class Known:
    """A facility of the file that is registered already: its own data stay as they are."""

    registered: Facility
    distance: float  # metres between the registered place and the one in the file
    new: list[tuple[int, Source]] = field(default_factory=list)  # (row, source) not registered yet
    changed: list[int] = field(default_factory=list)  # rows with another activity or date


@dataclass
class Repeat:
    """A row whose source is counted already."""

    row: int
    facility: Facility  # as the file gives it
    source: Source
    first_row: int = 0  # the earlier row it repeats, or
    holder: str = ""  # the registered facility that has the source
    known: Known | None = None  # its facility is registered


@dataclass
class ImportPlan:
    new: list[Facility] = field(default_factory=list)
    known: list[Known] = field(default_factory=list)
    repeats: list[Repeat] = field(default_factory=list)
    result: ImportResult = field(default_factory=ImportResult)

    def chosen(self, known: Collection[int] = (), repeats: Collection[int] = ()) -> list[Facility]:
        """What to save when the user approves these positions of ``known`` and ``repeats``."""
        rows = {id(s): row for row, _, s in self.result.origin}
        assumed = dict(self.result.assumptions)
        approved = [self.repeats[i] for i in repeats]
        refused = {id(r.source) for r in self.repeats} - {id(r.source) for r in approved}
        out = []
        for f in self.new:
            taken = [s for s in f.sources if id(s) not in refused]
            if not taken and f.sources:
                continue  # every row of it repeats a source, and none was approved
            left_out = {rows[id(s)] for s in f.sources if id(s) in refused} & assumed.keys()
            lines = {assumption_note(row, assumed[row]) for row in left_out}
            notes = "\n".join(line for line in f.notes.split("\n") if line not in lines)
            out.append(replace(f, sources=taken, notes=notes))
        for i, k in enumerate(self.known):
            taken = [s for _, s in k.new] if i in known else []
            taken += [r.source for r in approved if r.known is k]
            if not taken:
                continue
            notes = [k.registered.notes] if k.registered.notes else []
            for s in taken:  # only what was assumed about the source: the facility keeps its data
                values = assumed.get(rows[id(s)], {})
                values = {key: v for key, v in values.items() if key in SOURCE_FIELDS}
                if values:
                    notes.append(assumption_note(rows[id(s)], values))
            out.append(
                replace(
                    k.registered, sources=[*k.registered.sources, *taken], notes="\n".join(notes)
                )
            )
        return out


def serial_of(s: Source) -> str:
    """The serial number as an identity; empty when none was given ("-", "N/A", "unknown")."""
    text = "".join(str(unicodedata.digit(c, c)) for c in s.serial.casefold())
    text = re.sub(r"\s+", "", text)
    return text if any(c.isdigit() for c in text) else ""


def _same_amount(a: Source, b: Source, dated: bool = True) -> bool:
    return (
        a.nuclide == b.nuclide
        and math.isclose(to_tbq(a.activity, a.unit), to_tbq(b.activity, b.unit), rel_tol=1e-6)
        and (not dated or a.ref_date == b.ref_date)
    )


def _national(s: Source) -> tuple[str, str] | None:
    """What names a source in the whole country: its serial number, except a bare "1", "2" ... "99",
    because registers also number the sources of each facility that way."""
    serial = serial_of(s)
    if not serial or (serial.isdecimal() and len(serial) < 3):
        return None
    return s.nuclide, serial


def _identity(f: Facility, s: Source) -> tuple:
    """Two rows with the same identity seem to be one source; without a serial number every value
    has to be the same."""
    serial = serial_of(s)
    place = (_norm(f.name), round(f.lat, 4), round(f.lon, 4))
    if serial:
        return _national(s) or (s.nuclide, serial, place)
    amount = f"{to_tbq(s.activity, s.unit):.6g}"
    return s.nuclide, amount, s.ref_date, s.form, s.mobile, s.status, _norm(s.serial), place


def make_plan(result: ImportResult, registered: Iterable[Facility]) -> ImportPlan:
    """Compare the rows of ``result`` with each other and with the ``registered`` facilities."""
    plan = ImportPlan(result=result)
    by_name: dict[str, list[Facility]] = {}
    holders: dict[tuple[str, str], Facility] = {}
    for r in registered:
        by_name.setdefault(_norm(r.name), []).append(r)
        for s in r.sources:
            key = _national(s)
            if key:
                holders.setdefault(key, r)

    known_of: dict[int, Known] = {}  # facility of the file -> its registered one
    of_registered: dict[int, Known] = {}
    for f in result.facilities:
        there = by_name.get(_norm(f.name))
        if there is None:
            plan.new.append(f)
            continue
        distance, _, r = min(
            (haversine_m(f.lat, f.lon, r.lat, r.lon), n, r) for n, r in enumerate(there)
        )
        k = of_registered.setdefault(id(r), Known(r, distance))
        k.distance = max(k.distance, distance)
        known_of[id(f)] = k
    plan.known = list(of_registered.values())

    # sources of the registered facilities found again in the file: serial numbers first, so that a
    # row without one never takes the place of a row that names its source
    guessed_dates = {row for row, values in result.assumptions if "ref_date" in values}
    left = {id(k): list(k.registered.sources) for k in plan.known}
    found: set[int] = set()
    for with_serial in (True, False):
        for row, f, s in result.origin:
            k = known_of.get(id(f))
            if k is None or bool(serial_of(s)) != with_serial:
                continue
            here, dated = left[id(k)], row not in guessed_dates
            if with_serial:
                name = (s.nuclide, serial_of(s))
                same = [o for o in here if (o.nuclide, serial_of(o)) == name]
            else:
                same = [o for o in here if _same_amount(o, s, dated)]
                same.sort(key=lambda o: bool(serial_of(o)))
            if not same:
                continue
            here.remove(same[0])
            found.add(id(s))
            if not _same_amount(same[0], s, dated):
                k.changed.append(row)

    first: dict[tuple, int] = {}
    for row, f, s in result.origin:
        earlier = first.setdefault(_identity(f, s), row)
        if id(s) in found:
            continue
        k, name = known_of.get(id(f)), _national(s)
        holder = holders.get(name) if name else None
        if earlier != row:
            plan.repeats.append(Repeat(row, f, s, first_row=earlier, known=k))
        elif holder is not None:
            plan.repeats.append(Repeat(row, f, s, holder=holder.name, known=k))
        elif k is not None:
            k.new.append((row, s))
    return plan
