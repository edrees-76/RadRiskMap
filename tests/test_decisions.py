"""The committee's decisions: each with who carries it out and by when."""
import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QTextTable
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.gui import decisions
from radriskmap.gui.decisions import DecisionList, html, read, write

THREE = "Inspect A\tFictional team\t2027-01-15\nWrite to B\nCheck C\t\t2027-02-01"


@pytest.fixture
def listed(qtbot):
    w = DecisionList()
    qtbot.addWidget(w)
    w.resize(520, 300)
    w.show()
    return w


def test_the_text_keeps_every_decision():
    assert read(THREE) == [("Inspect A", "Fictional team", "2027-01-15"), ("Write to B", "", ""),
                           ("Check C", "", "2027-02-01")]
    assert write(read(THREE)) == THREE
    old = "1. Schedule the inspections.\n\n2. Follow up the action."  # a review saved by an older version
    assert [r[0] for r in read(old)] == ["1. Schedule the inspections.", "2. Follow up the action."]
    assert read("a\tb\tc\td") == [("a b c d", "", "")]  # tabs of another kind: nothing is lost
    assert not read("") and write([("", "", "")]) == ""


def test_on_paper():
    assert "<table" in html(THREE) and "Fictional team" in html(THREE) and html(THREE).count("<tr>") == 4
    assert html("First\nSecond") == "<p>First<br>Second</p>" and html(" ") == "<p>—</p>"
    assert "&lt;b&gt;" in html("<b>\tX")


def test_typing_goes_from_decision_to_decision(listed, qtbot):
    heard = []
    listed.textChanged.connect(lambda: heard.append(1))
    first = listed.table.cellWidget(0, 0)
    first.setFocus()
    qtbot.keyClicks(first, "Inspect A")
    assert listed.table.rowCount() == 2 and heard  # an empty row waits for the next one
    qtbot.keyClick(first, Qt.Key_Tab)
    who = listed.table.cellWidget(0, 1)
    assert who.hasFocus()
    qtbot.keyClicks(who, "Fictional team")
    qtbot.keyClick(who, Qt.Key_Return)
    due = listed.table.cellWidget(0, 2)
    assert due.hasFocus()
    qtbot.keyClicks(due, "15/1/2027")
    first.setFocus()
    qtbot.keyClick(first, Qt.Key_Return)
    second = listed.table.cellWidget(1, 0)
    assert second.hasFocus()
    qtbot.keyClicks(second, "Write to B")
    assert listed.toPlainText() == "Inspect A\tFictional team\t2027-01-15\nWrite to B" and listed.table.rowCount() == 3


def test_the_row_being_written_does_not_move(listed, qtbot):
    """An empty row is added below it: its other fields must stay under the mouse."""
    listed.resize(520, 170)
    listed.setPlainText("Inspect A\tFictional office with a very long name that takes lines\t2027-01-15")
    second = listed.table.cellWidget(1, 0)
    qtbot.wait(20)
    second.setFocus()
    listed.table.scrollToBottom()
    before = second.mapTo(listed, QPoint(0, 0)).y()
    assert listed.table.verticalScrollBar().value() > 0  # the last one of a list that is too long
    qtbot.keyClicks(second, "Write to B")
    qtbot.wait(20)
    assert listed.table.rowCount() == 3 and second.mapTo(listed, QPoint(0, 0)).y() == before


def test_a_long_decision_is_seen_whole(listed, qtbot):
    listed.setPlainText("Fictional decision with a long text " * 6)
    qtbot.wait(20)
    line = listed.table.cellWidget(0, 0)
    assert listed.table.rowHeight(0) >= line.needed() > 3 * line.fontMetrics().lineSpacing()
    assert listed.table.rowHeight(1) < listed.table.rowHeight(0) / 2
    listed.setPlainText("Short\tFictional office with a very long name that takes several lines")
    qtbot.wait(20)
    who = listed.table.cellWidget(0, 1)
    assert listed.table.rowHeight(0) >= who.needed() > 2 * who.fontMetrics().lineSpacing()


