"""What-if analysis: one facility's risk under changed conditions, and the ranking of the two
standard improvements (adequate security, disused sources removed) over all facilities."""
from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from ..core.model import SECURITY_STATUS, is_ranked, SETTINGS, THREAT_LEVELS
from ..core.risk import LEVEL_COLORS, improvements, source_ad, what_if
from . import theme
from .i18n import enum, fmt_ad, level, tr
from .widgets import ResizableDialog


def _combo(values, current) -> QComboBox:
    cb = QComboBox()
    for v in values:
        cb.addItem(enum(v), v)
    cb.setCurrentIndex(max(0, cb.findData(current)))
    return cb


def _level_item(lv: str) -> QTableWidgetItem:
    it = QTableWidgetItem(level(lv))
    it.setBackground(QBrush(QColor(LEVEL_COLORS[lv])))
    it.setForeground(QBrush(QColor("#111111")))
    it.setTextAlignment(Qt.AlignCenter)
    return it


class WhatIfDialog(ResizableDialog):
    def __init__(self, window, facility_id: int | None = None):
        super().__init__(window)
        self.window = window
        self.cfg = window.cfg
        self.setWindowTitle(tr("act_whatif").replace("&", "").rstrip("."))
        self.resize(1000, 640)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)
        tabs.addTab(self._scenario_tab(facility_id), tr("wi_tab_scenario"))
        tabs.addTab(self._ranking_tab(), tr("wi_tab_ranking"))
        note = QLabel(tr("wi_note"))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{theme.css('muted')};")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)

    # ------------------------------------------------------------------ one facility
    def _scenario_tab(self, facility_id) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QVBoxLayout()
        self.fac_combo = QComboBox()
        for f, _ in self.window.items:
            if is_ranked(f):
                self.fac_combo.addItem(f.name, f.id)
        if facility_id is not None:
            self.fac_combo.setCurrentIndex(max(0, self.fac_combo.findData(facility_id)))
        left.addWidget(self.fac_combo)
        g = QGroupBox(tr("wi_changes"))
        form = QFormLayout(g)
        self.security = _combo(SECURITY_STATUS, "partial")
        self.threat = _combo(THREAT_LEVELS, "low")
        self.setting = _combo(SETTINGS, "urban")
        self.incidents = QCheckBox(tr("f_incidents"))
        form.addRow(tr("f_security"), self.security)
        form.addRow(tr("f_threat"), self.threat)
        form.addRow(tr("f_setting"), self.setting)
        form.addRow(self.incidents)
        left.addWidget(g)
        g2 = QGroupBox(tr("wi_remove_sources"))
        v2 = QVBoxLayout(g2)
        self.sources = QListWidget()
        v2.addWidget(self.sources)
        left.addWidget(g2, 1)
        reset = QPushButton(tr("wi_reset"))
        reset.clicked.connect(self._load_facility)
        left.addWidget(reset)
        lay.addLayout(left, 1)

        self.result = QTableWidget(6, 3)
        self.result.setHorizontalHeaderLabels(["", tr("wi_now"), tr("wi_after")])
        self.result.setVerticalHeaderLabels([])
        self.result.verticalHeader().hide()
        self.result.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.result.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for r, key in enumerate(("col_ad", "col_cat", "col_c", "col_l", "wi_score", "col_level")):
            self.result.setItem(r, 0, QTableWidgetItem(tr(key)))
        right = QVBoxLayout()
        right.addWidget(self.result)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        f = self.summary.font()
        f.setPointSize(f.pointSize() + 1)
        self.summary.setFont(f)
        right.addWidget(self.summary)
        right.addStretch()
        lay.addLayout(right, 1)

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
        lay = QVBoxLayout(w)
        intro = QLabel(tr("wi_rank_intro"))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.ranked = improvements([item for item in self.window.items if is_ranked(item[0])], self.cfg)
        cols = ("col_rank", "col_name", "col_level", "wi_score", "wi_secured", "wi_disused", "wi_both", "wi_gain")
        t = QTableWidget(len(self.ranked), len(cols))
        t.setHorizontalHeaderLabels([tr(c) for c in cols])
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.verticalHeader().hide()
        for r, m in enumerate(self.ranked):
            cells = [QTableWidgetItem(str(r + 1)), QTableWidgetItem(m.facility.name), _level_item(m.now.level),
                     QTableWidgetItem(str(m.now.score))]
            for res in (m.secured, m.disused_removed, m.both):
                it = QTableWidgetItem(f"{res.score}  ({level(res.level)})")
                it.setForeground(QBrush(QColor(LEVEL_COLORS[res.level]).darker(115 if theme.is_dark() else 140)))
                cells.append(it)
            cells.append(QTableWidgetItem(f"−{m.best_gain}" if m.best_gain else "0"))
            for c, it in enumerate(cells):
                if c != 1:
                    it.setTextAlignment(Qt.AlignCenter)
                t.setItem(r, c, it)
        lay.addWidget(t, 1)
        exp = QPushButton(tr("btn_ov_csv"))
        exp.setEnabled(self.window.can("export"))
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
        with open(p, "w", newline="", encoding="utf-8-sig") as fh:
            from ..safe_cells import csv_row
            w = csv.writer(fh)
            w.writerow(["rank", "facility", "level_now", "score_now", "score_secured", "score_disused_removed",
                        "score_both", "gain"])
            for i, m in enumerate(self.ranked, 1):
                w.writerow(csv_row([i, m.facility.name, m.now.level, m.now.score, m.secured.score,
                                    m.disused_removed.score, m.both.score, m.best_gain]))
        self.window.db.log("whatif_export", Path(p).name, str(len(self.ranked)))
