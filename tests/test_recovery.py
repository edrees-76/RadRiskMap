"""Recovery question: the answer opens the file and gives the user a new password."""
import json
import struct

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit

from radriskmap import secure
from radriskmap.db import Database
from radriskmap.gui import auth_dialogs, i18n
from radriskmap.gui.auth_dialogs import LoginDialog, UsersDialog
from radriskmap.gui.recovery_dialogs import RecoverDialog, RecoveryQuestionDialog
from radriskmap.secure import AuthError, LoginDelayedError, SecureStore, check_answer, normalize_answer

PW, NEW = "first pass 2026", "second pass 2026"
QUESTION, ANSWER = "ما أول مدرسة درست فيها؟", "مدرسة الأمل، حي النور"


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "recovery.rrm"
    store, con, _ = SecureStore.create(p, "admin", "", PW)
    db = Database(con=con, on_change=store.save)
    store.add_user("second", "", "admin", PW)
    store.set_recovery("admin", QUESTION, ANSWER)
    db.log("setup")
    return p


def header(p):
    raw = p.read_bytes()
    n = len(secure.MAGIC)
    (size,) = struct.unpack(">I", raw[n:n + 4])
    return json.loads(raw[n + 4:n + 4 + size])


# ---------------------------------------------------------------------- encryption layer
def test_answer_opens_the_file_and_nothing_revealing_is_stored(path):
    con, user = SecureStore.read(path).recover("admin", ANSWER)
    assert user.username == "admin" and con.execute("SELECT count(*) FROM audit").fetchone()[0]
    text = json.dumps(header(path), ensure_ascii=False)
    assert QUESTION in text and ANSWER not in text and normalize_answer(ANSWER) not in text


@pytest.mark.parametrize("typed", ["مدرسه الامل، حي النور", "  مَدرسة   الأمل،  حى النور "])
def test_spelling_variants_of_the_answer_are_accepted(path, typed):
    assert SecureStore.read(path).recover("admin", typed)[1].username == "admin"


def test_normalize_answer_digits_case_and_bidi_marks():
    assert normalize_answer("School \u200f٢٠٢٦") == "school 2026"


def test_wrong_answer_other_user_and_user_without_question_are_refused(path):
    for name, answer in (("admin", "مدرسة أخرى تماماً"), ("second", ANSWER), ("nobody", ANSWER)):
        with pytest.raises(AuthError):
            SecureStore.read(path).recover(name, answer)


def test_answers_share_the_login_attempt_limit(path):
    for _ in range(5):
        with pytest.raises(AuthError):
            SecureStore.read(path).recover("admin", "wrong answer here")
    with pytest.raises(LoginDelayedError):
        SecureStore.read(path).recover("admin", ANSWER)
    with pytest.raises(LoginDelayedError):
        SecureStore.read(path).login("admin", PW)


@pytest.mark.parametrize("answer,question,error", [
    ("طرابلس", QUESTION, "short_answer"),
    ("a     b     c", QUESTION, "short_answer"),
    ("مدرسة الأم", QUESTION, "short_answer"),
    ("password 2026", QUESTION, "weak_answer"),
    ("aaaaaaaaaaaaaa", QUESTION, "weak_answer"),
    ("12/05/1980 2020", QUESTION, "weak_answer"),
    ("Administrator", QUESTION, "weak_answer"),
    ("مدرسة الأمل حي", "هل هي مدرسة الامل حي النور؟", "weak_answer"),
    (ANSWER, "  ", "question"),
])
def test_weak_answers_are_refused(answer, question, error):
    with pytest.raises(ValueError, match=error):
        check_answer(answer, question, "administrator")


def test_disabling_withdraws_the_answer_and_enabling_restores_it(path):
    store = SecureStore.read(path)
    con, _ = store.login("second", PW)
    store.update_user("admin", active=False)
    store.save(con)
    assert header(path)["recovery"]["admin"]["sealed"] == ""
    with pytest.raises(AuthError):
        SecureStore.read(path).recover("admin", ANSWER)
    store.update_user("admin", active=True)
    store.save(con)
    assert SecureStore.read(path).recover("admin", ANSWER)


def test_answer_follows_a_new_data_key(path):
    store = SecureStore.read(path)
    con, _ = store.login("admin", PW)
    store.remove_user("second")
    store.save(con)
    assert SecureStore.read(path).recover("admin", ANSWER)


def test_own_change_keeps_the_question_and_an_administrator_reset_drops_it(path):
    store = SecureStore.read(path)
    con, _ = store.login("admin", PW)
    store.set_password("admin", NEW, keep_recovery=True)
    store.save(con)
    assert SecureStore.read(path).recover("admin", ANSWER)
    store.set_password("admin", PW)
    store.save(con)
    assert "recovery" not in header(path)


def test_file_layout_stays_readable_by_0_4_0(path):
    """Older versions build User(**entry) for each user: the entries must have no new keys."""
    data = header(path)
    assert all("recovery" not in u for u in data["users"]) and set(data["recovery"]) == {"admin"}


def test_an_edited_question_makes_the_file_fail_to_open(path):
    raw = path.read_bytes()
    question = json.dumps(QUESTION, ensure_ascii=False).encode()
    assert raw.count(question) == 1
    path.write_bytes(raw.replace(question, question.replace("أول".encode(), "آول".encode())))
    with pytest.raises(secure.FileFormatError):
        SecureStore.read(path).recover("admin", ANSWER)


