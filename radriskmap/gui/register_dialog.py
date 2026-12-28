"""Import an external source register (any Excel / CSV) with column mapping.  Files of RAIS+ have their
own import (rais_dialog.py)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem)

from .. import register_import as ri
from ..core.nuclides import UNITS
from ..excel_io import COLUMNS
from ..rais.reader import is_rais_file
from . import theme
from .forms import entry_table, form_card, form_layout
from .i18n import counted, isolated, language, tr
from .import_dialog import error_text
from .pages import muted_label, scaled
from .reasons import reason
from .widgets import ResizableDialog, allow

_LABELS = {k: (en, ar) for k, en, ar, _ in COLUMNS}
SHOWN_ERRORS = 3


class RegisterImportDialog(ResizableDialog):
    def __init__(self, parent=None, start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("act_import_register").replace("&", "").rstrip("."))
        self.resize(scaled(900), scaled(690))
        self.table_data: ri.Table | None = None
        self.result = None
        self.path: Path | None = None
        self.rais_path: Path | None = None  # the chosen file is one of RAIS+: for the import made for it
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
        self.own_unit = self.unit.currentText()  # for files that do not say theirs
        self.unit.currentTextChanged.connect(self._unit_chosen)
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
        lay.addWidget(self.preview)

        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText(tr("btn_reg_import"))
        allow(self.bb.button(QDialogButtonBox.Ok), tr("reg_no_file"))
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
        if is_rais_file(path):
            QMessageBox.information(self, self.windowTitle(), tr("reg_is_rais", name=isolated(path.name)))
            self.rais_path = path
            self.reject()
            return False
        try:
            t = ri.read_table(path)
        except Exception as e:  # not a readable spreadsheet
            QMessageBox.critical(self, self.windowTitle(), tr("xlsx_unreadable", err=reason(e)))
            return False
        if not t.headers:
            QMessageBox.warning(self, self.windowTitle(), tr("xlsx_err_empty"))
            return False
        self.path, self.table_data = path, t
        self.file_label.setText(tr("reg_file", name=isolated(path.name), rows=counted(len(t.rows), "row"), row=t.header_row))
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
        self._refresh()
        return True

    # ------------------------------------------------------------------ mapping / preview
    def mapping(self) -> ri.Mapping:
        m = ri.Mapping({f: cb.currentData() for f, cb in self.combos.items()})
        act = m.columns.get("activity")
        if act is not None and self.table_data:
            m.unit_from_header = ri.unit_in_header(self.table_data.headers[act])
        return m

    def _unit_chosen(self, unit: str) -> None:
        self.own_unit = unit
        self._refresh()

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
        with QSignalBlocker(self.unit):  # the unit of one file is not kept for the next
            self.unit.setCurrentText(m.unit_from_header or self.own_unit)
        self.unit.setEnabled(m.unit_from_header is None)
        self.unit_note.setText(tr("reg_unit_from_header", unit=m.unit_from_header) if m.unit_from_header else "")
        missing = [f for f in ri.REQUIRED if m.columns.get(f) is None]
        why_not: list[str] = []
        if missing:
            names = [(_LABELS[f][1] if language() == "ar" else _LABELS[f][0]) for f in missing]
            text = tr("reg_missing", fields="، ".join(names) if language() == "ar" else ", ".join(names))
            why_not = [text]
            self.result = None
        else:
            self.result = res = ri.convert(t, m, self.own_unit, self.use_city.isChecked())
            text = tr("reg_preview", rows=res.rows, facs=len(res.facilities), srcs=res.n_sources,
                      approx=res.approximate, errors=len({r for r, _ in res.errors}))
            act = t.headers[m.columns["activity"]]
            if ri.is_current(act) and m.columns.get("ref_date") is not None:
                name = _LABELS["ref_date"][language() == "ar"]
                text = "\n".join([text, tr("reg_current", column=isolated(act), date=name)])
            if not res.facilities:  # the next window, which lists the errors, cannot be opened
                why_not = [tr("reg_row_why", row=r, why=error_text(e)) for r, e in res.errors[:SHOWN_ERRORS]]
                text = "\n".join([text, *why_not])
                why_not = why_not or [tr("xlsx_nothing")]
        self.preview.setText(text)
        allow(self.bb.button(QDialogButtonBox.Ok), why_not[0] if why_not else "")

    def _accept(self) -> None:
        if self.result is not None:
            self.accept()
