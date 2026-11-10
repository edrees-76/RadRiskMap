"""Source history (moves, status / activity changes, field locations) and the inspection log."""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from ..core.model import SECURITY_STATUS
from . import theme
from .i18n import enum, tr
from .widgets import ResizableDialog


def _table(cols) -> QTableWidget:
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels([tr(c).rstrip(":") for c in cols])
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.verticalHeader().hide()
    return t


def _qdate(text: str) -> QDate:
    d = QDate.fromString(text or "", "yyyy-MM-dd")
    return d if d.isValid() else QDate.currentDate()


# ====================================================================== source history
class LocationDialog(ResizableDialog):
    """Field report: where a mobile source is being used now."""

    def __init__(self, fac, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("btn_add_location"))
        form = QFormLayout(self)
        self.source = QComboBox()
        for i, s in enumerate(fac.sources):
            self.source.addItem(f"{s.nuclide} — {s.serial or '—'}" + (f" ({tr('s_mobile')})" if s.mobile else ""), i)
        mobiles = [i for i, s in enumerate(fac.sources) if s.mobile]
        if mobiles:
            self.source.setCurrentIndex(mobiles[0])
        self.lat, self.lon = QDoubleSpinBox(), QDoubleSpinBox()
        for sb, v in ((self.lat, fac.lat), (self.lon, fac.lon)):
            sb.setDecimals(5)
            sb.setRange(0, 90 if sb is self.lat else 180)
            sb.setValue(v)
            sb.setLayoutDirection(Qt.LeftToRight)
        self.note = QLineEdit()
        form.addRow(tr("s_nuclide"), self.source)
        form.addRow(tr("f_lat"), self.lat)
        form.addRow(tr("f_lon"), self.lon)
        form.addRow(tr("f_notes"), self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self) -> None:
        if not (19 <= self.lat.value() <= 34 and 9 <= self.lon.value() <= 26):
            QMessageBox.warning(self, self.windowTitle(), tr("err_coords"))
            return
        self.accept()


class HistoryDialog(ResizableDialog):
    COLS = ("col_time", "f_username", "hist_col_event", "s_nuclide", "s_serial", "col_name", "hist_col_from",
            "hist_col_to", "f_notes")

    def __init__(self, window, facility_id: int | None):
        super().__init__(window)
        self.window = window
        self.facility_id = facility_id
        self.setWindowTitle(tr("act_history").replace("&", "").rstrip("."))
        self.resize(1100, 560)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        fac = self._facility()
        self.title = QLabel(f"<b>{fac.name}</b>" if fac else "")
        top.addWidget(self.title, 1)
        self.all = QCheckBox(tr("hist_all"))
        self.all.setChecked(fac is None)
        self.all.toggled.connect(self._fill)
        top.addWidget(self.all)
        lay.addLayout(top)
        self.table = _table(self.COLS)
        lay.addWidget(self.table, 1)
        note = QLabel(tr("hist_note"))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{theme.css('muted')};")
        lay.addWidget(note)
        row = QHBoxLayout()
        self.b_loc = QPushButton(tr("btn_add_location"))
        self.b_loc.clicked.connect(self._add_location)
        self.b_loc.setEnabled(fac is not None and bool(fac.sources) and window.can("edit"))
        b_csv = QPushButton(tr("btn_ov_csv"))
        b_csv.setEnabled(window.can("export"))
        b_csv.clicked.connect(self._export)
        row.addWidget(self.b_loc)
        row.addWidget(b_csv)
        row.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        row.addWidget(bb)
        lay.addLayout(row)
        self._fill()

    def _facility(self):
        return next((f for f, _ in self.window.items if f.id == self.facility_id), None)

    def _fill(self, *_) -> None:
        fid = None if self.all.isChecked() else self.facility_id
        self.rows = self.window.db.source_events(fid)
        self.table.setRowCount(len(self.rows))
        for r, e in enumerate(self.rows):
            old, new = e["old"], e["new"]
            if e["event"] == "status":
                old, new = enum(old), enum(new)
            vals = (e["ts"].replace("T", " "), e["user"], tr("ev_" + e["event"]), e["nuclide"], e["serial"] or "—",
                    e["facility"], old, new, e["note"])
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))

    def _add_location(self) -> None:
        fac = self._facility()
        dlg = LocationDialog(fac, self)
        if dlg.exec():
            src = fac.sources[dlg.source.currentData()]
            self.window.db.add_location(src, fac, dlg.lat.value(), dlg.lon.value(), dlg.note.text().strip())
            self.window.map.set_mobile_locations(self.window.db.last_locations())
            self._fill()

    def _export(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("btn_ov_csv"),
                                           str(self.window.db.path.with_name("radriskmap_source_history.csv")),
                                           "CSV (*.csv)")
        if not p:
            return
        with open(p, "w", newline="", encoding="utf-8-sig") as fh:
            from ..safe_cells import csv_row
            w = csv.writer(fh)
            w.writerow(["ts", "user", "event", "nuclide", "serial", "facility", "old", "new", "lat", "lon", "note"])
            for e in self.rows:
                w.writerow(csv_row([e["ts"], e["user"], e["event"], e["nuclide"], e["serial"], e["facility"],
                                    e["old"], e["new"], e["lat"], e["lon"], e["note"]]))
        self.window.db.log("history_export", Path(p).name, str(len(self.rows)))


