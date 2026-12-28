"""A database of an older version is copied before this version changes it."""
import errno
import re

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from radriskmap import backup, secure
from radriskmap.db import Database
from radriskmap.gui import auth_dialogs, i18n
from radriskmap.gui.audit_text import action_name, without_marks
from radriskmap.lock import lock_path
from radriskmap.migrations import MIGRATIONS, SchemaVersionError, outdated
from radriskmap.secure import SecureStore

PW = "first pass 2026"


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)


@pytest.fixture
def new(tmp_path):
    """A database of this version, with one entry in its log."""
    path = tmp_path / "register.rrm"
    store, con, _ = SecureStore.create(path, "admin", "", PW)
    Database(con=con, on_change=store.save, user="admin").log("setup")
    con.close()
    return path


@pytest.fixture
def old(new):
    """The same file as version 0.5 of the program left it (version 5 of the database)."""
    store = SecureStore.read(new)
    con, _ = store.login("admin", PW)
    con.execute("ALTER TABLE facilities DROP COLUMN rais_no")
    con.execute("ALTER TABLE sources DROP COLUMN rais_no")
    con.execute("DROP TABLE rais_records")
    con.execute("PRAGMA user_version=5")
    con.commit()
    store.save(con)
    con.close()
    return new


@pytest.fixture
def told(monkeypatch):
    messages = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(auth_dialogs.QMessageBox, kind,
                            lambda *a, kind=kind, **k: messages.append((kind, without_marks(a[2]))))
    monkeypatch.setattr(auth_dialogs, "_tell_first",
                        lambda parent, title, text: messages.append(("information", without_marks(text))))
    return messages


@pytest.fixture
def log_in(qapp):
    def run(path):
        def fill():
            dlg = next(w for w in qapp.topLevelWidgets() if isinstance(w, auth_dialogs.LoginDialog) and w.isVisible())
            dlg.password.setText(PW)
            dlg.result_session = dlg.store.login("admin", PW)
            dlg.accept()

        QTimer.singleShot(0, fill)
        return auth_dialogs.open_session(path)

    return run


def version(path):
    con, _ = SecureStore.read(path).login("admin", PW)
    with_columns = "rais_no" in {r[1] for r in con.execute("PRAGMA table_info(facilities)")}
    found = con.execute("PRAGMA user_version").fetchone()[0], with_columns
    con.close()
    return found


def copies(path):
    return [p for p in path.parent.iterdir() if p.suffix == ".rrm" and p != path]


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_old_file_is_kept_and_the_user_is_told_where(old, told, log_in, lang, monkeypatch):
    monkeypatch.setattr(i18n, "_lang", lang)
    before = old.read_bytes()
    session = log_in(old)
    [copy] = copies(old)
    assert re.fullmatch(r"register_\d{4}-\d\d-\d\d_\d{6}_preupgrade\.rrm", copy.name)
    assert copy.read_bytes() == before and version(copy) == (5, False)  # the older program can open it
    assert version(old) == (len(MIGRATIONS), True)
    assert told == [("information", without_marks(i18n.tr("db_upgraded", path=i18n.shown_path(copy))))]
    assert copy.name in told[0][1]
    newest = [(a["action"], a["target"]) for a in session.db.audit()][:2]
    assert newest == [("login", ""), ("db_upgrade", copy.name)]
    assert action_name("db_upgrade") != "db_upgrade"
    session.close()


def test_the_next_sign_in_makes_no_copy(old, told, log_in):
    log_in(old).close()
    told.clear()
    log_in(old).close()
    assert len(copies(old)) == 1 and told == []


def test_a_database_of_this_version_is_not_copied(new, told, log_in):
    log_in(new).close()
    assert copies(new) == [] and told == []


def test_a_new_file_that_holds_nothing_yet_is_not_copied(tmp_path, told, log_in):
    path = tmp_path / "empty.rrm"
    SecureStore.create(path, "admin", "", PW)[1].close()
    log_in(path).close()
    assert copies(path) == [] and told == [] and version(path) == (len(MIGRATIONS), True)


def test_read_only_changes_and_copies_nothing(old, told, log_in, monkeypatch):
    monkeypatch.setattr(auth_dialogs, "_acquire_lock", lambda *a: (None, True))
    before = old.read_bytes()
    session = log_in(old)
    assert session.read_only and session.db.facilities() == []
    session.close()
    assert old.read_bytes() == before and copies(old) == [] and told == []


def test_without_a_copy_the_old_file_stays_as_it_is(old, told, log_in, monkeypatch):
    def full(*a):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(backup.shutil, "copyfile", full)
    before = old.read_bytes()
    assert log_in(old) is None
    assert old.read_bytes() == before and copies(old) == []
    full_disk = auth_dialogs.reason(OSError(errno.ENOSPC, ""))
    assert told == [("warning", without_marks(i18n.tr("err_upgrade_copy", err=full_disk)))]
    assert not lock_path(old).exists()  # the next one can open it for editing


def test_a_newer_file_is_refused_and_not_copied(new, told, log_in):
    store = SecureStore.read(new)
    con, _ = store.login("admin", PW)
    con.execute(f"PRAGMA user_version={len(MIGRATIONS) + 1}")
    con.commit()
    with pytest.raises(SchemaVersionError):
        outdated(con)
    store.save(con)
    con.close()
    assert log_in(new) is None
    assert told == [("warning", without_marks(i18n.tr("err_schema_version")))] and copies(new) == []


def test_the_number_of_copies_does_not_count_the_way_back(tmp_path):
    names = [f"register_2026-01-{d:02}_000000.rrm" for d in range(1, 5)]
    ways_back = ["register_2025-01-01_000000_preupgrade.rrm", "register_2025-01-02_000000_prerestore.rrm"]
    for name in names + ways_back:
        (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in backup.prune(tmp_path, "register", 2)] == names[1::-1]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(ways_back + names[2:])


def test_a_key_meant_for_something_else_does_not_close_the_message(qtbot, qapp):
    """It takes the keyboard when it comes: in a trial it was closed before anybody had seen it."""
    seen = []

    def look():
        box = qapp.activeModalWidget()
        QTimer.singleShot(5000, box, box.close)  # the test must not wait for ever
        for key in (Qt.Key_Return, Qt.Key_Space, Qt.Key_Escape):
            qtbot.keyClick(box, key)
        seen.append(box.isVisible())
        qtbot.waitUntil(box.button(QMessageBox.Ok).isEnabled, timeout=4000)
        qtbot.keyClick(box, Qt.Key_Return)
        seen.append(box.isVisible())

    QTimer.singleShot(300, look)  # when the message has been there for a moment
    auth_dialogs._tell_first(None, "title", "text")
    assert seen == [True, False]
