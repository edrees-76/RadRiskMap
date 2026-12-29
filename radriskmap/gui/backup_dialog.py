"""Backup settings, manual backup and restore (administrators)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialogButtonBox, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableWidgetItem)

from .. import backup
from ..backup import FREQUENCIES, BackupPolicy
from ..secure import FileFormatError, SecureStore
from .forms import Field, field_grid, form_card, form_layout
from .i18n import isolated, ltr_dates, shown_path, tr
from .pages import muted_label, plain_table, scaled
from .reasons import reason
from .widgets import ResizableDialog, SpinBox, inputs_ok, may_save

SETTING_KEY = "backup_policy"


def default_folder() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return str(Path(docs) / "RadRiskMap Backups")


def load_policy(db) -> BackupPolicy:
    pol = BackupPolicy.from_json(db.get_setting(SETTING_KEY))
    if not pol.folder:
        pol.folder = default_folder()
    return pol


def copy_and_log(session, policy: BackupPolicy, action: str, target: str = "") -> Path:
    """One copy and its entry in the audit log, for this window and for the automatic copies.

    The entry is written first, so the copy holds it too.  A folder that cannot be reached leaves no
    entry, and a copy that fails after it is followed by an entry that says so."""
    folder = Path(policy.folder)
    folder.mkdir(parents=True, exist_ok=True)
    session.db.log(action, target, policy.folder)
    try:
        path = backup.make_backup(session.path, folder)
    except OSError:
        session.db.log("backup_failed", "", policy.folder)
        raise
    backup.prune(folder, session.path.stem, policy.keep)
    return path


def _fmt_size(n: int) -> str:
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MB"


class BackupDialog(ResizableDialog):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.restored = False
        self.policy = load_policy(session.db)
        self.setWindowTitle(tr("act_backup").replace("&", "").rstrip("."))
        self.resize(scaled(860), scaled(620))
        lay = form_layout(self, self.windowTitle())
        card, box = form_card()
        self.freq = QComboBox()
        for f in FREQUENCIES:
            self.freq.addItem(tr(f"freq_{f}"), f)
        self.freq.setCurrentIndex(FREQUENCIES.index(self.policy.frequency))
        row = QHBoxLayout()
        self.folder = QLineEdit(self.policy.folder)
        browse = QPushButton(tr("btn_browse"))
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        self.keep = SpinBox()
        self.keep.setRange(1, 365)
        self.keep.setValue(self.policy.keep)
        folder = Field(tr("f_backup_folder"), row)
        folder.label.setBuddy(self.folder)
        box.addLayout(field_grid([[(Field(tr("f_backup_freq"), self.freq), 1),
                                   (Field(tr("f_backup_keep"), self.keep), 1)], [(folder, 2)]], 2))
        box.addWidget(muted_label(tr("backup_hint")))
        lay.addWidget(card)

        card, box = form_card()
        self.status = QLabel()
        box.addWidget(self.status)
        self.table = plain_table([tr("col_time"), tr("col_file"), tr("col_size")], stretch=1)
        box.addWidget(self.table, 1)
        btns = QHBoxLayout()
        for key, slot in (("btn_backup_now", self._backup_now), ("btn_restore", self._restore),
                          ("btn_open_folder", self._open_folder)):
            b = QPushButton(tr(key))
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch()
        box.addLayout(btns)
        lay.addWidget(card, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Save).clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    # ------------------------------------------------------------------ helpers
    def _current(self) -> BackupPolicy:
        return BackupPolicy(self.freq.currentData(), self.folder.text().strip(), self.keep.value())

    def _folder(self) -> Path | None:
        """The folder in the box; None, with a message, when it is not a full path."""
        folder = Path(self.folder.text().strip())
        if folder.is_absolute():
            return folder
        QMessageBox.warning(self, self.windowTitle(), tr("err_backup_folder"))
        return None

    def _fill(self) -> None:
        folder = Path(self.folder.text().strip())
        try:
            files = backup.list_backups(folder, self.session.path.stem) if folder.is_absolute() else []
            away = bool(folder.anchor) and not Path(folder.anchor).exists()
        except OSError:
            files, away = [], True
        self.table.setRowCount(len(files))
        for r, f in enumerate(files):
            vals = (f.time.strftime("%Y-%m-%d %H:%M:%S"), f.path.name, _fmt_size(f.size))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(ltr_dates(v))
                it.setData(Qt.UserRole, str(f.path))
                self.table.setItem(r, c, it)
        last = files[0].time.strftime("%Y-%m-%d %H:%M") if files else tr("backup_never")
        self.status.setText(tr("backup_away") if away else ltr_dates(tr("backup_status", last=last, n=len(files))))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("f_backup_folder"), self.folder.text())
        if d:
            self.folder.setText(d)
            self._fill()

    def _save(self) -> None:
        if not inputs_ok(self):
            return
        folder = self._folder()
        if folder is None or not may_save(self.session, self):
            return
        pol = self._current()
        if folder.resolve() == self.session.path.parent.resolve():
            QMessageBox.warning(self, self.windowTitle(), tr("warn_backup_same_folder"))
        self.session.db.set_setting("backup_policy", pol.to_json())
        self.session.db.log("backup_settings", pol.frequency, f"{pol.folder} · keep {pol.keep}")
        self.policy = pol
        self._fill()
        QMessageBox.information(self, self.windowTitle(), tr("backup_saved"))

    def _backup_now(self) -> None:
        if not inputs_ok(self) or self._folder() is None or not may_save(self.session, self):
            return
        try:
            path = copy_and_log(self.session, self._current(), "backup_manual")
        except OSError as e:
            QMessageBox.critical(self, self.windowTitle(), tr("err_backup", err=reason(e)))
            return
        self._fill()
        QMessageBox.information(self, self.windowTitle(), tr("backup_done", path=shown_path(path)))

    def _restore(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            src = Path(self.table.item(rows[0].row(), 0).data(Qt.UserRole))
        else:
            p, _ = QFileDialog.getOpenFileName(self, tr("btn_restore"), self.folder.text(), "RadRiskMap (*.rrm)")
            if not p:
                return
            src = Path(p)
        if QMessageBox.warning(self, self.windowTitle(), tr("confirm_restore", name=isolated(src.name)),
                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if not may_save(self.session, self):  # it would replace the file of whoever edits it now
            return
        folder = Path(self.folder.text().strip() or default_folder())
        db, saver, logged = self.session.db, self.session.db.on_change, False
        try:
            SecureStore.read(src)  # what cannot be restored is refused before it is written in the log
            folder.mkdir(parents=True, exist_ok=True)
            db.log("backup_restore", src.name)
            logged = True
            db.on_change = None  # from here on nothing may overwrite the restored file
            safety = backup.restore(src, self.session.path, folder)
        except (OSError, FileFormatError) as e:
            db.on_change = saver
            if logged:
                db.log("backup_failed", src.name)
            QMessageBox.critical(self, self.windowTitle(), tr("err_restore", err=reason(e)))
            return
        self.restored = True
        QMessageBox.information(self, self.windowTitle(), tr("restore_done", safety=shown_path(safety)))
        self.accept()

    def _open_folder(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.critical(self, self.windowTitle(), tr("err_open_folder", err=reason(e)))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
