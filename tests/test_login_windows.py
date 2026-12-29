"""What the user meets at the door: logging in, the lock screen, a file somebody else has open, one's own
password and the accounts of others."""
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QMessageBox
from test_gui_smoke import PW, window  # noqa: F401  (fixture)

from radriskmap import login_state, secure
from radriskmap.gui import auth_dialogs, i18n
from radriskmap.gui.auth_dialogs import (
    MAX_ATTEMPTS,
    AuditDialog,
    ChangePasswordDialog,
    LoginDialog,
    NewAccountDialog,
    UsersDialog,
    open_session,
)
from radriskmap.gui.i18n import tr
from radriskmap.gui.idle_lock import DEFAULT_MINUTES, SETTING_KEY, UnlockDialog, lock_minutes
from radriskmap.lock import FileLock, lock_path, read_lock
from radriskmap.secure import SecureStore

NEW = "another pass 2027"
WRONG = "not the password"


def actions(session):
    return [a["action"] for a in session.db.audit()]


def press(dlg, button=QDialogButtonBox.Ok):
    dlg.findChild(QDialogButtonBox).button(button).click()


@pytest.fixture
def path(tmp_path, monkeypatch, settings_file):
    """A database with an administrator, an analyst and an account that is switched off."""
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    p = tmp_path / "door.rrm"
    store, con, _ = SecureStore.create(p, "admin", "", PW)
    store.add_user("analyst", "Second Person", "analyst", PW)
    store.add_user("gone", "", "viewer", PW)
    store.update_user("gone", active=False)
    store.save(con)
    con.close()
    return p


@pytest.fixture
def login(qtbot, path):
    dlg = LoginDialog(SecureStore.read(path))
    qtbot.addWidget(dlg)
    return dlg


@pytest.fixture
def types(monkeypatch):
    """What is typed at the next log-in windows; None closes the window."""
    todo = []

    def run(dlg):
        name, password = todo.pop(0) or (None, None)
        if name is None:
            press(dlg, QDialogButtonBox.Cancel)
        else:
            dlg.username.setCurrentIndex(dlg.username.findData(name))
            dlg.password.setText(password)
            press(dlg)
        return dlg.result()

    monkeypatch.setattr(LoginDialog, "exec", run)
    return todo


# ---------------------------------------------------------------------- log-in window
def test_only_active_accounts_are_offered_with_their_names(login):
    names = [login.username.itemText(i) for i in range(login.username.count())]
    assert names == ["admin", "Second Person (analyst)"]


def test_an_empty_password_is_no_attempt(login):
    press(login)
    assert login.error.text() == tr("err_no_password") and login.attempts == 0
    assert login_state.LoginLedger(login.store.path).pending() == []


def test_wrong_passwords_count_down_and_close_the_window(login, told):
    for left in range(MAX_ATTEMPTS - 1, 0, -1):
        login.password.setText(WRONG)
        press(login)
        assert login.error.text() == tr("err_login_pw", left=left) and login.password.text() == ""
    login.password.setText(WRONG)
    press(login)
    assert told == [("critical", tr("err_too_many"))]
    assert login.result() == QDialog.Rejected and login.result_session is None


def test_after_five_wrong_passwords_even_the_right_one_has_to_wait(login, qtbot, told, monkeypatch):
    ledger = login_state.LoginLedger(login.store.path)
    for _ in range(MAX_ATTEMPTS):
        ledger.failed("admin")
    again = LoginDialog(SecureStore.read(login.store.path))  # starting the program again does not help
    qtbot.addWidget(again)
    again.password.setText(PW)
    press(again)
    assert again.error.text() == tr("err_login_delayed", wait=i18n.counted(2, "second"))
    assert again.result_session is None and again.password.text() == "" and again.attempts == 0
    later = time.time() + 5
    monkeypatch.setattr(login_state.time, "time", lambda: later)
    again.password.setText(PW)
    press(again)
    assert again.result() == QDialog.Accepted and again.result_session[1].username == "admin"


def test_no_log_in_when_attempts_cannot_be_counted(login, monkeypatch, tmp_path):
    (tmp_path / "file").write_text("x")
    monkeypatch.setattr(login_state, "state_root", lambda: tmp_path / "file" / "auth")
    login.password.setText(PW)
    press(login)
    assert login.error.text().startswith(tr("err_login_state", err="").split("\n")[0].rstrip(" .:"))
    assert login.result_session is None


