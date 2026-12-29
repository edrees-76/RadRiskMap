"""The commands around a session: another database, leaving with unsaved changes, a file that somebody else
took over, the added map layers and the window about the program."""
import csv
import errno
import json
from contextlib import contextmanager

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QDialog, QFileDialog, QLabel, QMessageBox, QTextBrowser
from test_gui_smoke import PW, window  # noqa: F401  (fixture)

from radriskmap import __version__
from radriskmap.db import Database
from radriskmap.gui import about, i18n, session_commands
from radriskmap.gui.auth_dialogs import LoginDialog, NewAccountDialog, shown_path
from radriskmap.gui.i18n import tr
from radriskmap.gui.idle_lock import UnlockDialog
from radriskmap.gui.overlay_dialog import OverlayDialog
from radriskmap.lock import FileLock, lock_path, read_lock
from radriskmap.secure import SecureStore

FULL = OSError(errno.ENOSPC, "No space left on device")


def actions(session):
    return [a["action"] for a in session.db.audit()]


@pytest.fixture
def chosen(monkeypatch):
    """The file picked in the next file windows; None is Cancel."""
    todo = []
    for name in ("getSaveFileName", "getOpenFileName"):
        monkeypatch.setattr(QFileDialog, name, lambda *a: (str(todo.pop(0) or ""), ""))
    return todo


@pytest.fixture
def other(window, tmp_path, settings_file, monkeypatch):  # noqa: F811
    """A second database, and a user who types the right password for it."""
    path = tmp_path / "other.rrm"
    store, con, user = SecureStore.create(path, "admin", "Other Person", PW)
    Database(con=con, on_change=store.save, user="admin", label=path).log("db_create")

    def run(dlg):
        dlg.password.setText(PW)
        dlg._login()
        return dlg.result()

    monkeypatch.setattr(LoginDialog, "exec", run)
    return path


@pytest.fixture
def disk(window, monkeypatch):  # noqa: F811
    """``with disk():`` the disk is full.  Afterwards nothing is left unsaved: the window is closed right
    after the test, before any fixture ends, and would ask about it."""
    full = []
    save = SecureStore.save

    def guarded(store, con):
        if full and store is window.session.store:  # a copy goes to another disk
            store.dirty = True
            raise FULL
        save(store, con)

    @contextmanager
    def fill():
        full.append(True)
        try:
            yield full
        finally:
            full.clear()
            window.session.store.dirty = False

    monkeypatch.setattr(SecureStore, "save", guarded)
    return fill


# ---------------------------------------------------------------------- another database
def test_another_database_is_opened_and_the_first_one_is_given_back(window, other, chosen):  # noqa: F811
    first = window.session
    chosen.append(other)
    window.choose_db()
    assert window.session.path == other and other.name in window.windowTitle()
    assert "Other Person" in window.user_label.text()
    assert not lock_path(first.path).exists() and read_lock(other).token == window.session.lock.info.token
    store = SecureStore.read(first.path)
    assert [a["action"] for a in Database(con=store.login("admin", PW)[0]).audit()][0] == "logout"
    window.db.log("still writes")
    assert not window.session.store.dirty


@pytest.mark.parametrize("spelling", [str, lambda p: str(p).upper()])
def test_the_open_database_chosen_again_is_not_somebody_elses(window, chosen, told, monkeypatch, spelling):  # noqa: F811
    """It asked for the password again, called the file open "elsewhere" and offered it as read-only."""
    first = window.session
    chosen.append(spelling(first.path))
    monkeypatch.setattr(LoginDialog, "exec", lambda dlg: QDialog.Rejected)
    window.choose_db()
    assert told == [("information", tr("db_open_already", path=shown_path(first.path)))]
    assert window.session is first and first.lock.held and not first.read_only


def test_nothing_happens_when_no_other_database_is_chosen(window, other, chosen, monkeypatch):  # noqa: F811
    first = window.session
    chosen += [None, None, other]
    window.choose_db()
    window.new_db()
    monkeypatch.setattr(LoginDialog, "exec", lambda dlg: QDialog.Rejected)
    window.choose_db()  # the log-in window of the other one is closed
    assert window.session is first and first.lock.held and not first.store.dirty


def test_a_new_database_never_replaces_a_file(window, other, chosen, told):  # noqa: F811
    before = other.read_bytes()
    chosen.append(other.with_suffix(""))  # typed without the ending
    window.new_db()
    assert told == [("warning", tr("err_target_exists", path=shown_path(other)))]
    assert other.read_bytes() == before


