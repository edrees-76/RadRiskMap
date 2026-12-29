"""The period that is compared with, and the report on what changed in a period."""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import QDate

from radriskmap.core.model import Source
from radriskmap.core.months import MonthFigure, month_figures
from radriskmap.core.period import COMPARED, Period, compared, period
from radriskmap.core.selection import Selection
from radriskmap.gui import audit_text, changes_report, data_commands, i18n, report_choice
from radriskmap.gui.report_choice import Choice
from radriskmap.gui.report_page import KINDS as KINDS_ON_PAGE
from test_gui_smoke import _three_facilities, window  # noqa: F401

TODAY = date.today()


# ------------------------------------------------------------------ the compared period
@pytest.mark.parametrize("p, before, year_before", [
    (period("quarter", date(2026, 12, 29)), ("2026-07-01", "2026-09-30"), ("2025-10-01", "2025-12-29")),
    (period("last_quarter", date(2026, 2, 3)), ("2025-07-01", "2025-09-30"), ("2024-10-01", "2024-12-31")),
    (period("year", date(2026, 5, 4)), ("2025-01-01", "2025-12-31"), ("2025-01-01", "2025-05-04")),
    (period("last_year", date(2026, 5, 4)), ("2024-01-01", "2024-12-31"), ("2024-01-01", "2024-12-31")),
    (period("months", date(2026, 5, 4)), ("2024-05-05", "2025-05-04"), ("2024-05-05", "2025-05-04")),
    # whole months are compared with as many whole months, other days with as many days
    (Period("own", date(2026, 3, 1), date(2026, 4, 30)), ("2026-01-01", "2026-02-28"), ("2025-03-01", "2025-04-30")),
    (Period("own", date(2025, 2, 1), date(2025, 2, 28)), ("2025-01-01", "2025-01-31"), ("2024-02-01", "2024-02-29")),
    (Period("own", date(2026, 3, 10), date(2026, 3, 19)), ("2026-02-28", "2026-03-09"), ("2025-03-10", "2025-03-19"))])
def test_the_compared_period(p, before, year_before):
    for kind, days in (("previous", before), ("year_before", year_before)):
        c = compared(kind, p)
        assert (c.kind, c.start.isoformat(), c.end.isoformat()) == (kind, *days)


def test_own_dates_to_compare_with():
    p = period("year", TODAY)
    assert compared("own", p, date(2020, 2, 1), date(2020, 1, 1)) == Period("own", date(2020, 1, 1), date(2020, 2, 1))
    with pytest.raises(ValueError):
        compared("own", p)


# ------------------------------------------------------------------ the report
@pytest.fixture(params=["en", "ar"])
def lang(request):
    with i18n.speaking(request.param):
        yield request.param


def day(n: int) -> date:
    return TODAY - timedelta(days=n)


def moment(n: int) -> str:
    return f"{day(n)}T10:00:00"


@pytest.fixture
def register(window):  # noqa: F811
    """Three facilities recorded 300 days ago; the changes of the tests are made today."""
    big, small, empty = _three_facilities(window)
    db = window.db
    numbered = [replace(s, serial=f"BIG-{i}") for i, s in enumerate(big.sources)]
    big, small = db.save(replace(big, city="Tripoli", sources=numbered)), db.save(replace(small, city="Zawiya"))
    db.con.execute("UPDATE audit SET ts=?", (moment(300),))
    db.con.execute("UPDATE source_events SET ts=?", (moment(300),))
    db.con.execute("DELETE FROM months")
    db.con.execute("DELETE FROM month_figures")
    window.refresh()
    return big, small, empty


def made(window, since=20, until=0, **choice):  # noqa: F811
    when = Period("own", day(since), day(until))
    choice.setdefault("compare", Period("own", day(120), day(100)))
    return changes_report.chosen(window, Choice(i18n.language(), period=when, **choice))


def text(rep) -> str:
    return "".join(changes_report.parts(rep))


def numbers(rep) -> dict[str, tuple[str, str, str]]:
    """The rows of the first table: this period, the compared one, the difference."""
    out = {}
    for row in re.findall(r"<tr>(.*?)</tr>", changes_report._numbers(rep)):
        cells = [re.sub(r"<[^>]+>|[\u2066\u2069]", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row)]
        if len(cells) == 4:
            out[cells[0]] = tuple(cells[1:])
    return out