def test_a_damaged_database_is_named_after_the_password(login, told, monkeypatch):
    def damaged(*a, **k):
        raise secure.FileFormatError("tag")

    monkeypatch.setattr(login.store, "_open_content", damaged)
    login.password.setText(PW)
    press(login)
    assert told == [("critical", tr("err_damaged"))] and login.result() == QDialog.Rejected


def test_the_user_name_is_remembered_only_when_asked_and_never_the_password(login, qtbot, settings_file):
    def enter(dlg, name, remember):
        dlg.username.setCurrentIndex(dlg.username.findData(name))
        dlg.remember.setChecked(remember)
        dlg.password.setText(PW)
        press(dlg)

    def reopened():
        dlg = LoginDialog(SecureStore.read(login.store.path))
        qtbot.addWidget(dlg)
        return dlg

    enter(login, "analyst", True)
    second = reopened()
    assert second.username.currentData() == "analyst" and second.remember.isChecked()
    stored = QSettings(settings_file, QSettings.IniFormat)
    assert [stored.value(k) for k in stored.allKeys()] == ["analyst"]
    enter(second, "analyst", False)
    third = reopened()
    assert third.username.currentData() == "admin" and not third.remember.isChecked()


# ---------------------------------------------------------------------- opening a database
def test_a_new_database_starts_with_its_administrator(qapp, tmp_path, monkeypatch, told):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)

    def fill(dlg):
        assert dlg.username.text() == "admin" and dlg.role is None and not dlg.pw1.text()
        dlg.display.setText("First Person")
        dlg.pw1.setText(PW)
        dlg.pw2.setText(PW)
        press(dlg)
        return dlg.result()

    monkeypatch.setattr(NewAccountDialog, "exec", fill)
    session = open_session(tmp_path / "new.rrm")
    assert (session.user.username, session.user.display, session.user.role) == ("admin", "First Person", "admin")
    assert actions(session) == ["db_create"] and session.lock.held
    session.close()
    assert not lock_path(session.path).exists() and SecureStore.read(session.path).login("admin", PW)


def test_nothing_is_created_when_the_first_account_is_cancelled(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(NewAccountDialog, "exec", lambda dlg: press(dlg, QDialogButtonBox.Cancel) or dlg.result())
    assert open_session(tmp_path / "new.rrm") is None
    assert not (tmp_path / "new.rrm").exists()


@pytest.mark.parametrize("fields, error", [
    (dict(username="  "), "err_username"),
    (dict(pw2=NEW), "err_mismatch"),
    (dict(pw1="short", pw2="short"), "err_short_password"),
    (dict(username="Password-2026", pw1="password-2026", pw2="password-2026"), "err_password_username"),
])
def test_the_first_account_is_checked_before_the_file_is_made(qtbot, fields, error):
    dlg = NewAccountDialog("t", "")
    qtbot.addWidget(dlg)
    for name, value in {"username": "admin", "pw1": PW, "pw2": PW, **fields}.items():
        getattr(dlg, name).setText(value)
    press(dlg)
    assert dlg.error.text() == tr(error, n=secure.MIN_PASSWORD) and dlg.result() != QDialog.Accepted


@pytest.mark.parametrize("content, key", [(b"%PDF-1.7 something else entirely", "err_not_rrm"),
                                          (secure.MAGIC + b"\x00" * 40, "err_damaged")])
def test_a_file_that_is_no_database_is_refused_with_words(qapp, tmp_path, told, content, key):
    p = tmp_path / "other.rrm"
    p.write_bytes(content)
    assert open_session(p) is None
    assert told == [("critical", tr(key, path=auth_dialogs.shown_path(p)))] and p.read_bytes() == content


def test_an_old_database_is_not_converted_over_an_existing_one(qapp, path, told):
    old = path.with_suffix(".db")
    old.write_bytes(secure.SQLITE_MAGIC + b"\x00" * 100)
    before = path.read_bytes()
    assert open_session(old) is None
    assert told == [("warning", tr("err_target_exists", path=auth_dialogs.shown_path(path)))]
    assert path.read_bytes() == before


def test_closing_the_log_in_window_opens_nothing(qapp, path, types):
    types.append(None)
    assert open_session(path) is None and not lock_path(path).exists()


@pytest.fixture
def held(path):
    """Another user has the database open for editing."""
    other = FileLock(path, "analyst", "Second Person")
    assert other.acquire() is None
    return other


def test_a_database_open_elsewhere_can_be_read_but_not_written(qapp, path, held, types, boxes):
    before = path.read_bytes()
    types.append(("admin", PW))
    boxes.answers.append(tr("btn_read_only"))
    session = open_session(path)
    assert "Second Person" in boxes.texts[0]
    assert session.read_only and session.lock is None
    assert session.can("view") and session.can("report") and not session.can("edit") and not session.can("users")
    session.db.log("anything")
    session.close()
    assert path.read_bytes() == before and read_lock(path).token == held.info.token


def test_giving_up_on_a_database_open_elsewhere(qapp, path, held, types, boxes):
    types.append(("admin", PW))
    boxes.answers.append("Cancel")
    assert open_session(path) is None and read_lock(path).token == held.info.token


@pytest.mark.parametrize("answer, opened, read_only", [
    (QMessageBox.Yes, True, False), (QMessageBox.No, True, True), (QMessageBox.Cancel, False, None)])
def test_a_lock_left_by_a_crash_is_taken_over_only_on_yes(qapp, path, held, types, monkeypatch, answer, opened, read_only):
    monkeypatch.setattr("radriskmap.lock.STALE_S", -1)
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a) or answer)
    types.append(("admin", PW))
    session = open_session(path)
    assert (session is not None) is opened and len(asked) == 1
    assert asked[0][4] == QMessageBox.No  # Enter does not take it over
    assert (read_lock(path).token != held.info.token) is (answer == QMessageBox.Yes)
    if session:
        assert session.read_only is read_only
        session.close()


