"""Where the database is kept: chosen when it is made, changed later, asked about when it is gone."""
import errno
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QMessageBox
from test_gui_smoke import PW, window  # noqa: F401  (fixture)

from radriskmap import relocate, secure
from radriskmap.core.model import Facility
from radriskmap.db import Database
from radriskmap.gui import app, database_place
from radriskmap.gui.auth_dialogs import LoginDialog, NewAccountDialog, open_session
from radriskmap.gui.database_place import find_lost
from radriskmap.gui.i18n import language, set_language, tr
from radriskmap.gui.settings_dialog import SettingsDialog
from radriskmap.lock import FileLock, lock_path, read_lock
from radriskmap.secure import SecureStore


@pytest.fixture
def folder(monkeypatch):
    """The folder chosen in the next folder windows."""
    todo = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(todo.pop(0) or ""))
    return todo


@pytest.fixture
def answers(monkeypatch):
    """The buttons pressed in the next questions; ``asked`` keeps their texts."""
    class Answers(list):
        asked = []
    todo = Answers()
    todo.asked = []

    def run(box):
        todo.asked.append(box.text())
        want = todo.pop(0)
        box.pressed = next(b for b in box.buttons() if b.text() == want)
        return 0
    monkeypatch.setattr(QMessageBox, "exec", run)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.pressed)
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a: todo.asked.append(a[2]))
    return todo


def names(path):
    con = SecureStore.read(path).login("admin", PW)[0]
    return sorted(f.name for f in Database(con=con).facilities())


def fill(dlg):
    dlg.pw1.setText(PW)
    dlg.pw2.setText(PW)
    dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()


# ---------------------------------------------------------------------- the first start
def test_a_new_database_is_made_in_the_chosen_folder(qapp, tmp_path, monkeypatch, folder):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    (tmp_path / "mine").mkdir()
    folder.append(tmp_path / "mine")

    def run(dlg):
        assert dlg.place.edit.text() == str(tmp_path / "radriskmap.rrm")
        dlg.place.change.click()
        assert dlg.place.edit.text() == str(tmp_path / "mine" / "radriskmap.rrm")
        fill(dlg)
        return dlg.result()

    monkeypatch.setattr(NewAccountDialog, "exec", run)
    session = open_session(tmp_path / "radriskmap.rrm")
    assert session.path == tmp_path / "mine" / "radriskmap.rrm" and session.path.exists() and session.lock.held
    assert not (tmp_path / "radriskmap.rrm").exists()
    session.close()


def test_a_folder_with_a_database_offers_to_open_it(qapp, tmp_path, monkeypatch, folder, answers):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    (tmp_path / "shared").mkdir()
    there = tmp_path / "shared" / "radriskmap.rrm"
    SecureStore.create(there, "admin", "", PW)
    before = there.read_bytes()
    folder += [tmp_path / "shared"] * 2
    answers += [tr("btn_cancel"), tr("btn_place_open")]

    def run(dlg):
        dlg.place.change.click()
        assert dlg.place.path == tmp_path / "radriskmap.rrm" and dlg.existing is None
        dlg.place.change.click()
        return dlg.result()

    def login(dlg):
        assert dlg.store.path == there and there.read_bytes() == before
        dlg.password.setText(PW)
        dlg._login()
        return dlg.result()

    monkeypatch.setattr(NewAccountDialog, "exec", run)
    monkeypatch.setattr(LoginDialog, "exec", login)
    session = open_session(tmp_path / "radriskmap.rrm")
    assert session.path == there and not session.read_only
    session.close()


def test_a_file_that_came_meanwhile_is_never_written_over(qtbot, tmp_path):
    path = tmp_path / "radriskmap.rrm"
    dlg = NewAccountDialog("t", "", place=path)
    qtbot.addWidget(dlg)
    path.write_bytes(b"of somebody else")
    fill(dlg)
    assert dlg.result() != QDialog.Accepted and "radriskmap.rrm" in dlg.error.text()


