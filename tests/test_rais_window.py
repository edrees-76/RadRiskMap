"""RAIS+ in the program's windows: its page, the import with the user's choices, the files for it, its sign."""
import json
from datetime import date, datetime

import pytest
from fake_rais import FakeRais
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtWidgets import QFileDialog
from test_gui_smoke import PW, window  # noqa: F401  (window: fixture)
from test_import_review import lang  # noqa: F401  (fixture)

from radriskmap import secure
from radriskmap.core.model import Facility, Source
from radriskmap.gui import rais_badge, rais_dialog, rais_page
from radriskmap.gui.audit_text import details_text, target_text, without_marks
from radriskmap.gui.auth_dialogs import LoginDialog
from radriskmap.gui.i18n import isolated, set_language, tr
from radriskmap.gui.rais_badge import RaisBadge
from radriskmap.gui.rais_dialog import ChoiceDialog, RaisImportDialog
from radriskmap.gui.rais_page import ADDRESS, EXPORT, LISTS, clean_address
from radriskmap.secure import SecureStore

DAY = date(2024, 5, 6)


@pytest.fixture(autouse=True)
def english():
    set_language("en")  # where a test does not ask for both languages


@pytest.fixture
def there(tmp_path):
    """RAIS+ with a hospital in Tripoli and a workshop whose district no map has."""
    folder = tmp_path / "Downloads"
    folder.mkdir()
    rais = FakeRais(folder)
    a = rais.add_facility("City Hospital", District="Tripoli", Practices="Radiotherapy")
    b = rais.add_facility("Workshop", District="Industrial zone", Practices="Industrial Radiography")
    for facility, serial in ((a, "TH-1"), (a, "TH-2"), (b, "IR-1")):
        rais.add_source(facility, Nuclide="Co-60" if facility is a else "Ir-192", Activity=(5, "TBq"),
                        ActivityDate=datetime(2024, 5, 26), SerialNumber=serial)
    return rais


@pytest.fixture
def act(window, qtbot, monkeypatch, told):  # noqa: F811
    """Import files; ``steps(dialog)`` is what the user does in the window before "Import" (or None)."""

    def run(files, steps=lambda d: None, choices=(), ok=True):
        answers = list(choices)

        def shown(dialog):
            qtbot.addWidget(dialog)
            dialog.show()
            steps(dialog)
            return ok

        def chosen(dialog):
            qtbot.addWidget(dialog)
            dialog.box.setEditText(answers.pop(0))
            assert dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()
            return True

        monkeypatch.setattr(RaisImportDialog, "exec", shown)
        monkeypatch.setattr(ChoiceDialog, "exec", chosen)
        monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: ([str(f) for f in files], ""))
        window.show_rais()
        window.pages["rais"].b_import.click()
        assert not answers
        return window.pages["rais"]

    return run


def click(qtbot, table, row, column=1):
    """A real click of the mouse on a cell."""
    qtbot.mouseClick(table.viewport(), Qt.LeftButton, pos=table.visualItemRect(table.item(row, column)).center())


def column(table, c):
    return [table.item(r, c).text() for r in range(table.rowCount())]


def titles(dialog):
    return [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]


def figures(dialog):
    return {k: v.text() for k, v in dialog.figures.items()}


def save_as(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))


