from datetime import date

import pytest

from radriskmap import export
from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess


def facilities():
    empty = Facility("EMPTY SHOULD NOT RANK", 32, 13, security="inadequate", threat="high", incidents=True, id=1)
    occupied = Facility("Fictional registered source", 32, 13,
                        sources=[Source("Co-60", 1, ref_date=date(2020, 1, 1))], id=2)
    return empty, occupied


def test_empty_is_unranked_without_changing_approved_scoring():
    empty, occupied = facilities()
    empty_result = assess(empty)
    items = [(empty, empty_result), (occupied, assess(occupied))]
    assert export.ranked(items) == [items[1]]
    assert empty_result.category is None
    assert (empty_result.consequence, empty_result.likelihood, empty_result.level) == (2, 5, "high")
    assert len(items) == 2 and empty.sources == []


def test_sources_remain_ranked_when_disused_or_decayed_to_zero():
    occupied = Facility("Fictional decayed source", 32, 13,
                        sources=[Source("F-18", 1, ref_date=date(1970, 1, 1), status="disused")])
    item = (occupied, assess(occupied))
    assert item[1].aggregate_ad == 0
    assert export.ranked([item]) == [item]


@pytest.mark.parametrize("kind", ["csv", "geojson", "kml"])
def test_ranked_exports_omit_empty_register_entries(kind, tmp_path, monkeypatch):
    empty, occupied = facilities()
    monkeypatch.setattr(export, "_sites", lambda *a: {})
    monkeypatch.setattr(export, "population_within", lambda *a: 0)
    path = tmp_path / f"ranked.{kind}"
    getattr(export, f"to_{kind}")([(empty, assess(empty)), (occupied, assess(occupied))], path)
    text = path.read_text(encoding="utf-8-sig")
    assert empty.name not in text and occupied.name in text


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_report_separates_empty_facilities_from_rankings(lang, monkeypatch):
    from radriskmap.gui import report
    from radriskmap.gui.i18n import language, set_language, tr
    old_language = language()
    set_language(lang)
    monkeypatch.setattr(report, "sites_summary", lambda *a: ([], []))
    monkeypatch.setattr(report, "population_within", lambda *a: 0)
    try:
        empty, occupied = facilities()
        rep = report.Report([(empty, assess(empty)), (occupied, assess(occupied))], RiskConfig())
        text = "".join(report.parts(rep))
        ranked_section = text.split(">2. ", 1)[1].split(">3. ", 1)[0]
        assert empty.name not in ranked_section and occupied.name in ranked_section
        assert empty.name in text and tr("empty_unranked") in text
    finally:
        set_language(old_language)
