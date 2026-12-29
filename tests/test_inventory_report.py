"""The inventory of the sources and the reports page: parts of the register, items left out, language."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess
from radriskmap.core.selection import Selection
from radriskmap.gui import app, audit_text, i18n, inventory_report, report, report_choice
from radriskmap.gui.report_choice import Choice

TODAY = date.today()


@pytest.fixture(params=["en", "ar"])
def lang(request, monkeypatch):
    app.QApplication.instance() or app.QApplication([])
    monkeypatch.setattr(report, "sites_summary", lambda *a: (["SITES"], ["NEAR"]))
    old = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(old)


def register():
    facilities = [
        Facility("Zeta", 32.123456, 13.654321, type="medical", operator="Ministry", city="Tripoli", id=1, security="partial",
                 threat="high", incidents=True, notes="Key at the <gate>", sources=[
                     Source("Cs-137", 0.002, ref_date=TODAY, serial="SN-1"),
                     Source("Co-60", 5000, ref_date=TODAY, serial="SN-2"),
                     Source("Ir-192", 3, ref_date=TODAY, serial="SN-GONE", status="stolen")]),
        Facility("Alpha", 31, 14, type="industrial", city="Tripoli", id=2, sources=[Source("Cs-137", 0.004, ref_date=TODAY)]),
        Facility("Only gone", 30, 15, city="Benghazi", id=3, sources=[Source("Ir-192", 1, ref_date=TODAY, status="lost")]),
        Facility("Empty", 29, 16, id=4),
    ]
    return [(f, assess(f)) for f in facilities]


def inventory(**choice) -> str:
    return "".join(inventory_report.parts(inventory_report.Inventory.of(register(), Choice(i18n.language(), **choice))))


def test_everything_is_shown_until_it_is_left_out(lang):
    text = inventory()
    for word in ("SN-1", "SN-2", "SN-GONE", "32.12346", "Key at the &lt;gate&gt;", "Ministry", "2 GBq", "5000 TBq",
                 i18n.enum("stolen"), i18n.enum("lost"), i18n.enum("partial"), i18n.level(register()[0][1].level)):
        assert word in text, word
    assert "Empty" not in text and i18n.counted(1, "facility") in text  # said, not listed
    assert text.index("Only gone") < text.index("Alpha") < text.index("Zeta")  # by city and name, not by risk
    assert report_choice.t("left_out", what="")[:10] not in text


@pytest.mark.parametrize("box, gone", [
    ("serials", ["SN-1", "SN-2"]), ("location", ["32.12"]), ("notes", ["Key at"]),
    ("security", ["partial"]), ("risk", ["level"]), ("incidents", ["SN-GONE", "Only gone", "stolen", "lost"])])
def test_an_item_left_out_is_nowhere_and_is_named_at_the_end(lang, box, gone):
    text = inventory(hidden=frozenset({box}))
    names = {"partial": i18n.enum("partial"), "stolen": i18n.enum("stolen"), "lost": i18n.enum("lost"),
             "level": i18n.level(register()[0][1].level)}
    body, _, end = text.rpartition("<p><b>")
    assert not [word for word in gone if names.get(word, word) in body]
    assert report_choice.t(box) in end
    assert "Zeta" in body and "Tripoli" in body


def test_the_inventory_of_a_part_lists_only_matching_sources(lang):
    text = inventory(selection=Selection(nuclides=frozenset({"Cs-137"})), decimals=2)
    assert "SN-1" in text and "SN-2" not in text and "Ir-192" not in text
    assert "32.12 " in text and "32.123" not in text
    assert f"{report_choice.t('nuclides')}: " in text and "Cs-137" in text
    nothing = inventory(selection=Selection(cities=frozenset({"Nowhere"})))
    assert inventory_report.t("nothing") in nothing and "<h2>" not in nothing


def test_the_totals_add_up(lang):
    sources = [s for f, _ in register() for s in f.sources]
    text = inventory_report._totals(sources)
    assert "<b>5</b>" in text and "6 GBq" in text  # five sources; the two of Cs-137 together
    assert [inventory_report.activity_text(v).strip("\u2066\u2069") for v in (12345, 1.5, 0.0123, 4.5e-6, 2e-9, 0)] == [
        "12345 TBq", "1.5 TBq", "12.3 GBq", "4.5 MBq", "2 kBq", "0 kBq"]


def test_the_national_report_leaves_out_what_was_chosen(lang):
    def text(**choice) -> str:
        rep = report.Report(register(), RiskConfig(), now={"incidents_open": 2}, full=True,
                            choice=Choice(lang, full=True, **choice))
        return "".join(report.parts(rep))

    everything = text()
    assert all(w in everything for w in ("SN-1", "SN-GONE", "32.12346", "SITES", "src='map'", report.t("incidents_open")))
    assert "SN-1" not in text(hidden=frozenset({"serials"}))
    place = text(hidden=frozenset({"location"}))
    # neither the map nor what lies around gives the place away, and the sections are still numbered in order
    assert not [w for w in ("32.12", "SITES", "NEAR", "src='map'") if w in place] and "<h2>4. " in place
    gone = text(hidden=frozenset({"incidents"})).rpartition("<p><b>")[0]  # without the closing line
    assert "SN-GONE" not in gone and i18n.enum("stolen") not in gone and report.t("incidents_open") not in gone
    line = i18n.tr("rep_fac_line").split(" · ")
    threat = next(p for p in line if "{threat}" in p).split("{")[0]
    # the method lists the weights of the threat levels, not those of a facility
    facility = report._facility
    rep = report.Report(register(), RiskConfig(), choice=Choice(lang, hidden=frozenset({"threat"}), full=True))
    assert threat not in facility(rep, 1, *rep.items[0])
    rep.choice = Choice(lang, full=True)
    assert threat in facility(rep, 1, *rep.items[0])


# ------------------------------------------------------------------ in the main window
from test_gui_smoke import _three_facilities, window  # noqa: E402, F401


@pytest.fixture
def page(window, qtbot):  # noqa: F811
    big, small, _ = _three_facilities(window)
    window.db.save(replace(big, city="Tripoli", type="medical"))
    window.db.save(replace(small, city="Zawiya"))
    window.refresh()
    window.show_report()
    page = window.pages["report"]
    qtbot.waitUntil(lambda: page._shown is not None, timeout=10000)
    return page


def drawn(page, qtbot) -> str:
    qtbot.waitUntil(lambda: not page._timer.isActive() and page._shown[4] == page.choice(), timeout=10000)
    return page.view.toPlainText()


def test_the_preview_follows_every_choice(page, qtbot):
    page.kinds.setCurrentIndex(1)
    assert "Fictional big" in drawn(page, qtbot)
    page.part.fields["cities"].open()
    box = page.part.fields["cities"].list
    row = next(box.item(i) for i in range(box.count()) if box.item(i).text() == i18n.isolated("Zawiya"))
    box.toggle(row)
    page.part.fields["cities"].popup.close()
    text = drawn(page, qtbot)
    assert "Fictional small" in text and "Fictional big" not in text
    assert page.part.selection() == Selection(cities=frozenset({"Zawiya"}))
    other = 1 - page.languages.currentIndex()
    before = i18n.language()
    page.languages.setCurrentIndex(other)
    assert drawn(page, qtbot) != text and i18n.language() == before  # only the report changes its language
    page.reset.click()
    assert not page.part.selection().used and "Fictional big" in drawn(page, qtbot)


def test_another_report_starts_with_everything_shown(page, qtbot):
    page.kinds.setCurrentIndex(1)
    page.boxes["risk"].setChecked(False)
    page.place.setCurrentIndex(page.place.findData("hidden"))
    assert page.choice().hidden == {"risk", "location"}
    assert not page.part.fields["levels"].isEnabled()  # what is not mentioned is no condition either
    page.kinds.setCurrentIndex(0)
    page.versions.setCurrentIndex(1)
    assert page.choice().hidden == frozenset() and page.choice().decimals == 2
    assert not page.boxes["risk"].isVisible() and page.boxes["threat"].isVisible()
    page.versions.setCurrentIndex(0)
    assert not page.place_field.isVisible() and page.boxes["incidents"].isVisible()


def test_what_is_chosen_survives_a_new_window(page, window):  # noqa: F811
    assert page.draft() is None
    page.kinds.setCurrentIndex(1)
    page.boxes["notes"].setChecked(False)
    page.part.set_selection(Selection(cities=frozenset({"Tripoli"})))
    choice = page.choice()
    draft = page.draft()
    window._drop_pages()
    window.show_report()
    fresh = window.pages["report"]
    fresh.set_draft(draft)
    assert fresh.kind == "inventory" and fresh.choice() == choice


def test_a_page_that_was_left_draws_nothing_until_it_is_opened_again(page, window, qtbot):  # noqa: F811
    page.boxes["incidents"].setChecked(False)
    assert page._timer.isActive()
    window.tabs.setCurrentWidget(window.map)  # at once, before the preview was drawn
    assert not page._timer.isActive() and page._shown[4].shows("incidents")
    window.show_report()
    qtbot.waitUntil(lambda: page._shown[4] == page.choice(), timeout=10000)
    assert not page._shown[4].shows("incidents")
    page.boxes["incidents"].setChecked(True)
    window._closing_for = "rebuild"
    window.close()
    assert not page._timer.isActive()  # the database is closed next


def test_saving_and_printing_are_logged_with_what_was_left_out(page, window, tmp_path, monkeypatch):  # noqa: F811
    from radriskmap.gui import data_commands, paper
    out = tmp_path / "inventory.pdf"
    names, said = [], []
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: names.append(a[2]) or (str(out), ""))
    monkeypatch.setattr(data_commands.QMessageBox, "information", lambda *a: said.append(a[2]))
    page.kinds.setCurrentIndex(1)
    page.boxes["serials"].setChecked(False)
    page.languages.setCurrentIndex([*i18n.LANGUAGES].index("en"))
    page.part.set_selection(Selection(cities=frozenset({"Tripoli"})))
    page.b_save.click()
    assert out.read_bytes().startswith(b"%PDF") and names[0].endswith("radriskmap_inventory_en.pdf") and len(said) == 1
    entry = window.db.audit(1)[0]
    details = {"report": "inventory", "language": "en", "facilities": 1, "selection": {"cities": ["Tripoli"]},
               "hidden": ["serials"], "coordinates": "exact", "decimal_places": None}
    assert entry["action"] == "report_pdf" and json.loads(entry["details"]) == details
    words = audit_text.details_text("report_pdf", out.name, entry["details"])
    assert "Tripoli" in words and report_choice.t("serials") in words and "{" not in words

    seen = []
    monkeypatch.setattr(paper, "preview", lambda *a, **kw: seen.append((a, kw)) or "Office printer")
    page.b_print.click()
    assert seen[0][1]["lang"] == "en" and seen[0][0][2] == "Inventory of radioactive sources"
    assert window.db.audit(1)[0]["action"] == "report_print" and window.db.audit(1)[0]["target"] == "Office printer"
    count = len(window.db.audit(100))
    monkeypatch.setattr(paper, "preview", lambda *a, **kw: "")  # closed without printing
    page.b_print.click()
    window.session.read_only = True
    window.save_chosen_report("inventory", page.choice())
    window.print_chosen_report("inventory", page.choice())
    window.session.read_only = False
    assert len(window.db.audit(100)) == count


def test_the_figures_of_the_follow_up_belong_to_the_part(page, window):  # noqa: F811
    big = next(f for f, _ in window.items if f.name == "Fictional big")
    window.db.save_inspection({"facility_id": big.id, "facility": big.name, "date": "2026-01-10", "inspector": "X",
                               "result": "ok", "findings": "", "actions": "", "next_due": ""})
    def never(**conditions) -> int:
        chosen = Choice("en", Selection(**{k: frozenset(v) for k, v in conditions.items()}))
        return report.Report.chosen(window, chosen).now["never"]
    assert never() == 2 and never(cities={"Tripoli"}) == 0 and never(cities={"Zawiya"}) == 1


def test_the_figures_of_the_month_are_kept_when_a_session_ends(window):  # noqa: F811
    month = f"{date.today():%Y-%m}"
    assert window.db.month_figures(month) == []  # taken at log-in, when the register was empty
    _three_facilities(window)
    window.logout(ask=False)
    kept = window.db.month_figures(month)
    assert [m.sources for m in kept] == [1, 1, 0] and kept[2].level == ""
    window._closing_for = None


def test_a_reader_writes_no_figures(window):  # noqa: F811
    window.session.read_only = True
    _three_facilities(window)
    window._keep_month()
    window.session.read_only = False
    assert window.db.month_figures(f"{date.today():%Y-%m}") == []
