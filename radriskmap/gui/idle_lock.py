"""Automatic lock after a period without keyboard or mouse activity."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QVBoxLayout)

from ..secure import AuthError, FileFormatError, LoginDelayedError, ConcurrentModificationError
from . import theme
from .auth_dialogs import MAX_ATTEMPTS, reauthenticate
from .i18n import tr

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
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        u = session.user
        lay.addWidget(QLabel(tr("lock_screen_text", name=u.display, db=session.path.name)))
        form = QFormLayout()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow(tr("f_password"), self.password)
        lay.addLayout(form)
        self.error = QLabel()
        self.error.setStyleSheet(f"color:{theme.css('error')};")
        lay.addWidget(self.error)
        bb = QDialogButtonBox()
        self.b_unlock = bb.addButton(tr("btn_unlock"), QDialogButtonBox.AcceptRole)
        self.b_logout = bb.addButton(tr("act_logout").replace("&", ""), QDialogButtonBox.DestructiveRole)
        bb.accepted.connect(self._unlock)
        self.b_logout.clicked.connect(self._logout)
        lay.addWidget(bb)
        self.password.setFocus()

    def _unlock(self) -> None:
        s = self.session
        try:
            reauthenticate(s, self.password.text())
        except LoginDelayedError as e:
            self.password.clear()
            self.error.setText(tr("err_login_delayed", seconds=e.seconds))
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
        self.timer.timeout.connect(self._fire)
        self.locked = False
        QApplication.instance().installEventFilter(self)
        self.restart()

    def restart(self) -> None:
        minutes = lock_minutes(self.window.db) if self.window.db else 0
        if minutes > 0 and not self.locked:
            self.timer.start(minutes * 60 * 1000)
        else:
            self.timer.stop()

    def eventFilter(self, obj, ev):  # noqa: N802
        if not self.locked and ev.type() in _ACTIVITY and self.timer.isActive():
            self.timer.start()  # same interval, from now
        return False

    def stop(self) -> None:
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)

    def _fire(self) -> None:
        if self.locked:
            return
        self.locked = True
        try:
            self.window.lock_screen()
        finally:
            self.locked = False
            self.restart()
