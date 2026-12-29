"""Where the database is kept: chosen when it is made, shown and changed in Administration > Settings."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..relocate import check_writable, move_database
from ..secure import ConcurrentModificationError
from .backup_dialog import load_policy
from .forms import Field, form_card
from .i18n import shown_path, tr
from .pages import heading_label, muted_label
from .reasons import reason
from .widgets import may_save


def choose_folder(parent: QWidget, start: Path) -> Path | None:
    """A folder in which a file can be written; says so when it is not one."""
    d = QFileDialog.getExistingDirectory(parent, tr("place_choose"), str(start))
    if not d:
        return None
    try:
        check_writable(Path(d))
    except OSError as e:
        e.filename, e.filename2 = d, None  # not the name of the trial file
        QMessageBox.warning(parent, tr("place_title"), tr("err_place_folder", err=reason(e)))
        return None
    return Path(d)


class PlaceRow(QWidget):
    """The path of the database and a button to choose another folder for it."""

    def __init__(self, path: Path, label: str = ""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)  # no empty room under it
        self.edit = QLineEdit()
        self.edit.setReadOnly(True)
        self.edit.setLayoutDirection(Qt.LeftToRight)
        self.change = QPushButton(tr("btn_place_change"))
        self.change.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.edit, 1)
        row.addWidget(self.change)
        lay.addWidget(Field(label or tr("place_title"), row))
        self.edit.setAccessibleName(label or tr("place_title"))
        self.set_path(path)

    def set_path(self, path: Path) -> None:
        self.path = Path(path)
        self.edit.setText(str(self.path))
        self.edit.setToolTip(str(self.path))
        self.edit.setCursorPosition(0)


def existing_ancestor(folder: Path) -> Path:
    """``folder``, or the nearest one above it that is there (a new user has no folder of the program yet)."""
    for d in (folder, *folder.parents):
        if d.is_dir():
            return d
    return Path.home()


class PlacePage(QWidget):
    """Administration > Settings > Database: it acts at once, not with the Save button of the window."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        card, box = form_card()
        box.addWidget(heading_label(tr("place_title")))
        self.row = PlaceRow(window.session.path, tr("place_now"))
        self.row.change.clicked.connect(self._move)
        box.addWidget(self.row)
        self.folder = QPushButton(tr("btn_open_folder"))
        self.folder.setAutoDefault(False)
        self.folder.clicked.connect(self._open_folder)
        line = QHBoxLayout()
        line.addWidget(self.folder)
        line.addStretch()
        box.addLayout(line)
        box.addWidget(muted_label(tr("place_hint")))
        lay.addWidget(card)
        lay.addStretch()

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.window_.session.path.parent)))

    def _move(self) -> None:
        w, title = self.window_, tr("place_title")
        s = w.session
        if not may_save(s, self):
            return
        folder = choose_folder(self, s.path.parent)
        if folder is None or folder.resolve() == s.path.parent.resolve():
            return
        target = folder / s.path.name
        if target.exists():
            QMessageBox.warning(self, title, tr("err_target_exists", path=shown_path(target)))
            return
        box = QMessageBox(QMessageBox.Question, title,
                          tr("place_confirm", old=shown_path(s.path), new=shown_path(target)), parent=self)
        yes = box.addButton(tr("btn_place_move"), QMessageBox.AcceptRole)
        no = box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        if box.clickedButton() is not yes or not may_save(s, self):  # the question may stay open for long
            return
        kept = self._moved(target)
        if kept is None:
            return
        self.row.set_path(target)
        QMessageBox.information(self, title, tr("place_done", new=shown_path(target), old=shown_path(kept)))
        backups = load_policy(s.db).folder
        if backups and Path(backups).resolve() == folder.resolve():
            QMessageBox.warning(self, title, tr("warn_backup_same_folder"))

    def _moved(self, target: Path) -> Path | None:
        """Move the file; the old one under its new name, or None after a message."""
        w, title = self.window_, tr("place_title")
        s = w.session
        s.db.log("db_move", str(target.parent))  # goes with the file
        if s.store.dirty or s.read_only:  # that was not saved, and the user has been told
            return None
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        failed = None
        try:
            kept, s.lock = move_database(s.store, s.lock, target)
        except (OSError, ConcurrentModificationError) as e:
            failed = e
        finally:
            QGuiApplication.restoreOverrideCursor()
        if failed is None:
            s.db.path = target
            w.show_place()
            return kept
        if isinstance(failed, ConcurrentModificationError):
            w._go_read_only(tr("err_lock_lost"))
        else:
            s.db.log("db_move_failed", str(target.parent))
            QMessageBox.critical(self, title, tr("err_place_move", err=reason(failed)))
        return None


def find_lost(path: Path, fresh: Path) -> Path | None:
    """The database is not where it was the last time.  Making a new, empty one there without a word would
    give two registers: ask.  Returns the file to open or to make, or None to leave the program."""
    while not path.exists():
        box = QMessageBox(QMessageBox.Warning, tr("login_title"), tr("db_not_there", path=shown_path(path)))
        again = box.addButton(tr("btn_try_again"), QMessageBox.AcceptRole)
        other = box.addButton(tr("btn_other_db"), QMessageBox.ActionRole)
        new = box.addButton(tr("act_new_db").replace("&", ""), QMessageBox.ActionRole)
        leave = box.addButton(tr("act_exit").replace("&", ""), QMessageBox.RejectRole)
        box.setDefaultButton(again)
        box.setEscapeButton(leave)
        box.exec()
        if box.clickedButton() is new:
            return path if fresh.exists() else fresh
        if box.clickedButton() is other:
            p, _ = QFileDialog.getOpenFileName(None, tr("act_open_db").replace("&", ""),
                                               str(existing_ancestor(path.parent)), "RadRiskMap (*.rrm)")
            if p:
                return Path(p)
        elif box.clickedButton() is not again:
            return None
    return path
