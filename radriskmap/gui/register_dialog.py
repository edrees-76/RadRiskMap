"""Import an external source register (RAIS+ export or any Excel / CSV) with column mapping."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem)

from .. import register_import as ri
from ..core.nuclides import UNITS
from ..excel_io import COLUMNS
from . import theme
from .forms import FormScroll, entry_table, form_card, form_layout
from .i18n import language, tr
from .pages import muted_label, scaled
from .widgets import ResizableDialog

_LABELS = {k: (en, ar) for k, en, ar, _ in COLUMNS}


class RegisterImportDialog(ResizableDialog):
    def __init__(self, parent=None, start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("act_import_register").replace("&", "").rstrip("."))
        self.resize(scaled(900), scaled(690))
        self.table_data: ri.Table | None = None
        self.result = None
        self.path: Path | None = None
        lay = form_layout(self, self.windowTitle(), tr("reg_intro"))
        card, box = form_card()
        row = QHBoxLayout()
        self.file_label = QLabel(tr("reg_no_file"))
        self.file_label.setObjectName("CardTitle")
        pick = QPushButton(tr("btn_reg_pick"))
        pick.clicked.connect(lambda: self._pick(start_dir))
        row.addWidget(self.file_label, 1)
        row.addWidget(pick)
        box.addLayout(row)

        self.map_table = entry_table([tr("reg_col_field"), tr("reg_col_column"), tr("reg_col_sample")], stretch=2)
        self.map_table.setRowCount(len(ri.FIELDS))
        self.map_table.setSelectionMode(QTableWidget.NoSelection)
        header = self.map_table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        self.map_table.setColumnWidth(1, scaled(240))
        self.combos: dict[str, QComboBox] = {}
        for r, f in enumerate(ri.FIELDS):
            en, ar = _LABELS[f]
            label = ar if language() == "ar" else en
            if f in ri.REQUIRED:
                label += " *"
            self.map_table.setItem(r, 0, QTableWidgetItem(label))
            cb = QComboBox()
            cb.currentIndexChanged.connect(self._refresh)
            self.combos[f] = cb
            self.map_table.setCellWidget(r, 1, cb)
            self.map_table.setItem(r, 2, QTableWidgetItem(""))
        box.addWidget(self.map_table, 1)
        self.unit = QComboBox()
        self.unit.addItems(list(UNITS))
        self.unit.currentIndexChanged.connect(self._refresh)
        self.unit_note = muted_label()
        urow = QHBoxLayout()
        name = QLabel(tr("reg_default_unit"))
        name.setBuddy(self.unit)
        urow.addWidget(name)
        urow.addWidget(self.unit)
        urow.addWidget(self.unit_note, 1)
        box.addLayout(urow)
        self.use_city = QCheckBox(tr("reg_use_city"))
        self.use_city.setChecked(True)
        self.use_city.toggled.connect(self._refresh)
        box.addWidget(self.use_city)
        lay.addWidget(card, 1)
        self.preview = QLabel(tr("reg_no_file"))
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet(f"background:{theme.css('note_bg')};border:1px solid {theme.css('note_border')};"
                                   "border-radius:6px;padding:8px;")
        notes = FormScroll(self.preview)  # many remarks scroll here instead of squeezing the matching
        notes.setMaximumHeight(scaled(118))
        lay.addWidget(notes)

        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText(tr("btn_reg_import"))
        self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
        self.bb.accepted.connect(self._accept)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)

    # ------------------------------------------------------------------ file
    def _pick(self, start_dir: str) -> None:
        p, _ = QFileDialog.getOpenFileName(self, tr("btn_reg_pick"), start_dir,
                                           tr("reg_filter") + " (*.xlsx *.xlsm *.csv)")
        if p:
            self.load(Path(p))

    def load(self, path: Path) -> bool:
        try:
            t = ri.read_table(path)
        except Exception as e:  # not a readable spreadsheet
            QMessageBox.critical(self, self.windowTitle(), tr("xlsx_unreadable", err=e))
            return False
        if not t.headers:
            QMessageBox.warning(self, self.windowTitle(), tr("xlsx_err_empty"))
            return False
        self.path, self.table_data = path, t
        self.file_label.setText(tr("reg_file", name=path.name, rows=len(t.rows), row=t.header_row))
        m = ri.guess_mapping(t.headers)
        for f, cb in self.combos.items():
            cb.blockSignals(True)
            cb.clear()
            cb.addItem("—", None)
            for i, h in enumerate(t.headers):
                cb.addItem(h or f"#{i + 1}", i)
            idx = m.columns.get(f)
            cb.setCurrentIndex(0 if idx is None else idx + 1)
            cb.blockSignals(False)
        if m.unit_from_header:
            self.unit.setCurrentText(m.unit_from_header)
        self._unit_hint = m.unit_from_header
        self._refresh()
        return True

    # ------------------------------------------------------------------ mapping / preview
    def mapping(self) -> ri.Mapping:
        m = ri.Mapping({f: cb.currentData() for f, cb in self.combos.items()})
        act = m.columns.get("activity")
        if act is not None and self.table_data:
            hint = ri.guess_mapping([self.table_data.headers[act]])
            m.unit_from_header = None if hint.columns.get("activity") is None else hint.unit_from_header
        return m

    def _refresh(self, *_) -> None:
        t = self.table_data
        if t is None:
            return
        first = t.rows[0] if t.rows else []
        for r, f in enumerate(ri.FIELDS):
            i = self.combos[f].currentData()
            sample = "" if i is None or i >= len(first) or first[i] is None else str(first[i])
            self.map_table.item(r, 2).setText(sample)
        m = self.mapping()
        self.unit.setEnabled(m.unit_from_header is None)
        self.unit_note.setText(tr("reg_unit_from_header", unit=m.unit_from_header) if m.unit_from_header else "")
        missing = [f for f in ri.REQUIRED if m.columns.get(f) is None]
        ok = not missing
        if missing:
            names = [(_LABELS[f][1] if language() == "ar" else _LABELS[f][0]) for f in missing]
            self.preview.setText(tr("reg_missing", fields="، ".join(names) if language() == "ar" else ", ".join(names)))
            self.result = None
        else:
            self.result = ri.convert(t, m, self.unit.currentText(), self.use_city.isChecked())
            res = self.result
            self.preview.setText(tr("reg_preview", rows=res.rows, facs=len(res.facilities),
                                    srcs=res.n_sources, approx=res.approximate,
                                    errors=len({r for r, _ in res.errors}))
                                 + "\n" + "\n".join(res.review_lines()))
            ok = bool(res.facilities)
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ok)

    def _accept(self) -> None:
        if self.result is not None:
            self.accept()