def test_a_new_database_is_made_and_opened(window, tmp_path, chosen, monkeypatch):  # noqa: F811
    def fill(dlg):
        dlg.pw1.setText(PW)
        dlg.pw2.setText(PW)
        dlg._ok()
        return dlg.result()

    monkeypatch.setattr(NewAccountDialog, "exec", fill)
    chosen.append(tmp_path / "fresh")
    window.new_db()
    assert window.session.path == tmp_path / "fresh.rrm" and window.can("edit") and not window.items


def test_unsaved_changes_come_before_another_database(window, other, chosen, disk, told, boxes):  # noqa: F811
    first = window.session
    first.store.dirty = True
    chosen.append(other)
    boxes.answers.append(tr("btn_cancel"))
    with disk():
        window.choose_db()
    assert window.session is first and boxes.seen[0][0] == tr("unsaved_warning")
    assert tr("discard_changes") not in boxes.seen[0][1]  # the session goes on: nothing to throw away


# ---------------------------------------------------------------------- leaving with unsaved changes
def test_saving_again_works_once_there_is_room(window, disk, told, boxes):  # noqa: F811
    boxes.answers += [tr("btn_cancel"), tr("retry_save")]
    with disk() as full:
        window.db.log("edit")
        assert not window.dirty_label.isHidden()
        full.clear()
        assert window._allow_leave() and window.dirty_label.isHidden()
    store = SecureStore.read(window.session.path)
    assert "edit" in [a["action"] for a in Database(con=store.login("admin", PW)[0]).audit()]


def test_a_copy_of_the_unsaved_changes_opens_with_the_same_password(window, disk, told, boxes, chosen, tmp_path):  # noqa: F811
    chosen.append(tmp_path / "copy")
    boxes.answers.append(tr("save_copy"))
    with disk():
        window.db.log("edit")
    store = SecureStore.read(tmp_path / "copy.rrm")
    assert "edit" in [a["action"] for a in Database(con=store.login("admin", PW)[0]).audit()]


def test_a_copy_that_cannot_be_written_is_explained(window, told, chosen, tmp_path):  # noqa: F811
    (tmp_path / "file").write_text("x")
    chosen += [None, tmp_path / "file" / "copy.rrm"]
    window._save_copy()
    assert not told
    window._save_copy()
    assert [kind for kind, _ in told] == ["critical"]


@pytest.mark.parametrize("sure", [True, False])
def test_changes_are_thrown_away_only_after_a_second_question(window, disk, told, boxes, sure):  # noqa: F811
    window.session.store.dirty = True
    boxes.answers += [tr("discard_changes"), tr("discard_changes" if sure else "btn_cancel")]
    with disk():
        assert window._allow_leave(discard=True) is sure
        assert window.session.store.dirty is not sure


def test_exit_asks_and_cancel_keeps_the_program_open(window, boxes, monkeypatch):  # noqa: F811
    boxes.answers.append(tr("btn_cancel"))
    with monkeypatch.context() as m:
        m.delenv("RADRISKMAP_NO_EXIT_CONFIRM", raising=False)
        window.close()
    assert window.isVisible() and window.session.lock.held and boxes.texts == [tr("confirm_exit")]


def test_exit_stays_open_when_the_last_entry_cannot_be_saved(window, disk, told, boxes):  # noqa: F811
    boxes.answers += [tr("btn_cancel"), tr("btn_cancel")]
    ev = QCloseEvent()
    with disk():
        window.closeEvent(ev)
    assert not ev.isAccepted() and window.session.lock.held and not window.idle.stopped


@pytest.mark.parametrize("sure", [True, False])
def test_log_out_is_asked_first(window, boxes, sure):  # noqa: F811
    left = []
    window.logoutRequested.connect(lambda: left.append(True))
    boxes.answers.append(tr("act_logout") if sure else tr("btn_cancel"))
    window.request_logout()
    assert bool(left) is sure and boxes.texts == [tr("confirm_logout")]
    assert ("logout" in actions(window.session)) is sure


def test_a_log_out_that_cannot_be_written_down_is_cancelled(window, disk, told, boxes):  # noqa: F811
    left = []
    window.logoutRequested.connect(lambda: left.append(True))
    boxes.answers += [tr("btn_cancel"), tr("btn_cancel")]
    with disk():
        assert not window.logout()
    assert not left and window._closing_for is None and not window.idle.stopped


