"""What-if analysis: one facility's risk under changed conditions, and the ranking of the two
standard improvements (adequate security, disused sources removed) over all facilities."""
from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from ..core.model import SECURITY_STATUS, is_ranked, SETTINGS, THREAT_LEVELS
from ..core.risk import improvements, source_ad, what_if
from ..files import replacing
from . import risk_gauge, theme
from .forms import Field, close_button, field_grid, form_card, form_layout
from .i18n import enum, fmt_ad, level, tr
from .pages import heading_label, muted_label, plain_table, scaled, strong
from .reasons import reason
from .widgets import ResizableDialog, allow


def _combo(values, current) -> QComboBox:
    cb = QComboBox()
    for v in values:
        cb.addItem(enum(v), v)
    cb.setCurrentIndex(max(0, cb.findData(current)))
    return cb


def _level_item(lv: str) -> QTableWidgetItem:
    it = QTableWidgetItem(level(lv))
    risk_gauge.set_level(it, lv)
    return it


class WhatIfDialog(ResizableDialog):
    def __init__(self, window, facility_id: int | None = None):
        super().__init__(window)
        self.window = window
        self.cfg = window.cfg
        self.setWindowTitle(tr("act_whatif").replace("&", "").rstrip("."))
        self.resize(scaled(1060), scaled(680))
        lay = form_layout(self, self.windowTitle())
        tabs = QTabWidget()
        tabs.setObjectName("FormTabs")
        lay.addWidget(tabs, 1)
        tabs.addTab(self._scenario_tab(facility_id), tr("wi_tab_scenario"))
        tabs.addTab(self._ranking_tab(), tr("wi_tab_ranking"))
        row = QHBoxLayout()
        row.addWidget(muted_label(tr("wi_note")), 1)
        row.addWidget(close_button(self))
        lay.addLayout(row)

    # ------------------------------------------------------------------ one facility
    def _scenario_tab(self, facility_id) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(12)
        card, left = form_card()
        self.fac_combo = QComboBox()
        for f, _ in self.window.items:
            if is_ranked(f):
                self.fac_combo.addItem(f.name, f.id)
        if facility_id is not None:
            self.fac_combo.setCurrentIndex(max(0, self.fac_combo.findData(facility_id)))
        left.addWidget(Field(tr("col_name"), self.fac_combo))
        left.addWidget(heading_label(tr("wi_changes")))
        self.security = _combo(SECURITY_STATUS, "partial")
        self.threat = _combo(THREAT_LEVELS, "low")
        self.setting = _combo(SETTINGS, "urban")
        self.incidents = QCheckBox(tr("f_incidents"))
        left.addLayout(field_grid([[(Field(tr("f_security"), self.security), 1), (Field(tr("f_threat"), self.threat), 1),
                                    (Field(tr("f_setting"), self.setting), 1)]], 3))
        left.addWidget(self.incidents)
        left.addWidget(heading_label(tr("wi_remove_sources")))
        self.sources = QListWidget()
        left.addWidget(self.sources, 1)
        reset = QPushButton(tr("wi_reset"))
        reset.setAutoDefault(False)
        reset.clicked.connect(self._load_facility)
        row = QHBoxLayout()
        row.addWidget(reset)
        row.addStretch()
        left.addLayout(row)
        lay.addWidget(card, 1)

        self.result = plain_table(["", tr("wi_now"), tr("wi_after")], stretch=0)
        self.result.setRowCount(6)
        self.result.setSelectionMode(QAbstractItemView.NoSelection)
        self.result.setFocusPolicy(Qt.NoFocus)
        header = self.result.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setDefaultAlignment(Qt.AlignCenter)
        self.result.setMinimumHeight(scaled(6 * 40 + 38))
        for r, key in enumerate(("col_ad", "col_cat", "col_c", "col_l", "wi_score", "col_level")):
            self.result.setItem(r, 0, QTableWidgetItem(tr(key)))
        card, right = form_card()
        right.addWidget(self.result)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        f = self.summary.font()
        f.setPointSize(f.pointSize() + 1)
        self.summary.setFont(f)
        right.addWidget(self.summary)
        right.addStretch()
        lay.addWidget(card, 1)

        self.fac_combo.currentIndexChanged.connect(self._load_facility)
        for cb in (self.security, self.threat, self.setting):
            cb.currentIndexChanged.connect(self._update)
        self.incidents.toggled.connect(self._update)
        self.sources.itemChanged.connect(self._update)
        self._load_facility()
        return w

    def _facility(self):
        fid = self.fac_combo.currentData()
        return next(((f, r) for f, r in self.window.items if f.id == fid), (None, None))

    def _load_facility(self, *_) -> None:
        f, _ = self._facility()
        if f is None:
            return
        for cb, v in ((self.security, f.security), (self.threat, f.threat), (self.setting, f.setting)):
            cb.blockSignals(True)
            cb.setCurrentIndex(max(0, cb.findData(v)))
            cb.blockSignals(False)
        self.incidents.blockSignals(True)
        self.incidents.setChecked(f.incidents)
        self.incidents.blockSignals(False)
        self.sources.blockSignals(True)
        self.sources.clear()
        for s in f.sources:
            it = QListWidgetItem(f"{s.nuclide} — {s.activity:g} {s.unit} — A/D {fmt_ad(source_ad(s))} — {enum(s.status)}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.sources.addItem(it)
        self.sources.blockSignals(False)
        self._update()

    def _update(self, *_) -> None:
        f, now = self._facility()
        if f is None:
            return
        remove = tuple(i for i in range(self.sources.count()) if self.sources.item(i).checkState() == Qt.Checked)
        after = what_if(f, self.cfg, security=self.security.currentData(), threat=self.threat.currentData(),
                        setting=self.setting.currentData(), incidents=self.incidents.isChecked(), remove=remove)
        for col, r in ((1, now), (2, after)):
            vals = (fmt_ad(r.aggregate_ad), r.category or "—", r.consequence, r.likelihood, r.score)
            for row, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                it.setTextAlignment(Qt.AlignCenter)
                self.result.setItem(row, col, it)
            self.result.setItem(5, col, _level_item(r.level))
        gain = now.score - after.score
        key = "wi_better" if gain > 0 else ("wi_worse" if gain < 0 else "wi_same")
        self.summary.setText(tr(key, n=abs(gain), now=level(now.level), after=level(after.level)))

    # ------------------------------------------------------------------ ranking
    def _ranking_tab(self) -> QWidget:
        w = QWidget()
        page = QVBoxLayout(w)
        page.setContentsMargins(0, 12, 0, 0)
        card, lay = form_card()
        page.addWidget(card)
        lay.addWidget(muted_label(tr("wi_rank_intro")))
        self.ranked = improvements([item for item in self.window.items if is_ranked(item[0])], self.cfg)
        cols = ("col_rank", "col_name", "col_level", "wi_score", "wi_secured", "wi_disused", "wi_both", "wi_gain")
        t = plain_table([tr(c) for c in cols], stretch=1)
        t.setRowCount(len(self.ranked))
        for c in range(len(cols)):
            if c != 1:
                t.horizontalHeaderItem(c).setTextAlignment(Qt.AlignCenter)
        for r, m in enumerate(self.ranked):
            cells = [QTableWidgetItem(str(r + 1)), QTableWidgetItem(m.facility.name), _level_item(m.now.level),
                     QTableWidgetItem(str(m.now.score))]
            for res in (m.secured, m.disused_removed, m.both):
                it = QTableWidgetItem(f"{res.score}  ({level(res.level)})")
                it.setForeground(QBrush(theme.color("lv_" + res.level)))
                cells.append(it)
            cells.append(QTableWidgetItem(f"−{m.best_gain}" if m.best_gain else "0"))
            for c, it in enumerate(cells):
                if c != 1:
                    it.setTextAlignment(Qt.AlignCenter)
                t.setItem(r, c, it)
            strong(cells[1], t)
        lay.addWidget(t, 1)
        exp = QPushButton(tr("btn_ov_csv"))
        allow(exp, self.window.why_not("export"))
        exp.setAutoDefault(False)
        exp.clicked.connect(self._export)
        row = QHBoxLayout()
        row.addWidget(exp)
        row.addStretch()
        lay.addLayout(row)
        return w

    def _export(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, tr("btn_ov_csv"),
                                           str(self.window.db.path.with_name("radriskmap_improvements.csv")),
                                           "CSV (*.csv)")
        if not p:
            return
        try:
            with replacing(p) as part, open(part, "w", newline="", encoding="utf-8-sig") as fh:
                from ..safe_cells import csv_row
                w = csv.writer(fh)
                w.writerow(["rank", "facility", "level_now", "score_now", "score_secured", "score_disused_removed",
                            "score_both", "gain"])
                for i, m in enumerate(self.ranked, 1):
                    w.writerow(csv_row([i, m.facility.name, m.now.level, m.now.score, m.secured.score,
                                        m.disused_removed.score, m.both.score, m.best_gain]))
        except OSError as e:  # the file is open in Excel, the disk is full ...
            QMessageBox.critical(self, self.windowTitle(), tr("export_failed", err=reason(e)))
            return
        self.window.db.log("whatif_export", Path(p).name, str(len(self.ranked)))