# ---------------------------------------------------------------------- windows
def drive_recovery(qapp, answer=ANSWER):
    """Press "Forgot password?" in the open log-in window and fill in the recovery window."""
    def fill():
        dlg = next(w for w in qapp.topLevelWidgets() if isinstance(w, RecoverDialog) and w.isVisible())
        dlg.answer.setText(answer)
        dlg.pw1.setText(NEW)
        dlg.pw2.setText(NEW)
        dlg._ok()

    def press():
        login = next(w for w in qapp.topLevelWidgets() if isinstance(w, LoginDialog) and w.isVisible())
        login.username.setCurrentIndex(login.username.findData("admin"))
        QTimer.singleShot(0, fill)
        login.forgot.click()

    QTimer.singleShot(0, press)


@pytest.fixture
def shown(monkeypatch):
    messages = []
    monkeypatch.setattr(auth_dialogs.QMessageBox, "information", lambda *a, **k: messages.append(a[2]))
    return messages


def test_forgotten_password_is_replaced_from_the_login_window(qapp, path, shown):
    drive_recovery(qapp)
    session = auth_dialogs.open_session(path)
    assert session.user.username == "admin" and not session.read_only
    assert "password_recovered" in [a["action"] for a in session.db.audit()]
    session.close()
    assert shown == [i18n.tr("password_changed")]
    assert SecureStore.read(path).login("admin", NEW)
    with pytest.raises(AuthError):
        SecureStore.read(path).login("admin", PW)
    assert SecureStore.read(path).recover("admin", ANSWER)  # the question stays for next time


def test_read_only_recovery_opens_but_says_the_password_did_not_change(qapp, path, shown, monkeypatch):
    monkeypatch.setattr(auth_dialogs, "_acquire_lock", lambda *a: (None, True))
    before = path.read_bytes()
    drive_recovery(qapp)
    session = auth_dialogs.open_session(path)
    assert session.read_only and shown == [i18n.tr("recover_read_only")]
    session.close()
    assert path.read_bytes() == before and SecureStore.read(path).login("admin", PW)


def test_login_window_explains_when_no_question_is_set(qtbot, path, shown):
    login = LoginDialog(SecureStore.read(path))
    qtbot.addWidget(login)
    login.username.setCurrentIndex(login.username.findData("second"))
    login.forgot.click()
    assert shown == [i18n.tr("recover_none", name="second")] and login.result_session is None


def test_recover_window_checks_the_new_password_before_the_answer(qtbot, path):
    dlg = RecoverDialog(SecureStore.read(path), "admin")
    qtbot.addWidget(dlg)
    dlg.answer.setText("wrong answer here")
    dlg.pw1.setText("short")
    dlg.pw2.setText("short")
    dlg._ok()
    assert dlg.attempts == 0 and dlg.error.text() == i18n.tr("err_short_password")
    dlg.pw1.setText(NEW)
    dlg.pw2.setText(NEW)
    dlg._ok()
    assert dlg.attempts == 1 and dlg.result_session is None and dlg.answer.text() == ""


def open_as_admin(path):
    store = SecureStore.read(path)
    con, user = store.login("admin", PW)
    return auth_dialogs.Session(store, Database(con=con, on_change=store.save, user="admin"), user)


def test_question_window_needs_the_current_password_and_saves(qtbot, path):
    session = open_as_admin(path)
    dlg = RecoveryQuestionDialog(session)
    qtbot.addWidget(dlg)
    assert dlg.answer1.echoMode() == QLineEdit.Password and dlg.question.currentText() == ""
    dlg.question.setCurrentText("سؤال جديد")
    dlg.answer1.setText("كتاب الأيام لطه حسين")
    dlg.answer2.setText("كتاب الأيام")
    dlg._ok()
    assert dlg.error.text() == i18n.tr("err_answer_mismatch")
    dlg.answer2.setText("كتاب الايام لطه حسين")
    dlg.old.setText("not the password")
    dlg._ok()
    assert dlg.error.text() == i18n.tr("err_old_password")
    dlg.old.setText(PW)
    dlg._ok()
    assert dlg.message == i18n.tr("recovery_saved")
    stored = SecureStore.read(path)
    assert stored.user("admin").recovery.question == "سؤال جديد"
    assert stored.recover("admin", "كتاب الأيام لطه حسين")
    again = RecoveryQuestionDialog(session)
    qtbot.addWidget(again)
    again.old.setText(PW)
    again._remove()
    assert SecureStore.read(path).user("admin").recovery is None
    actions = [a["action"] for a in session.db.audit()]
    assert "recovery_set" in actions and "recovery_remove" in actions
    session.close()


def test_question_window_is_refused_read_only(qtbot, path):
    session = open_as_admin(path)
    session.read_only = True
    dlg = RecoveryQuestionDialog(session)
    qtbot.addWidget(dlg)
    dlg.old.setText(PW)
    dlg._remove()
    assert dlg.error.text() == i18n.tr("err_password_read_only")
    assert session.store.user("admin").recovery is not None
    session.close()


def test_users_window_shows_who_has_a_question(qtbot, path):
    session = open_as_admin(path)
    dlg = UsersDialog(session)
    qtbot.addWidget(dlg)
    assert [dlg.table.item(r, 4).text() for r in range(2)] == [i18n.tr("yes"), i18n.tr("no")]
    session.close()


def test_recovery_texts_exist_in_both_languages():
    en, ar = i18n.STRINGS["en"], i18n.STRINGS["ar"]
    keys = [k for k in en if "recover" in k or "answer" in k or k.startswith("rq_")]
    assert len(keys) > 25 and all(k in ar and ar[k] != en[k] for k in keys)
