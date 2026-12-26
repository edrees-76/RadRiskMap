"""Add / edit a facility and its radioactive sources, with a live risk preview."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..core.model import (ALL_SOURCE_STATUS, FACILITY_TYPES, FORMS, MISSING_STATUS, SECURITY_STATUS, SETTINGS,
                          SOURCE_STATUS,
                          THREAT_LEVELS, Facility, Source)
from ..core.nuclides import NUCLIDES, UNITS
from ..core.risk import LEVEL_COLORS, RiskConfig, assess, source_ad
from ..core.validate import ValidationError, validate_facility
from .. import geo
from ..geo.population import suggested_setting
from . import theme
from .i18n import enum, fmt_ad, fmt_pop, language, tr
from .risk_gauge import gauge_html
from .widgets import DoubleSpinBox, ResizableDialog, set_date_format

COLS = ("s_nuclide", "s_activity", "s_unit", "s_ref_date", "s_form", "s_mobile", "s_serial",
        "s_status", "s_now")


def _enum_combo(values, current) -> QComboBox:
    cb = QComboBox()
    for v in values:
        cb.addItem(enum(v), v)
    i = cb.findData(current)
    cb.setCurrentIndex(max(0, i))
    return cb


class FacilityDialog(ResizableDialog):
    def __init__(self, fac: Facility | None, cfg: RiskConfig, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.fac = fac or Facility(name="", lat=32.9, lon=13.2)
        self.setWindowTitle(tr("dlg_edit") if fac and fac.id else tr("dlg_new"))
        self.resize(980, 720)
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        lay.addLayout(top)
        # facility group
        g1 = QGroupBox(tr("grp_facility"))
        f1 = QFormLayout(g1)
        self.name = QLineEdit(self.fac.name)
        self.type = _enum_combo(FACILITY_TYPES, self.fac.type)
        self.operator = QLineEdit(self.fac.operator)
        self.city = QComboBox()
        self.city.setEditable(True)
        self.city.addItems(sorted({pl.name(language()) for pl in geo.places()}))
        self.city.setCurrentText(self.fac.city)
        self.lat = self._coord(self.fac.lat)
        self.lon = self._coord(self.fac.lon)
        f1.addRow(tr("f_name"), self.name)
        f1.addRow(tr("f_type"), self.type)
        f1.addRow(tr("f_operator"), self.operator)
        f1.addRow(tr("f_city"), self.city)
        f1.addRow(tr("f_lat"), self.lat)
        f1.addRow(tr("f_lon"), self.lon)
        prow = QHBoxLayout()
        self.pop_hint = QLabel()
        self.pop_hint.setWordWrap(True)
        self.pop_hint.setStyleSheet(f"color:{theme.css('muted')};")
        self.apply_setting = QPushButton(tr("btn_apply_setting"))
        self.apply_setting.clicked.connect(self._apply_suggestion)
        prow.addWidget(self.pop_hint, 1)
        prow.addWidget(self.apply_setting)
        f1.addRow(prow)
        top.addWidget(g1, 3)
        # security group
        g2 = QGroupBox(tr("grp_security"))
        f2 = QFormLayout(g2)
        self.setting = _enum_combo(SETTINGS, self.fac.setting)
        self.security = _enum_combo(SECURITY_STATUS, self.fac.security)
        self.threat = _enum_combo(THREAT_LEVELS, self.fac.threat)
        self.incidents = QCheckBox(tr("f_incidents"))
        self.incidents.setChecked(self.fac.incidents)
        self.notes = QPlainTextEdit(self.fac.notes)
        self.notes.setMaximumHeight(70)
        f2.addRow(tr("f_setting"), self.setting)
        f2.addRow(tr("f_security"), self.security)
        f2.addRow(tr("f_threat"), self.threat)
        f2.addRow(self.incidents)
        f2.addRow(tr("f_notes"), self.notes)
        top.addWidget(g2, 2)

        # sources
        g3 = QGroupBox(tr("grp_sources"))
        v3 = QVBoxLayout(g3)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setMinimumHeight(118)  # the heading and at least two sources stay in view
        v3.addWidget(self.table)
        btns = QHBoxLayout()
        add = QPushButton(tr("btn_add_source"))
        rem = QPushButton(tr("btn_remove_source"))
        add.clicked.connect(lambda: self._add_row(Source("Co-60", 1.0)))
        rem.clicked.connect(self._remove_row)
        btns.addWidget(add)
        btns.addWidget(rem)
        btns.addStretch()
        v3.addLayout(btns)
        lay.addWidget(g3, 1)

        # preview
        g4 = QGroupBox(tr("grp_preview"))
        v4 = QVBoxLayout(g4)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.RichText)
        self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f = self.preview.font()
        f.setPointSize(f.pointSize() + 1)
        self.preview.setFont(f)
        v4.addWidget(self.preview)
        lay.addWidget(g4)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        for s in self.fac.sources:
            self._add_row(s)
        for w in (self.setting, self.security, self.threat):
            w.currentIndexChanged.connect(self._update_preview)
        self.setting.currentIndexChanged.connect(self._update_pop_hint)
        self.incidents.toggled.connect(self._update_preview)
        self.lat.valueChanged.connect(self._update_pop_hint)
        self.lon.valueChanged.connect(self._update_pop_hint)
        self._update_pop_hint()
        self._update_preview()

    # ------------------------------------------------------------- widgets
    def _coord(self, v) -> QDoubleSpinBox:
        sb = DoubleSpinBox()
        sb.setDecimals(5)
        sb.setRange(0, 180)  # Libya range is checked on OK
        sb.setSingleStep(0.001)
        sb.setValue(v)
        return sb

    def _add_row(self, s: Source) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        nuc = QComboBox()
        nuc.setProperty("source_id", s.id)
        nuc.addItems(sorted(NUCLIDES))
        nuc.setEditable(True)  # 349 radionuclides: type to search
        nuc.setInsertPolicy(QComboBox.NoInsert)
        nuc.completer().setFilterMode(Qt.MatchContains)
        nuc.completer().setCaseSensitivity(Qt.CaseInsensitive)
        nuc.setCurrentText(s.nuclide)
        act = DoubleSpinBox()
        act.setDecimals(4)
        act.setRange(0, 1e7)
        act.setValue(s.activity)
        unit = QComboBox()
        unit.addItems(list(UNITS))
        unit.setCurrentText(s.unit)
        d = QDateEdit(QDate(s.ref_date.year, s.ref_date.month, s.ref_date.day))
        d.setCalendarPopup(True)
        set_date_format(d)
        form = _enum_combo(FORMS, s.form)
        mob = QWidget()
        ml = QHBoxLayout(mob)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setAlignment(Qt.AlignCenter)
        mobile = QCheckBox()
        mobile.setChecked(s.mobile)
        ml.addWidget(mobile)
        mob.checkbox = mobile
        serial = QLineEdit(s.serial)
        if s.status in MISSING_STATUS:  # changed only by closing its incident (Emergency menu)
            status = _enum_combo(ALL_SOURCE_STATUS, s.status)
            status.setEnabled(False)
            status.setToolTip(tr("status_by_incident"))
        else:
            status = _enum_combo(SOURCE_STATUS, s.status)
        for c, w in enumerate((nuc, act, unit, d, form, mob, serial, status)):
            self.table.setCellWidget(r, c, w)
        now = QTableWidgetItem("")
        now.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r, 8, now)
        nuc.currentTextChanged.connect(self._update_preview)
        act.valueChanged.connect(self._update_preview)
        unit.currentIndexChanged.connect(self._update_preview)
        d.dateChanged.connect(self._update_preview)
        form.currentIndexChanged.connect(self._update_preview)
        mobile.toggled.connect(self._update_preview)
        self._update_preview()

    def _remove_row(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if not rows and self.table.rowCount():
            rows = [self.table.rowCount() - 1]
        for r in rows:
            self.table.removeRow(r)
        self._update_preview()

    # ------------------------------------------------------------- model
    def _sources(self) -> list[Source]:
        out = []
        for r in range(self.table.rowCount()):
            w = [self.table.cellWidget(r, c) for c in range(8)]
            qd = w[3].date()
            out.append(Source(
                nuclide=w[0].currentText(), activity=w[1].value(), unit=w[2].currentText(),
                ref_date=date(qd.year(), qd.month(), qd.day()), form=w[4].currentData(),
                mobile=w[5].checkbox.isChecked(), serial=w[6].text().strip(),
                status=w[7].currentData(), id=w[0].property("source_id")))
        return out

    def _collect(self) -> Facility:
        return Facility(
            name=self.name.text().strip(), lat=self.lat.value(), lon=self.lon.value(),
            type=self.type.currentData(), operator=self.operator.text().strip(),
            city=self.city.currentText().strip(), setting=self.setting.currentData(),
            security=self.security.currentData(), threat=self.threat.currentData(),
            incidents=self.incidents.isChecked(), notes=self.notes.toPlainText().strip(),
            sources=self._sources(), id=self.fac.id)

    def _update_preview(self, *_) -> None:
        if not hasattr(self, "preview"):
            return
        fac = self._collect()
        fac.sources = [s for s in fac.sources if s.nuclide in NUCLIDES]  # while a name is being typed
        for r, s in enumerate(fac.sources):
            item = self.table.item(r, 8)
            if item is not None:
                item.setText(fmt_ad(source_ad(s)))
        risk = assess(fac, self.cfg)
        if not fac.sources:
            self.preview.setText(tr("empty_unranked"))
            self.preview.setStyleSheet(f"color:{theme.css('muted')}; padding:6px;")
            return
        self.preview.setText(tr("preview_text", ad=fmt_ad(risk.aggregate_ad),
                                cat=risk.category or tr("category_none"), c=risk.consequence,
                                l=risk.likelihood, s=risk.score, level=gauge_html(risk.level)))
        side = "right" if language() == "ar" else "left"
        self.preview.setStyleSheet(
            f"background:{theme.css('surface2')}; border-{side}:4px solid {LEVEL_COLORS[risk.level]}; padding:8px;")

    def _update_pop_hint(self, *_) -> None:
        lat, lon = self.lat.value(), self.lon.value()
        if not (19 <= lat <= 34 and 9 <= lon <= 26):
            self.pop_hint.setText("")
            self.apply_setting.setEnabled(False)
            return
        self._suggested, pop = suggested_setting(lat, lon)
        self.pop_hint.setText(tr("pop_suggest", pop=fmt_pop(pop), setting=enum(self._suggested)))
        self.apply_setting.setEnabled(self.setting.currentData() != self._suggested)

    def _apply_suggestion(self) -> None:
        self.setting.setCurrentIndex(self.setting.findData(self._suggested))
        self.apply_setting.setEnabled(False)

    def _accept(self) -> None:
        for r in range(self.table.rowCount()):
            name = self.table.cellWidget(r, 0).currentText()
            if name not in NUCLIDES:
                QMessageBox.warning(self, self.windowTitle(), tr("xlsx_err_nuclide") + f": {name}")
                return
        fac = self._collect()
        try:
            warnings = validate_facility(fac)
        except ValidationError as e:
            lines = []
            for error in e.errors:
                key, _, detail = error.partition(":")
                lines.append(tr(f"xlsx_err_{key}", detail=detail))
            QMessageBox.warning(self, self.windowTitle(), "\n".join(lines))
            return
        if warnings:
            QMessageBox.warning(self, self.windowTitle(), tr("coords_review"))
        self.result_facility = fac
        self.accept()
