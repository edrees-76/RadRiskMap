"""Imported layers (HotSpot contours, KML / GeoJSON): list, visibility, per-area statistics."""
from __future__ import annotations

import csv
import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialogButtonBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..geo.overlay import area_stats
from . import theme
from .i18n import fmt_pop, is_rtl, tr
from .widgets import ResizableDialog

COLS = ("ov_col_area", "ov_col_kind", "ov_col_pop", "ov_col_sites", "ov_col_facilities")


def _ltr(text: str) -> str:
    """Keep a Latin contour label such as "0.1 Sv" in order inside right-to-left text."""
    return text if re.search(r"[؀-ۿ]", text) else f"‎{text}‎"


def shape_rows(ov, facilities) -> list[tuple]:
    """(name, kind, people, sensitive sites text, facilities text, colour) per shape."""
    sep = "، " if is_rtl() else ", "
    rows = []
    for s in ov.shapes:
        name = _ltr(s.name) if s.name else "—"
        if s.is_area:
            st = area_stats(s, facilities)
            sites = sep.join(f"{tr('site_' + t)} {n}" for t, n in st.sites.items() if n) or "—"
            rows.append((name, tr(f"ov_kind_{s.kind}"), fmt_pop(st.population), sites,
                         sep.join(st.facilities) or "—", s.color))
        else:
            rows.append((name, tr(f"ov_kind_{s.kind}"), "—", "—", "—", s.color))
    return rows


class OverlayDialog(ResizableDialog):
    def __init__(self, window, parent=None):
        super().__init__(parent or window)
        self.window = window
        self.setWindowTitle(tr("act_overlays").replace("&", "").rstrip("."))
        self.resize(1050, 560)
        lay = QVBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel(tr("ov_layers")))
        self.list = QListWidget()
        self.list.itemChanged.connect(self._toggled)
        self.list.currentRowChanged.connect(self._show)
        lv.addWidget(self.list, 1)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel()
        self.info.setWordWrap(True)
        rv.addWidget(self.info)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        rv.addWidget(self.table, 1)
        note = QLabel(tr("ov_note"))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{theme.css('muted')};")
        rv.addWidget(note)
        split.addWidget(right)
        split.setSizes([260, 790])

        btns = QHBoxLayout()
        self.b_import = QPushButton(tr("btn_ov_import"))
        self.b_import.clicked.connect(self._import)
        self.b_zoom = QPushButton(tr("btn_ov_zoom"))
        self.b_zoom.clicked.connect(self._zoom)
        self.b_csv = QPushButton(tr("btn_ov_csv"))
        self.b_csv.clicked.connect(self._csv)
        self.b_delete = QPushButton(tr("btn_ov_delete"))
        self.b_delete.clicked.connect(self._delete)
        for b in (self.b_import, self.b_zoom, self.b_csv, self.b_delete):
            btns.addWidget(b)
        btns.addStretch()
        lay.addLayout(btns)
        self.b_import.setEnabled(window.can("import"))
        self.b_delete.setEnabled(window.can("edit"))
        self.b_csv.setEnabled(window.can("export"))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)
        self._rows: list[tuple] = []
        self._fill()

    @property
    def overlays(self):
        return self.window.overlays

    def _fill(self, select: int | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for ov in self.overlays:
            label = f"{ov.name}  ({tr('ov_src_' + ov.source)}, {len(ov.shapes)})"
            it = QListWidgetItem(label)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if ov.visible else Qt.Unchecked)
            it.setData(Qt.UserRole, ov.id)
            self.list.addItem(it)
        self.list.blockSignals(False)
        if self.overlays:
            ids = [o.id for o in self.overlays]
            self.list.setCurrentRow(ids.index(select) if select in ids else 0)
        else:
            self._show(-1)

    def _current(self):
        r = self.list.currentRow()
        return self.overlays[r] if 0 <= r < len(self.overlays) else None

    def _show(self, row: int) -> None:
        ov = self._current()
        self.table.setRowCount(0)
        self.b_zoom.setEnabled(ov is not None)
        self.b_delete.setEnabled(ov is not None and self.window.can("edit"))
        self.b_csv.setEnabled(ov is not None and self.window.can("export"))
        if ov is None:
            self.info.setText(tr("ov_empty"))
            return
        self.info.setText(tr("ov_info", name=ov.name, src=tr("ov_src_" + ov.source), n=len(ov.shapes)))
        facilities = [f for f, _ in self.window.items]
        self._rows = shape_rows(ov, facilities)
        self.table.setRowCount(len(self._rows))
        for r, row in enumerate(self._rows):
            for c, v in enumerate(row[:5]):
                it = QTableWidgetItem(str(v))
                if c == 0:
                    it.setForeground(QBrush((QColor(row[5]).lighter(140) if theme.is_dark() else QColor(row[5]).darker(150))))
                self.table.setItem(r, c, it)

    def _toggled(self, item: QListWidgetItem) -> None:
        ov = next(o for o in self.overlays if o.id == item.data(Qt.UserRole))
        ov.visible = item.checkState() == Qt.Checked
        self.window.db.save_overlay(ov)
        self.window.map.set_overlays(self.overlays)

    def _import(self) -> None:
        ov = self.window.import_overlay()
        if ov is not None:
            self._fill(ov.id)

    def _zoom(self) -> None:
        ov = self._current()
        if ov:
            self.window.map.fit_overlay(ov)
            self.window.tabs.setCurrentWidget(self.window.map)

    def _csv(self) -> None:
        ov = self._current()
        if not ov:
            return
        p, _ = QFileDialog.getSaveFileName(self, tr("btn_ov_csv"),
                                           str(self.window.db.path.with_name(f"{ov.name}_stats.csv")), "CSV (*.csv)")
        if not p:
            return
        with open(p, "w", newline="", encoding="utf-8-sig") as fh:
            from ..safe_cells import csv_row
            w = csv.writer(fh)
            w.writerow([tr(c) for c in COLS])
            for row in self._rows:
                w.writerow(csv_row(row[:5]))
        self.window.db.log("overlay_export", ov.name, Path(p).name)

    def _delete(self) -> None:
        ov = self._current()
        if ov and QMessageBox.question(self, self.windowTitle(), tr("ov_confirm_delete", name=ov.name)) \
                == QMessageBox.Yes:
            self.window.db.delete_overlay(ov.id, ov.name)
            self.window.overlays = [o for o in self.overlays if o.id != ov.id]
            self.window.map.set_overlays(self.window.overlays)
            self._fill()
