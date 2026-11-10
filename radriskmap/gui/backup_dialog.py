"""Backup settings, manual backup and restore (administrators)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import backup
from ..backup import FREQUENCIES, BackupPolicy
from ..secure import FileFormatError
from . import theme
from .i18n import tr
from .widgets import ResizableDialog

SETTING_KEY = "backup_policy"


def default_folder() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return str(Path(docs) / "RadRiskMap Backups")


def load_policy(db) -> BackupPolicy:
    pol = BackupPolicy.from_json(db.get_setting(SETTING_KEY))
    if not pol.folder:
        pol.folder = default_folder()
    return pol


def _fmt_size(n: int) -> str:
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MB"


class BackupDialog(ResizableDialog):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.restored = False
        self.policy = load_policy(session.db)
        self.setWindowTitle(tr("act_backup").replace("&", "").rstrip("."))
        self.resize(760, 520)
        lay = QVBoxLayout(self)

        form = QFormLayout()
        self.freq = QComboBox()
        for f in FREQUENCIES:
            self.freq.addItem(tr(f"freq_{f}"), f)
        self.freq.setCurrentIndex(FREQUENCIES.index(self.policy.frequency))
        row = QHBoxLayout()
        self.folder = QLineEdit(self.policy.folder)
        browse = QPushButton(tr("btn_browse"))
        browse.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        self.keep = QSpinBox()
        self.keep.setRange(1, 365)
        self.keep.setValue(self.policy.keep)
        form.addRow(tr("f_backup_freq"), self.freq)
        form.addRow(tr("f_backup_folder"), row)
        form.addRow(tr("f_backup_keep"), self.keep)
        lay.addLayout(form)
        hint = QLabel(tr("backup_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{theme.css('muted')};")
        lay.addWidget(hint)

        self.status = QLabel()
        lay.addWidget(self.status)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("col_time"), tr("col_file"), tr("col_size")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        for key, slot in (("btn_backup_now", self._backup_now), ("btn_restore", self._restore),
                          ("btn_open_folder", self._open_folder)):
            b = QPushButton(tr(key))
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch()
        lay.addLayout(btns)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Save).clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    # ------------------------------------------------------------------ helpers
    def _current(self) -> BackupPolicy:
        return BackupPolicy(self.freq.currentData(), self.folder.text().strip(), self.keep.value())

    def _fill(self) -> None:
        pol = self._current()
        files = backup.list_backups(Path(pol.folder), self.session.path.stem) if pol.folder else []
        self.table.setRowCount(len(files))
        for r, f in enumerate(files):
            vals = (f.time.strftime("%Y-%m-%d %H:%M:%S"), f.path.name, _fmt_size(f.size))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, str(f.path))
                self.table.setItem(r, c, it)
        last = files[0].time.strftime("%Y-%m-%d %H:%M") if files else tr("backup_never")
        self.status.setText(tr("backup_status", last=last, n=len(files)))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("f_backup_folder"), self.folder.text())
        if d:
            self.folder.setText(d)
            self._fill()

    def _save(self) -> None:
        pol = self._current()
        if not pol.folder:
            QMessageBox.warning(self, self.windowTitle(), tr("err_backup_folder"))
            return
        if Path(pol.folder).resolve() == self.session.path.parent.resolve():
            QMessageBox.warning(self, self.windowTitle(), tr("warn_backup_same_folder"))
        self.session.db.set_setting("backup_policy", pol.to_json())
        self.session.db.log("backup_settings", pol.frequency, f"{pol.folder} · keep {pol.keep}")
        self.policy = pol
        QMessageBox.information(self, self.windowTitle(), tr("backup_saved"))

    def _backup_now(self) -> None:
        pol = self._current()
        if not pol.folder:
            QMessageBox.warning(self, self.windowTitle(), tr("err_backup_folder"))
            return
        try:
            self.session.db.log("backup_manual", "", pol.folder)   # logged first: the copy includes it
            path = backup.make_backup(self.session.path, Path(pol.folder))
            backup.prune(Path(pol.folder), self.session.path.stem, pol.keep)
        except OSError as e:
            QMessageBox.critical(self, self.windowTitle(), tr("err_backup", err=e))
            return
        self._fill()
        QMessageBox.information(self, self.windowTitle(), tr("backup_done", path=path))

    def _restore(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            src = Path(self.table.item(rows[0].row(), 0).data(Qt.UserRole))
        else:
            p, _ = QFileDialog.getOpenFileName(self, tr("btn_restore"), self.folder.text(), "RadRiskMap (*.rrm)")
            if not p:
                return
            src = Path(p)
        if QMessageBox.warning(self, self.windowTitle(), tr("confirm_restore", name=src.name),
                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        folder = Path(self.folder.text().strip() or default_folder())
        db = self.session.db
        db.log("backup_restore", src.name)
        saver, db.on_change = db.on_change, None  # from here on nothing may overwrite the restored file
        try:
            safety = backup.restore(src, self.session.path, folder)
        except (OSError, FileFormatError) as e:
            db.on_change = saver
            QMessageBox.critical(self, self.windowTitle(), tr("err_restore", err=e))
            return
        self.restored = True
        QMessageBox.information(self, self.windowTitle(), tr("restore_done", safety=safety))
        self.accept()

    def _open_folder(self) -> None:
        folder = Path(self.folder.text().strip())
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