# ---------------------------------------------------------------------- lock screen
@pytest.fixture
def lock(window, qtbot):  # noqa: F811
    dlg = UnlockDialog(window.session)
    qtbot.addWidget(dlg)
    dlg.show()
    return dlg


def test_the_lock_screen_does_not_open_without_the_password(lock, qtbot):
    lock.b_unlock.click()
    assert lock.error.text() == tr("err_no_password") and lock.attempts == 0
    qtbot.keyClick(lock, Qt.Key_Escape)
    lock.close()
    assert lock.isVisible() and lock.result() != QDialog.Accepted


def test_five_wrong_passwords_on_the_lock_screen_end_the_session(lock, window):  # noqa: F811
    for left in range(MAX_ATTEMPTS - 1, 0, -1):
        lock.password.setText(WRONG)
        lock.b_unlock.click()
        assert lock.error.text() == tr("err_login_pw", left=left) and not lock.logout
    lock.password.setText(WRONG)
    lock.b_unlock.click()
    assert lock.logout and not lock.isVisible()


def test_the_lock_screen_waits_after_failed_attempts(lock, window):  # noqa: F811
    ledger = login_state.LoginLedger(window.session.path)
    for _ in range(MAX_ATTEMPTS):
        ledger.failed("admin")
    lock.password.setText(PW)
    lock.b_unlock.click()
    assert lock.isVisible() and lock.password.text() == ""
    assert lock.error.text() == tr("err_login_delayed", wait=i18n.counted(2, "second"))


def test_failed_attempts_at_the_lock_screen_are_in_the_log(lock, window):  # noqa: F811
    lock.password.setText(WRONG)
    lock.b_unlock.click()
    lock.password.setText(PW)
    lock.b_unlock.click()
    assert lock.result() == QDialog.Accepted and not lock.logout
    assert actions(window.session)[0] == "login_failed"


@pytest.mark.parametrize("stored, minutes", [("5", 5), ("0", 0), ("-3", 0), ("soon", DEFAULT_MINUTES)])
def test_minutes_until_the_lock(window, stored, minutes):  # noqa: F811
    window.db.set_setting(SETTING_KEY, stored)
    assert lock_minutes(window.db) == minutes
    window.idle.restart()
    assert window.idle.timer.isActive() is (minutes > 0)
    assert not minutes or window.idle.timer.interval() == minutes * 60_000