def test_pasted_lines_become_decisions(listed):
    listed.setPlainText("Before\nAfter")
    data = QMimeData()
    data.setText(" one\n\ntwo\tx\nthree\n")
    listed.table.cellWidget(0, 0).selectAll()
    listed.table.cellWidget(0, 0).insertFromMimeData(data)
    assert listed.toPlainText() == "one\ntwo x\nthree\nAfter"
    listed.table.cellWidget(3, 1).insertFromMimeData(data)  # a person is one text, whatever was copied
    assert listed.toPlainText() == "one\ntwo x\nthree\nAfter\tone two x three"


def test_removing_asks_and_shows_the_decision(listed, monkeypatch):
    asked, answer = [], [decisions.QMessageBox.No, decisions.QMessageBox.Yes]
    monkeypatch.setattr(decisions.QMessageBox, "question", lambda p, a, text, *k: asked.append(text) or answer.pop(0))
    monkeypatch.setattr(decisions.QMessageBox, "information", lambda p, a, text: asked.append(text))
    listed.setPlainText(THREE)
    listed.remove.click()
    assert asked == [decisions.t("pick")] and listed.toPlainText() == THREE
    listed.table.setCurrentCell(0, 1)
    listed.remove.click()
    assert "Inspect A" in asked[-1] and listed.toPlainText() == THREE
    listed.remove.click()
    assert listed.toPlainText() == "Write to B\nCheck C\t\t2027-02-01"


@pytest.fixture
def page(window, monkeypatch):  # noqa: F811
    window.show_review()
    page = window.pages["review"]
    monkeypatch.setattr(page, "may_leave", lambda: True)  # no question at the end, whatever happens
    return page


def test_a_date_that_is_none_stops_the_saving(page, monkeypatch):
    from radriskmap.gui import widgets
    said = []
    monkeypatch.setattr(widgets.QMessageBox, "warning", lambda parent, title, text: said.append(text))
    page.decisions.setPlainText("Fictional decision\tTeam\tsoon")
    page.save()
    assert len(said) == 1 and "soon" in said[0] and page.dirty and page.saved is None
    page.decisions.setPlainText(THREE)
    page.save()
    assert not page.dirty and page.saved["decisions"] == THREE
    text = page.document().toPlainText()
    assert "Fictional team" in text and "2027-02-01" in text


def test_the_level_colours_keep_a_dark_text(page):
    """White on yellow cannot be read, and that is the text colour of the dark look."""
    table = next(t for t in tables(page.view.document()) if t.cellAt(0, 0).format().background().style() != Qt.NoBrush)
    for c in range(table.columns()):
        block = table.cellAt(0, c).firstCursorPosition().block()
        assert block.text().strip()
        for part in block.begin():
            ink = part.fragment().charFormat().foreground()
            assert ink.style() != Qt.NoBrush and ink.color().lightness() < 40  # its own colour, in every look


def tables(document) -> list:
    return [f for f in document.rootFrame().childFrames() if isinstance(f, QTextTable)]


def test_who_may_not_save_may_only_read(window, page, qtbot):  # noqa: F811
    page.decisions.setPlainText(THREE)
    page.save()
    window.session.user.role = "viewer"
    window._apply_permissions()
    page.refresh()
    fields = [page.attendees, page.observations, page.followup, page.next_date, page.decisions.table.cellWidget(0, 0)]
    assert all(f.isReadOnly() for f in fields) and page.decisions.remove.isHidden()
    assert not page.next_date.pick.isVisible() and not page.decisions.table.cellWidget(0, 2).pick.isVisible()
    date = page.next_date.text()
    qtbot.keyClick(page.next_date, Qt.Key_Up)
    assert page.next_date.text() == date and page.decisions.toPlainText() == THREE and not page.dirty
