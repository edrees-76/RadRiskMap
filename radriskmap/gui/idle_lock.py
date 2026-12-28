"""Automatic lock after a period without keyboard or mouse activity."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from ..secure import AuthError, FileFormatError, LoginDelayedError, ConcurrentModificationError
from .auth_dialogs import MAX_ATTEMPTS, delayed_text, reauthenticate
from .forms import ErrorLabel, Field, WideButtonBox, brand_head
from .i18n import tr
from .pages import scaled
from .widgets import PasswordEdit

SETTING_KEY = "auto_lock_minutes"
DEFAULT_MINUTES = 15
_ACTIVITY = {QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.Wheel, QEvent.TouchBegin}


def lock_minutes(db) -> int:
    try:
        return max(0, int(db.get_setting(SETTING_KEY, str(DEFAULT_MINUTES))))
    except (TypeError, ValueError):
        return DEFAULT_MINUTES


class UnlockDialog(QDialog):
    """Asks the locked user's password again; 'Log out' ends the session instead."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.logout = False
        self.attempts = 0
        self.setWindowTitle(tr("lock_screen_title"))
        self.setMinimumWidth(scaled(420))
        self.setObjectName("LoginPage")
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(brand_head())
        lay = QVBoxLayout()
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(14)
        page.addLayout(lay)
        u = session.user
        text = QLabel(tr("lock_screen_text", name=u.display, db=session.path.name))
        text.setWordWrap(True)
        lay.addWidget(text)
        self.password = PasswordEdit()
        lay.addWidget(Field(tr("f_password"), self.password))
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = WideButtonBox()
        self.b_unlock = bb.addButton(tr("btn_unlock"), QDialogButtonBox.AcceptRole)
        bb.set_main(self.b_unlock, tr("btn_unlock"))
        self.b_logout = bb.addButton(tr("act_logout").replace("&", ""), QDialogButtonBox.DestructiveRole)
        bb.accepted.connect(self._unlock)
        self.b_logout.clicked.connect(self._logout)
        lay.addWidget(bb)
        self.password.setFocus()

    def _unlock(self) -> None:
        s = self.session
        if not self.password.text():  # nothing was tried: not a failed attempt
            self.error.setText(tr("err_no_password"))
            self.password.setFocus()
            return
        try:
            reauthenticate(s, self.password.text())
        except LoginDelayedError as e:
            self.password.clear()
            self.error.setText(delayed_text(e))
            return
        except (OSError, ConcurrentModificationError) as e:
            self.error.setText(tr("err_login_state", err=e))
            return
        except (AuthError, FileFormatError):
            self.attempts += 1
            self.password.clear()
            if self.attempts >= MAX_ATTEMPTS:
                self._logout()
                return
            self.error.setText(tr("err_login_pw", left=MAX_ATTEMPTS - self.attempts))
            return
        self.accept()

    def _logout(self) -> None:
        self.logout = True
        self.accept()

    def reject(self) -> None:  # Esc / window close must not unlock
        pass


class IdleLock(QObject):
    """Watches the application's input events; after ``minutes`` of inactivity it hides the main
    window and asks for the password (``window.lock_screen()``)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.lock)
        self.locked = False
        self.stopped = False
        self.restart()

    def restart(self) -> None:
        """(Re)start watching: also after stop(), e.g. when a log-out is cancelled."""
        self.stopped = False
        # installing again moves the filter to the front, it is never installed twice
        QApplication.instance().installEventFilter(self)
        try:
            minutes = lock_minutes(self.window.db) if self.window.db else 0
        except sqlite3.ProgrammingError:  # the session was closed meanwhile (log-out)
            minutes = 0
        if minutes > 0 and not self.locked:
            self.timer.start(minutes * 60 * 1000)
        else:
            self.timer.stop()

    def eventFilter(self, obj, ev):  # noqa: N802
        if not self.locked and ev.type() in _ACTIVITY and self.timer.isActive():
            self.timer.start()  # same interval, from now
        return False

    def stop(self) -> None:
        self.stopped = True
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)

    def lock(self, manual: bool = False) -> None:
        """Lock now: after the time without activity, or because the user asked (``manual``)."""
        if self.locked:
            return
        self.locked = True
        try:
            self.window.lock_screen(manual)
        finally:
            self.locked = False
            # logging out from the lock screen stops the lock and closes the database: it must
            # stay stopped (it used to restart, read the closed database and fail)
            if not self.stopped:
                self.restart()