def test_the_program_locks_by_itself_unless_somebody_works(window, qtbot, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(window, "lock_screen", lambda manual: seen.append((manual, window.idle.locked)))
    idle = window.idle
    idle.timer.setInterval(400)
    idle.timer.start()
    for _ in range(6):  # longer than the interval in all, never without a key for that long
        qtbot.wait(120)
        qtbot.keyClick(window, Qt.Key_Shift)
        assert not seen
    qtbot.waitUntil(lambda: bool(seen), timeout=5000)
    assert seen == [(False, True)] and not idle.locked
    assert idle.timer.isActive() and idle.timer.interval() == DEFAULT_MINUTES * 60_000


def test_the_lock_does_not_start_twice(window, monkeypatch):  # noqa: F811
    seen = []

    def screen(manual):
        seen.append(manual)
        window.idle.lock()  # the time runs out while the lock screen is open

    monkeypatch.setattr(window, "lock_screen", screen)
    window.lock_now()
    assert seen == [True]


# ---------------------------------------------------------------------- one's own password
@pytest.fixture
def change(window, qtbot):  # noqa: F811
    dlg = ChangePasswordDialog(window.session, window)
    qtbot.addWidget(dlg)

    def fill(old, new, again=None):
        dlg.old.setText(old)
        dlg.pw1.setText(new)
        dlg.pw2.setText(new if again is None else again)
        press(dlg)
        return dlg.error.text()

    return SimpleNamespace(dlg=dlg, fill=fill, session=window.session)


@pytest.mark.parametrize("old, new, again, error", [
    ("", NEW, NEW, "err_no_password"), (WRONG, NEW, NEW, "err_old_password"),
    (PW, NEW, PW, "err_mismatch"), (PW, "short", "short", "err_short_password")])
def test_a_password_is_not_changed_when_something_is_wrong(change, old, new, again, error):
    assert change.fill(old, new, again) == tr(error, n=secure.MIN_PASSWORD)
    assert change.dlg.result() != QDialog.Accepted
    assert SecureStore.read(change.session.path).login("admin", PW)


def test_guessing_the_old_password_has_to_wait_too(change):
    for _ in range(MAX_ATTEMPTS):
        assert change.fill(WRONG, NEW) == tr("err_old_password")
    assert change.fill(PW, NEW) == tr("err_login_delayed", wait=i18n.counted(2, "second"))


def test_the_new_password_opens_the_file_and_the_old_one_does_not(change):
    change.fill(PW, NEW)
    assert change.dlg.result() == QDialog.Accepted and "password_change" in actions(change.session)
    assert SecureStore.read(change.session.path).login("admin", NEW)
    with pytest.raises(secure.AuthError):
        SecureStore.read(change.session.path).login("admin", PW)


def test_no_password_is_changed_after_the_file_became_read_only(change):
    change.session.read_only = True
    assert change.fill(PW, NEW) == tr("err_password_read_only")


# ---------------------------------------------------------------------- the accounts of others
@pytest.fixture
def users(window, qtbot, told, monkeypatch):  # noqa: F811
    s = window.session
    s.store.add_user("second", "Second Person", "analyst", PW)
    s.db.log("user_add", "second")
    dlg = UsersDialog(s, window)
    qtbot.addWidget(dlg)
    dlg.questions = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: dlg.questions.append(a[2]) or QMessageBox.Yes)
    return dlg


def row(dlg, r):
    return [dlg.table.item(r, c).text() for c in range(dlg.table.columnCount())]


def on_disk(dlg):
    return {u.username: u for u in SecureStore.read(dlg.session.path).users}


@pytest.mark.parametrize("command", ["_role", "_password", "_toggle", "_remove"])
def test_a_user_must_be_chosen_first(users, told, command):
    users.table.clearSelection()
    getattr(users, command)()
    assert told == [("information", tr("err_select_user"))] and not users.questions


