"""Source history (moves, status / activity changes, field locations) and the inspection log."""
from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import QDate, QDateTime, QSignalBlocker, QTime
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QHBoxLayout,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..core.model import SECURITY_STATUS
from ..files import replacing
from .forms import Field, FormScroll, close_button, field_grid, form_card, form_layout, plain_number
from .i18n import counted, enum, ltr_dates, tr
from .pages import heading_label, muted_label, plain_table, scaled
from .reasons import reason
from .widgets import (DateField, DoubleSpinBox, ResizableDialog, align_text, allow, ask_unsaved, bulk_fill,
                      inputs_ok, may_save)


def _qdate(text: str) -> QDate:
    d = QDate.fromString(text or "", "yyyy-MM-dd")
    return d if d.isValid() else QDate.currentDate()


# ====================================================================== source history
class LocationDialog(ResizableDialog):
    """Field report: where a mobile source is being used now."""

    def __init__(self, fac, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("btn_add_location"))
        self.setMinimumWidth(scaled(480))
        lay = form_layout(self, self.windowTitle().rstrip("."))
        self.source = QComboBox()
        for i, s in enumerate(fac.sources):
            self.source.addItem(f"{s.nuclide} — {s.label or '—'}" + (f" ({tr('s_mobile')})" if s.mobile else ""), i)
        mobiles = [i for i, s in enumerate(fac.sources) if s.mobile]
        if mobiles:
            self.source.setCurrentIndex(mobiles[0])
        self.lat, self.lon = DoubleSpinBox(), DoubleSpinBox()
        for sb, v in ((self.lat, fac.lat), (self.lon, fac.lon)):
            sb.setDecimals(5)
            sb.setRange(0, 90 if sb is self.lat else 180)
            sb.setValue(v)
            plain_number(sb)
        self.note = QLineEdit()
        lay.addLayout(field_grid([[(Field(tr("s_nuclide"), self.source), 2)],
                                  [(Field(tr("f_lat"), self.lat), 1), (Field(tr("f_lon"), self.lon), 1)],
                                  [(Field(tr("f_notes"), self.note), 2)]], 2))
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self) -> None:
        if not inputs_ok(self):
            return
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
        self.resize(scaled(1100), scaled(560))
        lay = form_layout(self, self.windowTitle())
        card, box = form_card()
        top = QHBoxLayout()
        fac = self._facility()
        self.title = heading_label(fac.name if fac else "")
        top.addWidget(self.title, 1)
        self.all = QCheckBox(tr("hist_all"))
        self.all.setChecked(fac is None)
        self.all.toggled.connect(self._fill)
        top.addWidget(self.all)
        box.addLayout(top)
        self.table = plain_table([tr(c).rstrip(":") for c in self.COLS], stretch=8)
        box.addWidget(self.table, 1)
        lay.addWidget(card, 1)
        lay.addWidget(muted_label(tr("hist_note")))
        row = QHBoxLayout()
        self.b_loc = QPushButton(tr("btn_add_location"))
        self.b_loc.clicked.connect(self._add_location)
        allow(self.b_loc, window.why_not("edit") or (tr("zoom_none") if fac is None else
                                                     "" if fac.sources else tr("no_sources")))
        b_csv = QPushButton(tr("btn_ov_csv"))
        allow(b_csv, window.why_not("export"))
        b_csv.clicked.connect(self._export)
        row.addWidget(self.b_loc)
        row.addWidget(b_csv)
        row.addStretch()
        row.addWidget(close_button(self))
        for b in (self.b_loc, b_csv):
            b.setAutoDefault(False)
        lay.addLayout(row)
        self._fill()

    def _facility(self):
        return next((f for f, _ in self.window.items if f.id == self.facility_id), None)

    def _fill(self, *_) -> None:
        fid = None if self.all.isChecked() else self.facility_id
        self.rows = self.window.db.source_events(fid)
        with bulk_fill(self.table):
            self.table.setRowCount(len(self.rows))
            for r, e in enumerate(self.rows):
                old, new = e["old"], e["new"]
                if e["event"] == "status":
                    old, new = enum(old), enum(new)
                vals = (e["ts"].replace("T", " "), e["user"], tr("ev_" + e["event"]), e["nuclide"], e["serial"] or "—",
                        e["facility"], old, new, e["note"])
                for c, v in enumerate(vals):
                    self.table.setItem(r, c, QTableWidgetItem(ltr_dates(str(v))))

    def _add_location(self) -> None:
        fac = self._facility()
        dlg = LocationDialog(fac, self)
        while dlg.exec():
            if not may_save(self.window.session, self):
                continue  # the form comes back with what was typed
            src = fac.sources[dlg.source.currentData()]
            self.window.db.add_location(src, fac, dlg.lat.value(), dlg.lon.value(), dlg.note.text().strip())
            self.window.map.set_mobile_locations(self.window.db.last_locations())
            self._fill()
            return

    def _export(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("btn_ov_csv"),
                                           str(self.window.db.path.with_name("radriskmap_source_history.csv")),
                                           "CSV (*.csv)")
        if not p:
            return
        columns = ["ts", "user", "event", "nuclide", "serial", "facility", "old", "new", "lat", "lon", "note"]
        try:
            with replacing(p) as part, open(part, "w", newline="", encoding="utf-8-sig") as fh:
                from ..safe_cells import csv_row
                w = csv.writer(fh)
                w.writerow(columns)
                w.writerows(csv_row([row[c] for c in columns]) for row in self.rows)
        except OSError as e:  # the file is open in Excel, the disk is full ...
            QMessageBox.critical(self, self.windowTitle(), tr("export_failed", err=reason(e)))
            return
        self.window.db.log("history_export", Path(p).name, str(len(self.rows)))


