"""Secure-database sessions: create / convert / log in, user management, audit log."""
from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import hashlib

from PySide6.QtCore import QEvent, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QHBoxLayout, QInputDialog, QLineEdit,
                               QMessageBox, QPushButton, QTableWidgetItem, QVBoxLayout)

from .. import secure
from ..backup import before_upgrade
from ..db import Database
from ..files import replacing
from ..lock import FileLock, is_stale
from ..secure import ROLES, AuthError, FileFormatError, SecureStore
from ..login_state import flush_login_failures
from ..migrations import SchemaVersionError, outdated
from . import login_background, theme
from .audit_text import action_name, details_text, local_time, target_text, without_marks
from .database_place import PlaceRow, choose_folder, existing_ancestor
from .forms import (ErrorLabel, Field, WideButtonBox, brand_head, close_button, field_grid, form_card,
                    form_layout)
from .i18n import counted, ltr_dates, shown_path, tr
from .pages import muted_label, plain_table, scaled, strong
from .rais_badge import RaisBadge
from .reasons import reason
from .widgets import PasswordEdit, ResizableDialog, bulk_fill, cover_rect

MAX_ATTEMPTS = 5
READ_FIRST_MS = 1200


def ask_password(parent, title: str, label: str, hint: str = "") -> tuple[str, bool]:
    """Like QInputDialog.getText for a password, with the show/hide eye."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(420)
    lay = form_layout(dlg)
    field = PasswordEdit()
    lay.addWidget(Field(label, field, hint))
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Cancel).setText(tr("btn_cancel"))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    ok = dlg.exec() == QDialog.Accepted
    return (field.text() if ok else ""), ok


def _path_key(path: Path) -> str:
    """Settings key for one database file (remembered user names are per database)."""
    return hashlib.sha1(str(Path(path).resolve()).lower().encode("utf-8")).hexdigest()[:16]


@dataclass
class Session:
    store: SecureStore
    db: Database
    user: secure.User
    lock: FileLock | None = None
    read_only: bool = False   # another user holds the file for editing

    @property
    def path(self) -> Path:
        return self.store.path

    def can(self, permission: str) -> bool:
        if self.read_only and permission not in ("view", "report"):
            return False
        return self.user.can(permission)

    def close(self) -> None:
        if self.lock:
            self.lock.release()
        self.db.close()


def reauthenticate(session: Session, password: str) -> None:
    """Verify through the same throttle, retaining the session's current database."""
    try:
        con, _ = session.store.login(session.user.username, password, upgrade=not session.read_only)
        con.close()
    except FileFormatError:
        # The password did open the user's key.  Only the last saved contents do not open with it:
        # the file was given a new key (a user was disabled or removed) and that is not saved yet.
        if not session.store.dirty:
            raise
    if not session.read_only:
        flush_login_failures(session.store, session.db)


def delayed_text(e: secure.LoginDelayedError) -> str:
    return tr("err_login_delayed", wait=counted(e.seconds, "second"))


def _acquire_lock(path: Path, user: secure.User, parent) -> tuple[FileLock | None, bool] | None:
    """(lock, read_only), or None if the user gives up.  A fresh lock held by someone else gives
    read-only access; a stale one (left by a crash) may be taken over."""
    lk = FileLock(path, user.username, user.display)

    def unreadable(e: OSError) -> tuple[None, bool]:
        QMessageBox.warning(parent, tr("lock_title"), tr("err_lock_unreadable", err=e))
        return None, True

    try:
        holder = lk.acquire()
    except OSError as e:
        return unreadable(e)
    if holder is None:
        return lk, False
    who = ltr_dates(tr("lock_holder", name=holder.display or holder.user, host=holder.host,
                       since=holder.since.replace("T", " ")))
    if is_stale(path, holder):
        ans = QMessageBox.question(parent, tr("lock_title"), tr("lock_stale", who=who),
                                   QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.No)
        if ans == QMessageBox.Cancel:
            return None
        try:
            if ans == QMessageBox.Yes and lk.acquire(force=True) is None:
                return lk, False
        except OSError as e:
            return unreadable(e)
        return None, True
    box = QMessageBox(QMessageBox.Information, tr("lock_title"), tr("lock_busy", who=who), parent=parent)
    ro = box.addButton(tr("btn_read_only"), QMessageBox.AcceptRole)
    box.addButton(QMessageBox.Cancel)
    box.exec()
    return (None, True) if box.clickedButton() is ro else None


