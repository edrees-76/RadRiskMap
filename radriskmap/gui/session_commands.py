"""Main-window session, save recovery and lifecycle commands."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QWidget
from .. import backup, secure
from ..core.months import month_figures
from .auth_dialogs import (
    AuditDialog,
    ChangePasswordDialog,
    Session,
    UsersDialog,
    open_session,
    role_name,
)
from .backup_dialog import BackupDialog, copy_and_log, load_policy
from .idle_lock import UnlockDialog
from .i18n import shown_path, tr
from .reasons import reason
from .shell import plain


def _same_file(a: Path, b: Path) -> bool:
    """Also through another spelling, a mapped drive or a network name."""
    try:
        return a.samefile(b)
    except OSError:  # one of them is gone
        return False


def _out_of_sight(w: QWidget) -> Callable[[], None]:
    """Take an open window off the screen; the function returned brings it back.

    A form that waits for its answer (exec) must not be hidden: Qt takes that for Cancel, and after
    the unlock its OK would save nothing.  It becomes transparent, with a sheet over its contents."""
    if not (isinstance(w, QDialog) and w.isModal()):
        w.hide()
        return w.show
    opacity = w.windowOpacity()
    sheet = QWidget(w)
    sheet.setAutoFillBackground(True)
    sheet.resize(w.size())
    sheet.show()
    sheet.raise_()
    w.setWindowOpacity(0)

    def back() -> None:
        sheet.hide()
        sheet.deleteLater()
        w.setWindowOpacity(opacity)
        w.raise_()
        w.activateWindow()

    return back


class SessionCommands:
    def config_path(self) -> Path:
        return self.db.path.with_name("risk_config.json")

    def set_session(self, session: Session) -> None:
        if self.session and self.session is not session:
            self._keep_month(save=False)  # the entry below writes the file
            if not self._log_logout():
                session.close()
                return
            self.session.close()
            self._drop_pages()
        self.session, self.db = session, session.db
        if not session.read_only:
            session.db.on_change = self._guarded_save
        from .settings_dialog import load_config

        self.cfg = load_config(session.db, self.config_path())
        self.show_place()
        u = session.user
        self.user_label.setText(tr("status_user", name=u.display, role=role_name(u.role)))
        if hasattr(self, "top_bar"):
            self.top_bar.set_user(f"{u.display} · {role_name(u.role)}")
        self._apply_permissions()
        self.overlays = self.db.overlays()
        self.map.set_overlays(self.overlays)
        self.map.set_mobile_locations(self.db.last_locations())
        self.refresh()
        self._auto_backup()
        self.idle.restart()

    def show_place(self) -> None:
        """The file of the session: for the next start, in the title and on the status line."""
        path = self.session.path
        self.settings.setValue("db/path", str(path))
        self.count_label.setToolTip(tr("status_db", path=shown_path(path)))
        self._update_title()

    def _keep_month(self, save: bool = True) -> None:
        """The figures of this month, for the comparison in later reports: taken when a session starts,
        every hour and when it ends, so the last ones of a month stay."""
        if self.session.read_only:
            return
        weights = json.dumps(asdict(self.cfg), sort_keys=True)
        self.db.keep_month(f"{date.today():%Y-%m}", month_figures(self.items), weights, save)

    def can(self, permission: str) -> bool:
        return self.session is not None and self.session.can(permission)

    def why_not(self, permission: str) -> str:
        """Why this user may not do it now, or an empty string."""
        if self.can(permission):
            return ""
        role_allows = self.session is not None and self.session.user.can(permission)
        return tr("why_read_only") if role_allows else tr(f"why_{permission}")

    def _update_title(self) -> None:
        self.dirty_label.setText(tr("unsaved_badge") if self.session.store.dirty else "")
        self.dirty_label.setVisible(self.session.store.dirty)
        ro = f"  — {tr('read_only_title')}" if self.session.read_only else ""
        self.setWindowTitle(
            f"{tr('app_name')} — {tr('app_subtitle')}  [{self.session.path.name}]{ro}"
        )
        self.ro_label.setVisible(self.session.read_only)

    def _go_read_only(self, message: str) -> None:
        """Stop writing: the file belongs to someone else now (or changed under us)."""
        s = self.session
        s.read_only = True
        s.db.on_change = None
        # Edits that a failed save left in memory can still be saved as a copy, and leaving asks about
        # them.  Without any, nothing more is taken in: it would be lost without a word.
        s.db.read_only = not s.store.dirty
        if s.lock:
            s.lock.release()
        self._apply_permissions()
        self._update_title()
        QMessageBox.warning(self, tr("lock_title"), message)

    def _guarded_save(self, con) -> None:
        try:
            self.session.store.save(con)
        except secure.ConcurrentModificationError:
            self._go_read_only(tr("err_concurrent"))
            self._recover_save(False)
        except OSError as e:  # network folder unreachable, disk full ...
            QMessageBox.critical(self, tr("lock_title"), tr("err_save_failed", err=reason(e)))
            self._recover_save(True)
        self._update_title()

    def _save_while_locked(self, con) -> None:
        """No message and no question on a locked screen: the edits stay marked as unsaved, and the
        next save, right after the unlock, says what is wrong to the user who is back."""
        try:
            self.session.store.save(con)
        except (OSError, secure.ConcurrentModificationError):
            pass

    def _recover_save(self, retry: bool, leaving: bool = False) -> None:
        """Unsaved edits: retry, save an encrypted copy, or (when leaving) discard them."""
        self._update_title()
        box = QMessageBox(QMessageBox.Warning, tr("lock_title"), tr("unsaved_warning"), parent=self)
        again = box.addButton(tr("retry_save"), QMessageBox.AcceptRole) if retry else None
        copy = box.addButton(tr("save_copy"), QMessageBox.ActionRole)
        discard = (
            box.addButton(tr("discard_changes"), QMessageBox.DestructiveRole) if leaving else None
        )
        cancel = box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        if again is not None and box.clickedButton() is again:
            self._guarded_save(self.db.con)
        elif box.clickedButton() is copy:
            self._save_copy()
        elif (
            discard is not None
            and box.clickedButton() is discard
            and self._ask("discard_changes", "confirm_discard", "discard_changes")
        ):
            # only offered when the session is ending: its in-memory edits go with it, and nothing
            # more is written (no audit entry either: it could not be saved)
            self.session.store.dirty = False
            self.db.on_change = None
            self._update_title()

    def _save_copy(self) -> None:
        p, _ = QFileDialog.getSaveFileName(
            self,
            tr("save_copy"),
            str(self.session.path.with_stem(self.session.path.stem + "-copy")),
            "RadRiskMap (*.rrm)",
        )
        if p:
            try:
                self.session.store.save_copy(self.db.con, Path(p).with_suffix(".rrm"))
            except OSError as e:
                QMessageBox.critical(self, tr("lock_title"), tr("err_save_failed", err=reason(e)))
        self._update_title()

    def _allow_leave(self, discard: bool = False) -> bool:
        """True when the session holds no unsaved edits (after retry / copy / discard).
        ``discard`` offers dropping them: only when the session is certainly ending."""
        if not self.session.store.dirty:
            return True
        self._recover_save(not self.session.read_only, leaving=discard)
        return not self.session.store.dirty

    def _log_logout(self) -> bool:
        """Write the end of the session in the audit log.  False when that cannot be saved and the user
        stays: then the log says so too."""
        db = self.session.db
        db.log("logout")
        if self._allow_leave():
            return True
        saver, db.on_change = db.on_change, None  # no second question about the same fault
        db.log("logout_cancelled")
        db.on_change = saver
        return False

    def _leave_pages(self) -> bool:
        """False when the user wants to keep text that is not saved yet (quarterly review)."""
        return all(page.may_leave() for page in list(self.pages.values()))

    def lock_now(self) -> None:
        """File > Lock Now; through the automatic lock, so that it does not lock a second time."""
        self.idle.lock(manual=True)

    def lock_screen(self, manual: bool = False) -> None:
        """Hide the data and ask for the password again."""
        windows = [
            w
            for w in QApplication.topLevelWidgets()  # open dialogs too
            if w is not self and w.isVisible() and w.isWindow()
        ]
        bring_back = [_out_of_sight(w) for w in windows]
        self.hide()
        # only now, for the save of this entry can fail
        self._questions_while_locked(False)
        self.db.log("screen_lock", "", "manual" if manual else "auto")
        while True:
            dlg = UnlockDialog(self.session)
            dlg.exec()
            self._questions_while_locked(True)
            if not dlg.logout:
                break
            if self.logout(ask=False, windows=windows):  # never show the data to answer a question
                return
            self._questions_while_locked(False)  # the log-out was cancelled: still locked
        self.show()
        for back in bring_back:  # a dialog that was open goes on where it was
            back()
        self.db.log("screen_unlock")

    def _questions_while_locked(self, on: bool) -> None:
        if self.db.on_change is not None:  # read-only: nothing is saved
            self.db.on_change = self._guarded_save if on else self._save_while_locked

    def security_settings(self) -> None:
        from .settings_dialog import SettingsDialog

        dlg = SettingsDialog(self)
        if dlg.exec():
            self.idle.restart()
            self.cfg = dlg.saved_config or self.cfg
            self.refresh()

    def _heartbeat(self) -> None:
        s = self.session
        if self._closing_for is not None:
            return  # logged out: the lock was given back, nobody took it over
        if s and not s.read_only and s.lock and not s.lock.heartbeat():
            self._go_read_only(tr("err_lock_lost"))

    def _apply_permissions(self) -> None:
        for a in self._guarded:
            why = self.why_not(a.property("perm"))
            a.setToolTip(why or plain(a.text()))
            a.setEnabled(not why)
        if hasattr(self, "a_password"):
            self.a_password.setEnabled(not self.session.read_only)
            self.a_recovery.setEnabled(not self.session.read_only)
        for m in self._admin_menus:
            m.menuAction().setVisible(self.can("users"))
        if hasattr(self, "rail"):
            self.rail.buttons["admin"].setVisible(self.can("users"))
        self._refresh_page()

    def _switch(self, path: Path) -> None:
        if not self._leave_pages() or not self._allow_leave():
            return
        session = open_session(path, self)
        if session:
            self.set_session(session)
            self.map.fit_country()

    def new_db(self) -> None:
        p, _ = QFileDialog.getSaveFileName(
            self, tr("act_new_db").replace("&", ""), str(self.db.path.parent), "RadRiskMap (*.rrm)"
        )
        if p:
            path = Path(p).with_suffix(".rrm")
            if path.exists():
                QMessageBox.warning(self, tr("create_title"), tr("err_target_exists", path=shown_path(path)))
                return
            self._switch(path)

    def choose_db(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self,
            tr("act_open_db").replace("&", ""),
            str(self.db.path.parent),
            "RadRiskMap (*.rrm);;" + tr("filter_old_db") + " (*.db)",
        )
        if p and _same_file(Path(p), self.session.path):
            # its lock is our own: it would be called open elsewhere, and offered as read-only
            QMessageBox.information(
                self,
                tr("act_open_db").replace("&", "").rstrip("."),
                tr("db_open_already", path=shown_path(self.session.path)),
            )
        elif p:
            self._switch(Path(p))

    def _ask(self, title_key: str, text_key: str, yes_key: str) -> bool:
        """Yes / Cancel question whose safe answer (Cancel) is the default."""
        box = QMessageBox(
            QMessageBox.Question, tr(title_key).replace("&", ""), tr(text_key), parent=self
        )
        yes = box.addButton(tr(yes_key).replace("&", ""), QMessageBox.AcceptRole)
        no = box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def request_logout(self) -> None:
        """File > Log Out: confirm, then go back to the log-in screen."""
        if self._ask("act_logout", "confirm_logout", "act_logout"):
            self.logout()

    def logout(self, ask: bool = True, windows: list[QWidget] | None = None) -> bool:
        """End the session, with the ``windows`` still open; False when the user stays after all."""
        if ask and not self._leave_pages():
            return False
        if not self._allow_leave(discard=True):
            return False
        self.idle.stop()
        self._closing_for = "logout"
        self._keep_month(save=False)
        if not self._log_logout():
            self._closing_for = None
            self.idle.restart()
            return False
        for w in windows or ():
            if isinstance(w, QDialog):
                QDialog.done(w, QDialog.Rejected)  # not its own done(), which may ask about typed text
            else:
                w.close()
        self.logoutRequested.emit()
        return True

    def _written(self, version: bytes) -> bool:
        """The file on disk is newer than ``version`` (the store's nonce) and holds every edit."""
        store = self.session.store
        return not store.dirty and store._nonce != version

    def change_password(self) -> None:
        title = tr("act_password").replace("&", "").rstrip(".")
        if self.session.read_only:  # the new password would stay in memory, never in the file
            QMessageBox.information(self, title, tr("err_password_read_only"))
            return
        version = self.session.store._nonce
        # after a failed save the user has been told so already
        if ChangePasswordDialog(self.session, self).exec() and self._written(version):
            QMessageBox.information(self, title, tr("password_changed"))

    def recovery_question(self) -> None:
        from .recovery_dialogs import RecoveryQuestionDialog

        title = tr("act_recovery").replace("&", "").rstrip(".")
        if self.session.read_only:
            QMessageBox.information(self, title, tr("err_password_read_only"))
            return
        version = self.session.store._nonce
        dlg = RecoveryQuestionDialog(self.session, self)
        if dlg.exec() and self._written(version):
            QMessageBox.information(self, title, dlg.message)

    def manage_users(self) -> None:
        UsersDialog(self.session, self).exec()

    def show_audit(self) -> None:
        AuditDialog(self.session, self).exec()

    def verify_audit(self) -> None:
        if not self.can("audit"):
            return
        broken = self.db.verify_audit()
        if broken is None:
            QMessageBox.information(self, tr("act_verify_audit"), tr("audit_chain_ok"))
        else:
            QMessageBox.warning(self, tr("act_verify_audit"), tr("audit_chain_broken", row=broken))

    def backup_settings(self) -> None:
        dlg = BackupDialog(self.session, self)
        dlg.exec()
        if dlg.restored:  # the file on disk changed: log in again to the restored copy
            self._closing_for = "logout"
            self.logoutRequested.emit()

    def _auto_backup(self) -> None:
        """The figures of the month and the scheduled backup, at log-in and then every hour."""
        if self._closing_for is not None or not self.session or self.session.read_only:
            return
        self._keep_month()
        if os.environ.get("RADRISKMAP_NO_AUTOBACKUP"):
            return  # the variable is set by test and screenshot scripts
        pol = load_policy(self.session.db)
        try:
            if backup.is_due(pol, self.session.path):
                path = copy_and_log(self.session, pol, "backup_auto", pol.frequency)
                self.flash(tr("backup_auto_done"), 10000, tip=str(path))
        except OSError as e:
            self.flash(tr("err_backup", err=reason(e)), 15000)

    def closeEvent(self, ev):  # noqa: N802
        # the window's X button or File > Exit: ask first (not when logging out or rebuilding),
        # then deal with unsaved edits (retry / copy / discard)
        if (
            self._closing_for is None
            and not os.environ.get("RADRISKMAP_NO_EXIT_CONFIRM")
            and not self._ask("act_exit", "confirm_exit", "act_exit")
        ):
            ev.ignore()
            return
        if self._closing_for is None and not (self._leave_pages() and self._allow_leave(discard=True)):
            ev.ignore()
            return
        if self._closing_for != "logout":
            self.idle.stop()
        if self.session and self._closing_for is None:
            self._keep_month(save=False)  # the entry below writes the file
            if not self._log_logout():
                self.idle.restart()
                ev.ignore()
                return
            self.session.close()
        super().closeEvent(ev)
