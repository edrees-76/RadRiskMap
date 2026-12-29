"""The period of a report, and the report on the inspections and corrective actions in it."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QDate

from radriskmap.core.period import KINDS, period
from radriskmap.core.selection import Selection
from radriskmap.gui import audit_text, data_commands, facility_report, i18n, inspections_report, report_choice
from radriskmap.gui.report_choice import Choice
from radriskmap.gui.report_page import KINDS as KINDS_ON_PAGE
from test_gui_smoke import _three_facilities, window  # noqa: F401

TODAY = date.today()


# ------------------------------------------------------------------ the period
@pytest.mark.parametrize("kind, start, end", [
    ("quarter", "2028-01-01", "2028-02-29"), ("last_quarter", "2027-10-01", "2027-12-31"),
    ("year", "2028-01-01", "2028-02-29"), ("last_year", "2027-01-01", "2027-12-31"),
    ("months", "2027-03-01", "2028-02-29")])
def test_a_period_ends_today_at_the_latest(kind, start, end):
    p = period(kind, date(2028, 2, 29))
    assert (p.kind, p.start.isoformat(), p.end.isoformat()) == (kind, start, end)


def test_two_dates_in_any_order():
    p = period("own", date(2026, 6, 1), date(2026, 5, 31), date(2026, 5, 1))
    assert (p.start, p.end) == (date(2026, 5, 1), date(2026, 5, 31))
    assert [p.holds(d) for d in ("2026-04-30", "2026-05-01", "2026-05-31T23:59:59", "2026-06-01", "")] == [
        False, True, True, False, False]
    assert period("own", date(2026, 6, 1), date(2027, 1, 1), date(2026, 5, 1)).end == date(2026, 6, 1)
    with pytest.raises(ValueError):
        period("own", TODAY)


# ------------------------------------------------------------------ the report
@pytest.fixture(params=["en", "ar"])
def lang(request):
    with i18n.speaking(request.param):
        yield request.param


def day(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


@pytest.fixture
def follow_up(window):  # noqa: F811
    """Big: inspected twice, 400 and 20 days ago.  Small: 300 days ago.  Empty: never."""
    big, small, empty = _three_facilities(window)
    db = window.db
    big, small = db.save(replace(big, city="Tripoli")), db.save(replace(small, city="Zawiya"))

    def visit(fac, ago, found, actions=()):
        db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": day(ago), "inspector": f"INSPECTOR{ago}",
                            "security_found": found, "findings": f"FINDING{ago}"}, list(actions))

    def action(text, due, status):
        return {"description": text, "responsible": "RESPONSIBLE", "due": due, "status": status, "note": "EVIDENCE"}

    visit(big, 400, "inadequate", [action("OLD LATE", day(100), "open"), action("OLD DONE", day(200), "done")])
    visit(big, 20, "partial", [action("NEW OPEN", day(-30), "in_progress")])
    visit(small, 300, "adequate", [action("VERIFIED", day(200), "verified")])
    # the program stamps today: these steps were taken earlier
    db.con.execute("UPDATE actions SET done_date=? WHERE description='OLD DONE'", (day(10),))
    db.con.execute("UPDATE actions SET done_date=?, verified_date=?, verified_by='VERIFIER' WHERE description='VERIFIED'",
                   (day(250), day(240)))
    window.refresh()
    return big, small, empty


def made(window, since=30, until=0, **choice):  # noqa: F811
    when = period("own", TODAY, TODAY - timedelta(days=since), TODAY - timedelta(days=until))
    return inspections_report.chosen(window, Choice(i18n.language(), period=when, **choice))


def text(rep) -> str:
    return "".join(inspections_report.parts(rep))


def test_only_what_happened_in_the_period_is_listed(window, follow_up, lang):  # noqa: F811
    rep = made(window)
    assert [v["date"] for v in rep.visits] == [day(20)]
    assert [a["description"] for a in rep.finished] == ["OLD DONE"]  # required long before, done in the period
    assert [a["description"] for a in rep.overdue] == ["OLD LATE"]  # today, whenever it was required
    assert [f.name for f, _ in rep.missed] == ["Fictional empty", "Fictional small"]  # never comes first
    out = text(rep)
    assert "FINDING20" in out and "FINDING400" not in out and "NEW OPEN" not in out and out.count("<h2>") == 5
    assert inspections_report.t("never") in out and day(300) in out

    wide = made(window, since=500)
    assert [v["date"] for v in wide.visits] == [day(400), day(300), day(20)]
    assert [a["description"] for a in wide.finished] == ["VERIFIED", "OLD DONE"]
    assert [f.name for f, _ in wide.missed] == ["Fictional empty"]
    # done in the period and verified after it: both dates are told
    early = made(window, since=260, until=245)
    assert [a["description"] for a in early.finished] == ["VERIFIED"] and day(250) in text(early) and day(240) in text(early)


def test_the_figures_count_the_period_and_today(window, follow_up):  # noqa: F811
    def figures(rep) -> dict[str, int]:
        import re
        cells = re.findall(r"<td align='\w+'>([^<]+)</td><td align='center'><b>([\d,]+)</b></td>", inspections_report._numbers(rep))
        names = {inspections_report.t(k): k for k in inspections_report._T["en"] if k.startswith("n_")}
        return {names[a]: int(b) for a, b in cells}

    with i18n.speaking("en"):
        assert figures(made(window)) == {
            "n_facilities": 3, "n_visits": 1, "n_visited": 1, "n_not": 2, "n_asked": 1, "n_done": 1, "n_verified": 0,
            "n_due": 2, "n_never": 1, "n_pending": 2, "n_late": 1, "n_waiting": 1}
        part = figures(made(window, since=500, selection=Selection(cities=frozenset({"Zawiya"}))))
        assert (part["n_facilities"], part["n_visits"], part["n_verified"], part["n_pending"]) == (1, 1, 1, 0)


@pytest.mark.parametrize("box, gone", [
    ("people", ["INSPECTOR", "RESPONSIBLE", "VERIFIER", "admin"]), ("notes", ["FINDING", "EVIDENCE"]),
    ("security", ["adequate", "partial"]), ("risk", ["level", "next"])])
def test_an_item_left_out_is_nowhere_in_the_report(window, follow_up, lang, box, gone):  # noqa: F811
    words = {"adequate": i18n.enum("adequate"), "partial": i18n.enum("partial"),
             "level": inspections_report.t("c_level"), "next": inspections_report.t("c_next")}
    everything = text(made(window, since=500))
    assert not [w for w in gone if w != "admin" and words.get(w, w) not in everything]
    body, _, end = text(made(window, since=500, hidden=frozenset({box}))).rpartition("<p><b>")
    assert not [w for w in gone if words.get(w, w) in body]
    assert report_choice.t(box) in end and "Fictional big" in body and "OLD LATE" in body


def test_the_next_inspection_does_not_tell_what_is_left_out(window, follow_up, lang):  # noqa: F811
    big = follow_up[0]
    for box in ("risk", "security", "incidents"):
        choice = Choice(lang, Selection(facilities=frozenset({big.id})), frozenset({box}))
        assert facility_report.t("next") not in facility_report.body(facility_report.chosen(window, choice).file(0))
    choice = Choice(lang, Selection(facilities=frozenset({big.id})))
    assert facility_report.t("next") in facility_report.body(facility_report.chosen(window, choice).file(0))


def test_facilities_that_were_deleted_are_counted_not_listed(window, follow_up, lang):  # noqa: F811
    window.db.delete(follow_up[1].id)
    window.refresh()
    rep = made(window, since=500)
    assert rep.gone == 1 and i18n.counted(1, "inspection") in text(rep) and "FINDING300" not in text(rep)
    assert made(window, since=500, selection=Selection(cities=frozenset({"Tripoli"}))).gone == 0


def test_an_inspection_dated_in_the_future_is_not_one_yet(window, follow_up):  # noqa: F811
    empty = follow_up[2]
    window.db.save_inspection({"facility_id": empty.id, "facility": empty.name, "date": day(-10)}, [])
    rep = made(window, since=500)
    assert len(rep.visits) == 3 and empty.id not in rep.last


def test_empty_lists_say_so(window, lang):  # noqa: F811
    out = text(made(window))
    assert inspections_report.t("nothing") in out and "<h2>" not in out
    _three_facilities(window)
    out = text(made(window))
    for key in ("no_visits", "no_finished", "no_late"):
        assert inspections_report.t(key) in out


# ------------------------------------------------------------------ on the page
def test_the_period_is_chosen_on_the_page_and_logged(window, follow_up, tmp_path, monkeypatch, qtbot):  # noqa: F811
    names, out = [], tmp_path / "inspections.pdf"
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: names.append(a[2]) or (str(out), ""))
    monkeypatch.setattr(data_commands.QMessageBox, "information", lambda *a: None)
    window.show_report()
    page = window.pages["report"]
    assert not page.period_field.isVisible() and page.choice().period is None
    page.kinds.setCurrentIndex(KINDS_ON_PAGE.index("inspections"))
    assert page.period_field.isVisible() and not page.dates.isVisible() and not page.place_field.isVisible()
    assert [page.period.itemData(i) for i in range(page.period.count())] == list(KINDS)
    assert page.choice().period == period("year", TODAY)
    page.period.setCurrentIndex(page.period.findData("own"))
    since = TODAY - timedelta(days=40)
    page.since.setDate(QDate(since.year, since.month, since.day))
    assert page.dates.isVisible()
    choice = page.choice()
    assert (choice.period.start, choice.period.end) == (since, TODAY)
    qtbot.waitUntil(lambda: not page._timer.isActive() and page._shown[4] == choice, timeout=10000)
    assert "FINDING20" in page.view.toPlainText() and "FINDING300" not in page.view.toPlainText()
    page.b_save.click()
    assert out.read_bytes().startswith(b"%PDF") and f"inspections_{since}_{TODAY}_" in names[0]
    entry = window.db.audit(1)[0]
    assert json.loads(entry["details"])["period"] == [since.isoformat(), TODAY.isoformat()]
    assert since.isoformat() in audit_text.details_text(entry["action"], entry["target"], entry["details"])

    draft = page.draft()
    window._drop_pages()
    window.show_report()
    fresh = window.pages["report"]
    fresh.set_draft(draft)
    assert fresh.choice() == choice
    fresh.kinds.setCurrentIndex(0)
    assert fresh.choice().period is None and not fresh.dates.isVisible()