def role_name(role: str) -> str:
    return tr(f"role_{role}")


def password_error(e: ValueError) -> str:
    n = secure.MIN_ANSWER if str(e) == "short_answer" else secure.MIN_PASSWORD
    return tr(f"err_{e}", n=n) if str(e) in ("short_password", "exists", "last_admin", "username",
                                       "password_username", "common_password", "question",
                                       "short_answer", "weak_answer") else str(e)


# ---------------------------------------------------------------------- dialogs
class NewAccountDialog(QDialog):
    """User name, display name and a confirmed password (first admin, or a new user)."""

    def __init__(self, title: str, intro: str, parent=None, with_role: bool = False, place: Path | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(scaled(520))
        lay = form_layout(self, title, intro)
        self.existing: Path | None = None  # a database that is in the chosen folder already: open it instead
        self.place = None
        if place is not None:
            self.place = PlaceRow(place)
            self.place.change.clicked.connect(self._change_place)
            lay.addWidget(self.place)
        self.username = QLineEdit()
        self.display = QLineEdit()
        self.pw1 = PasswordEdit()
        self.pw2 = PasswordEdit()
        rows = [[(Field(tr("f_username"), self.username), 1), (Field(tr("f_display"), self.display), 1)]]
        if not with_role:
            # first administrator: suggest the conventional name, never a default password
            self.username.setText("admin")
            self.username.selectAll()
        self.role = None
        if with_role:
            self.role = QComboBox()
            for r in ROLES:
                self.role.addItem(role_name(r), r)
            self.role.setCurrentIndex(ROLES.index("analyst"))
            rows.append([(Field(tr("f_role"), self.role), 2)])
        rows.append([(Field(tr("f_password"), self.pw1), 1), (Field(tr("f_password2"), self.pw2), 1)])
        lay.addLayout(field_grid(rows, 2))
        lay.addWidget(muted_label(tr("password_policy", n=secure.MIN_PASSWORD)))
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _change_place(self) -> None:
        folder = choose_folder(self, existing_ancestor(self.place.path.parent))
        if folder is None:
            return
        path = folder / self.place.path.name
        if not path.exists():
            self.place.set_path(path)
            return
        box = QMessageBox(QMessageBox.Question, self.windowTitle(), tr("place_taken", path=shown_path(path)), parent=self)
        opened = box.addButton(tr("btn_place_open"), QMessageBox.AcceptRole)
        box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is opened:
            self.existing = path
            self.reject()

    def _ok(self) -> None:
        if self.place is not None and self.place.path.exists():  # it came there meanwhile: never written over
            self.error.setText(tr("err_target_exists", path=shown_path(self.place.path)))
        elif not self.username.text().strip():
            self.error.setText(tr("err_username"))
        elif self.pw1.text() != self.pw2.text():
            self.error.setText(tr("err_mismatch"))
        else:
            try:
                secure.check_password(self.pw1.text(), self.username.text())
            except ValueError as e:
                self.error.setText(password_error(e))
                return
            self.accept()

    def values(self) -> tuple[str, str, str, str]:
        role = self.role.currentData() if self.role else "admin"
        return self.username.text().strip(), self.display.text().strip(), role, self.pw1.text()


class LoginDialog(QDialog):
    def __init__(self, store: SecureStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.result_session: tuple | None = None
        self.new_password = ""   # chosen after answering the recovery question
        self.attempts = 0
        self.setWindowTitle(tr("login_title"))
        self.setMinimumWidth(scaled(420))
        # minimize / maximize like the main window; maximized, the form sits on a card
        # over a blurred map of Libya (public geography only: nobody has signed in yet)
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame()
        self.card.setObjectName("login_card")
        self._outer.addWidget(self.card)
        self.card.setAttribute(Qt.WA_StyledBackground, True)
        page = QVBoxLayout(self.card)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.head = brand_head()
        page.addWidget(self.head)
        lay = QVBoxLayout()
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(14)
        page.addLayout(lay)
        page.addStretch()
        # active accounts of this database (the header is readable before decryption)
        self.username = QComboBox()
        for u in store.users:
            if u.active:
                label = u.username if u.display == u.username else f"{u.display} ({u.username})"
                self.username.addItem(label, u.username)
        self.password = PasswordEdit()
        lay.addWidget(Field(tr("f_username"), self.username))
        lay.addWidget(Field(tr("f_password"), self.password))
        # "remember me" keeps only the user name, never the password (it is the decryption key)
        self.remember = QCheckBox(tr("remember_me"))
        self.remember.setToolTip(tr("remember_me_tip"))
        self.forgot = QPushButton(tr("btn_forgot"))
        self.forgot.setObjectName("LinkButton")
        self.forgot.setAutoDefault(False)
        self.forgot.setCursor(Qt.PointingHandCursor)
        self.forgot.clicked.connect(self._forgot)
        row = QHBoxLayout()
        row.addWidget(self.remember)
        row.addStretch()
        row.addWidget(self.forgot)
        lay.addLayout(row)
        self._settings = QSettings("RadRiskMap", "RadRiskMap")
        self._key = f"login/last_user/{_path_key(store.path)}"
        last = self._settings.value(self._key, "")
        if last:
            i = self.username.findData(last)
            if i >= 0:
                self.username.setCurrentIndex(i)
                self.remember.setChecked(True)
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = WideButtonBox()
        bb.setStandardButtons(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.set_main(bb.button(QDialogButtonBox.Ok), tr("btn_login"))
        bb.accepted.connect(self._login)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        # which database this is: the same person may have several files
        file_name = muted_label(tr("login_file", name=store.path.name))
        file_name.setTextFormat(Qt.PlainText)
        file_name.setAlignment(Qt.AlignCenter)
        file_name.setToolTip(str(store.path))
        lay.addWidget(file_name)
        supports = muted_label(tr("rais_supports"))
        supports.setAlignment(Qt.AlignCenter)
        rais = QVBoxLayout()
        rais.setSpacing(4)
        rais.addWidget(supports)
        rais.addWidget(RaisBadge(58, clickable=False))
        lay.addLayout(rais)
        self._apply_window_state()
        (self.password if self.remember.isChecked() else self.username).setFocus()

    # ---------------------------------------------------------------- maximized look
    def _apply_window_state(self) -> None:
        if self.isMaximized():
            self.card.setStyleSheet(
                f"QFrame#login_card {{ background: {theme.css('surface')}; border-radius: 12px; }}"
                f"QFrame#BrandHead {{ border-top-left-radius: 12px; border-top-right-radius: 12px; }}")
            self.card.setFixedWidth(scaled(480))
            self._outer.setAlignment(self.card, Qt.AlignCenter)
        else:
            self.card.setStyleSheet(f"QFrame#login_card {{ background: {theme.css('surface')}; }}")
            self.card.setMinimumWidth(0)
            self.card.setMaximumWidth(16777215)
            self._outer.setAlignment(self.card, Qt.Alignment())
        self.update()

    def changeEvent(self, ev):  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowStateChange:
            # A window Qt never resized itself is shrunk back to its contents whenever its
            # layout changes; mark it resized so the new card layout keeps it maximized.
            self.setAttribute(Qt.WA_Resized, self.isMaximized())
            QTimer.singleShot(0, self._apply_window_state)

    def paintEvent(self, ev):  # noqa: N802
        pm = login_background.pixmap() if self.isMaximized() else None
        if pm is None:
            super().paintEvent(ev)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        target = QRectF(self.rect())
        p.drawPixmap(target, pm, cover_rect(pm.width(), pm.height(), target))
        # a veil in the programme's blue keeps the card readable on any part of the map
        p.fillRect(self.rect(), QColor(10, 18, 32, 120) if theme.is_dark() else QColor(26, 58, 107, 60))
        p.end()

    def _login(self) -> None:
        username = self.username.currentData() or ""
        if not self.password.text():  # nothing was tried: not a failed attempt
            self.error.setText(tr("err_no_password"))
            self.password.setFocus()
            return
        try:
            self.result_session = self.store.login(username, self.password.text())
        except secure.LoginDelayedError as e:
            self.password.clear()
            self.error.setText(delayed_text(e))
            return
        except secure.LoginStateError as e:
            self.error.setText(tr("err_login_state", err=e))
            return
        except AuthError:
            self.attempts += 1
            self.password.clear()
            if self.attempts >= MAX_ATTEMPTS:
                QMessageBox.critical(self, self.windowTitle(), tr("err_too_many"))
                self.reject()
                return
            self.error.setText(tr("err_login_pw", left=MAX_ATTEMPTS - self.attempts))
            return
        except FileFormatError:
            QMessageBox.critical(self, self.windowTitle(), tr("err_damaged"))
            self.reject()
            return
        self._finish(username)

    def _finish(self, username: str) -> None:
        if self.remember.isChecked():
            self._settings.setValue(self._key, username)
        else:
            self._settings.remove(self._key)
        self.accept()

    def _forgot(self) -> None:
        from .recovery_dialogs import RecoverDialog

        username = self.username.currentData() or ""
        user = self.store.user(username)
        if user is None:
            return
        if user.recovery is None:
            QMessageBox.information(self, tr("recover_title"), tr("recover_none", name=user.display))
            return
        dlg = RecoverDialog(self.store, username, self)
        if dlg.exec() and dlg.result_session:
            self.result_session, self.new_password = dlg.result_session, dlg.pw1.text()
            self._finish(username)


def _create(path: Path, parent, intro_key: str, con=None) -> Session | None:
    dlg = NewAccountDialog(tr("create_title"), tr(intro_key, path=shown_path(path)), parent,
                           place=path if intro_key == "create_intro" else None)
    accepted = dlg.exec()
    if dlg.existing is not None:
        return open_session(dlg.existing, parent)
    if not accepted:
        return None
    if dlg.place is not None:
        path = dlg.place.path
    username, display, _, pw = dlg.values()
    try:
        store, con, user = SecureStore.create(path, username, display, pw, con=con)
    except OSError as e:  # a folder without permission, a disk that is not connected ...
        QMessageBox.critical(parent, tr("create_title"), tr("err_save_failed", err=reason(e)))
        return None
    db = Database(con=con, on_change=store.save, user=user.username, label=path)
    db.log("db_create" if intro_key == "create_intro" else "db_convert")
    lk = FileLock(path, user.username, user.display)
    lk.acquire(force=True)
    return Session(store, db, user, lk)


def _tell_first(parent, title: str, text: str) -> None:
    """A message that cannot be closed unread by a key that was meant for something else.

    A message takes the keyboard as soon as it comes: its button works only after a moment.
    """
    box = QMessageBox(QMessageBox.Information, title, text, QMessageBox.Ok, parent)
    ok = box.button(QMessageBox.Ok)
    ok.setEnabled(False)

    def ready() -> None:
        ok.setEnabled(True)
        ok.setFocus()

    QTimer.singleShot(READ_FIRST_MS, box, ready)
    box.exec()


def open_session(path: Path, parent=None) -> Session | None:
    """Log in to ``path``; create it, or convert an old unencrypted database, as needed."""
    try:
        kind = secure.kind(path)
    except OSError as e:
        QMessageBox.critical(parent, tr("login_title"), tr("err_open_db", err=reason(e)))
        return None
    if kind == "missing":
        return _create(path, parent, "create_intro")
    if kind == "plain":
        target = path.with_suffix(".rrm")
        if target.exists():
            QMessageBox.warning(parent, tr("create_title"), tr("err_target_exists", path=shown_path(target)))
            return None
        try:
            old = secure.import_plain(path)
        except sqlite3.DatabaseError:
            QMessageBox.critical(parent, tr("login_title"), tr("err_damaged"))
            return None
        session = _create(target, parent, "convert_intro", con=old)
        if session and QMessageBox.question(
                parent, tr("create_title"), tr("convert_done", old=path, new=target),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes:
            try:
                path.unlink()
            except OSError as e:  # open in another program
                QMessageBox.warning(parent, tr("create_title"), tr("plain_not_deleted", err=reason(e)))
            else:
                session.db.log("db_plain_deleted", path.name)
        return session
    if kind == "unknown":
        QMessageBox.critical(parent, tr("login_title"), tr("err_not_rrm", path=shown_path(path)))
        return None
    try:
        store = SecureStore.read(path)
    except FileFormatError:
        QMessageBox.critical(parent, tr("login_title"), tr("err_damaged"))
        return None
    except OSError as e:
        QMessageBox.critical(parent, tr("login_title"), tr("err_open_db", err=reason(e)))
        return None
    dlg = LoginDialog(store, parent)
    if not dlg.exec() or not dlg.result_session:
        return None
    con, user = dlg.result_session
    got = _acquire_lock(path, user, parent)
    if got is None:
        return None
    lk, read_only = got
    if read_only:
        store.defer_login_upgrade()
        user = store.user(user.username)
    # read-only: changes stay in memory and are never written over the other user's file
    kept, copying = None, False
    try:
        if not read_only and outdated(con):  # there is no way back once this version has saved the file
            copying = True
            kept = before_upgrade(path)
            copying = False
        db = Database(con=con, on_change=None if read_only else store.save, user=user.username, label=path,
                      read_only=read_only)
        if not read_only:
            if kept:
                db.log("db_upgrade", kept.name)
            flush_login_failures(store, db)
            if dlg.new_password:
                store.set_password(user.username, dlg.new_password, keep_recovery=True)
                user = store.user(user.username)
                db.log("password_recovered", user.username)
            db.log("login")
    except (OSError, secure.ConcurrentModificationError, SchemaVersionError) as e:
        if lk:
            lk.release()
        con.close()
        if isinstance(e, SchemaVersionError):
            text = tr("err_schema_version")
        elif copying:
            text = tr("err_upgrade_copy", err=reason(e))
        else:
            text = tr("err_login_state", err=e)
        QMessageBox.warning(parent, tr("login_title"), text)
        return None
    if kept:
        _tell_first(parent, tr("login_title"), tr("db_upgraded", path=shown_path(kept)))
    if dlg.new_password:
        QMessageBox.information(parent, tr("recover_title"),
                                tr("recover_read_only" if read_only else "password_changed"))
    return Session(store, db, user, lk, read_only)


class ChangePasswordDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle(tr("act_password").replace("&", "").rstrip("."))
        self.setMinimumWidth(scaled(520))
        lay = form_layout(self, self.windowTitle())
        self.old, self.pw1, self.pw2 = PasswordEdit(), PasswordEdit(), PasswordEdit()
        lay.addLayout(field_grid([[(Field(tr("f_password_old"), self.old), 2)],
                                  [(Field(tr("f_new_password"), self.pw1), 1),
                                   (Field(tr("f_password2"), self.pw2), 1)]], 2))
        lay.addWidget(muted_label(tr("password_policy", n=secure.MIN_PASSWORD)))
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self) -> None:
        s = self.session
        if s.read_only:  # nothing would reach the file, yet the change would look done
            self.error.setText(tr("err_password_read_only"))
            return
        if not self.old.text():
            self.error.setText(tr("err_no_password"))
            self.old.setFocus()
            return
        try:
            reauthenticate(s, self.old.text())
        except secure.LoginDelayedError as e:
            self.error.setText(delayed_text(e))
            return
        except (OSError, secure.ConcurrentModificationError) as e:
            self.error.setText(tr("err_login_state", err=e))
            return
        except (AuthError, FileFormatError):
            self.error.setText(tr("err_old_password"))
            return
        if self.pw1.text() != self.pw2.text():
            self.error.setText(tr("err_mismatch"))
            return
        try:
            s.store.set_password(s.user.username, self.pw1.text(), keep_recovery=True)
        except ValueError as e:
            self.error.setText(password_error(e))
            return
        s.db.log("password_change", s.user.username)
        self.accept()


class UsersDialog(ResizableDialog):
    COLS = ("f_username", "f_display", "f_role", "col_status", "col_recovery")

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle(tr("act_users").replace("&", "").rstrip("."))
        self.resize(scaled(860), scaled(480))
        lay = form_layout(self, self.windowTitle())
        card, box = form_card()
        self.table = plain_table([tr(c).rstrip(":") for c in self.COLS], stretch=1)
        box.addWidget(self.table)
        lay.addWidget(card, 1)
        row = QHBoxLayout()
        for key, slot in (("btn_user_add", self._add), ("btn_user_role", self._role),
                          ("btn_user_password", self._password), ("btn_user_toggle", self._toggle),
                          ("btn_user_remove", self._remove)):
            b = QPushButton(tr(key))
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            if key == "btn_user_add":
                b.setObjectName("PrimaryCommand")
            row.addWidget(b)
        row.addStretch()
        row.addWidget(close_button(self))
        lay.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        users = self.session.store.users
        self.table.setRowCount(len(users))
        for r, u in enumerate(users):
            vals = (u.username, u.display, role_name(u.role), tr("user_active") if u.active else tr("user_disabled"),
                    tr("yes") if u.recovery else tr("no"))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, u.username)
                if c == 0:
                    strong(it, self.table)
                self.table.setItem(r, c, it)

    def _selected(self) -> secure.User | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, self.windowTitle(), tr("err_select_user"))
            return None
        return self.session.store.user(self.table.item(rows[0].row(), 0).data(Qt.UserRole))

    def _commit(self, action: str, target: str, details: str = "") -> None:
        self.session.db.log(action, target, details)   # the save also writes the new header
        self._fill()

    def _guard(self, fn) -> bool:
        if self.session.read_only:  # since this window was opened: nothing would reach the file
            QMessageBox.warning(self, self.windowTitle(), tr("why_read_only"))
            return False
        try:
            self._lost = fn() or []
            return True
        except ValueError as e:
            QMessageBox.warning(self, self.windowTitle(), password_error(e))
            return False

    def _rotated(self, target: str) -> None:
        """After a disable / removal the file has a new data key: say so and log it."""
        self.session.db.log("key_rotate", target)
        msg = tr("key_rotated", name=target)
        lost = [x for x in self._lost if x != target]
        if lost:
            msg += "\n\n" + tr("users_need_password", names=", ".join(lost))
        QMessageBox.information(self, self.windowTitle(), msg)

    def _add(self) -> None:
        dlg = NewAccountDialog(tr("btn_user_add"), "", self, with_role=True)
        if dlg.exec():
            username, display, role, pw = dlg.values()
            if self._guard(lambda: self.session.store.add_user(username, display, role, pw)):
                self._commit("user_add", username, role)

    def _role(self) -> None:
        u = self._selected()
        if not u:
            return
        names = [role_name(r) for r in ROLES]
        name, ok = QInputDialog.getItem(self, tr("btn_user_role"), tr("f_role"), names,
                                        ROLES.index(u.role), False)
        if ok and self._guard(lambda: self.session.store.update_user(u.username, role=ROLES[names.index(name)])):
            self._commit("user_role", u.username, u.role)

    def _password(self) -> None:
        u = self._selected()
        if not u:
            return
        pw, ok = ask_password(self, tr("btn_user_password"), tr("f_new_password"),
                              tr("password_policy", n=secure.MIN_PASSWORD))
        if ok and self._guard(lambda: self.session.store.set_password(u.username, pw)):
            self._commit("user_password_reset", u.username)

    def _toggle(self) -> None:
        u = self._selected()
        if u and self._guard(lambda: self.session.store.update_user(u.username, active=not u.active)):
            self._commit("user_enable" if u.active else "user_disable", u.username)
            if not u.active:
                self._rotated(u.username)
            elif self._lost:
                QMessageBox.information(self, self.windowTitle(),
                                        tr("users_need_password", names=", ".join(self._lost)))

    def _remove(self) -> None:
        u = self._selected()
        if not u:
            return
        if u.username == self.session.user.username:
            QMessageBox.warning(self, self.windowTitle(), tr("err_remove_self"))
            return
        if QMessageBox.question(self, self.windowTitle(), tr("confirm_user_remove", name=u.username)) \
                == QMessageBox.Yes and self._guard(lambda: self.session.store.remove_user(u.username)):
            self._commit("user_remove", u.username)
            self._rotated(u.username)


class AuditDialog(ResizableDialog):
    COLS = ("col_time", "f_username", "col_action", "col_target", "col_details")

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle(tr("act_audit").replace("&", "").rstrip("."))
        self.resize(scaled(1060), scaled(600))
        lay = form_layout(self, self.windowTitle())
        card, box = form_card()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("filter_placeholder_audit"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply)
        box.addWidget(self.filter)
        self.rows = session.db.audit()
        self.table = plain_table([tr(c).rstrip(":") for c in self.COLS], stretch=4)
        self.table.itemSelectionChanged.connect(self._show_whole)
        with bulk_fill(self.table):
            self.table.setRowCount(len(self.rows))
            for r, row in enumerate(self.rows):
                for c, v in enumerate(self._words(row)):
                    self.table.setItem(r, c, QTableWidgetItem(ltr_dates(v)))
        box.addWidget(self.table, 1)
        self.whole = muted_label()  # the selected entry's details: the table shortens long ones
        self.whole.setTextFormat(Qt.PlainText)
        self.whole.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.whole.hide()
        box.addWidget(self.whole)
        lay.addWidget(card, 1)
        row = QHBoxLayout()
        exp = QPushButton(tr("btn_audit_export"))
        exp.setAutoDefault(False)
        exp.clicked.connect(self._export)
        row.addWidget(exp)
        row.addStretch()
        row.addWidget(close_button(self))
        lay.addLayout(row)

    @staticmethod
    def _words(row) -> tuple[str, str, str, str, str]:
        """An entry as it is read; what is stored never changes."""
        action, target = row["action"], row["target"]
        return (local_time(row["ts"]), row["user"], action_name(action), target_text(action, target),
                details_text(action, target, row["details"]))

    def _show_whole(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        text = self.table.item(rows[0].row(), 4).text() if rows else ""
        self.whole.setText(text)
        self.whole.setVisible(bool(text))

    def _apply(self, text: str) -> None:
        t = text.strip().lower()
        for r in range(self.table.rowCount()):
            hay = " ".join(self.table.item(r, c).text().lower() for c in range(len(self.COLS)))
            self.table.setRowHidden(r, bool(t) and t not in hay)

    def _export(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("btn_audit_export"),
                                           str(self.session.path.with_name("radriskmap_audit.csv")),
                                           "CSV (*.csv)")
        if not p:
            return
        try:
            with replacing(p) as part, open(part, "w", newline="", encoding="utf-8-sig") as fh:
                from ..safe_cells import csv_row
                w = csv.writer(fh)
                # in words first, then exactly as stored
                w.writerow([*(tr(c).rstrip(":") for c in self.COLS), "ts", "action", "target", "details"])
                for row in self.rows:
                    words = [without_marks(v) for v in self._words(row)]
                    w.writerow(csv_row([*words, row["ts"], row["action"], row["target"], row["details"]]))
        except OSError as e:  # the file is open in Excel, the disk is full ...
            QMessageBox.critical(self, self.windowTitle(), tr("export_failed", err=reason(e)))
            return
        self.session.db.log("audit_export", Path(p).name)
