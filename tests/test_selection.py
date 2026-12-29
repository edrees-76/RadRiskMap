"""A part of the register, and the figures kept for every month."""
from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.months import MonthFigure, month_figures
from radriskmap.core.risk import assess
from radriskmap.core.selection import UNRANKED, Selection
from radriskmap.db import Database
from radriskmap.migrations import MIGRATIONS

TODAY = date.today()


def register():
    facilities = [
        Facility("A hospital", 32, 13, type="medical", operator="Ministry", city="Tripoli", id=1, sources=[
            Source("Co-60", 100, ref_date=TODAY, serial="A1"), Source("Cs-137", 1e-6, ref_date=TODAY, status="disused")]),
        Facility("B plant", 32, 13, type="industrial", operator="Company", city="Tripoli", id=2, sources=[
            Source("Cs-137", 0.01, ref_date=TODAY)]),
        Facility("C hospital", 31, 14, type="medical", city="Zawiya", id=3, sources=[
            Source("Ir-192", 1, ref_date=TODAY, status="stolen")]),
        Facility("D empty", 30, 15, type="medical", city="Sabha", id=4),
    ]
    return [(f, assess(f)) for f in facilities]


@pytest.mark.parametrize("conditions, expected", [
    ({}, {1, 2, 3, 4}),
    ({"cities": {"Tripoli"}}, {1, 2}),
    ({"cities": {"Tripoli", "Zawiya"}, "types": {"medical"}}, {1, 3}),
    ({"operators": {""}}, {3, 4}),  # those without an operator can be asked for
    ({"nuclides": {"Cs-137"}}, {1, 2}),
    ({"nuclides": {"Cs-137"}, "statuses": {"disused"}}, {1}),
    ({"nuclides": {"Co-60"}, "statuses": {"disused"}}, set()),  # one source must meet both
    ({"categories": {1}}, {1}),
    ({"levels": {UNRANKED}}, {3, 4}),
    ({"facilities": {2, 4}}, {2, 4}),
    ({"facilities": {2, 4}, "cities": {"Sabha"}}, {4}),
])
def test_all_conditions_hold_together(conditions, expected):
    chosen = Selection(**{k: frozenset(v) for k, v in conditions.items()})
    assert {f.id for f, _ in chosen.of(register())} == expected
    assert set(chosen.used) == set(conditions)


def test_only_the_matching_sources_are_listed():
    hospital = register()[0][0]
    chosen = Selection(nuclides=frozenset({"Cs-137"}))
    assert [s.nuclide for s in chosen.sources(hospital)] == ["Cs-137"]
    assert len(chosen.without("nuclides").sources(hospital)) == 2


# ------------------------------------------------------------------ monthly figures
def test_a_month_keeps_its_last_figures(tmp_path):
    saved = []
    db = Database(tmp_path / "x.db")
    db.on_change = saved.append
    items = register()
    figures = month_figures(items)
    assert [f.level for f in figures][2:] == ["", ""] and [f.sources for f in figures] == [2, 1, 0, 0]
    assert db.month_figures("2026-12") is None  # not used in that month: unknown, not empty
    assert db.keep_month("2026-12", figures, "w") and len(saved) == 1
    assert db.month_figures("2026-12") == figures
    assert not db.keep_month("2026-12", figures, "w") and len(saved) == 1  # nothing new, nothing written
    assert db.keep_month("2026-12", figures, "other weights")
    items[1][0].sources.clear()
    later = month_figures([(f, assess(f)) for f, _ in items[1:]])  # one deleted, one without its source
    assert db.keep_month("2027-01", later, "w", save=False) and len(saved) == 2
    assert db.month_figures("2026-12") == figures and db.month_figures("2027-01") == later
    assert db.keep_month("2026-12", [], "w") and db.month_figures("2026-12") == []
    db.close()


def test_the_new_tables_do_not_lock_out_older_programs(tmp_path):
    path = tmp_path / "x.db"
    db = Database(path)
    assert db.con.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS) == 6
    # a file written before the tables existed gets them when it is opened
    db.con.executescript("DROP TABLE month_figures; DROP TABLE months;")
    db.con.commit()
    db.close()
    again = Database(path)
    assert again.keep_month("2026-12", [MonthFigure(1, "A", "", "other", "low", 3, 5, 1)], "")
    again.close()
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM month_figures").fetchone()[0] == 1