# ------------------------------------------------------------------ the import
def test_the_first_import_from_its_page_to_the_map(window, act, there, qtbot, told, lang):  # noqa: F811
    t = rais_dialog.t

    def steps(d):
        assert titles(d) == [t("tab_facilities", n="2"), t("tab_sources", n="3")]
        assert figures(d) == {"facilities": "1", "sources": "2", "changes": "0", "here": "0"}
        table = d.facilities.table
        assert column(table, 3) == [t("town", city="Tripoli" if lang == "en" else "طرابلس"), t("no_place")]
        assert not d.b_town.isEnabled()  # no row chosen
        click(qtbot, table, 1)
        assert d.b_town.isEnabled() and d.facilities.ticked() == [0]  # without a place it cannot be ticked
        qtbot.mouseClick(d.b_town, Qt.LeftButton)
        assert d.facilities.ticked() == [0, 1] and d.sources.ticked() == [0, 1, 2]
        assert figures(d)["facilities"] == "2"

    page = act(there.export(), steps, ["Sirte" if lang == "en" else "سرت"])
    assert sorted((f.name, f.rais_no, f.type, len(f.sources)) for f, _ in window.items) == [
        ("City Hospital", "FAC/0001", "medical", 2), ("Workshop", "FAC/0002", "industrial", 1)]
    [(kind, text)] = told
    assert kind == "information" and t("done_facilities", n=2) in text and t("done_sources", n=3) in text
    assert date.today().isoformat() in page.last.text()
    assert not page.pending.facilities and not page.pending.sources
    # the town of the district serves the next facility there
    there.add_facility("Second workshop", District="Industrial zone")
    act([there.facilities()], lambda d: figures(d)["facilities"] == "1" or pytest.fail(str(figures(d))))
    new = next(f for f, _ in window.items if f.name == "Second workshop")
    assert (new.lat, new.lon) == next((f.lat, f.lon) for f, _ in window.items if f.name == "Workshop")


def test_nothing_is_saved_when_the_window_is_cancelled(window, act, there, told):  # noqa: F811
    act(there.export(), ok=False)
    assert not window.items and not window.db.rais_records() and not told


def test_a_facility_and_its_sources_are_ticked_together(window, act, there, qtbot):  # noqa: F811
    there.add_source(there.find("Facility", "FAC/0001"), "Lost / Theft", Nuclide="Co-60", Activity=(1, "TBq"),
                     ActivityDate=datetime(2024, 5, 26), SerialNumber="TH-3")

    def steps(d):
        assert d.sources.ticked() == [0, 1]  # neither the one without a place nor the lost one
        click(qtbot, d.facilities.table, 0)
        assert d.facilities.ticked() == [] and d.sources.ticked() == []
        assert not d.nothing.isHidden() and d.nothing.text() == rais_dialog.t("unticked")
        d.tabs.setCurrentWidget(d.sources)
        click(qtbot, d.sources.table, 1)  # a source brings its facility
        assert d.facilities.ticked() == [0] and d.sources.ticked() == [1]
        d._read()  # the files read again: the choices stay
        assert d.facilities.ticked() == [0] and d.sources.ticked() == [1] and d.nothing.isHidden()

    act(there.export(), steps)
    [f] = [f for f, _ in window.items]
    assert [s.serial for s in f.sources] == ["TH-2"]
    act(there.export(), lambda d: d.sources.ticked() == [] or pytest.fail("left out before"))


def test_a_click_on_a_facility_to_change_its_town_loses_no_source(window, act, there, qtbot):  # noqa: F811
    def steps(d):
        d.tabs.setCurrentWidget(d.sources)
        click(qtbot, d.sources.table, 0)  # one source is not wanted
        d.tabs.setCurrentWidget(d.facilities)
        click(qtbot, d.facilities.table, 0)  # the row has to be chosen, which also takes its tick away
        assert d.facilities.ticked() == [] and d.sources.ticked() == []
        qtbot.mouseClick(d.b_town, Qt.LeftButton)
        assert d.facilities.ticked() == [0] and d.sources.ticked() == [1]
        click(qtbot, d.facilities.table, 0)
        click(qtbot, d.facilities.table, 0)
        assert d.facilities.ticked() == [0] and d.sources.ticked() == [1]

    act(there.export(), steps, ["Misrata"])
    [f] = [f for f, _ in window.items]
    assert [s.serial for s in f.sources] == ["TH-2"] and f.lon > 15


