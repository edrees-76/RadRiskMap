"""Faults of the lock screen, of saving and of opening a file, each found by a test of these windows."""
import errno
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QMessageBox
from test_gui_smoke import PW, window  # noqa: F401  (fixture)

from radriskmap import secure
from radriskmap.db import Database
from radriskmap.gui import auth_dialogs, recovery_dialogs, session_commands
from radriskmap.gui.audit_text import without_marks
from radriskmap.gui.auth_dialogs import AuditDialog, UsersDialog, open_session, reauthenticate
from radriskmap.gui.i18n import tr
from radriskmap.gui.idle_lock import UnlockDialog
from radriskmap.gui.overlay_dialog import OverlayDialog
from radriskmap.gui.reasons import reason
from radriskmap.lock import FileLock
from radriskmap.secure import SecureStore

NEW = "another pass 2027"
FULL = OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture
def disk(window, monkeypatch):  # noqa: F811
    """A disk that can be full: with ``disk.full = True`` nothing is saved any more."""
    state = SimpleNamespace(full=False)
    save = SecureStore.save

    def guarded(store, con):
        if state.full:
            store.dirty = True
            raise FULL
        save(store, con)

    monkeypatch.setattr(SecureStore, "save", guarded)
    return state


@pytest.fixture
def at_lock(window, monkeypatch):  # noqa: F811
    """What the user does at each lock screen: types a password, or None for "Log out"."""
    state = SimpleNamespace(todo=[], shown=[], look=lambda: window.isVisible())

    def run(dlg):
        state.shown.append(state.look())
        assert state.todo, "one more lock screen than expected"
        typed = state.todo.pop(0)
        if typed is None:
            dlg.b_logout.click()
        else:
            dlg.password.setText(typed)
            dlg.b_unlock.click()

    monkeypatch.setattr(UnlockDialog, "exec", run)
    return state


def actions(session):
    return [a["action"] for a in session.db.audit()]


def finish(window, disk):  # noqa: F811
    """Or closing the window after the test would ask what to do with the unsaved edits."""
    disk.full = window.session.store.dirty = False


# ---------------------------------------------------------------------- lock screen
def test_cancelling_a_log_out_on_the_lock_screen_does_not_open_the_program(window, disk, at_lock, told, boxes):  # noqa: F811
    """"Log out", then "Cancel" at the question about unsaved changes, showed the data to anyone."""
    window.session.store.dirty = disk.full = True
    left = []
    window.logoutRequested.connect(lambda: left.append(True))
    at_lock.todo += [None, PW]
    boxes.answers += [tr("btn_cancel"), tr("btn_cancel")]  # leaving; then the save after the unlock
    try:
        window.idle.lock()
        assert at_lock.shown == [False, False]  # out of sight, and the password was asked for again
        assert window.isVisible() and not left and not window.idle.stopped
    finally:
        finish(window, disk)


def test_the_screen_is_locked_although_the_disk_is_full(window, disk, at_lock, told, boxes):  # noqa: F811
    """The question about the failed save came first and left the data in view until somebody answered."""
    disk.full = True
    at_lock.look = lambda: (window.isVisible(), list(told), boxes.texts)
    at_lock.todo.append(PW)
    boxes.answers.append(tr("btn_cancel"))
    try:
        window.idle.lock()
        assert at_lock.shown == [(False, [], [])]
        assert told == [("critical", tr("err_save_failed", err=reason(FULL)))]  # once the user is back
        assert window.session.store.dirty
        assert actions(window.session)[:2] == ["screen_unlock", "screen_lock"]
    finally:
        finish(window, disk)