def test_a_folder_that_takes_no_file_is_refused(qtbot, tmp_path, monkeypatch, folder, answers):
    def refuse(_):
        raise PermissionError(errno.EACCES, "denied", "trial-file")
    monkeypatch.setattr(database_place, "check_writable", refuse)
    dlg = NewAccountDialog("t", "", place=tmp_path / "a.rrm")
    qtbot.addWidget(dlg)
    folder.append(tmp_path / "locked")
    dlg.place.change.click()
    assert dlg.place.path == tmp_path / "a.rrm"
    assert len(answers.asked) == 1 and "locked" in answers.asked[0] and "trial-file" not in answers.asked[0]


def test_a_new_user_of_an_old_database_is_not_asked_for_a_place(qtbot):
    dlg = NewAccountDialog("t", "", with_role=True)
    qtbot.addWidget(dlg)
    assert dlg.place is None


# ---------------------------------------------------------------------- Settings > Database
@pytest.fixture
def page(window, qtbot):  # noqa: F811
    dlg = SettingsDialog(window)
    qtbot.addWidget(dlg)
    return dlg.place


def test_the_database_moves_and_work_goes_on_there(window, page, tmp_path, folder, answers):  # noqa: F811
    old, new = window.session.path, tmp_path / "new place" / window.session.path.name
    new.parent.mkdir()
    old.with_name("risk_config.json").write_text("{}")
    window.db.save(Facility("Before", 32.8, 13.1))
    folder.append(new.parent)
    answers.append(tr("btn_place_move"))
    page.row.change.click()

    assert window.session.path == window.db.path == new and page.row.edit.text() == str(new)
    assert window.settings.value("db/path") == str(new) and new.name in window.windowTitle()
    assert read_lock(new).token == window.session.lock.info.token and window.session.lock.heartbeat()
    assert not old.exists() and not lock_path(old).exists()
    kept, = old.parent.glob("*_moved.rrm")
    assert names(kept) == ["Before"] and kept.name in answers.asked[-1]
    assert (new.parent / "risk_config.json").exists() and not list(new.parent.glob("*.move-part"))
    window.db.save(Facility("After", 32.8, 13.1))
    assert names(new) == ["After", "Before"] and names(kept) == ["Before"] and not old.exists()
    assert "db_move" in [a["action"] for a in window.db.audit()]


@pytest.mark.parametrize("answer", ["cancel", "none", "same"])
def test_nothing_moves_without_a_yes(window, page, tmp_path, folder, answers, answer):  # noqa: F811
    old = window.session.path
    (tmp_path / "x").mkdir()
    folder.append({"cancel": tmp_path / "x", "none": None, "same": old.parent}[answer])
    answers.append(tr("btn_cancel"))
    page.row.change.click()
    assert window.session.path == old and old.exists() and not list((tmp_path / "x").iterdir())


def test_a_database_in_the_new_folder_stays_as_it_is(window, page, tmp_path, folder, answers):  # noqa: F811
    there = tmp_path / "x" / window.session.path.name
    there.parent.mkdir()
    there.write_bytes(b"another")
    folder.append(there.parent)
    page.row.change.click()
    assert there.read_bytes() == b"another" and window.session.path != there and len(answers.asked) == 1


@pytest.mark.parametrize("step", ["copyfile", "replace_retrying", "sha256"])
def test_a_move_that_fails_changes_nothing(window, page, tmp_path, folder, answers, monkeypatch, step):  # noqa: F811
    old = window.session.path
    old.with_name("risk_config.json").write_text("{}")
    (tmp_path / "x").mkdir()
    folder.append(tmp_path / "x")
    answers.append(tr("btn_place_move"))

    def fail(*a):
        raise OSError(errno.ENOSPC, "No space left on device")

    if step == "sha256":
        monkeypatch.setattr(relocate, "sha256", lambda p: str(p))
    else:
        monkeypatch.setattr(relocate.shutil if step == "copyfile" else relocate, step, fail)
    page.row.change.click()
    assert window.session.path == old and not list((tmp_path / "x").iterdir())
    assert window.session.lock.heartbeat() and not window.session.read_only
    window.db.save(Facility("Still here", 32.8, 13.1))
    assert names(old) == ["Still here"]
    assert window.db.audit()[0]["action"] != "db_move" and len(answers.asked) == 2