def test_a_facility_that_is_registered_under_another_name(window, act, there, qtbot):  # noqa: F811
    window.db.save(Facility("مستشفى المدينة", 32.88, 13.19, city="طرابلس", sources=[
        Source("Co-60", 5, "TBq", date(2024, 5, 26), serial="TH-1")]))
    window.refresh()

    def steps(d):
        click(qtbot, d.facilities.table, 0)
        assert d.b_link.isEnabled()
        qtbot.mouseClick(d.b_link, Qt.LeftButton)
        assert [n.rais.name for n in d.plan.facilities] == ["Workshop"]
        assert column(d.pages["links"].table, 0) == ["\u2066FAC/0001\u2069", "\u2066SS/0001\u2069"]

    act(there.export(), steps, ["مستشفى المدينة \u2014 طرابلس"])
    [f] = [f for f, _ in window.items]
    assert (f.name, f.rais_no, sorted(s.rais_no for s in f.sources)) == (
        "مستشفى المدينة", "FAC/0001", ["SS/0001", "SS/0002"])


def test_dates_with_two_meanings_are_asked_about_once(window, act, there):  # noqa: F811
    for source in there.records["SealedSource"]:
        source["ActivityDate"] = datetime(2024, 5, 6)
    for state in there.records["History"]:
        state["StatusDate"] = datetime(2024, 5, 6)

    def month_first(d):
        assert not d.order_card.isHidden() and d.day_first
        assert d.plan.sources[0].source.ref_date == DAY
        d.order.button(0).click()
        assert d.plan.sources[0].source.ref_date == date(2024, 6, 5)

    act(there.export(), month_first, ok=False)
    act(there.export(), lambda d: d.day_first or pytest.fail("a cancelled answer was kept"), ok=False)
    act(there.export(), month_first)
    act(there.export(), lambda d: d.day_first and pytest.fail("the answer was forgotten"), ok=False)


def test_changes_are_taken_over_or_wait_for_rais(window, act, there, told):  # noqa: F811
    act(there.export())
    first, second = there.records["SealedSource"][:2]
    home = there.find("Facility", "FAC/0001")
    there.set_state(first, home, "In Storage", datetime(2026, 12, 1))
    f = window.items[0][0]
    f.sources[1].status = "stored"
    window.db.save(f)
    window.refresh()
    told.clear()

    def steps(d):
        assert titles(d)[1:] == [rais_dialog.t("tab_sources", n=1), rais_dialog.t("tab_changes", n=1),
                                 rais_dialog.t("tab_here", n=1)]
        assert d.changes.ticked() == [0]

    page = act(there.export(), steps)
    assert [s.status for s in window.items[0][0].sources] == ["stored", "stored"]
    assert rais_dialog.t("done_changes", n=1) in told[0][1] and rais_dialog.t("done_here", n=1) in told[0][1]
    assert [c.rais.no for c in page.pending.corrections] == [second["RAN"]]
    [entry] = [e for e in window.db.audit() if e["action"] == "rais_changes"]
    assert [(c["no"], c["what"], c["to"]) for c in json.loads(entry["details"])] == [("SS/0001", "status", "stored")]


def test_lists_of_values_are_kept_for_the_files(window, act, there, told):  # noqa: F811
    act([there.values("District")])
    assert window.db.rais_records()["District", "Tripoli"].rid == there.lists["District"]["Tripoli"]
    assert rais_dialog.t("District") in told[0][1] and not window.items


def test_other_files_say_what_is_wrong(window, act, tmp_path, told):  # noqa: F811
    path = tmp_path / "damaged.xlsx"
    path.write_bytes(b"no workbook")
    act([path])
    [(kind, text)] = told
    assert kind == "warning" and "damaged.xlsx" in text and rais_dialog.t("p_unreadable") in text


@pytest.mark.parametrize("command", ["import_excel", "import_register"])
def test_the_other_imports_hand_a_file_of_rais_over(window, there, qtbot, monkeypatch, told, command):  # noqa: F811
    from radriskmap.gui.register_dialog import RegisterImportDialog
    path, given = there.facilities(), []
    monkeypatch.setattr(window, "import_rais", given.append)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(RegisterImportDialog, "exec", lambda d: d.load(path) or d.result is not None)
    getattr(window, command)()
    assert given == [[path]] and told == [("information", tr("reg_is_rais", name=isolated(path.name)))]