def test_a_user_is_added_and_can_log_in(users, monkeypatch):
    def fill(dlg):
        assert dlg.role.currentData() == "analyst"
        dlg.username.setText("third")
        dlg.role.setCurrentIndex(dlg.role.findData("viewer"))
        dlg.pw1.setText(NEW)
        dlg.pw2.setText(NEW)
        press(dlg)
        return dlg.result()

    monkeypatch.setattr(NewAccountDialog, "exec", fill)
    users._add()
    assert row(users, 2)[:4] == ["third", "third", tr("role_viewer"), tr("user_active")]
    assert actions(users.session)[0] == "user_add"
    assert SecureStore.read(users.session.path).login("third", NEW)[1].role == "viewer"


def test_a_name_that_is_taken_is_refused(users, told, monkeypatch):
    monkeypatch.setattr(NewAccountDialog, "exec", lambda dlg: QDialog.Accepted)
    monkeypatch.setattr(NewAccountDialog, "values", lambda dlg: ("SECOND", "", "viewer", NEW))
    logged = actions(users.session)
    users._add()
    assert told == [("warning", tr("err_exists"))] and users.table.rowCount() == 2
    assert actions(users.session) == logged


def test_the_role_changes_and_the_log_names_the_new_one(users, monkeypatch):
    users.table.selectRow(1)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: (tr("role_viewer"), True))
    users._role()
    assert row(users, 1)[2] == tr("role_viewer") and on_disk(users)["second"].role == "viewer"
    entry = users.session.db.audit()[0]
    assert (entry["action"], entry["target"], entry["details"]) == ("user_role", "second", "viewer")


def test_the_last_administrator_stays_one(users, told, monkeypatch):
    users.table.selectRow(0)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: (tr("role_viewer"), True))
    users._role()
    users._toggle()
    assert told == [("warning", tr("err_last_admin"))] * 2
    assert on_disk(users)["admin"].role == "admin" and on_disk(users)["admin"].active


def test_an_administrator_gives_a_new_password(users, monkeypatch, told):
    users.table.selectRow(1)
    typed = [("short", True), ("", False), (NEW, True)]
    monkeypatch.setattr(auth_dialogs, "ask_password", lambda *a: typed.pop(0))
    users._password()
    assert told == [("warning", tr("err_short_password", n=secure.MIN_PASSWORD))]
    users._password()  # cancelled
    assert SecureStore.read(users.session.path).login("second", PW)
    users._password()
    assert SecureStore.read(users.session.path).login("second", NEW)
    assert actions(users.session)[0] == "user_password_reset"


def test_a_disabled_user_cannot_log_in_until_enabled_again(users, told):
    users.table.selectRow(1)
    users._toggle()
    assert row(users, 1)[3] == tr("user_disabled")
    assert told == [("information", tr("key_rotated", name="second"))]
    with pytest.raises(secure.AuthError):
        SecureStore.read(users.session.path).login("second", PW)
    users.table.selectRow(1)
    users._toggle()
    assert row(users, 1)[3] == tr("user_active") and len(told) == 1
    assert SecureStore.read(users.session.path).login("second", PW)
    assert actions(users.session)[0] == "user_enable" and "key_rotate" in actions(users.session)


def test_accounts_that_a_new_key_leaves_out_are_named(users, told):
    s = users.session
    s.store.add_user("early", "", "viewer", PW).pub = ""  # as an account of version 0.1
    users._fill()
    users.table.selectRow(1)
    users._toggle()
    assert told == [("information", tr("key_rotated", name="second") + "\n\n"
                     + tr("users_need_password", names="early"))]


def test_a_user_is_removed_but_never_oneself(users, told, monkeypatch):
    users.table.selectRow(0)
    users._remove()
    assert told == [("warning", tr("err_remove_self"))] and not users.questions
    users.table.selectRow(1)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    users._remove()
    assert "second" in on_disk(users)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    users._remove()
    assert list(on_disk(users)) == ["admin"] and users.table.rowCount() == 1
    assert told[-1] == ("information", tr("key_rotated", name="second"))


def test_the_log_is_filtered_while_typing(window, qtbot):  # noqa: F811
    window.db.log("user_add", "somebody")
    dlg = AuditDialog(window.session, window)
    qtbot.addWidget(dlg)
    dlg.filter.setText(" SOMEbody ")
    shown = [r for r in range(dlg.table.rowCount()) if not dlg.table.isRowHidden(r)]
    assert shown == [0]
    dlg.filter.clear()
    assert not any(dlg.table.isRowHidden(r) for r in range(dlg.table.rowCount()))