def test_a_form_open_during_the_lock_still_saves_afterwards(window, at_lock):  # noqa: F811
    """It came back after the unlock, but its OK did nothing: hiding it had counted as Cancel."""
    form = QDialog(window)
    form.resize(300, 80)
    text = QLineEdit(form)
    at_lock.look = lambda: (form.windowOpacity(), form.childAt(text.geometry().center()) is text)
    at_lock.todo.append(PW)

    def lock():
        text.setText("typed before the lock")
        window.idle.lock()
        at_lock.shown.append(at_lock.look())
        QTimer.singleShot(0, form.accept)

    QTimer.singleShot(0, lock)
    QTimer.singleShot(20_000, form, form.reject)  # the test must not wait for ever
    assert form.exec() == QDialog.Accepted and text.text() == "typed before the lock"
    assert at_lock.shown == [(0.0, False), (1.0, True)]  # out of sight and covered, then back


def test_logging_out_on_the_lock_screen_ends_an_open_form(window, at_lock):  # noqa: F811
    asked = []

    class Asks(QDialog):
        def done(self, result):
            asked.append(result)  # a form that asks about its typed text would show it here

    form = Asks(window)
    at_lock.todo.append(None)
    QTimer.singleShot(0, window.idle.lock)
    QTimer.singleShot(20_000, form, lambda: QDialog.done(form, 7))
    assert form.exec() == QDialog.Rejected and asked == []
    assert not window.isVisible() and window._closing_for == "logout"


def test_the_right_password_is_accepted_after_a_new_key_could_not_be_saved(window, disk, told, boxes, qtbot):  # noqa: F811
    """Disabling a user makes a new key; with the disk full, the lock screen then refused everybody."""
    s = window.session
    s.store.add_user("second", "", "admin", PW)
    s.db.log("user_add")
    disk.full = True
    boxes.answers.append(tr("btn_cancel"))
    try:
        s.store.update_user("second", active=False)
        s.db.log("user_disable", "second")
        with pytest.raises(secure.AuthError):
            reauthenticate(s, "not the password")
        s.db.on_change = s.store.save = lambda con: None  # the failed attempt is written down later
        dlg = UnlockDialog(s)
        qtbot.addWidget(dlg)
        dlg.password.setText(PW)
        dlg.b_unlock.click()
        assert dlg.result() == QDialog.Accepted and not dlg.logout
    finally:
        finish(window, disk)


# ---------------------------------------------------------------------- what is said to be done
@pytest.mark.parametrize("command", ["change_password", "recovery_question"])
def test_nothing_is_called_changed_that_was_not_saved(window, disk, told, boxes, monkeypatch, command):  # noqa: F811
    passwords = [PW, NEW]

    def fill(dlg):
        dlg.old.setText(PW)
        if command == "change_password":
            dlg.old.setText(passwords[0])
            dlg.pw1.setText(passwords[1])
            dlg.pw2.setText(passwords[1])
            passwords.reverse()
        else:
            dlg.question.setCurrentText("سؤال")
            dlg.answer1.setText("كتاب الأيام لطه حسين")
            dlg.answer2.setText("كتاب الأيام لطه حسين")
        dlg._ok()
        return dlg.result()

    monkeypatch.setattr(session_commands.ChangePasswordDialog, "exec", fill)
    monkeypatch.setattr(recovery_dialogs.RecoveryQuestionDialog, "exec", fill)
    disk.full = True
    boxes.answers.append(tr("btn_cancel"))
    try:
        getattr(window, command)()
        assert told == [("critical", tr("err_save_failed", err=reason(FULL)))]
        disk.full = False
        told.clear()
        getattr(window, command)()
        assert [kind for kind, _ in told] == ["information"]  # and it is said when it is true
    finally:
        finish(window, disk)


def test_users_cannot_be_changed_once_the_program_became_read_only(window, qtbot, told):  # noqa: F811
    """The lock can be lost while the window is open: it announced a new key that no file ever had."""
    s = window.session
    s.store.add_user("second", "", "admin", PW)
    s.db.log("user_add")
    dlg = UsersDialog(s, window)
    qtbot.addWidget(dlg)
    dlg.table.selectRow(1)
    window._go_read_only("lost")
    told.clear()
    dlg._toggle()
    assert told == [("warning", tr("why_read_only"))] and s.store.user("second").active