# ------------------------------------------------------------------ the page and the files for RAIS+
def own(window):  # noqa: F811
    window.db.save(Facility("Own Lab", 32.88, 13.19, city="Tripoli", sources=[
        Source("Cs-137", 3, "GBq", DAY, serial="C-1"), Source("Kr-87", 3, "GBq", DAY, serial="K-1"),
        Source("I-131", 3, "GBq", DAY, form="dispersible", serial="I-1")]))
    window.refresh()
    window.show_rais()
    return window.pages["rais"]


def test_the_whole_way_to_rais_and_back(window, act, there, qtbot, tmp_path, monkeypatch, told):  # noqa: F811
    page, t = own(window), rais_page.t
    assert column(page.table, 3) == [t("need_file")]
    assert not page.lines["sources"][1].isEnabled()  # their facility comes first
    path = tmp_path / "f.xlsx"
    save_as(monkeypatch, path)
    qtbot.mouseClick(page.lines["facilities"][1], Qt.LeftButton)
    assert there.take("Facility", path) == 1 and not there.failed
    assert told[-1][0] == "information" and "f.xlsx" in told[-1][1]
    assert window.items[0][0].rais_no == "RRM-FAC/0001" and column(page.table, 3) == [t("need_read")]
    act([there.facilities()], lambda d: None)
    assert page.lines["sources"][1].isEnabled()
    page.which.setCurrentIndex(1)
    assert column(page.table, 3) == [t("need_ready")]
    page.which.setCurrentIndex(2)
    assert column(page.table, 3) == [t("need_nuclide"), t("need_unsealed")]
    path = tmp_path / "s.xlsx"
    save_as(monkeypatch, path)
    qtbot.mouseClick(page.lines["sources"][1], Qt.LeftButton)
    assert there.take("SealedSource", path) == 1 and not there.failed
    act(there.export(), lambda d: d.facilities.tick([0, 1], False))
    assert not page.pending.sources and [s.nuclide for _, s in page.pending.unknown] == ["Kr-87"]
    assert [s.nuclide for _, s in page.pending.unsealed] == ["I-131"]

    # one number typed in the facility window: that source leaves the list
    [f] = [f for f, _ in window.items if f.name == "Own Lab"]
    f.sources[2].rais_no = "US/0001"
    window.db.save(f)
    window.refresh()
    path = tmp_path / t("changes_file")
    save_as(monkeypatch, path)
    page.lines["changes"][1].click()
    _, *rows = load_workbook(path).worksheets[0].iter_rows(values_only=True)
    assert [(r[0], r[2], r[3]) for r in rows] == [(None, "Own Lab", t("need_nuclide"))]


def test_the_list_of_changes_for_typing(window, act, there, tmp_path, monkeypatch, told):  # noqa: F811
    act(there.export())
    f = window.items[0][0]
    f.operator, f.sources[0].status = "Dr B", "stored"
    del f.sources[1]
    window.db.save(f)
    window.refresh()
    page = window.pages["rais"]
    page.which.setCurrentIndex(2)
    assert page.table.rowCount() == 3
    path = tmp_path / rais_page.t("changes_file")
    save_as(monkeypatch, path)
    page.lines["changes"][1].click()
    head, *rows = load_workbook(path).worksheets[0].iter_rows(values_only=True)
    assert list(head) == rais_page.headings()
    assert sorted(r[0] for r in rows) == ["FAC/0001", "SS/0001", "SS/0002"]
    text = " ".join(str(x) for r in rows for x in r)
    assert not set(text) & set("\u2066\u2067\u2068\u2069\u200e\u200f")  # they would be seen in Excel
    assert rais_page.t("removed").replace("\u200e", "") in text


def test_a_double_click_opens_the_facility(window, qtbot, monkeypatch):  # noqa: F811
    page, opened = own(window), []
    monkeypatch.setattr(window, "show_facility_details", opened.append)
    where = page.table.visualItemRect(page.table.item(0, 1)).center()
    qtbot.mouseClick(page.table.viewport(), Qt.LeftButton, pos=where)
    qtbot.mouseDClick(page.table.viewport(), Qt.LeftButton, pos=where)
    assert opened == [window.items[0][0].id]


