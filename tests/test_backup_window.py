"""The backup window and the automatic copies: what is copied, kept, restored, refused, and what the audit log says."""
import os
import string
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog, QMessageBox, QPushButton
from test_gui_smoke import PW, window  # noqa: F401  (fixture)
from test_import_review import lang  # noqa: F401  (fixture)

from radriskmap import backup, secure
from radriskmap.backup import BackupPolicy
from radriskmap.core.model import Facility
from radriskmap.db import Database
from radriskmap.gui import backup_dialog
from radriskmap.gui.audit_text import without_marks
from radriskmap.gui.auth_dialogs import Session
from radriskmap.gui.backup_dialog import BackupDialog, load_policy
from radriskmap.gui.i18n import isolated, shown_path, tr
from radriskmap.gui.reasons import reason
from radriskmap.secure import SecureStore


@pytest.fixture
def copies(tmp_path):
    return tmp_path / "copies"


@pytest.fixture
def session(tmp_path, copies, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "data" / "register.rrm"
    path.parent.mkdir()
    store, con, admin = SecureStore.create(path, "admin", "", PW)
    s = Session(store, Database(con=con, on_change=store.save, user="admin", label=path), admin)
    s.db.set_setting("backup_policy", BackupPolicy("daily", str(copies), 3).to_json())
    s.db.save(Facility("Before", 32, 13))
    yield s
    s.close()


@pytest.fixture
def dlg(qtbot, lang, session, told):  # noqa: F811  (told: no message box may wait for a click)
    d = BackupDialog(session)
    qtbot.addWidget(d)
    d.show()
    return d


@pytest.fixture
def unplugged():
    """A folder on a disk that is not connected."""
    letter = next(x for x in reversed(string.ascii_uppercase) if not os.path.exists(f"{x}:\\"))
    return Path(f"{letter}:\\RadRiskMap Backups")


def press(d, key):
    [b] = [b for b in d.findChildren(QPushButton) if b.text() == tr(key)]
    b.click()


def names(d):
    return [without_marks(d.table.item(r, 1).text()) for r in range(d.table.rowCount())]


def log(s_or_path, n=99):
    """(action, target, details), newest first, of an open database or of a file."""
    if isinstance(s_or_path, Path):
        con, _ = SecureStore.read(s_or_path).login("admin", PW)
        entries = Database(con=con).audit(n)
        con.close()
    else:
        entries = s_or_path.db.audit(n)
    return [(e["action"], e["target"], e["details"]) for e in entries]


def facilities(path):
    con, _ = SecureStore.read(path).login("admin", PW)
    found = [f.name for f in Database(con=con).facilities()]
    con.close()
    return found


# ---------------------------------------------------------------- settings
def test_the_window_shows_the_saved_settings_and_the_copies(dlg, session, copies):
    assert (dlg.freq.currentData(), dlg.folder.text(), dlg.keep.value()) == ("daily", str(copies), 3)
    assert dlg.table.rowCount() == 0 and tr("backup_never") in dlg.status.text()
    old = copies / "register_2026-01-02_030405.rrm"
    copies.mkdir()
    old.write_bytes(b"x" * 2048)
    (copies / "another_2026-01-02_030405.rrm").write_bytes(b"another database")
    d = BackupDialog(session)
    assert names(d) == [old.name] and d.table.item(0, 2).text() == "2 KB"
    assert "2026-01-02 03:04" in without_marks(d.status.text())
    d.deleteLater()


def test_without_settings_a_folder_in_the_documents_is_proposed(session, tmp_path, monkeypatch):
    monkeypatch.setattr(backup_dialog.QStandardPaths, "writableLocation", lambda *a: str(tmp_path / "Documents"))
    session.db.set_setting("backup_policy", "")
    assert load_policy(session.db) == BackupPolicy("weekly", str(tmp_path / "Documents" / "RadRiskMap Backups"), 10)


def test_the_settings_are_saved_and_logged(dlg, session, told, tmp_path):
    dlg.freq.setCurrentIndex(dlg.freq.findData("monthly"))
    dlg.folder.setText(str(tmp_path / "other"))
    dlg.keep.setValue(7)
    save = dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
    save.click()
    assert load_policy(session.db) == BackupPolicy("monthly", str(tmp_path / "other"), 7)
    assert log(session, 1) == [("backup_settings", "monthly", f"{tmp_path / 'other'} · keep 7")]
    assert told == [("information", tr("backup_saved"))]
    # beside the database: allowed, with a warning
    dlg.folder.setText(str(session.path.parent))
    save.click()
    assert told[1:] == [("warning", tr("warn_backup_same_folder")), ("information", tr("backup_saved"))]


@pytest.mark.parametrize("text", ["", "   ", "Backups"])
def test_a_full_folder_is_needed(dlg, session, told, text, monkeypatch, tmp_path):
    """A bare name would mean another folder each time, depending on where the program was started."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(backup_dialog.QDesktopServices, "openUrl", lambda url: pytest.fail("nothing to open"))
    before = log(session)
    dlg.folder.setText(text)
    dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()
    press(dlg, "btn_backup_now")
    press(dlg, "btn_open_folder")
    assert told == [("warning", tr("err_backup_folder"))] * 3 and log(session) == before
    assert not (tmp_path / "Backups").exists()


def test_the_folder_is_chosen_or_kept(dlg, tmp_path, monkeypatch):
    answers = iter(["", str(tmp_path)])
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: next(answers))
    before = dlg.folder.text()
    press(dlg, "btn_browse")
    assert dlg.folder.text() == before
    (tmp_path / "register_2026-01-02_030405.rrm").write_bytes(b"x")
    press(dlg, "btn_browse")
    assert dlg.folder.text() == str(tmp_path) and names(dlg) == ["register_2026-01-02_030405.rrm"]


# ---------------------------------------------------------------- a copy
def test_a_copy_holds_everything_and_its_own_log_entry(dlg, session, told, copies):
    press(dlg, "btn_backup_now")
    [copy] = copies.iterdir()
    assert names(dlg) == [copy.name] and tr("backup_never") not in dlg.status.text()
    assert copy.read_bytes() == session.path.read_bytes() and facilities(copy) == ["Before"]
    assert log(copy, 1) == log(session, 1) == [("backup_manual", "", str(copies))]
    assert told == [("information", tr("backup_done", path=shown_path(copy)))]


def test_only_the_wanted_number_of_copies_is_kept(dlg, copies):
    copies.mkdir()
    for day in range(1, 6):
        (copies / f"register_2026-01-0{day}_000000.rrm").write_bytes(b"old")
    (copies / "register_2026-01-01_000000_prerestore.rrm").write_bytes(b"the way back")
    in_use = open(copies / "register_2026-01-02_000000.rrm", "rb")  # e.g. being synchronised
    try:
        press(dlg, "btn_backup_now")
    finally:
        in_use.close()
    new, *rest = names(dlg)
    assert rest == ["register_2026-01-05_000000.rrm", "register_2026-01-04_000000.rrm", "register_2026-01-02_000000.rrm",
                    "register_2026-01-01_000000_prerestore.rrm"]


def test_a_number_of_copies_that_cannot_be_used_deletes_nothing(dlg, copies, told):
    dlg.keep.setFocus()
    dlg.keep.selectAll()
    QTest.keyClicks(dlg.keep, "999")
    QTest.keyClick(dlg.keep, Qt.Key_Tab)
    press(dlg, "btn_backup_now")
    [(kind, text)] = told
    assert kind == "warning" and "999" in text and not copies.exists()
    press(dlg, "btn_backup_now")  # said once; the number from before is back in the box
    assert dlg.keep.value() == 3 and len(list(copies.iterdir())) == 1


def test_a_disk_that_is_not_connected_is_told_and_not_logged_as_a_copy(dlg, session, told, unplugged, monkeypatch):
    monkeypatch.setattr(backup_dialog.QDesktopServices, "openUrl", lambda url: pytest.fail("nothing to open"))
    before = log(session)
    dlg.folder.setText(str(unplugged))
    press(dlg, "btn_backup_now")
    press(dlg, "btn_open_folder")
    assert [kind for kind, _ in told] == ["critical"] * 2
    for _, text in told:
        assert "WinError" not in text and shown_path(unplugged.anchor) in text
    assert log(session) == before
    # the settings can be saved: the disk may be connected later, and the window says that it is away now
    dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()
    assert load_policy(session.db).folder == str(unplugged)
    assert dlg.status.text() == tr("backup_away")


def test_a_folder_that_windows_refuses_does_not_keep_the_window_closed(session, monkeypatch, qtbot, lang):  # noqa: F811
    monkeypatch.setattr(backup, "list_backups", lambda *a: (_ for _ in ()).throw(PermissionError(13, "Access is denied", "X:\\")))
    d = BackupDialog(session)
    qtbot.addWidget(d)
    assert d.status.text() == tr("backup_away") and d.table.rowCount() == 0


def test_a_copy_that_fails_half_way_is_logged_as_failed_and_leaves_no_piece(dlg, session, told, copies, monkeypatch):
    def full(src, dst):
        Path(dst).write_bytes(b"half")
        raise OSError(28, "No space left on device", dst)

    monkeypatch.setattr(backup.shutil, "copyfile", full)
    press(dlg, "btn_backup_now")
    assert list(copies.iterdir()) == [] and told[0][0] == "critical"
    assert log(session, 2) == [("backup_failed", "", str(copies)), ("backup_manual", "", str(copies))]


# ---------------------------------------------------------------- the way back
@pytest.fixture
def answer(monkeypatch, told):
    """The answer to «Replace the current database?»; the questions asked are returned."""
    asked = []

    def will_be(button):
        monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *a: asked.append(text) or button)
        return asked

    return will_be


def test_a_copy_is_restored_after_a_yes(dlg, session, told, copies, answer, qtbot):
    press(dlg, "btn_backup_now")
    [copy] = copies.iterdir()
    session.db.save(Facility("After", 31, 13))
    now = session.path.read_bytes()
    dlg.table.selectRow(0)
    asked = answer(QMessageBox.No)
    press(dlg, "btn_restore")
    assert asked == [tr("confirm_restore", name=isolated(copy.name))]
    assert session.path.read_bytes() == now and not dlg.restored

    answer(QMessageBox.Yes)
    with qtbot.waitSignal(dlg.accepted):
        press(dlg, "btn_restore")
    assert dlg.restored and session.path.read_bytes() == copy.read_bytes() and facilities(session.path) == ["Before"]
    [safety] = [p for p in copies.iterdir() if p.stem.endswith("_prerestore")]
    assert sorted(facilities(safety)) == ["After", "Before"] and log(safety, 1) == [("backup_restore", copy.name, "")]
    assert told[-1] == ("information", tr("restore_done", safety=shown_path(safety)))
    session.db.log("login")  # whatever this session still does must not overwrite the restored file
    assert session.path.read_bytes() == copy.read_bytes()


def test_without_a_selected_copy_the_file_is_asked_for(dlg, session, copies, tmp_path, answer, monkeypatch):
    elsewhere = tmp_path / "from another computer.rrm"
    elsewhere.write_bytes(session.path.read_bytes())
    answers = iter(["", str(elsewhere)])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (next(answers), ""))
    asked = answer(QMessageBox.Yes)
    press(dlg, "btn_restore")
    assert not asked and not dlg.restored
    press(dlg, "btn_restore")
    assert elsewhere.name in asked[0] and dlg.restored


def test_a_damaged_copy_changes_nothing_and_is_not_logged_as_restored(dlg, session, told, copies, answer):
    copies.mkdir()
    (copies / "register_2026-01-02_030405.rrm").write_bytes(b"damaged")
    dlg._fill()
    dlg.table.selectRow(0)
    answer(QMessageBox.Yes)
    before, entries = session.path.read_bytes(), log(session)
    press(dlg, "btn_restore")
    assert not dlg.restored and session.path.read_bytes() == before and log(session) == entries
    assert told == [("critical", tr("err_restore", err=reason(secure.FileFormatError("not a RadRiskMap secure file"))))]
    assert "secure file" not in told[0][1]
    session.db.save(Facility("After", 31, 13))  # the session goes on and still saves
    assert sorted(facilities(session.path)) == ["After", "Before"]


def test_a_restore_that_fails_half_way_is_logged_and_the_session_goes_on(dlg, session, told, copies, answer, monkeypatch):
    press(dlg, "btn_backup_now")
    [copy] = copies.iterdir()
    dlg.table.selectRow(0)
    answer(QMessageBox.Yes)
    monkeypatch.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(PermissionError(13, "Permission denied", "x.rrm")))
    press(dlg, "btn_restore")
    assert not dlg.restored and told[-1][0] == "critical" and "Errno" not in told[-1][1]
    assert log(session.path, 2) == [("backup_failed", copy.name, ""), ("backup_restore", copy.name, "")]


def test_the_folder_is_opened(dlg, copies, monkeypatch):
    opened = []
    monkeypatch.setattr(backup_dialog.QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())))
    press(dlg, "btn_open_folder")
    assert opened == [copies] and copies.is_dir()


# ---------------------------------------------------------------- the main window
def test_the_main_window_asks_for_a_new_log_in_after_a_restore(window, monkeypatch, qtbot):  # noqa: F811
    monkeypatch.setattr(BackupDialog, "exec", lambda d: None)
    window.backup_settings()
    assert window._closing_for is None
    monkeypatch.setattr(BackupDialog, "exec", lambda d: setattr(d, "restored", True))
    with qtbot.waitSignal(window.logoutRequested):
        window.backup_settings()


def test_the_automatic_copy_is_made_when_it_is_due(window, copies, unplugged, monkeypatch):  # noqa: F811
    monkeypatch.delenv("RADRISKMAP_NO_AUTOBACKUP")
    window.db.set_setting("backup_policy", BackupPolicy("daily", str(copies), 3).to_json())
    window._auto_backup()
    [copy] = copies.iterdir()
    assert log(copy, 1) == log(window.session, 1) == [("backup_auto", "daily", str(copies))]
    assert window.msg_label.text() == tr("backup_auto_done") and window.msg_label.toolTip() == str(copy)
    window._auto_backup()  # not due again
    assert list(copies.iterdir()) == [copy]
    # every hour while the disk is away: a message, and no entry of a copy that was not made
    window.db.set_setting("backup_policy", BackupPolicy("daily", str(unplugged), 3).to_json())
    before = log(window.session)
    window._auto_backup()
    assert shown_path(unplugged.anchor) in window.msg_label.text() and log(window.session) == before