@pytest.mark.parametrize("which", ["audit", "layers"])
def test_a_table_open_in_excel_is_not_written_and_the_user_hears_why(window, qtbot, told, tmp_path, monkeypatch, which):  # noqa: F811
    if which == "audit":
        dlg, save = AuditDialog(window.session, window), "_export"
    else:
        from radriskmap.geo.overlay import Overlay, Shape
        window.overlays.append(Overlay("layer", "kml", [Shape("p", "point", [[(13.0, 32.0)]], "#ff0000")], 1))
        dlg, save = OverlayDialog(window), "_csv"
    qtbot.addWidget(dlg)
    taken = tmp_path / "taken.csv"
    taken.mkdir()  # Windows refuses it with the same error as a file that Excel holds
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(taken), ""))
    logged = actions(window.session)
    getattr(dlg, save)()
    [(kind, text)] = told
    refused = reason(PermissionError(errno.EACCES, "", str(taken)))
    assert kind == "critical" and without_marks(text) == without_marks(tr("export_failed", err=refused))
    assert actions(window.session) == logged  # no export in the log that never was


# ---------------------------------------------------------------------- opening a file
@pytest.fixture
def new_account(monkeypatch, settings_file):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)

    def fill(dlg):
        dlg.pw1.setText(PW)
        dlg.pw2.setText(PW)
        dlg._ok()
        return dlg.result()

    monkeypatch.setattr(auth_dialogs.NewAccountDialog, "exec", fill)


def test_a_folder_that_cannot_be_written_is_explained(qapp, tmp_path, new_account, told):
    (tmp_path / "file").write_text("x")
    assert open_session(tmp_path / "file" / "new.rrm") is None
    [(kind, text)] = told
    assert kind == "critical" and text.startswith(tr("err_save_failed", err="").split("\n")[0])


def test_an_old_file_in_use_is_kept_and_the_new_database_opens(qapp, tmp_path, new_account, told, monkeypatch):
    plain = tmp_path / "old.db"
    Database(plain).log("kept")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    refused = PermissionError(errno.EACCES, "in use", str(plain))
    real = Path.unlink

    def unlink(self, *a, **k):
        if self == plain:
            raise refused
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    session = open_session(plain)
    assert session is not None and session.path == plain.with_suffix(".rrm")
    assert told == [("warning", tr("plain_not_deleted", err=reason(refused)))]
    assert "db_plain_deleted" not in actions(session) and plain.exists()
    session.close()


def test_a_damaged_old_database_is_refused_with_words(qapp, tmp_path, new_account, told):
    path = tmp_path / "damaged.db"
    path.write_bytes(secure.SQLITE_MAGIC + b"\x55" * 4096)
    assert open_session(path) is None
    assert told == [("critical", tr("err_damaged"))] and not path.with_suffix(".rrm").exists()


@pytest.mark.parametrize("fails", ["kind", "read"])
def test_a_file_that_windows_refuses_to_read_is_explained(qapp, tmp_path, new_account, told, monkeypatch, fails):
    path = tmp_path / "r.rrm"
    SecureStore.create(path, "admin", "", PW)[1].close()
    refused = PermissionError(errno.EACCES, "denied", str(path))

    def no(*a):
        raise refused

    monkeypatch.setattr(secure if fails == "kind" else SecureStore, fails, no)
    assert open_session(path) is None
    assert told == [("critical", tr("err_open_db", err=reason(refused)))]


def test_a_lock_that_cannot_be_taken_over_gives_read_only(qapp, tmp_path, told, monkeypatch):
    path = tmp_path / "r.rrm"
    FileLock(path, "other", "Other").acquire()
    monkeypatch.setattr("radriskmap.lock.STALE_S", -1)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    acquire = FileLock.acquire

    def refused(self, force=False):
        if force:
            raise OSError("network gone")
        return acquire(self)

    monkeypatch.setattr(FileLock, "acquire", refused)
    user = secure.User("me", "Me", "admin", True, "")
    assert auth_dialogs._acquire_lock(path, user, None) == (None, True)
    assert told == [("warning", tr("err_lock_unreadable", err="network gone"))]