def test_the_buttons_open_rais_in_the_browser(window, monkeypatch):  # noqa: F811
    window.show_rais()
    page, opened = window.pages["rais"], []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    page.b_open.click()
    for name in LISTS:
        page.downloads[name].click()
    assert opened == [ADDRESS, *(ADDRESS + EXPORT + name for name in LISTS)]
    opened.clear()
    page.address.setText("not an address")
    page.b_open.click()
    assert not opened and rais_page.t("bad_address", example=rais_dialog.number_text(ADDRESS)) == page.error.text()
    page.address.setText(" rais.example:5001/Facility?id=1 ")
    page.b_open.click()
    assert opened == ["https://rais.example:5001"] and not page.error.text()
    assert window.settings.value("rais/address") == "https://rais.example:5001"
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
    page.b_open.click()
    assert page.error.text() == rais_page.t("no_browser")


@pytest.mark.parametrize("text, address", [
    ("https://localhost:5001/", "https://localhost:5001"), ("server:5001", "https://server:5001"),
    ("http://10.0.0.5", "http://10.0.0.5"), ("https://name:secret@server", ""), ("file:///C:/x", ""),
    ("javascript:alert(1)", ""), ("", ""), ("a b", "")])
def test_only_an_address_of_a_web_page_is_opened(text, address):
    assert clean_address(text) == address


def test_who_may_only_look_sees_the_page_but_changes_nothing(window, act, there, told):  # noqa: F811
    page = own(window)
    window.session.user.role = "viewer"
    page.refresh()
    assert not page.b_import.isEnabled() and page.b_import.toolTip() == window.why_not("import")
    assert not page.lines["facilities"][1].isEnabled() and page.b_open.isEnabled()
    window.import_rais(there.export())
    window.export_rais("facilities")
    assert not window.db.rais_records() and not window.items[0][0].rais_no


def test_the_guide_opens_the_manual(window, monkeypatch):  # noqa: F811
    window.show_rais()
    opened = []
    monkeypatch.setattr(rais_page, "open_manual", lambda language, parent: opened.append(language))
    window.pages["rais"].b_guide.click()
    assert opened == [None]


# ------------------------------------------------------------------ the sign
def test_the_sign_is_in_the_top_bar_and_opens_the_page(window, qtbot):  # noqa: F811
    window.resize(1920, 1000)
    badge = window.top_bar.rais
    qtbot.waitUntil(badge.isVisible)
    assert "RAIS" in badge.accessibleName() and "IAEA" in tr("rais_supported").replace(
        "الوكالة الدولية للطاقة الذرية", "IAEA")
    qtbot.mouseClick(badge, Qt.LeftButton)
    assert window.page_key() == "rais"


def test_the_sign_never_makes_the_window_wider(window, qtbot):  # noqa: F811
    top = window.top_bar
    without = top.minimumSizeHint().width()
    top.rais.setFixedWidth(top.rais.forms()[2])
    assert top.minimumSizeHint().width() == without


