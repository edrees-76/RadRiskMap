from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from radriskmap import data_quality
from radriskmap.core.model import Facility, Source
from radriskmap.excel_io import APPROX_MARK
from radriskmap.gui.i18n import STRINGS


def assumed(lang, row=2):
    return STRINGS[lang]["import_assumptions"].format(row=row, detail="reference date")


def test_counts_use_all_facilities_bilingual_notes_and_actual_half_lives():
    today = date(2026, 11, 10)
    a = Facility("Fictional A", 32, 13, id=1, notes=APPROX_MARK + "\n" + assumed("en") + "\n" + assumed("en", 3),
                 sources=[Source("F-18", 1, ref_date=today - timedelta(days=3))])
    b = Facility("Fictional B", 32, 13, id=2, notes=assumed("ar"),
                 sources=[Source("F-18", 1, ref_date=today - timedelta(days=1))])
    empty = Facility("Fictional empty", 32, 13, id=3)
    result = data_quality.summarize(iter([a, b, empty]), {1: "2025-11-10", 2: "2025-11-09"}, today)
    assert result == data_quality.DataQualityCounts(1, 2, 2, 1)
    assert len(a.sources) == 1 and empty.sources == []


@pytest.mark.parametrize("inspected,stale", [
    ("2023-02-28", 0), ("2023-02-27", 1), ("2024-02-29", 0),
    ("2024-03-01", 1), ("invalid", 1), ("", 1), (None, 1),
])
def test_twelve_calendar_month_boundary_including_leap_day(inspected, stale):
    facility = Facility("Fictional A", 32, 13, id=1)
    inspections = {} if inspected is None else {1: inspected}
    result = data_quality.summarize([facility], inspections, date(2024, 2, 29))
    assert result.stale_inspection_facilities == stale


@pytest.mark.parametrize("days,half_life,old", [(40, 2, 0), (41, 2, 1),
                                               (2, 0.1, 0), (3, 0.1, 1),
                                               (0, 2, 0), (-1, 2, 0), (9999, float("inf"), 0)])
def test_old_reference_strict_twenty_half_life_boundary(days, half_life, old, monkeypatch):
    today = date(2026, 11, 10)
    monkeypatch.setattr(data_quality, "get_nuclide", lambda name: SimpleNamespace(half_life_days=half_life))
    facility = Facility("Fictional A", 32, 13,
                        sources=[Source("Co-60", 1, ref_date=today - timedelta(days=days))])
    result = data_quality.summarize([facility], {}, today)
    assert result.old_sources == old


def test_empty_register_has_zero_counts():
    assert data_quality.summarize([], {}, date(2026, 11, 10)) == data_quality.DataQualityCounts()


def test_a_lost_source_is_not_an_old_one_to_measure_again():
    today = date(2026, 11, 10)
    sources = [Source("Co-60", 1, ref_date=date(1900, 1, 1), status=s) for s in ("in_use", "disused", "lost", "stolen")]
    assert data_quality.summarize([Facility("Fictional A", 32, 13, sources=sources)], {}, today).old_sources == 2