# ---------------------------------------------------------------------- the file belongs to somebody else
def test_a_lock_taken_over_makes_the_program_read_only(window, told):  # noqa: F811
    s = window.session
    window._heartbeat()
    assert not s.read_only and not told
    FileLock(s.path, "second", "Second Person").acquire(force=True)
    window._heartbeat()
    assert told == [("warning", tr("err_lock_lost"))]
    assert s.read_only and not window.a_add.isEnabled() and not window.ro_label.isHidden()
    assert window.a_add.toolTip() == tr("why_read_only") and tr("read_only_title") in window.windowTitle()
    before = s.path.read_bytes()
    window.db.log("only in memory")
    window._heartbeat()  # said once
    assert s.path.read_bytes() == before and len(told) == 1
    assert read_lock(s.path).user == "second"  # and the other user's lock is left alone


def test_a_file_changed_by_somebody_else_is_not_overwritten(window, told, boxes):  # noqa: F811
    s = window.session
    theirs = SecureStore.read(s.path)
    con, _ = theirs.login("admin", PW)
    theirs.save(con)
    before = s.path.read_bytes()
    boxes.answers.append(tr("btn_cancel"))
    window.db.log("edit")
    assert told == [("warning", tr("err_concurrent"))] and s.read_only
    assert tr("retry_save") not in boxes.seen[0][1] and tr("save_copy") in boxes.seen[0][1]
    assert s.path.read_bytes() == before
    s.store.dirty = False


@pytest.mark.parametrize("command", ["change_password", "recovery_question"])
def test_passwords_cannot_be_changed_in_read_only(window, told, command):  # noqa: F811
    window.session.read_only = True
    window._apply_permissions()
    assert not window.a_password.isEnabled() and not window.a_recovery.isEnabled()
    getattr(window, command)()
    assert told == [("information", tr("err_password_read_only"))]


def test_an_altered_log_is_noticed(window, told):  # noqa: F811
    window.db.log("first")
    window.verify_audit()
    assert told.pop() == ("information", tr("audit_chain_ok"))
    window.db.con.execute("UPDATE audit SET user='somebody' WHERE id=(SELECT MIN(id) FROM audit)")
    window.verify_audit()
    assert told[0][0] == "warning"


@pytest.mark.parametrize("command, dialog", [("manage_users", "UsersDialog"), ("show_audit", "AuditDialog")])
def test_administration_windows_open_from_the_menu(window, monkeypatch, command, dialog):  # noqa: F811
    opened = []
    monkeypatch.setattr(getattr(session_commands, dialog), "exec", lambda dlg: opened.append(dlg.windowTitle()))
    getattr(window, command)()
    assert len(opened) == 1 and opened[0]


# ---------------------------------------------------------------------- the lock and the reports
def test_a_report_chosen_right_before_the_lock_is_drawn_after_it(window, qtbot, monkeypatch):  # noqa: F811
    """The page stops drawing while it is hidden, and nobody told it to go on when it came back."""
    window.show_report()
    page = window.pages["report"]
    qtbot.waitUntil(lambda: not page._timer.isActive(), timeout=15_000)
    drawn = []
    monkeypatch.setattr(page, "_preview", lambda: drawn.append(True))
    page._timer.timeout.disconnect()
    page._timer.timeout.connect(page._preview)

    def unlock(dlg):
        assert not page._timer.isActive() and not drawn
        dlg.password.setText(PW)
        dlg.b_unlock.click()

    monkeypatch.setattr(UnlockDialog, "exec", unlock)
    page.versions.setCurrentIndex(1 - page.versions.currentIndex())
    assert page._timer.isActive()
    window.lock_now()
    qtbot.waitUntil(lambda: bool(drawn), timeout=5000)


def test_the_hourly_figures_raise_no_question_on_a_locked_screen(window, disk, told, boxes, monkeypatch):  # noqa: F811
    def hour(dlg):
        with disk():
            window.db.con.execute("DELETE FROM months")
            window._auto_backup()
            assert not told and not boxes.seen
        dlg.password.setText(PW)
        dlg.b_unlock.click()

    monkeypatch.setattr(UnlockDialog, "exec", hour)
    window.lock_now()
    assert window.isVisible() and not window.session.store.dirty and not told