def test_what_happened_is_counted_and_listed(window, register):  # noqa: F811
    big, small, empty = register
    db = window.db
    moving = big.sources[0]
    db.save(replace(big, sources=big.sources[1:]))
    db.save(replace(small, sources=[*small.sources, replace(moving, id=None)]))
    db.save(replace(empty, sources=[Source("Cs-137", 5, "GBq", date(2020, 1, 1), serial="NEW-1"),
                                    Source("Cs-137", 5, "GBq", date(2020, 1, 1))]))
    new = db.save(replace(empty, id=None, name="Brand new", city="Sirte", sources=[]))
    window.refresh()
    with i18n.speaking("en"):
        rep = made(window)
        found = numbers(rep)
        assert found["Facilities added"] == ("1", "0", "+1") and found["Facilities deleted"] == ("0", "0", "0")
        assert found["Changes to facility records"][0] == "3"
        assert found["Sources added"][0] == "2"
        # from one facility to another is one change, not a removal as well
        assert found["Sources moved to another facility"][0] == "1" and found["Sources removed"][0] == "0"
        out = text(rep)
        assert "Brand new" in out and f"moved here from {i18n.isolated(big.name)}" in out and "NEW-1" in out and "×2" in out
        # seen from the facility it left
        left = text(made(window, selection=Selection(facilities=frozenset({big.id}))))
        assert f"moved to {i18n.isolated(small.name)}" in left and "NEW-1" not in left
        # two weeks later in another period: nothing
        quiet = made(window, since=200, until=150)
        assert not quiet.changes and changes_report.t("no_sources") in text(quiet)
    db.delete(new.id)
    window.refresh()
    with i18n.speaking("en"):
        assert numbers(made(window))["Facilities deleted"] == ("1", "0", "+1")


def test_before_the_first_record_nothing_is_known(window, register, lang):  # noqa: F811
    rep = made(window, compare=Period("own", day(700), day(600)))
    found = numbers(rep)
    assert found[changes_report.t("fac_created")] == ("0", changes_report.t("unknown"), "—")
    assert found[changes_report.t("added")][1] == changes_report.t("unknown")
    assert found[changes_report.t("visits")] == ("0", "0", "0")  # inspections carry their own date
    assert changes_report.t("log_from", d=day(300)) in text(rep)
    assert changes_report.t("log_from", d=day(300)) not in text(made(window))


# ------------------------------------------------------------------ how the register was
def month_of(d: date) -> str:
    return f"{d:%Y-%m}"


def test_the_state_comes_from_the_figures_of_the_month(window, register):  # noqa: F811
    db, figures = window.db, month_figures(window.items)
    big, small, _ = register

    def at(d: date, selection=None):
        selection = selection or Selection()
        return changes_report.standing(window, d, selection, {f.id for f, _ in selection.of(window.items)}, date(2026, 6, 15))

    assert at(date(2026, 6, 15)).source == ("today", "2026-06-15")
    assert at(date(2026, 3, 31)) is None
    old = [replace(m, level="low", sources=9) for m in figures if m.facility_id != small.id]
    gone = MonthFigure(999, "Gone", "Tripoli", "medical", "high", 6, 2, 4)
    db.keep_month("2026-03", [*old, gone], "w")
    db.con.execute("UPDATE months SET taken='2026-03-20'")
    then = at(date(2026, 3, 31))
    assert then.source == ("month", "2026-03") and then.numbers["facilities"] == 3 and then.numbers["high"] == 1
    # on the 10th the figures of March were not there yet, and February was not kept
    assert at(date(2026, 3, 10)) is None
    db.keep_month("2026-02", figures, "w")
    assert at(date(2026, 3, 10)).source == ("month", "2026-02")
    assert at(date(2026, 4, 30)) is None  # a month without the program stays unknown
    # a city counts what was in it then, other conditions follow the facilities of today
    assert set(at(date(2026, 3, 31), Selection(cities=frozenset({"Tripoli"}))).figures) == {big.id, 999}
    assert set(at(date(2026, 3, 31), Selection(facilities=frozenset({big.id}))).figures) == {big.id}