# ====================================================================== inspections
class InspectionDialog(ResizableDialog):
    COLS = ("insp_date", "insp_inspector", "insp_security", "insp_findings", "insp_actions", "insp_due",
            "insp_status")

    def __init__(self, window, facility_id: int):
        super().__init__(window)
        self.window = window
        self.fac = next(f for f, _ in window.items if f.id == facility_id)
        self.editing: int | None = None
        self.changed_facility = False
        self.setWindowTitle(tr("act_inspections").replace("&", "").rstrip(".") + " — " + self.fac.name)
        self.resize(1050, 680)
        lay = QVBoxLayout(self)
        self.table = _table(self.COLS)
        self.table.itemSelectionChanged.connect(self._load_selected)
        lay.addWidget(self.table, 1)

        form = QFormLayout()
        self.date = QDateEdit(QDate.currentDate())
        self.due = QDateEdit(QDate.currentDate().addMonths(3))
        for d in (self.date, self.due):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        self.inspector = QLineEdit(window.session.user.display)
        self.security = QComboBox()
        for v in SECURITY_STATUS:
            self.security.addItem(enum(v), v)
        self.security.setCurrentIndex(max(0, self.security.findData(self.fac.security)))
        self.findings = QPlainTextEdit()
        self.actions = QPlainTextEdit()
        for t in (self.findings, self.actions):
            t.setMaximumHeight(70)
        self.closed = QCheckBox(tr("insp_closed"))
        self.apply_security = QCheckBox(tr("insp_apply_security"))
        self.apply_security.setChecked(True)
        form.addRow(tr("insp_date"), self.date)
        form.addRow(tr("insp_inspector"), self.inspector)
        form.addRow(tr("insp_security"), self.security)
        form.addRow(tr("insp_findings"), self.findings)
        form.addRow(tr("insp_actions"), self.actions)
        form.addRow(tr("insp_due"), self.due)
        form.addRow(self.closed)
        form.addRow(self.apply_security)
        lay.addLayout(form)

        row = QHBoxLayout()
        self.b_new = QPushButton(tr("insp_new"))
        self.b_new.clicked.connect(self._clear)
        self.b_save = QPushButton(tr("insp_save"))
        self.b_save.clicked.connect(self._save)
        self.b_del = QPushButton(tr("insp_delete"))
        self.b_del.clicked.connect(self._delete)
        for b in (self.b_new, self.b_save, self.b_del):
            b.setEnabled(window.can("edit"))
            row.addWidget(b)
        row.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        row.addWidget(bb)
        lay.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        self.rows = self.window.db.inspections(self.fac.id)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        today = date.today().isoformat()
        for r, i in enumerate(self.rows):
            status = tr("insp_done") if i["closed"] else (tr("insp_overdue") if i["due"] and i["due"] < today
                                                           else tr("insp_open"))
            vals = (i["date"], i["inspector"], enum(i["security_found"]) if i["security_found"] else "—",
                    i["findings"].replace("\n", " "), i["actions"].replace("\n", " "), i["due"] or "—", status)
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))
        self.table.blockSignals(False)

    def _clear(self) -> None:
        self.editing = None
        self.table.clearSelection()
        self.date.setDate(QDate.currentDate())
        self.due.setDate(QDate.currentDate().addMonths(3))
        self.findings.clear()
        self.actions.clear()
        self.closed.setChecked(False)

    def _load_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        i = self.rows[rows[0].row()]
        self.editing = i["id"]
        self.date.setDate(_qdate(i["date"]))
        self.inspector.setText(i["inspector"])
        self.security.setCurrentIndex(max(0, self.security.findData(i["security_found"])))
        self.findings.setPlainText(i["findings"])
        self.actions.setPlainText(i["actions"])
        self.due.setDate(_qdate(i["due"]))
        self.closed.setChecked(bool(i["closed"]))

    def _save(self) -> None:
        rec = {"id": self.editing, "facility_id": self.fac.id, "facility": self.fac.name,
               "date": self.date.date().toString("yyyy-MM-dd"), "inspector": self.inspector.text().strip(),
               "security_found": self.security.currentData(), "findings": self.findings.toPlainText().strip(),
               "actions": self.actions.toPlainText().strip(),
               "due": self.due.date().toString("yyyy-MM-dd") if self.actions.toPlainText().strip() else "",
               "closed": self.closed.isChecked()}
        self.window.db.save_inspection(rec)
        latest = max((r["date"] for r in self.window.db.inspections(self.fac.id)), default="")
        if self.apply_security.isChecked() and rec["date"] >= latest and self.fac.security != rec["security_found"]:
            self.fac.security = rec["security_found"]
            self.window.db.save(self.fac)
            self.changed_facility = True
        self._fill()
        self._clear()

    def _delete(self) -> None:
        if self.editing is None:
            return
        if QMessageBox.question(self, self.windowTitle(), tr("insp_confirm_delete")) == QMessageBox.Yes:
            self.window.db.delete_inspection(self.editing, self.fac.name)
            self._fill()
            self._clear()