# ---------------------------------------------------------------------- added map layers
def square(name, lon, lat):
    ring = [[lon, lat], [lon + .2, lat], [lon + .2, lat + .2], [lon, lat + .2], [lon, lat]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


@pytest.fixture
def layers(window, qtbot, chosen, tmp_path):  # noqa: F811
    """The window with one layer that was read from a file: an area over Tripoli and a line."""
    line = {"type": "Feature", "properties": {"name": "=1+1"},
            "geometry": {"type": "LineString", "coordinates": [[13.0, 32.5], [13.5, 32.8]]}}
    path = tmp_path / "plume.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [square("0.1 Sv", 13.1, 32.8), line]}))
    dlg = OverlayDialog(window)
    qtbot.addWidget(dlg)
    assert dlg.info.text() == tr("ov_empty") and not dlg.b_delete.isEnabled() and not dlg.b_csv.isEnabled()
    chosen.append(path)
    dlg.b_import.click()
    return dlg


def test_a_layer_is_added_from_a_file_and_kept(window, layers):  # noqa: F811
    assert layers.list.count() == 1 and layers.list.item(0).checkState() == Qt.Checked
    assert layers.table.rowCount() == 2 and "0.1 Sv" in layers.table.item(0, 0).text()
    assert int("".join(c for c in layers.table.item(0, 2).text() if c.isdigit())) > 1000  # people in the area
    assert layers.table.item(1, 2).text() == "—"  # a line has no inside
    assert [o.name for o in window.db.overlays()] == [window.overlays[0].name]


def test_an_unreadable_layer_file_adds_nothing(window, layers, chosen, told, tmp_path):  # noqa: F811
    bad = tmp_path / "bad.kml"
    bad.write_text("<kml>")
    chosen += [bad, None]
    layers.b_import.click()
    layers.b_import.click()
    assert [kind for kind, _ in told] == ["critical"] and layers.list.count() == 1 == len(window.db.overlays())


def test_a_layer_is_hidden_and_shown_on_the_map(window, layers):  # noqa: F811
    layers.list.item(0).setCheckState(Qt.Unchecked)
    assert not window.db.overlays()[0].visible and not window.overlays[0].visible
    layers.list.item(0).setCheckState(Qt.Checked)
    assert window.db.overlays()[0].visible


def test_show_on_the_map_goes_to_the_layer(window, layers, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(window.map, "fit_overlay", shown.append)
    layers.b_zoom.click()
    assert shown == [window.overlays[0]] and window.tabs.currentWidget() is window.map


def test_the_figures_of_a_layer_are_written_to_a_table(window, layers, chosen, tmp_path):  # noqa: F811
    out = tmp_path / "stats.csv"
    chosen += [None, out]
    layers.b_csv.click()
    assert "overlay_export" not in actions(window.session)
    layers.b_csv.click()
    rows = list(csv.reader(out.open(encoding="utf-8-sig")))
    assert len(rows) == 3 and "0.1 Sv" in rows[1][0]
    assert not rows[2][0].startswith("=")  # a name from the file is never a formula in Excel
    assert actions(window.session)[0] == "overlay_export"


def test_a_layer_is_deleted_only_on_yes(window, layers, monkeypatch):  # noqa: F811
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    layers.b_delete.click()
    assert layers.list.count() == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    layers.b_delete.click()
    assert layers.list.count() == 0 and not window.overlays and not window.db.overlays()
    assert layers.info.text() == tr("ov_empty") and not layers.b_delete.isEnabled()


def test_layers_can_only_be_looked_at_in_read_only(window, layers, qtbot):  # noqa: F811
    window.session.read_only = True
    dlg = OverlayDialog(window)
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() == 2 and dlg.b_zoom.isEnabled()
    for button in (dlg.b_import, dlg.b_csv, dlg.b_delete):
        assert not button.isEnabled() and button.toolTip() == tr("why_read_only")


# ---------------------------------------------------------------------- about the program
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_about_names_the_version_and_the_sources(qtbot, lang):
    before = i18n.language()
    i18n.set_language(lang)
    try:
        dlg = about.AboutDialog()
        qtbot.addWidget(dlg)
        texts = " ".join(label.text() for label in dlg.findChildren(QLabel))
        assert __version__ in texts and about.DESIGNER_NAME in texts
        assert "IAEA" in dlg.findChild(QTextBrowser).toPlainText()
    finally:
        i18n.set_language(before)


def test_the_opening_picture_is_drawn_and_can_be_switched_off(qapp, monkeypatch):
    splash = about.make_splash()
    assert (splash.pixmap().width(), splash.pixmap().height()) == (560, 330)
    splash.deleteLater()
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
    monkeypatch.setenv("RADRISKMAP_NO_SPLASH", "1")
    assert not about.splash_enabled()
    monkeypatch.delenv("RADRISKMAP_NO_SPLASH")
    assert about.splash_enabled()
