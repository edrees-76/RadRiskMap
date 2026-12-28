"""The inspection window and the actions tracker: nothing typed or saved goes without a question."""
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QMessageBox
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.gui import actions_dialogs, history_dialogs, widgets
from radriskmap.gui.actions_dialogs import ActionsPage
from radriskmap.gui.history_dialogs import InspectionDialog


@pytest.fixture
def fac(window):  # noqa: F811
    f = window.db.save(Facility("Fictional lab", 32.4, 15.1, city="Fictional city", security="partial",
                                sources=[Source("Ir-192", 1, ref_date=date(2026, 10, 1))]))
    window.refresh(select_id=f.id)
    return f


def inspection(window, fac, day, *actions, **more):  # noqa: F811
    rec = {"facility_id": fac.id, "facility": fac.name, "date": day, "inspector": "Someone else",
           "security_found": "adequate", "findings": "As before", **more}
    return window.db.save_inspection(rec, list(actions))


@pytest.fixture
def ask(monkeypatch):
    """The answers to give, and the questions that were asked."""
    class Asked(list):
        unsaved, question = "back", QMessageBox.No
    asked = Asked()

    def unsaved(parent, title, text):
        asked.append(text)
        return asked.unsaved

    def box(parent, title, text, *more):
        asked.append(text)
        return asked.question
    monkeypatch.setattr(history_dialogs, "ask_unsaved", unsaved)
    for name in ("question", "information", "warning"):
        monkeypatch.setattr(QMessageBox, name, box)
    return asked


@pytest.fixture
def open_window(window, fac, qtbot):  # noqa: F811
    def make(select=None):
        dlg = InspectionDialog(window, fac.id, select=select)
        qtbot.addWidget(dlg)
        dlg.show()
        return dlg
    return make


def cell(dlg, r, c):
    return dlg.editor.table.cellWidget(r, c)


# ---------------------------------------------------------------- the form
def test_a_new_inspection_starts_with_this_user_and_the_facility_as_it_is(window, fac, open_window, ask):  # noqa: F811
    iid = inspection(window, fac, "2026-10-01")
    dlg = open_window(iid)
    assert dlg.inspector.text() == "Someone else" and dlg.security.currentData() == "adequate"
    dlg.b_new.click()
    assert dlg.inspector.text() == window.session.user.display
    assert dlg.security.currentData() == fac.security == "partial"
    assert dlg.date.text() == date.today().isoformat() and not ask  # nothing was typed: no question