def test_a_database_that_somebody_took_over_is_not_moved(window, page, tmp_path, folder, answers):  # noqa: F811
    old = window.session.path
    (tmp_path / "x").mkdir()
    FileLock(old, "second", "Second").acquire(force=True)
    folder.append(tmp_path / "x")
    answers.append(tr("btn_place_move"))
    page.row.change.click()
    assert old.exists() and not list((tmp_path / "x").iterdir()) and window.session.read_only
    assert read_lock(old).user == "second"


# ---------------------------------------------------------------------- the file is gone
def test_a_missing_database_is_asked_about(qapp, tmp_path, monkeypatch, answers):
    path, fresh, other = tmp_path / "gone" / "a.rrm", tmp_path / "fresh.rrm", tmp_path / "b.rrm"
    answers.append(tr("act_exit").replace("&", ""))
    assert find_lost(path, fresh) is None and "a.rrm" in answers.asked[0]
    answers.append(tr("act_new_db").replace("&", ""))
    assert find_lost(path, fresh) == fresh
    fresh.write_bytes(b"x")
    answers.append(tr("act_new_db").replace("&", ""))
    assert find_lost(path, fresh) == path
    started = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: started.append(a[2]) or (str(other), ""))
    answers.append(tr("btn_other_db"))
    assert find_lost(path, fresh) == other and Path(started[0]) == tmp_path
    assert find_lost(fresh, fresh) == fresh and not answers


def test_try_again_finds_a_disk_that_was_connected(qapp, tmp_path, monkeypatch, answers):
    path = tmp_path / "a.rrm"
    run = QMessageBox.exec

    def connect(box):
        if len(answers) == 1:
            path.write_bytes(b"x")
        return run(box)

    monkeypatch.setattr(QMessageBox, "exec", connect)
    answers += [tr("btn_try_again")] * 2
    assert find_lost(path, tmp_path / "f.rrm") == path and not answers


@pytest.mark.parametrize("saved, given, asked", [("gone.rrm", None, True), ("gone.rrm", "other.rrm", False),
                                                 (None, None, False), ("old.db", None, False)])
def test_the_start_asks_only_about_a_database_that_was_opened_before(qapp, tmp_path, monkeypatch, saved, given, asked):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    if saved:
        settings.setValue("db/path", str(tmp_path / saved))
    questions, opened = [], []
    monkeypatch.setattr(app, "QSettings", lambda *a: settings)
    monkeypatch.setattr(app, "splash_enabled", lambda: False)
    monkeypatch.setattr(app.qt_ar, "install", lambda lang: None)  # it would stay for the next tests
    monkeypatch.setattr(app, "default_db_path", lambda: tmp_path / "default.rrm")
    monkeypatch.setattr(app, "find_lost", lambda path, fresh: questions.append(path.name))
    monkeypatch.setattr(app, "open_session", lambda path: opened.append(path.name))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: None)
    before = qapp.quitOnLastWindowClosed(), qapp.layoutDirection(), qapp.styleSheet(), language()
    try:
        assert app.main(["x", str(tmp_path / given)] if given else ["x"]) == 0
    finally:
        qapp.setQuitOnLastWindowClosed(before[0])
        qapp.setLayoutDirection(before[1])
        qapp.setStyleSheet(before[2])
        set_language(before[3])
    assert questions == (["gone.rrm"] if asked else [])
    assert opened == ([] if asked else [given or "default.rrm"])