# ====================================================================== inspections
class InspectionDialog(ResizableDialog):
    COLS = ("insp_date", "insp_inspector", "insp_security", "insp_findings", "insp_actions")

    def __init__(self, window, facility_id: int, select: int | None = None):
        from .actions_dialogs import ActionsEditor
        super().__init__(window)
        self.window = window
        self.fac = next(f for f, _ in window.items if f.id == facility_id)
        self.editing: int | None = None
        self.changed_facility = False
        self.setWindowTitle(tr("act_inspections").replace("&", "").rstrip(".") + " — " + self.fac.name)
        self.resize(scaled(1100), scaled(700))
        lay = form_layout(self, self.windowTitle())
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        lay.addWidget(FormScroll(body), 1)

        card, box = form_card()
        row = QHBoxLayout()
        self.list_title = heading_label("")
        self.b_new = QPushButton(tr("insp_new"))
        self.b_new.setAutoDefault(False)
        self.b_new.clicked.connect(self._new)
        row.addWidget(self.list_title)
        row.addStretch()
        row.addWidget(self.b_new)
        box.addLayout(row)
        self.table = plain_table([tr(c) for c in self.COLS], stretch=3)
        self.table.setMinimumHeight(scaled(116))
        self.table.itemSelectionChanged.connect(self._load_selected)
        box.addWidget(self.table)
        self.empty = muted_label(tr("insp_never"))
        box.addWidget(self.empty)
        column.addWidget(card, 2)

        self.form, box = form_card()
        box.setSpacing(9)
        self.form_title = heading_label(tr("insp_new"))
        box.addWidget(self.form_title)
        self.date = DateField(QDate.currentDate())
        self.date.setMaximumDateTime(QDateTime(QDate.currentDate(), QTime(23, 59)))
        self.date.dateChanged.connect(lambda d: setattr(self.editor, "default_due", d.addMonths(3)))
        self.inspector = QLineEdit(window.session.user.display)
        self.security = QComboBox()
        for v in SECURITY_STATUS:
            self.security.addItem(enum(v), v)
        self.security.setCurrentIndex(max(0, self.security.findData(self.fac.security)))
        self.findings = QPlainTextEdit()
        align_text(self.findings)
        self.findings.setTabChangesFocus(True)
        self.findings.setFixedHeight(scaled(52))
        self.apply_security = QCheckBox(tr("insp_apply_security"))
        self.apply_security.setChecked(True)
        box.addLayout(field_grid([[(Field(tr("insp_date"), self.date), 3),
                                   (Field(tr("insp_inspector"), self.inspector), 4),
                                   (Field(tr("insp_security"), self.security), 5)],
                                  [(Field(tr("insp_findings"), self.findings), 7),
                                   (Field("", self.apply_security), 5)]], 12))
        self.editor = ActionsEditor(window.can("edit"), window.can("verify"))
        box.addWidget(self.editor, 1)
        column.addWidget(self.form, 3)

        row = QHBoxLayout()
        self.b_save = QPushButton(tr("insp_save"))
        self.b_save.setObjectName("PrimaryCommand")
        self.b_save.clicked.connect(self._save)
        self.b_del = QPushButton(tr("insp_delete"))
        self.b_del.clicked.connect(self._delete)
        for b in (self.b_save, self.b_del):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.done_note = muted_label()  # what was just saved or deleted
        row.addWidget(self.done_note, 1)
        row.addWidget(close_button(self))
        lay.addLayout(row)
        if not window.can("edit"):  # to read only: nothing here looks like a field to fill in
            for w in (self.b_new, self.b_save, self.b_del, self.apply_security):
                w.hide()
            for w in (self.date, self.inspector, self.security, self.findings):
                w.setEnabled(False)
        self._fill()
        self._clear()
        if select is None and not window.can("edit") and self.rows:
            select = self.rows[0]["id"]
        if any(i["id"] == select for i in self.rows):
            self._load(select)

    def _fill(self) -> None:
        from .actions_dialogs import summary
        self.rows = self.window.db.inspections(self.fac.id)
        acts: dict[int, list] = {}
        for a in self.window.db.actions(facility_id=self.fac.id):
            acts.setdefault(a["inspection_id"], []).append(a)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for r, i in enumerate(self.rows):
            vals = (i["date"], i["inspector"], enum(i["security_found"]) if i["security_found"] else "—",
                    i["findings"].replace("\n", " "), summary(acts.get(i["id"], [])))
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))
        self.table.blockSignals(False)
        self.table.setVisible(bool(self.rows))
        self.empty.setHidden(bool(self.rows))
        self.form.setVisible(bool(self.rows) or self.window.can("edit"))
        self.list_title.setText(tr("insp_past") + (f" ({len(self.rows)})" if self.rows else ""))

    def _show_mode(self) -> None:
        """Say which inspection the form holds: a new one, or the one selected above."""
        allow(self.b_del, tr("insp_delete_none") if self.editing is None else "")
        self.form_title.setText(tr("insp_new") if self.editing is None else
                                ltr_dates(tr("insp_edit", d=self.date.date().toString("yyyy-MM-dd"))))

    def _new(self) -> None:
        if self._settled():
            self.done_note.clear()
            self._clear()

    def _clear(self) -> None:
        """An empty form for a new inspection by this user, at the facility as it is now."""
        self.editing = None
        self._select(None)
        self.date.setDate(QDate.currentDate())
        self.inspector.setText(self.window.session.user.display)
        self.security.setCurrentIndex(max(0, self.security.findData(self.fac.security)))
        self.findings.clear()
        self.editor.set_actions([])
        self._show_mode()
        self._start = self._state()

    def _state(self) -> tuple:
        return (self.date.text(), self.inspector.text(), self.security.currentData(),
                self.findings.toPlainText(), self.editor.state())

    def _settled(self) -> bool:
        """True when the form may hold something else: nothing was typed in it, or it was saved or
        given up.  False: the user goes back to it."""
        if self._state() == self._start or not self.window.can("edit"):
            return True
        choice = ask_unsaved(self, self.windowTitle(), tr("insp_unsaved"))
        return self._save() if choice == "save" else choice == "discard"

    def done(self, result: int) -> None:
        """Closing in any way (button, Esc, the X of the window) keeps typed text safe."""
        if self._settled():
            super().done(result)

    def _select(self, iid: int | None) -> None:
        """Mark the row of an inspection without loading it."""
        with QSignalBlocker(self.table):
            r = next((r for r, i in enumerate(self.rows) if i["id"] == iid), -1)
            self.table.clearSelection()
            self.table.setCurrentCell(r, 0 if r >= 0 else -1)

    def _load_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        wanted = self.rows[rows[0].row()]["id"] if rows else self.editing
        if wanted == self.editing:
            return
        if self._settled():
            self.done_note.clear()
            self._load(wanted)
        else:
            self._select(self.editing)

    def _load(self, iid: int) -> None:
        i = next(i for i in self.rows if i["id"] == iid)
        self.editing = iid
        self._select(iid)
        self.date.setDate(_qdate(i["date"]))
        self.inspector.setText(i["inspector"])
        self.security.setCurrentIndex(max(0, self.security.findData(i["security_found"])))
        self.findings.setPlainText(i["findings"])
        self.editor.set_actions(self.window.db.actions(inspection_id=i["id"]))
        self._show_mode()
        self._start = self._state()

    def _save(self) -> bool:
        if not inputs_ok(self):
            return False
        if why := self.editor.problem():
            QMessageBox.warning(self, self.windowTitle(), why)
            return False
        if not may_save(self.window.session, self):
            return False
        rec = {"id": self.editing, "facility_id": self.fac.id, "facility": self.fac.name,
               "date": self.date.date().toString("yyyy-MM-dd"), "inspector": self.inspector.text().strip(),
               "security_found": self.security.currentData(), "findings": self.findings.toPlainText().strip()}
        self.window.db.save_inspection(rec, self.editor.actions())
        latest = max((r["date"] for r in self.window.db.inspections(self.fac.id)), default="")
        if self.apply_security.isChecked() and rec["date"] >= latest and self.fac.security != rec["security_found"]:
            self.fac.security = rec["security_found"]
            self.window.db.save(self.fac)
            self.changed_facility = True
        self._fill()
        self._clear()
        if not self.window.session.store.dirty:  # else the user was told that it is not in the file
            self.done_note.setText(ltr_dates(tr("insp_saved", d=rec["date"])))
        return True

    def _delete(self) -> None:
        if self.editing is None:
            return
        i = next(i for i in self.rows if i["id"] == self.editing)
        actions = self.window.db.actions(inspection_id=self.editing)
        if any(a["status"] == "verified" for a in actions) and not self.window.can("verify"):
            QMessageBox.information(self, self.windowTitle(), tr("insp_delete_denied"))
            return
        ask = tr("insp_confirm_delete", d=i["date"])
        if actions:
            ask += "\n" + tr("insp_confirm_actions", n=counted(len(actions), "action"))
        if QMessageBox.question(self, self.windowTitle(), ltr_dates(ask), QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes and may_save(self.window.session, self):
            self.window.db.delete_inspection(self.editing, self.fac.name)
            self._fill()
            self._clear()
            self.done_note.setText(ltr_dates(tr("insp_deleted", d=i["date"])))
