"""Recovery question: set it while logged in, and use its answer when the password is forgotten."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QLabel, QMessageBox

from .. import secure
from ..secure import AuthError, FileFormatError, SecureStore
from . import theme
from .auth_dialogs import MAX_ATTEMPTS, Session, delayed_text, password_error, reauthenticate
from .forms import ErrorLabel, Field, field_grid, form_layout
from .i18n import tr
from .pages import scaled
from .widgets import PasswordEdit

SUGGESTIONS = ("rq_school", "rq_teacher", "rq_book", "rq_trip")


def _note(text: str, colour: str = "muted") -> QLabel:
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.PlainText)   # a question is typed by a user: never read it as HTML
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{theme.css(colour)};")
    return lbl


class RecoveryQuestionDialog(QDialog):
    """Set, replace or remove the logged-in user's own recovery question."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.message = ""   # what was done, for the caller to show
        self.setWindowTitle(tr("act_recovery").replace("&", "").rstrip("."))
        self.setMinimumWidth(scaled(560))
        current = session.store.user(session.user.username).recovery
        lay = form_layout(self, self.windowTitle(), tr("recovery_intro"))
        lay.addWidget(_note(tr("recovery_current", question=current.question) if current
                            else tr("recovery_none_set"), "text"))
        self.old = PasswordEdit()
        self.question = QComboBox()
        self.question.setEditable(True)
        self.question.addItems([tr(k) for k in SUGGESTIONS])
        self.question.setCurrentIndex(-1)
        self.question.lineEdit().setPlaceholderText(tr("recovery_question_hint"))
        self.answer1, self.answer2 = PasswordEdit(answer=True), PasswordEdit(answer=True)
        lay.addLayout(field_grid([[(Field(tr("f_password_old"), self.old), 2)],
                                  [(Field(tr("f_question"), self.question), 2)],
                                  [(Field(tr("f_answer"), self.answer1), 1),
                                   (Field(tr("f_answer2"), self.answer2), 1)]], 2))
        lay.addWidget(_note(tr("answer_policy", n=secure.MIN_ANSWER)))
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("btn_recovery_save"))
        self.b_remove = bb.addButton(tr("btn_recovery_remove"), QDialogButtonBox.DestructiveRole)
        self.b_remove.setVisible(current is not None)
        self.b_remove.setAutoDefault(False)
        self.b_remove.clicked.connect(self._remove)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.old.setFocus()

    def _confirmed(self) -> bool:
        """The current password, checked again: an unattended window must not be enough."""
        if self.session.read_only:   # nothing would reach the file
            self.error.setText(tr("err_password_read_only"))
            return False
        if not self.old.text():
            self.error.setText(tr("err_no_password"))
            self.old.setFocus()
            return False
        try:
            reauthenticate(self.session, self.old.text())
        except secure.LoginDelayedError as e:
            self.error.setText(delayed_text(e))
        except (OSError, secure.ConcurrentModificationError) as e:
            self.error.setText(tr("err_login_state", err=e))
        except (AuthError, FileFormatError):
            self.old.clear()
            self.error.setText(tr("err_old_password"))
        else:
            return True
        return False

    def _ok(self) -> None:
        s, question = self.session, self.question.currentText()
        if secure.normalize_answer(self.answer1.text()) != secure.normalize_answer(self.answer2.text()):
            self.error.setText(tr("err_answer_mismatch"))
            return
        try:
            secure.check_answer(self.answer1.text(), question, s.user.username)
        except ValueError as e:
            self.error.setText(password_error(e))
            return
        if self._confirmed():
            s.store.set_recovery(s.user.username, question, self.answer1.text())
            s.db.log("recovery_set", s.user.username)
            self.message = tr("recovery_saved")
            self.accept()

    def _remove(self) -> None:
        if self._confirmed():
            self.session.store.clear_recovery(self.session.user.username)
            self.session.db.log("recovery_remove", self.session.user.username)
            self.message = tr("recovery_removed")
            self.accept()


class RecoverDialog(QDialog):
    """At log-in: the user's question, its answer and the new password.

    On success ``result_session`` holds what ``SecureStore.recover`` returned; the new password
    is written by ``open_session`` once it holds the file's lock."""

    def __init__(self, store: SecureStore, username: str, parent=None):
        super().__init__(parent)
        self.store, self.username = store, username
        self.result_session: tuple | None = None
        self.attempts = 0
        self.setWindowTitle(tr("recover_title"))
        self.setMinimumWidth(scaled(520))
        user = store.user(username)
        lay = form_layout(self, self.windowTitle(), tr("recover_intro", name=user.display))
        question = _note(user.recovery.question, "text")
        font = question.font()
        font.setBold(True)
        question.setFont(font)
        lay.addWidget(question)
        self.answer = PasswordEdit(answer=True)
        self.pw1, self.pw2 = PasswordEdit(), PasswordEdit()
        lay.addLayout(field_grid([[(Field(tr("f_answer"), self.answer), 2)],
                                  [(Field(tr("f_new_password"), self.pw1), 1),
                                   (Field(tr("f_password2"), self.pw2), 1)]], 2))
        lay.addWidget(_note(tr("password_policy", n=secure.MIN_PASSWORD)))
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("btn_recover"))
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.answer.setFocus()

    def _ok(self) -> None:
        if self.pw1.text() != self.pw2.text():
            self.error.setText(tr("err_mismatch"))
            return
        if not self.answer.text().strip():  # nothing was tried: not a failed attempt
            self.error.setText(tr("err_no_answer"))
            self.answer.setFocus()
            return
        try:   # before the answer is tried, so a rejected password never costs an attempt
            secure.check_password(self.pw1.text(), self.username)
        except ValueError as e:
            self.error.setText(password_error(e))
            return
        try:
            self.result_session = self.store.recover(self.username, self.answer.text())
        except secure.LoginDelayedError as e:
            self.error.setText(delayed_text(e))
        except secure.LoginStateError as e:
            self.error.setText(tr("err_login_state", err=e))
        except AuthError:
            self.attempts += 1
            self.answer.clear()
            if self.attempts >= MAX_ATTEMPTS:
                QMessageBox.critical(self, self.windowTitle(), tr("err_too_many"))
                self.reject()
                return
            self.error.setText(tr("err_answer", left=MAX_ATTEMPTS - self.attempts))
        except FileFormatError:
            QMessageBox.critical(self, self.windowTitle(), tr("err_damaged"))
            self.reject()
        else:
            self.accept()