def test_the_title_stands_over_the_subtitle(lang, window):  # noqa: F811
    """"RAIS+" is Latin text, which Qt puts at the left of its place in an Arabic window too."""
    window.setLayoutDirection(Qt.RightToLeft if lang == "ar" else Qt.LeftToRight)
    window.show_rais()
    title = window.top_bar.title
    title.resize(300, title.height())
    image = title.grab().toImage()
    columns = [tuple(image.pixel(x, y) for y in range(image.height())) for x in range(image.width())]
    inked = [x for x, column in enumerate(columns) if column != columns[image.width() // 2]]  # the middle is empty
    left, right = inked[0], image.width() - 1 - inked[-1]
    assert right < 20 < left if lang == "ar" else left < 20 < right


def test_the_sign_is_on_the_sign_in_screen(qtbot, tmp_path, monkeypatch, lang):  # noqa: F811
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    dialog = LoginDialog(SecureStore.create(tmp_path / "x.rrm", "admin", "", PW)[0])
    qtbot.addWidget(dialog)
    dialog.show()
    [badge] = dialog.findChildren(RaisBadge)
    assert badge.isVisible() and badge.width() >= badge.forms()[0]
    qtbot.mouseClick(badge, Qt.LeftButton)  # nobody is signed in: it only tells
    assert dialog.isVisible() and badge.focusPolicy() == Qt.NoFocus


@pytest.mark.parametrize("picture", [False, True])
def test_the_sign_is_drawn_with_and_without_the_emblem(qtbot, monkeypatch, picture):
    """A copy of the source code does not have the picture: the names stand alone."""
    emblem = QPixmap(100, 80) if picture else QPixmap()
    if picture:
        emblem.fill(QColor("red"))
    rais_badge._drawn.cache_clear()
    monkeypatch.setattr(rais_badge, "_emblem", lambda: emblem)
    badge = RaisBadge(40, "supports")
    qtbot.addWidget(badge)
    short, wide, whole = badge.forms()
    assert short < wide < whole
    for width in (short, wide, whole, whole + 50):
        badge.resize(width, badge.tall)
        image = badge.grab().toImage()
        colors = {image.pixelColor(x, y).name() for x in range(0, image.width()) for y in range(0, image.height(), 3)}
        assert ("#ff0000" in colors) is picture and rais_badge.BLUE in colors
    rais_badge._drawn.cache_clear()


# ------------------------------------------------------------------ the log
def test_the_log_says_it_in_words(lang):  # noqa: F811
    ar = lang == "ar"
    changes = [{"no": "SS/0004", "what": "status", "from": "in_use", "to": "stored"},
               {"no": "FAC/0001", "what": "operator", "from": "", "to": "Dr B"}]
    said = without_marks(details_text("rais_changes", "f.xlsx", json.dumps(changes)))
    assert ("SS/0004 الحالة: من «قيد الاستخدام»" if ar else "SS/0004 Status: from “In use”") in said and "Dr B" in said
    text = without_marks(details_text("export_rais", "f.xlsx", json.dumps({"kind": "sources", "rows": 2})))
    assert text == ("مصدران" if ar else "2 sources")
    assert target_text("rais_numbers", "0") == ""
    assert target_text("import_rais", "2") == ("منشأتان" if ar else "2 facilities")
    for action in ("import_rais", "rais_changes", "export_rais", "rais_numbers"):
        assert "RAIS+" in tr(f"audit_{action}")


def test_another_file_suggests_the_order_and_the_user_decides(window, tmp_path, monkeypatch, told, qtbot):  # noqa: F811
    import rais_files as rf

    def state(source, day, n):
        return {"SealedSource": source, "Facility": "City Hospital (FAC/1)", "SourceStatus": "In Use",
                "StatusDate": day, "Id": rf.rid(n)}
    clear = rf.history(tmp_path / "a.xlsx", state("SS/3", "02/03/2021", 1), state("SS/4", "03/25/2021", 2))
    unclear = rf.history(tmp_path / "b.xlsx", state("SS/1", "03/04/2020", 3))
    seen = []

    def shown(d):
        qtbot.addWidget(d)
        d.show()
        seen.append((d.order_card.isHidden(), d.day_first, d.data.sources[next(
            k for k, s in d.data.sources.items() if s.no == "SS/1")].since))
        d.order.button(1).click()
        seen.append(next(s.since for s in d.data.sources.values() if s.no == "SS/1"))
        d.paths.append(clear)
        d._read()
        seen.append(d.day_first)
        return False
    monkeypatch.setattr(RaisImportDialog, "exec", shown)
    window.settings.setValue("rais/day_first", "1")  # the last answer counts less than the files at hand
    window.import_rais([unclear, clear])
    assert seen == [(False, False, date(2020, 3, 4)), date(2020, 4, 3), True]

    def added(d):
        qtbot.addWidget(d)
        d.show()
        assert d.day_first
        monkeypatch.setattr(rais_dialog, "choose_files", lambda *a: [clear])
        d._add_files()
        assert not d.day_first and not d.order_card.isHidden()
        return False
    monkeypatch.setattr(RaisImportDialog, "exec", added)
    window.import_rais([unclear])