def test_a_quarterly_review_tells_the_figures_of_the_whole_country_only(window, register):  # noqa: F811
    now = {"facilities": 70, "sources": 200, "unranked": 1, "levels": {"low": 1, "medium": 2, "high": 3, "very_high": 4}}
    for year, snapshot in ((2026, {"computed": "2026-04-06", "now": now}), (2025, {"computed": "2025-04-01"})):
        window.db.save_review({"year": year, "quarter": 1, "period_start": f"{year}-01-01", "period_end": f"{year}-03-31",
                               "snapshot": json.dumps(snapshot)})
    today = date(2026, 12, 1)
    got = changes_report.standing(window, date(2026, 3, 31), Selection(), set(), today)
    assert got.source == ("review", "2026-04-06") and got.numbers["facilities"] == 70 and got.numbers["very_high"] == 4
    part = Selection(cities=frozenset({"Tripoli"}))
    assert changes_report.standing(window, date(2026, 3, 31), part, set(), today) is None
    assert changes_report.standing(window, date(2025, 3, 31), Selection(), set(), today) is None  # without figures
    assert changes_report.standing(window, date(2026, 8, 31), Selection(), set(), today) is None  # too far away


def test_a_changed_level_is_listed_with_the_reason_to_doubt(window, register, lang):  # noqa: F811
    big, small, _ = register
    start = day(70)
    old = [replace(m, level="low" if m.facility_id == big.id else m.level) for m in month_figures(window.items)]
    before = start - timedelta(days=1)
    window.db.keep_month(month_of(before), old, "other weights")
    window.db.con.execute("UPDATE months SET taken=?", (f"{before:%Y-%m}-01",))
    rep = made(window, since=70)
    section = text(rep).partition(changes_report.t("h_levels"))[2]
    now = next(r.level for f, r in window.items if f.id == big.id)
    assert big.name in section and i18n.level("low") in section and i18n.level(now) in section
    assert small.name not in section.partition("<h2>")[0] and changes_report.t("weights") in section
    assert changes_report.t("levels_unknown") in text(made(window, since=1000))


# ------------------------------------------------------------------ parts, imports, deleted facilities
def test_a_deleted_facility_is_counted_where_its_figures_place_it(window, register, lang):  # noqa: F811
    big, small, empty = register
    db, tripoli = window.db, Selection(cities=frozenset({"Tripoli"}))
    db.keep_month("2020-01", [m for m in month_figures(window.items) if m.facility_id == big.id], "w")
    db.save_inspection({"facility_id": big.id, "facility": big.name, "date": day(5).isoformat()}, [])
    db.delete(big.id)
    window.refresh()
    rep = made(window, selection=tripoli)
    assert len(rep.listed("facility_delete")) == 1 and rep.undecided == 0 and big.name in text(rep)
    assert changes_report.t("deleted_too", n=i18n.counted(1, "inspection")) in text(rep)
    assert not made(window, selection=Selection(cities=frozenset({"Zawiya"}))).listed("facility_delete")
    db.con.execute("DELETE FROM month_figures")
    rep = made(window, selection=tripoli)  # nobody knows any more in which city it was
    assert not rep.listed("facility_delete") and rep.undecided >= 2
    assert changes_report.t("undecided", n=i18n.counted(rep.undecided, "record")) in text(rep)
    assert len(made(window).listed("facility_delete")) == 1


def test_an_import_is_counted_for_the_whole_register_only(window, register, lang):  # noqa: F811
    window.db.log("import_register", "7", "file.xlsx")
    name = changes_report.t("fac_created")
    rep = made(window)
    assert numbers(rep)[name][0] == "7" and changes_report.t("imported", n=i18n.counted(7, "facility")) in text(rep)
    assert changes_report.t("no_created") not in text(rep)
    part = made(window, selection=Selection(cities=frozenset({"Tripoli"})))
    assert numbers(part)[name][0] == changes_report.t("unknown")
    assert changes_report.t("imported_part", n=i18n.counted(7, "facility")) in text(part)


