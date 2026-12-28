"""Add / edit a facility and its radioactive sources, with a live risk preview."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..core.model import (ALL_SOURCE_STATUS, FACILITY_TYPES, FORMS, MISSING_STATUS, SECURITY_STATUS, SETTINGS,
                          SOURCE_STATUS,
                          THREAT_LEVELS, Facility, Source)
from ..core.nuclides import NUCLIDES, UNITS
from ..core.risk import RiskConfig, assess, source_ad
from ..core.validate import ValidationError, validate_facility
from .. import geo
from ..geo.population import suggested_setting
from . import facility_panel, theme
from .forms import (Field, FormScroll, entry_table, field_grid, fit_columns, form_card, form_layout,
                    plain_number)
from .i18n import enum, fmt_ad, fmt_pop, isolated, language, rtl_html, tr
from .pages import heading_label, muted_label, scaled
from .risk_gauge import gauge_html
from .widgets import (ActivitySpinBox, DateField, DoubleSpinBox, ResizableDialog, align_text, inputs_ok,
                      searchable)

COLS = ("s_nuclide", "s_activity", "s_unit", "s_ref_date", "s_form", "s_mobile", "s_serial",
        "s_status", "s_now", "s_rais")


def _enum_combo(values, current) -> QComboBox:
    cb = QComboBox()
    for v in values:
        cb.addItem(enum(v), v)
    i = cb.findData(current)
    cb.setCurrentIndex(max(0, i))
    return cb


class FacilityDialog(ResizableDialog):
    """``rais_holder(number, source)`` names the other facility that uses a number of RAIS+."""

    def __init__(self, fac: Facility | None, cfg: RiskConfig, parent=None,
                 rais_holder: Callable[[str, bool], str] | None = None):
        super().__init__(parent)
        self._rais_holder = rais_holder or (lambda number, source: "")
        self._population: float | None = None  # within 1 km of the coordinates
        self._suggested = ""
        self.cfg = cfg
        self.fac = fac or Facility(name="", lat=0.0, lon=0.0)  # its place is not known yet
        self.setWindowTitle(tr("dlg_edit") if fac and fac.id else tr("dlg_new"))
        self.resize(scaled(1280), scaled(690))
        self.setMinimumWidth(scaled(1040))
        known = bool(fac and fac.id)
        lay = form_layout(self, tr("fd_edit_title", name=self.fac.name) if known else tr("dlg_new"))
        body = QWidget()
        columns = QHBoxLayout(body)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        lay.addWidget(FormScroll(body), 1)
        main, side = QVBoxLayout(), QVBoxLayout()
        for column in (main, side):
            column.setSpacing(12)
        columns.addLayout(main, 1)
        columns.addLayout(side)

        # facility
        card, box = form_card()
        box.addWidget(heading_label(tr("grp_facility")))
        self.name = QLineEdit(self.fac.name)
        self.type = _enum_combo(FACILITY_TYPES, self.fac.type)
        self.operator = QLineEdit(self.fac.operator)
        self.rais_no = QLineEdit(self.fac.rais_no)
        self.rais_no.setToolTip(tr("f_rais_tip"))
        self.city = QComboBox()
        searchable(self.city)
        self.city.addItems(sorted({pl.name(language()) for pl in geo.places()}))
        self.city.setCurrentText(self.fac.city)
        self._city_follows = not known  # the nearest city, until one is chosen
        self.city.lineEdit().textEdited.connect(self._city_chosen)
        self.city.activated.connect(self._city_chosen)
        self.lat = self._coord(self.fac.lat)
        self.lon = self._coord(self.fac.lon)
        box.addLayout(field_grid([
            [(Field(tr("f_name"), self.name), 2), (Field(tr("f_type"), self.type), 1),
             (Field(tr("f_city"), self.city), 1)],
            [(Field(tr("f_operator"), self.operator), 1), (Field(tr("f_rais_no"), self.rais_no), 1),
             (Field(tr("f_lat"), self.lat), 1), (Field(tr("f_lon"), self.lon), 1)]], 4))
        main.addWidget(card)

        # security
        card, box = form_card()
        box.addWidget(heading_label(tr("grp_security")))
        self.setting = _enum_combo(SETTINGS, self.fac.setting)
        self.security = _enum_combo(SECURITY_STATUS, self.fac.security)
        self.threat = _enum_combo(THREAT_LEVELS, self.fac.threat)
        box.addLayout(field_grid([[(Field(tr("f_setting"), self.setting), 1),
                                   (Field(tr("f_security"), self.security), 1),
                                   (Field(tr("f_threat"), self.threat), 1)]], 3))
        row = QHBoxLayout()
        self.incidents = QCheckBox(tr("f_incidents"))
        self.incidents.setChecked(self.fac.incidents)
        self.pop_hint = muted_label()
        self.pop_hint.setWordWrap(False)
        self.apply_setting = QPushButton(tr("btn_apply_setting"))
        self.apply_setting.setObjectName("LinkButton")
        self.apply_setting.setAutoDefault(False)
        self.apply_setting.clicked.connect(self._apply_suggestion)
        row.addWidget(self.incidents)
        row.addStretch()
        row.addWidget(self.pop_hint)
        row.addWidget(self.apply_setting)
        box.addLayout(row)
        main.addWidget(card)

        # sources
        card, box = form_card()
        row = QHBoxLayout()
        self.sources_title = heading_label(tr("grp_sources"))
        add = QPushButton(tr("btn_add_source"))
        rem = QPushButton(tr("btn_remove_source"))
        add.clicked.connect(lambda: self._add_row(Source("Co-60", 1.0)))
        rem.clicked.connect(self._remove_row)
        row.addWidget(self.sources_title)
        row.addStretch()
        for b in (add, rem):
            b.setAutoDefault(False)
            row.addWidget(b)
        box.addLayout(row)
        self.table = entry_table([tr(c) for c in COLS], stretch=6)
        names = [enum(v) for v in ALL_SOURCE_STATUS]
        fit_columns(self.table, {0: ["Am-241m"], 1: ["1000.0000"], 2: list(UNITS), 3: ["2026-12-30"],
                                 4: [enum(v) for v in FORMS], 5: [], 6: ["SN-000000"], 7: names, 8: ["10,000"],
                                 9: ["SS/00000"]},
                    (0, 2, 3, 4, 7))
        self.table.setMinimumHeight(scaled(118))  # the heading and at least two sources stay in view
        box.addWidget(self.table)
        main.addWidget(card, 1)

        # assessment, worked out again on every change
        card, box = form_card()
        card.setFixedWidth(scaled(270))
        box.setSpacing(4)
        box.addWidget(heading_label(tr("fd_live")))
        box.addWidget(muted_label(tr("fd_live_note")))
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.RichText)
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignTop | Qt.AlignLeading)
        self.preview.setMinimumHeight(scaled(230))
        box.addSpacing(8)
        self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.preview, 1)
        side.addWidget(card, 1)
        card, box = form_card()
        card.setFixedWidth(scaled(270))
        self.notes = QPlainTextEdit(self.fac.notes)
        align_text(self.notes)
        self.notes.setTabChangesFocus(True)
        self.notes.setFixedHeight(scaled(96))
        box.addWidget(Field(tr("f_notes"), self.notes))
        side.addWidget(card)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("btn_save"))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        for s in self.fac.sources:
            self._add_row(s)
        for w in (self.setting, self.security, self.threat):
            w.currentIndexChanged.connect(self._update_preview)
        self.setting.currentIndexChanged.connect(self._update_pop_hint)
        self.incidents.toggled.connect(self._update_preview)
        self.lat.valueChanged.connect(self._moved)
        self.lon.valueChanged.connect(self._moved)
        self._update_pop_hint()
        self._update_preview()

    # ------------------------------------------------------------- widgets
    def _coord(self, v) -> QDoubleSpinBox:
        sb = DoubleSpinBox()
        sb.setDecimals(5)
        sb.setRange(0, 180)  # Libya range is checked on OK
        sb.setSpecialValueText(" ")  # 0: not given yet
        sb.setSingleStep(0.001)
        plain_number(sb)
        sb.setValue(v)
        return sb

    def _add_row(self, s: Source) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        nuc = QComboBox()
        nuc.setProperty("source_id", s.id)
        nuc.addItems(sorted(NUCLIDES))
        searchable(nuc)  # 349 radionuclides: type to search
        nuc.setInsertPolicy(QComboBox.NoInsert)
        nuc.completer().setFilterMode(Qt.MatchContains)
        nuc.completer().setCaseSensitivity(Qt.CaseInsensitive)
        nuc.setCurrentText(s.nuclide)
        act = ActivitySpinBox()
        plain_number(act)
        act.setValue(s.activity)
        unit = QComboBox()
        unit.addItems(list(UNITS))
        unit.setCurrentText(s.unit)
        d = DateField(QDate(s.ref_date.year, s.ref_date.month, s.ref_date.day))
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
            w.setAccessibleName(tr(COLS[c]))
            self.table.setCellWidget(r, c, w)
        now = QTableWidgetItem("")
        now.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r, 8, now)
        rais_no = QLineEdit(s.rais_no)
        rais_no.setToolTip(tr("s_rais_tip"))
        rais_no.setAccessibleName(tr(COLS[9]))
        self.table.setCellWidget(r, 9, rais_no)
        nuc.currentTextChanged.connect(self._update_preview)
        act.valueChanged.connect(self._update_preview)
        unit.currentIndexChanged.connect(self._update_preview)
        d.dateChanged.connect(self._update_preview)
        form.currentIndexChanged.connect(self._update_preview)
        mobile.toggled.connect(self._update_preview)
        self._update_preview()

    def _remove_row(self) -> None:
        """Remove the source the user works in; a registered one is named and asked about."""
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows and self.table.rowCount() == 1:
            rows = {0}
        if not rows:
            QMessageBox.information(self, tr("btn_remove_source"), tr("fd_pick_source"))
            return
        known = [s for r, s in enumerate(self._sources()) if r in rows and s.id]
        if known:
            names = "\n".join(isolated(f"{s.nuclide} {s.serial}".strip()) for s in known)
            if QMessageBox.question(self, tr("btn_remove_source"), tr("fd_ask_source", text=names),
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        for r in sorted(rows, reverse=True):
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
                status=w[7].currentData(), id=w[0].property("source_id"),
                rais_no=self.table.cellWidget(r, 9).text().strip()))
        return out

    def _collect(self) -> Facility:
        return Facility(
            name=self.name.text().strip(), lat=self.lat.value(), lon=self.lon.value(),
            type=self.type.currentData(), operator=self.operator.text().strip(),
            city=self.city.currentText().strip(), setting=self.setting.currentData(),
            security=self.security.currentData(), threat=self.threat.currentData(),
            incidents=self.incidents.isChecked(), notes=self.notes.toPlainText().strip(),
            sources=self._sources(), id=self.fac.id, rais_no=self.rais_no.text().strip())

    def _update_preview(self, *_) -> None:
        if not hasattr(self, "preview"):
            return
        fac = self._collect()
        for r, s in enumerate(fac.sources):
            item = self.table.item(r, 8)
            if item is not None:
                item.setText(fmt_ad(source_ad(s)) if s.nuclide in NUCLIDES else "—")
        fac.sources = [s for s in fac.sources if s.nuclide in NUCLIDES]  # while a name is being typed
        n = self.table.rowCount()
        self.sources_title.setText(tr("grp_sources") + (f" ({n})" if n else ""))
        if not fac.sources:
            self.preview.setText(tr("empty_unranked"))
            self.preview.setStyleSheet(f"color:{theme.css('muted')};")
            return
        self.preview.setStyleSheet("")
        self.preview.setText(self._preview_html(assess(fac, self.cfg)))

    def _preview_html(self, risk) -> str:
        """The level, the total that decides it, and what the total is made of."""
        of5 = lambda v: f"<b>{tr('fd_of5', n=v)}</b>"  # noqa: E731
        pop = self._population
        pairs = [(tr("card_ad"), f"<b>{fmt_ad(risk.aggregate_ad)}</b>"),
                 (tr("card_cat"), f"<b>{risk.category or tr('category_none')}</b>"),
                 (tr("col_c"), of5(risk.consequence)), (tr("col_l"), of5(risk.likelihood)),
                 (tr("fd_pop"), "—" if pop is None else f"<b>{tr('fd_about', n=fmt_pop(pop))}</b>")]
        return rtl_html(
            f"<p style='margin-top:0;margin-bottom:0;font-size:{theme.pt(12)}'>{gauge_html(risk.level)}</p>"
            f"<p style='margin-top:4px;margin-bottom:0'><span style=\"font-family:'{theme.heading_font()}';"
            f"font-weight:800;font-size:{theme.pt(30)}\">{risk.score}</span></p>"
            f"<p style='margin-top:0;margin-bottom:0'>{facility_panel.muted(tr('fd_total'))}</p>"
            "<p style='margin:0;font-size:6pt'>&nbsp;</p>"
            + facility_panel.rows(pairs, 62))

    def _moved(self, *_) -> None:
        self._update_pop_hint()
        self._update_preview()
        if self._city_follows and self._population is not None:
            self.city.setCurrentText(geo.nearest_city(self.lat.value(), self.lon.value(), language()))

    def _city_chosen(self, *_) -> None:
        self._city_follows = False

    def _update_pop_hint(self, *_) -> None:
        lat, lon = self.lat.value(), self.lon.value()
        self._population = None
        if not (19 <= lat <= 34 and 9 <= lon <= 26):
            self._show_suggestion("")
            return
        self._suggested, self._population = suggested_setting(lat, lon)
        differs = self.setting.currentData() != self._suggested
        self._show_suggestion(tr("fd_suggest", setting=enum(self._suggested)) if differs else "")

    def _show_suggestion(self, text: str) -> None:
        """Offered only while it differs from the surroundings chosen above."""
        self.pop_hint.setText(text)
        for w in (self.pop_hint, self.apply_setting):
            w.setVisible(bool(text))
        self.apply_setting.setEnabled(bool(text))

    def _apply_suggestion(self) -> None:
        self.setting.setCurrentIndex(self.setting.findData(self._suggested))

    def _accept(self) -> None:
        if not inputs_ok(self):
            return
        if not self.lat.value() or not self.lon.value():
            QMessageBox.warning(self, self.windowTitle(), tr("fd_no_place"))
            (self.lon if self.lat.value() else self.lat).setFocus()
            return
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
        for number, source in ((fac.rais_no, False), *((s.rais_no, True) for s in fac.sources)):
            holder = self._rais_holder(number, source) if number else ""
            if holder:
                QMessageBox.warning(self, self.windowTitle(),
                                    tr("fd_rais_taken", no=isolated(number), name=isolated(holder)))
                return
        if not fac.city and (self.fac.city or not self.fac.id) and QMessageBox.question(
                self, self.windowTitle(), tr("fd_no_city"), QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            self.city.setFocus()
            return
        if warnings:
            QMessageBox.warning(self, self.windowTitle(), tr("coords_review"))
        self.result_facility = fac
        self.accept()