def test_typed_text_is_not_lost_by_closing(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window()
    dlg.findings.setPlainText("Broken fence")
    dlg.reject()  # Esc, or the X of the window
    assert dlg.isVisible() and dlg.findings.toPlainText() == "Broken fence" and len(ask) == 1
    ask.unsaved = "save"
    dlg.accept()  # the button "Close"
    assert not dlg.isVisible() and window.db.inspections(fac.id)[0]["findings"] == "Broken fence"


def test_typed_text_can_be_given_up(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window()
    dlg.inspector.setText("Other")
    ask.unsaved = "discard"
    dlg.accept()
    assert not dlg.isVisible() and window.db.inspections(fac.id) == []


def test_an_untouched_window_closes_without_a_question(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window(inspection(window, fac, "2026-10-01", {"description": "Fence", "due": "2026-11-01"}))
    dlg.accept()
    assert not dlg.isVisible() and not ask


def test_choosing_another_inspection_asks_about_typed_text(window, fac, open_window, ask):  # noqa: F811
    old, new = inspection(window, fac, "2026-09-01"), inspection(window, fac, "2026-10-01")
    dlg = open_window(new)
    dlg.findings.setPlainText("Typed")
    dlg.table.selectRow(1)
    assert dlg.editing == new and dlg.findings.toPlainText() == "Typed"  # back to the text
    assert dlg.table.currentRow() == 0
    ask.unsaved = "save"
    dlg.table.selectRow(1)
    assert dlg.editing == old and dlg.table.currentRow() == 1 and len(ask) == 2
    assert {i["id"]: i["findings"] for i in window.db.inspections(fac.id)}[new] == "Typed"


def test_a_future_inspection_is_refused(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window()
    dlg.date.setText((date.today() + timedelta(days=3)).isoformat())
    dlg._save()
    assert window.db.inspections(fac.id) == [] and len(ask) == 1


def test_deleting_an_inspection_says_what_goes_with_it(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window(inspection(window, fac, "2026-10-01", {"description": "Fence"}, {"description": "Alarm"}))
    dlg.b_del.click()
    assert "2026-10-01" in ask[0] and ("2 actions" in ask[0] or "إجراءان" in ask[0])
    assert len(window.db.actions()) == 2
    ask.question = QMessageBox.Yes
    dlg.b_del.click()
    assert window.db.actions() == [] and dlg.editing is None and dlg.done_note.text()


# ---------------------------------------------------------------- the actions in it
def test_removing_an_action_asks_and_takes_the_row_in_use(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window(inspection(window, fac, "2026-10-01", {"description": "Fence", "due": "2026-11-01"},
                                 {"description": "Alarm", "due": "2026-12-01"}))
    dlg.editor.remove.click()  # no row chosen: the last one used to go
    assert dlg.editor.table.rowCount() == 2 and len(ask) == 1
    dlg.activateWindow()
    cell(dlg, 0, 1).setFocus()
    dlg.editor.table.setCurrentCell(0, 1)
    dlg.editor.remove.click()
    assert "Fence" in ask[1] and dlg.editor.table.rowCount() == 2
    ask.question = QMessageBox.Yes
    dlg.editor.remove.click()
    assert [a["description"] for a in dlg.editor.actions()] == ["Alarm"]
    assert len(window.db.actions()) == 2  # nothing is deleted before the inspection is saved
    dlg._save()
    assert [a["description"] for a in window.db.actions()] == ["Alarm"]


def test_an_action_emptied_of_its_text_is_not_deleted(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window(inspection(window, fac, "2026-10-01", {"description": "Fence", "due": "2026-11-01"}))
    cell(dlg, 0, 0).clear()
    dlg._save()
    assert len(ask) == 1 and [a["description"] for a in window.db.actions()] == ["Fence"]


def test_a_new_action_without_text_is_refused_but_an_empty_row_is_not_counted(window, fac, open_window, ask):  # noqa: F811
    dlg = open_window()
    dlg.editor.add.click()
    dlg.editor.add.click()
    cell(dlg, 1, 1).setText("The facility")
    dlg._save()
    assert len(ask) == 1 and window.db.inspections(fac.id) == []
    cell(dlg, 1, 0).setText("Fence")
    dlg._save()
    assert [a["description"] for a in window.db.actions()] == ["Fence"] and len(ask) == 1


def test_an_empty_new_row_goes_without_a_question(open_window, ask):
    dlg = open_window()
    dlg.editor.add.click()
    dlg.editor.remove.click()
    assert dlg.editor.table.rowCount() == 0 and not ask


# ---------------------------------------------------------------- who may verify
def test_only_an_administrator_verifies(window, fac, open_window, ask, qtbot):  # noqa: F811
    iid = inspection(window, fac, "2026-10-01", {"description": "Fence", "status": "done"},
                     {"description": "Alarm", "status": "verified"})
    page = ActionsPage(window)
    qtbot.addWidget(page)
    page.view.setCurrentIndex(3)
    rows = {a["description"]: r for r, a in enumerate(page.rows)}
    page.table.setCurrentCell(rows["Fence"], 0)
    assert page.b_status["verified"].isEnabled()  # the administrator

    window.session.user.role = "analyst"
    page.refresh()
    assert not page.b_status["verified"].isEnabled() and page.b_status["verified"].toolTip()
    assert page.b_status["in_progress"].isEnabled()
    page.set_status("verified")
    page.table.setCurrentCell(rows["Alarm"], 0)
    assert not any(b.isEnabled() for b in page.b_status.values())
    assert {a["description"]: a["status"] for a in window.db.actions()} == {"Fence": "done", "Alarm": "verified"}

    dlg = open_window(iid)
    status = {cell(dlg, r, 0).text(): cell(dlg, r, 3) for r in range(2)}
    verified = status["Fence"].findData("verified")
    assert not status["Fence"].model().item(verified).isEnabled() and status["Fence"].isEnabled()
    assert not status["Alarm"].isEnabled()
    dlg.b_del.click()  # would take the verified action with it
    assert len(window.db.inspections(fac.id)) == 1 and len(ask) == 1


def test_a_viewer_reads_the_inspection_without_fields_to_fill(window, fac, open_window):  # noqa: F811
    window.session.user.role = "viewer"
    dlg = open_window()
    assert not dlg.empty.isHidden() and dlg.form.isHidden()  # nothing recorded: no empty form
    iid = inspection(window, fac, "2026-10-01", {"description": "Fence"})
    dlg = open_window()
    assert dlg.editing == iid and dlg.findings.toPlainText() == "As before"
    assert dlg.b_new.isHidden() and dlg.b_save.isHidden() and dlg.b_del.isHidden() and dlg.editor.add.isHidden()
    assert not dlg.inspector.isEnabled() and not cell(dlg, 0, 0).isEnabled()
    dlg.accept()
    assert not dlg.isVisible()


# ---------------------------------------------------------------- the tracker
def test_the_tracker_shows_the_status_of_a_late_action_and_counts_what_it_lists(window, fac, qtbot):  # noqa: F811
    late = (date.today() - timedelta(days=4)).isoformat()
    inspection(window, fac, "2026-10-01", {"description": "Fence", "due": late, "status": "in_progress"})
    other = window.db.save(Facility("Second lab", 32.0, 13.0, city="Other city", sources=[Source("Cs-137", 1)]))
    inspection(window, other, "2026-10-01", {"description": "Alarm", "due": late})
    window.refresh()
    page = ActionsPage(window)
    qtbot.addWidget(page)
    page.filter.setText("Fictional")
    assert page.table.rowCount() == 1 and page.table.item(0, 7).text() == "4"
    assert page.table.item(0, 6).text() == actions_dialogs.status_text("in_progress")
    assert "2" not in page.count.text()  # one shown, one late: not the two of the whole country


def test_the_question_about_typed_text_has_a_safe_way_back(qtbot, monkeypatch):
    seen = {}

    def run(box):
        seen.update(buttons=[b.text() for b in box.buttons()], default=box.defaultButton().text(),
                    escape=box.escapeButton().text())
        box.setProperty("done", True)
    monkeypatch.setattr(QMessageBox, "exec", run)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.escapeButton())
    assert widgets.ask_unsaved(None, "t", "x") == "back"
    assert len(seen["buttons"]) == 3 and seen["default"] != seen["escape"]


def test_dates_due_follow_the_inspection_date(open_window, ask):
    dlg = open_window()
    dlg.date.setDate(QDate(2026, 1, 15))
    dlg.editor.add.click()
    assert cell(dlg, 0, 2).text() == "2026-04-15"
    assert Qt.LeftToRight == cell(dlg, 0, 2).layoutDirection()