# ------------------------------------------------------------------ what is left out
@pytest.fixture
def stolen(window, register):  # noqa: F811
    """A source added and stolen in the period."""
    big = register[0]
    fac = window.db.save(replace(big, sources=[*big.sources, Source("Ir-192", 2, "TBq", date(2026, 1, 1), serial="STOLEN-9")]))
    window.db.report_incident(fac, fac.sources[-1], "stolen", datetime.now() - timedelta(hours=1), 32.0, 13.0,
                              location_note="PLACE", circumstances="CIRCUMSTANCES")
    window.db.save_inspection({"facility_id": big.id, "facility": big.name, "date": day(3).isoformat(),
                               "inspector": "INSPECTOR", "security_found": "inadequate", "findings": "FINDING"}, [])
    window.refresh()


@pytest.mark.parametrize("box, gone", [
    ("incidents", ["STOLEN-9", "Ir-192", "CIRCUMSTANCES", "INC-", "stolen"]), ("serials", ["STOLEN-9"]),
    ("notes", ["CIRCUMSTANCES"]), ("security", ["inadequate"]), ("risk", ["high"])])
def test_an_item_left_out_is_nowhere_in_the_report(window, stolen, lang, box, gone):  # noqa: F811
    words = {"stolen": i18n.enum("stolen"), "inadequate": i18n.enum("inadequate"), "high": changes_report.t("c_level")}
    everything = text(made(window))
    assert not [w for w in gone if words.get(w, w) not in everything]
    assert "PLACE" not in everything and "INSPECTOR" not in everything and "FINDING" not in everything
    body, _, end = text(made(window, hidden=frozenset({box}))).rpartition("<p><b>")
    assert not [w for w in gone if words.get(w, w) in body]
    assert report_choice.t(box) in end


def test_an_empty_register(window, lang):  # noqa: F811
    window.db.con.execute("DELETE FROM audit")
    out = text(made(window))
    assert changes_report.t("nothing") in out and "<h2>" not in out


# ------------------------------------------------------------------ on the page
def test_the_comparison_is_chosen_on_the_page_and_logged(window, register, tmp_path, monkeypatch, qtbot):  # noqa: F811
    names, out = [], tmp_path / "changes.pdf"
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: names.append(a[2]) or (str(out), ""))
    monkeypatch.setattr(data_commands.QMessageBox, "information", lambda *a: None)
    window.show_report()
    page = window.pages["report"]
    page.kinds.setCurrentIndex(KINDS_ON_PAGE.index("inspections"))
    assert not page.compare_field.isVisible() and page.choice().compare is None
    page.kinds.setCurrentIndex(KINDS_ON_PAGE.index("changes"))
    assert page.compare_field.isVisible() and not page.dates2.isVisible()
    assert [page.compare.itemData(i) for i in range(page.compare.count())] == list(COMPARED)
    when = period("quarter", TODAY)
    assert page.choice().period == when and page.choice().compare == compared("previous", when)
    page.period.setCurrentIndex(page.period.findData("last_year"))
    page.compare.setCurrentIndex(page.compare.findData("year_before"))
    page.compare.setCurrentIndex(page.compare.findData("own"))  # starts with what was compared until now
    c = page.choice().compare
    assert page.dates2.isVisible() and (c.start, c.end) == (date(TODAY.year - 2, 1, 1), date(TODAY.year - 2, 12, 31))
    page.since2.setDate(QDate(TODAY.year - 2, 6, 1))
    choice = page.choice()
    assert choice.compare == Period("own", date(TODAY.year - 2, 6, 1), date(TODAY.year - 2, 12, 31))
    qtbot.waitUntil(lambda: not page._timer.isActive() and page._shown[4] == choice, timeout=10000)
    assert f"{TODAY.year - 2}-06-01" in page.view.toPlainText()
    page.b_save.click()
    assert out.read_bytes().startswith(b"%PDF") and f"changes_{TODAY.year - 1}-01-01_{TODAY.year - 1}-12-31_" in names[0]
    entry = window.db.audit(1)[0]
    assert json.loads(entry["details"])["compared"] == [f"{TODAY.year - 2}-06-01", f"{TODAY.year - 2}-12-31"]
    assert f"{TODAY.year - 2}-06-01" in audit_text.details_text(entry["action"], entry["target"], entry["details"])

    draft = page.draft()
    window._drop_pages()
    window.show_report()
    fresh = window.pages["report"]
    fresh.set_draft(draft)
    assert fresh.choice() == choice
    fresh.kinds.setCurrentIndex(0)
    assert fresh.choice().compare is None and not fresh.dates2.isVisible()
