"""Lost / stolen radioactive sources: the report, the emergency banner, the incidents register,
closing an incident and the printable incident sheet for the police and first responders.

An open incident keeps the program in emergency mode (red banner, pulsing marker on the map,
first group of the dashboard alerts) until an administrator closes it."""
from __future__ import annotations

import json
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtGui import QImage, QTextDocument
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialogButtonBox, QDoubleSpinBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QRadioButton, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core.model import MISSING_STATUS, SOURCE_STATUS, Facility, held
from ..core.nuclides import NUCLIDES
from ..core.risk import CORDONS
from ..geo import haversine_m, nearest_place
from . import facility_panel, paper, risk_gauge, theme
from .export_dialog import ExportOptionsDialog
from .help_categories import c as cat_text
from .help_categories import _ltr, category_of
from .i18n import counted, enum, is_rtl, language, ltr_dates, rtl_html, tr
from .forms import Field, FormScroll, field_grid, field_label, form_card, form_layout, plain_number
from .map_view import RiskMapView
from .pages import Page, SidePanel, heading_label, muted_label, plain_table, scaled, strong
from .widgets import DateField, DoubleSpinBox, ResizableDialog, align_text, allow, bulk_fill, inputs_ok, may_save

BANNER_BG = "#a92a25"
STATE_TONES = {"open": "danger", "found": "ok", "written_off": "neutral"}

_T = {
    "en": {
        "rep_title": "Report a Lost or Stolen Source",
        "rep_intro": "Use this as soon as a source is found missing. The source leaves the facility's "
                     "assessment and the program stays in emergency mode until an administrator closes the "
                     "incident.",
        "rep_facility": "Facility:", "rep_source": "Source:", "rep_kind": "What happened:",
        "rep_discovered": "Discovered on:", "rep_where": "Last known location:",
        "rep_lat": "Latitude:", "rep_lon": "Longitude:", "rep_pick": "Pick on the Map",
        "rep_where_note": "Location details:", "rep_circ": "Circumstances:", "rep_to": "Reported to:",
        "rep_to_ph": "e.g. police, civil defence, the facility's management",
        "rep_mark": "Record that this facility has had security incidents (raises its likelihood)",
        "rep_ok": "Report and Start Emergency",
        "rep_none": "No facility holds a source that could be reported.",
        "rep_choose_facility": "Choose the facility", "rep_choose_source": "Choose the source",
        "rep_choose_first": "Choose the facility first", "rep_left": "Still to choose: {what}.",
        "loc_facility": "The facility's location", "loc_last": "Last reported field location ({d})",
        "loc_other": "Other coordinates",
        "pick_status": "Click the source's last known location on the map (Esc cancels).",
        "reported": "Incident {ref} recorded: emergency mode is on.",
        "banner_one": "EMERGENCY — {kind} source: {nuc} {sn} (category {cat}) · discovered {when} ({ago} ago) · {fac}",
        "banner_many": "EMERGENCY — {n}: {list}",
        "b_map": "Show on Map", "b_response": "Response Plan", "b_sheet": "Incident Sheet",
        "b_register": "Incidents Register", "b_close": "Close Incident...",
        "reg_title": "Incidents Register", "b_all_map": "Open Incidents on the Map",
        "reg_empty": "No lost or stolen source has been reported.\nThe red button above starts a report.",
        "reg_count": "Incidents: {n} · open: {open}", "since": "{ago} ago",
        "c_ref": "Reference", "c_state": "State", "c_kind": "Event", "c_source": "Source", "c_facility": "Facility",
        "c_discovered": "Discovered", "c_closed": "Closed",
        "st_open": "OPEN", "st_found": "Found", "st_written_off": "Written off",
        "b_pdf": "Save as PDF", "b_print": "Print Sheet",
        "none_open": "No incident is open.", "is_closed": "This incident is closed.",
        "cl_title": "Close Incident {ref}", "cl_found": "The source was found",
        "cl_written_off": "Write off: the source is considered permanently lost",
        "cl_lat": "Found at, latitude", "cl_lon": "Longitude", "cl_status": "Status after recovery:",
        "cl_note": "What was done (required):", "cl_ok": "Close Incident",
        "cl_note_missing": "Describe the outcome before closing the incident.",
        "cl_written_off_hint": "The source stays in the register as lost / stolen and no longer counts in "
                               "the facility's assessment.",
        "closed_msg": "Incident {ref} closed.",
        "sh_title": "Radioactive Source Incident Sheet",
        "sh_ref": "Incident", "sh_state": "State", "sh_kind": "Event", "sh_discovered": "Discovered",
        "sh_reported_by": "Recorded by", "sh_source": "The source", "sh_nuclide": "Radionuclide",
        "sh_serial": "Serial number", "sh_form": "Form", "sh_cert": "Activity on the certificate",
        "sh_today": "Activity today ({d})", "sh_dval": "D-value", "sh_ad": "A/D", "sh_cat": "Category",
        "sh_where": "Last known location", "sh_coords": "Coordinates", "sh_facility": "Holder facility",
        "sh_note": "Details", "sh_circ": "Circumstances", "sh_to": "Reported to",
        "sh_cordons": "Safety cordons (IAEA guidance for first responders)",
        "sh_looks": "What it may look like",
        "sh_looks_text": "Usually a heavy metal container (shielding), often with the radiation trefoil, a "
                         "label or a serial number. The source itself is a small metal capsule, from the size of "
                         "a pencil down to a grain of rice, and may have been taken out of its container.",
        "sh_do": "For the police and first responders",
        "sh_do_list": [
            "Do not touch, pick up or open a suspicious container or metal object; never put it in a "
            "pocket or a vehicle.",
            "Keep everyone at least 30 m away from a suspected source; 300–400 m if there is a fire, an "
            "explosion or a risk of dispersal.",
            "Saving life comes first: rescue and first aid must never wait because of radiation.",
            "Write down everyone who handled the item and keep them available for a medical check "
            "(redness or burns of the skin, nausea, vomiting).",
            "Inform the Libyan Atomic Energy Establishment at once and quote the incident reference.",
        ],
        "sh_outcome": "Outcome", "sh_closed": "Closed on {when} by {who}",
        "sh_map": "Red circle: the last known location.", "sh_map_facility": "The other point is the holder facility.",
        "sh_map_rounded": "The circle is at the rounded coordinates written above, not at the exact place.",
        "sh_calls": "Who to call", "sh_name": "Name", "sh_number": "Telephone",
        "sh_rpo": "Radiation protection officer of the facility",
        "sh_blank": ["Police", "Civil defence", "Ambulance"],
        "sh_signed": "Handed over", "sh_step": "", "sh_who": "Name and position", "sh_sign": "Signature",
        "sh_when": "Date and time", "sh_made": "Prepared by", "sh_got": "Received by",
    },
    "ar": {
        "rep_title": "الإبلاغ عن فقد أو سرقة مصدر",
        "rep_intro": "استخدم هذه النافذة فور اكتشاف فقد المصدر. يخرج المصدر من تقييم المنشأة ويبقى البرنامج في "
                     "وضع الطوارئ إلى أن يُغلق المدير الحادثة.",
        "rep_facility": "المنشأة:", "rep_source": "المصدر:", "rep_kind": "ماذا حدث:",
        "rep_discovered": "تاريخ ووقت الاكتشاف:", "rep_where": "آخر موقع معروف:",
        "rep_lat": "خط العرض:", "rep_lon": "خط الطول:", "rep_pick": "اختيار من الخريطة",
        "rep_where_note": "تفاصيل الموقع:", "rep_circ": "الظروف:", "rep_to": "الجهات التي أُبلغت:",
        "rep_to_ph": "مثلاً: الشرطة، الدفاع المدني، إدارة المنشأة",
        "rep_mark": "تسجيل أن المنشأة تعرّضت لحوادث أمنية (يرفع درجة الاحتمال)",
        "rep_ok": "إبلاغ وبدء وضع الطوارئ",
        "rep_none": "لا توجد منشأة لديها مصدر يمكن الإبلاغ عنه.",
        "rep_choose_facility": "اختر المنشأة", "rep_choose_source": "اختر المصدر",
        "rep_choose_first": "اختر المنشأة أولاً", "rep_left": "بقي أن تختار: {what}.",
        "loc_facility": "موقع المنشأة", "loc_last": "آخر موقع ميداني مسجّل ({d})",
        "loc_other": "إحداثيات أخرى",
        "pick_status": "انقر على آخر موقع معروف للمصدر في الخريطة (Esc للإلغاء).",
        "reported": "سُجّلت الحادثة {ref}: وضع الطوارئ مفعّل.",
        "banner_one": "طوارئ — مصدر {kind}: {nuc} {sn} (الفئة {cat}) · اكتُشف {when} (منذ {ago}) · {fac}",
        "banner_many": "طوارئ — {n}: {list}",
        "b_map": "عرض على الخريطة", "b_response": "خطة الاستجابة", "b_sheet": "ورقة الحادث",
        "b_register": "سجل الحوادث", "b_close": "إغلاق الحادثة...",
        "reg_title": "سجل الحوادث", "b_all_map": "الحوادث المفتوحة على الخريطة",
        "reg_empty": "لم يُبلَّغ عن فقد أو سرقة أي مصدر.\nللإبلاغ استخدم الزر الأحمر أعلى الشاشة.",
        "reg_count": "الحوادث: {n} · المفتوحة: {open}", "since": "منذ {ago}",
        "c_ref": "المرجع", "c_state": "الحالة", "c_kind": "الحدث", "c_source": "المصدر", "c_facility": "المنشأة",
        "c_discovered": "الاكتشاف", "c_closed": "الإغلاق",
        "st_open": "مفتوحة", "st_found": "عُثر عليه", "st_written_off": "شُطب",
        "b_pdf": "حفظ PDF", "b_print": "طباعة الورقة",
        "none_open": "لا توجد حادثة مفتوحة.", "is_closed": "هذه الحادثة مغلقة.",
        "cl_title": "إغلاق الحادثة {ref}", "cl_found": "عُثر على المصدر",
        "cl_written_off": "شطب: يُعدّ المصدر مفقوداً نهائياً",
        "cl_lat": "مكان العثور، خط العرض", "cl_lon": "خط الطول", "cl_status": "حالة المصدر بعد استرجاعه:",
        "cl_note": "ما الذي تمّ (إلزامي):", "cl_ok": "إغلاق الحادثة",
        "cl_note_missing": "اكتب ما انتهت إليه الحادثة قبل إغلاقها.",
        "cl_written_off_hint": "يبقى المصدر في السجل بحالة مفقود / مسروق ولا يُحسب في تقييم المنشأة.",
        "closed_msg": "أُغلقت الحادثة {ref}.",
        "sh_title": "ورقة حادثة مصدر مشع",
        "sh_ref": "الحادثة", "sh_state": "الحالة", "sh_kind": "الحدث", "sh_discovered": "الاكتشاف",
        "sh_reported_by": "سجّلها", "sh_source": "المصدر", "sh_nuclide": "النظير المشع",
        "sh_serial": "الرقم التسلسلي", "sh_form": "الشكل", "sh_cert": "النشاط في الشهادة",
        "sh_today": "النشاط اليوم ({d})", "sh_dval": "قيمة D", "sh_ad": "A/D", "sh_cat": "الفئة",
        "sh_where": "آخر موقع معروف", "sh_coords": "الإحداثيات", "sh_facility": "المنشأة الحائزة",
        "sh_note": "التفاصيل", "sh_circ": "الظروف", "sh_to": "الجهات التي أُبلغت",
        "sh_cordons": "أطواق السلامة (إرشادات الوكالة للمستجيبين الأوائل)",
        "sh_looks": "كيف قد يبدو",
        "sh_looks_text": "عادةً حاوية معدنية ثقيلة (درع) عليها غالباً شعار الإشعاع أو ملصق أو رقم تسلسلي. أما المصدر "
                         "نفسه فكبسولة معدنية صغيرة، من حجم قلم رصاص إلى حجم حبة أرز، وقد يكون أُخرج من حاويته.",
        "sh_do": "للشرطة والمستجيبين الأوائل",
        "sh_do_list": [
            "لا تلمس أي حاوية أو جسم معدني مشبوه ولا ترفعه ولا تفتحه، ولا تضعه أبداً في جيب أو سيارة.",
            "أبعد الجميع 30 م على الأقل عن المصدر المشتبه به، و300–400 م إذا كان هناك حريق أو انفجار أو خطر انتشار.",
            "إنقاذ الأرواح أولاً: لا يُؤخَّر الإنقاذ والإسعاف بسبب الإشعاع.",
            "سجّل أسماء كل من لمس الجسم وأبقهم متاحين للفحص الطبي (احمرار الجلد أو حروق، غثيان، قيء).",
            "أبلغ مؤسسة الطاقة الذرية الليبية فوراً واذكر مرجع الحادثة.",
        ],
        "sh_outcome": "النتيجة", "sh_closed": "أُغلقت في {when} بواسطة {who}",
        "sh_map": "الدائرة الحمراء: آخر موقع معروف.", "sh_map_facility": "النقطة الأخرى هي المنشأة الحائزة.",
        "sh_map_rounded": "الدائرة عند الإحداثيات المقرّبة المكتوبة أعلاه، لا عند المكان الدقيق.",
        "sh_calls": "أرقام الاتصال", "sh_name": "الجهة", "sh_number": "رقم الهاتف",
        "sh_rpo": "مسؤول الوقاية من الإشعاع في المنشأة",
        "sh_blank": ["الشرطة", "الدفاع المدني", "الإسعاف"],
        "sh_signed": "التسليم والاستلام", "sh_step": "", "sh_who": "الاسم والصفة", "sh_sign": "التوقيع",
        "sh_when": "التاريخ والوقت", "sh_made": "أعدّ الورقة", "sh_got": "استلمها",
    },
}


def t(key: str, **kw):
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw and isinstance(v, str) else v


def ref(inc) -> str:
    return f"INC-{inc['id']:04d}"


def ago(discovered: str, now: datetime | None = None) -> str:
    minutes = max(0, int(((now or datetime.now()) - datetime.fromisoformat(discovered)).total_seconds() // 60))
    if minutes < 60:
        return counted(minutes, "minute")
    if minutes < 48 * 60:
        return counted(minutes // 60, "hour")
    return counted(minutes // (24 * 60), "day")


def category_now(inc, on: date | None = None):
    """Category result of the missing source today (None for an unknown nuclide)."""
    if inc["nuclide"] not in NUCLIDES:
        return None
    return category_of(inc["nuclide"], inc["activity"], inc["unit"], date.fromisoformat(inc["ref_date"]),
                       on or date.today())


def _when(text: str) -> str:
    return text.replace("T", " ")[:16]


def place(inc) -> Facility:
    """The last known location as a facility-like point (map, response plan)."""
    return Facility(name=f"{ref(inc)} {inc['nuclide']} {inc['serial']}".strip(), lat=inc["lat"], lon=inc["lon"])


def card_html(inc) -> str:
    """Hover card of the pulsing marker."""
    cat = category_now(inc)
    return (f"<b style='color:{BANNER_BG}'>{ref(inc)} — {enum(inc['kind'])}</b><br>"
            f"<b>{escape(inc['nuclide'])} {escape(inc['serial'] or '—')}</b>"
            + (f" · {tr('col_cat')} {cat.category}" if cat else "")
            + f"<br>{escape(inc['facility'])}<br>{t('rep_discovered')} {_when(inc['discovered'])}"
            + (f"<br>{escape(inc['location_note'])}" if inc["location_note"] else ""))


def _coord_spin(lo: float, hi: float) -> QDoubleSpinBox:
    s = DoubleSpinBox()
    s.setDecimals(5)
    s.setRange(lo, hi)
    s.setSingleStep(0.001)
    plain_number(s)
    return s


# ====================================================================== report
class ReportIncidentDialog(ResizableDialog):
    """Not modal, so the map stays usable to pick the last known location.

    Facility, source and event start empty (only the facility selected in the main window is kept):
    the emergency cannot be started with something nobody chose."""

    def __init__(self, window, facility_id: int | None = None):
        super().__init__(window)
        self.win = window
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(t("rep_title"))
        self.resize(scaled(900), scaled(650))
        self.facs = [f for f, _ in window.items if held(f.sources)]
        self.last_loc = {(r["serial"], r["nuclide"]): r for r in window.db.last_locations()}
        self._proposed = ("", "")  # the coordinates that came from the list of places
        lay = form_layout(self, t("rep_title"))
        intro = muted_label(t("rep_intro"))
        lay.addWidget(intro)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        lay.addWidget(FormScroll(body), 1)
        self.facility = QComboBox()
        for f in self.facs:
            self.facility.addItem(f"{f.name} — {f.city}" if f.city else f.name, f.id)
        self.facility.setPlaceholderText(t("rep_choose_facility"))
        self.source = QComboBox()
        self.kind = QButtonGroup(self)
        kinds = QHBoxLayout()
        kinds.setSpacing(18)
        kinds.setContentsMargins(0, 6, 0, 0)
        for i, k in enumerate(MISSING_STATUS):
            b = QRadioButton(enum(k))
            self.kind.addButton(b, i)
            kinds.addWidget(b)
        kinds.addStretch()
        self.discovered = DateField(QDateTime.currentDateTime(), time=True)
        self.discovered.setMaximumDateTime(QDateTime.currentDateTime().addSecs(300))
        self.where = QComboBox()
        self.lat = _coord_spin(19, 34)
        self.lon = _coord_spin(9, 26)
        self.pick = QPushButton(t("rep_pick"))
        self.pick.setAutoDefault(False)
        self.pick.clicked.connect(self.start_pick)
        self.where_note = QLineEdit()
        self.circumstances = QPlainTextEdit()
        align_text(self.circumstances)
        self.circumstances.setTabChangesFocus(True)
        self.circumstances.setMinimumHeight(scaled(58))
        self.circumstances.setMaximumHeight(scaled(84))
        self.reported_to = QLineEdit()
        self.reported_to.setPlaceholderText(t("rep_to_ph"))
        self.mark = QCheckBox(t("rep_mark"))
        self.mark.setChecked(True)
        card, box = form_card()
        box.addLayout(field_grid([[(Field(t("rep_facility"), self.facility), 1),
                                   (Field(t("rep_source"), self.source), 1)],
                                  [(Field(t("rep_kind"), kinds), 1),
                                   (Field(t("rep_discovered"), self.discovered), 1)]], 2))
        column.addWidget(card)
        card, box = form_card()
        box.addLayout(field_grid([[(Field(t("rep_where"), self.where), 4), (Field(t("rep_lat"), self.lat), 2),
                                   (Field(t("rep_lon"), self.lon), 2), (Field("", self.pick), 2)],
                                  [(Field(t("rep_where_note"), self.where_note), 10)]], 10))
        column.addWidget(card)
        self.place_card = card
        card, box = form_card()
        box.addLayout(field_grid([[(Field(t("rep_circ"), self.circumstances), 1),
                                   (Field(t("rep_to"), self.reported_to), 1)]], 2))
        box.addWidget(self.mark)
        column.addWidget(card, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.Ok)
        self.ok.setText(t("rep_ok"))
        self.ok.setObjectName("DangerCommand")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.left = muted_label()  # why the red button does not work yet
        foot = QHBoxLayout()
        foot.addWidget(self.left, 1)
        foot.addWidget(self.buttons)
        lay.addLayout(foot)
        self.facility.currentIndexChanged.connect(self._facility_changed)
        self.source.currentIndexChanged.connect(self._fill_where)
        self.where.currentIndexChanged.connect(self._where_changed)
        self.kind.idToggled.connect(lambda *_: self._show_left())
        self.facility.setCurrentIndex(self.facility.findData(facility_id))  # -1: nothing chosen
        self._facility_changed()
        if not self.facs:
            intro.setText(t("rep_none"))

    def continue_from(self, old: ReportIncidentDialog) -> None:
        """Take over what was typed before the theme, the language or the text size changed."""
        self.facility.setCurrentIndex(old.facility.currentIndex())
        self.source.setCurrentIndex(old.source.currentIndex())
        if old.kind.checkedButton():
            self.kind.button(old.kind.checkedId()).setChecked(True)
        self.where.setCurrentIndex(old.where.currentIndex())
        for name in ("lat", "lon"):
            getattr(self, name).lineEdit().setText(getattr(old, name).lineEdit().text())
        for name in ("discovered", "where_note", "reported_to"):
            getattr(self, name).setText(getattr(old, name).text())
        self.circumstances.setPlainText(old.circumstances.toPlainText())
        self.mark.setChecked(old.mark.isChecked())

    def fac(self) -> Facility | None:
        fid = self.facility.currentData()
        return next((f for f in self.facs if f.id == fid), None)

    def src(self):
        f = self.fac()
        sid = self.source.currentData()
        return next((s for s in f.sources if s.id == sid), None) if f else None

    def _facility_changed(self, *_) -> None:
        f = self.fac()
        self.source.blockSignals(True)
        self.source.clear()
        for s in held(f.sources) if f else []:
            self.source.addItem(f"{s.nuclide} · {s.label or '—'} · {s.activity:g} {s.unit} ({s.ref_date}) · "
                                f"{enum(s.status)}", s.id)
        self.source.setPlaceholderText(t("rep_choose_source" if f else "rep_choose_first"))
        self.source.setCurrentIndex(0 if self.source.count() == 1 else -1)  # the only one there is
        self.source.setEnabled(f is not None)
        self.source.blockSignals(False)
        self.place_card.setEnabled(f is not None)
        self.mark.setEnabled(bool(f and not f.incidents))
        self.mark.setChecked(True)
        self._fill_where()

    def _show_left(self) -> None:
        """The red button works once facility, source and event are chosen; until then say what is left."""
        chosen = (("rep_facility", self.fac()), ("rep_source", self.src()), ("rep_kind", self.kind.checkedButton()))
        left = [t(key).rstrip(":") for key, value in chosen if value is None]
        self.ok.setEnabled(not left)
        self.left.setText(t("rep_left", what=("، " if is_rtl() else ", ").join(left)) if left and self.facs else "")

    def _own_place(self) -> bool:
        """Did the user type a place or pick it on the map? Then no other choice may replace it."""
        return bool(self.where.count()) and self.where.currentData() is None \
            and (self.lat.text(), self.lon.text()) != self._proposed

    def _fill_where(self, *_) -> None:
        f, s, own = self.fac(), self.src(), self._own_place()
        self.where.blockSignals(True)
        self.where.clear()
        if f:
            self.where.addItem(t("loc_facility"), (f.lat, f.lon))
            keys = [(name, s.nuclide) for name in (s.label, s.serial.strip())] if s and s.mobile else []
            row = next((self.last_loc[k] for k in keys if k in self.last_loc), None)
            if row is not None and row["lat"] is not None:
                self.where.addItem(ltr_dates(t("loc_last", d=_when(row["ts"]))), (row["lat"], row["lon"]))
                self.where.setCurrentIndex(1)  # a mobile source: where it was last used
            self.where.addItem(t("loc_other"), None)
            if own:
                self.where.setCurrentIndex(self.where.count() - 1)
        self.where.blockSignals(False)
        self._where_changed()
        self._show_left()

    def _where_changed(self, *_) -> None:
        pos = self.where.currentData()
        if pos is not None:
            self.lat.setValue(pos[0])
            self.lon.setValue(pos[1])
            self._proposed = self.lat.text(), self.lon.text()
        for w in (self.lat, self.lon):
            w.setEnabled(pos is None)
            if self.fac() is None:
                w.clear()  # no place yet

    # ---- picking on the map: this window steps aside, it would cover nearly all of it
    def start_pick(self) -> None:
        self.hide()
        self.win.start_pick(self.set_location, t("pick_status"), self._come_back)

    def set_location(self, lat: float, lon: float) -> None:
        if not (self.lat.minimum() <= lat <= self.lat.maximum() and self.lon.minimum() <= lon <= self.lon.maximum()):
            self._come_back()  # the fields would take the nearest place inside the area, without a word
            QMessageBox.warning(self, t("rep_title"), tr("err_coords"))
            return
        self.where.setCurrentIndex(self.where.count() - 1)
        self.lat.setValue(round(lat, 5))
        self.lon.setValue(round(lon, 5))
        self._come_back()

    def _come_back(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def accept(self) -> None:
        f, s = self.fac(), self.src()
        if not self.ok.isEnabled() or f is None or s is None or not inputs_ok(self):
            return
        if not may_save(self.win.session, self):
            return
        kind = MISSING_STATUS[self.kind.checkedId()]
        when = self.discovered.dateTime().toPython()
        try:
            iid = self.win.db.report_incident(
                f, s, kind, when, self.lat.value(), self.lon.value(),
                location_note=self.where_note.text().strip(),
                circumstances=self.circumstances.toPlainText().strip(),
                reported_to=self.reported_to.text().strip(),
                mark_incidents=self.mark.isChecked() and self.mark.isEnabled())
        except ValueError as e:  # the register changed meanwhile
            QMessageBox.warning(self, t("rep_title"), str(e))
            return
        self.incident_id = iid
        self.win.refresh(select_id=f.id)
        if not self.win.session.store.dirty:  # else the user was told that it is not in the file
            self.win.flash(t("reported", ref=f"INC-{iid:04d}"), 15000)
        super().accept()


# ====================================================================== close
class CloseIncidentDialog(ResizableDialog):
    def __init__(self, window, inc):
        super().__init__(window)
        self.win = window
        self.inc = inc
        self.setWindowTitle(t("cl_title", ref=ref(inc)))
        self.resize(scaled(600), scaled(520))
        lay = form_layout(self, self.windowTitle())
        head = QLabel(f"<b>{enum(inc['kind'])}</b> · {escape(inc['nuclide'])} · "
                      f"{escape(inc['serial'] or '—')}<br>{escape(inc['facility'])}")
        lay.addWidget(head)
        card, box = form_card()
        self.found = QRadioButton(t("cl_found"))
        self.found.setChecked(True)
        self.written_off = QRadioButton(t("cl_written_off"))
        box.addWidget(self.found)
        self.lat = _coord_spin(19, 34)
        self.lon = _coord_spin(9, 26)
        self.lat.setValue(inc["lat"])
        self.lon.setValue(inc["lon"])
        self.status_after = QComboBox()
        for st in SOURCE_STATUS:
            self.status_after.addItem(enum(st), st)
        self.status_after.setCurrentIndex(SOURCE_STATUS.index("stored"))
        self.found_box = QWidget()
        grid = field_grid([[(Field(t("cl_lat"), self.lat), 1), (Field(t("cl_lon"), self.lon), 1),
                            (Field(t("cl_status"), self.status_after), 1)]], 3)
        grid.setContentsMargins(scaled(24), 0, scaled(24), 0)
        self.found_box.setLayout(grid)
        box.addWidget(self.found_box)
        box.addWidget(self.written_off)
        hint = muted_label(t("cl_written_off_hint"))
        hint.setContentsMargins(scaled(24), 0, scaled(24), 0)
        box.addWidget(hint)
        lay.addWidget(card)
        self.note = QPlainTextEdit()
        align_text(self.note)
        self.note.setTabChangesFocus(True)
        lay.addWidget(field_label(t("cl_note"), self.note))
        lay.addWidget(self.note, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(t("cl_ok"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.found.toggled.connect(self.found_box.setEnabled)

    def accept(self) -> None:
        note = self.note.toPlainText().strip()
        if not note:
            QMessageBox.warning(self, self.windowTitle(), t("cl_note_missing"))
            return
        if not inputs_ok(self) or not may_save(self.win.session, self):
            return
        found = self.found.isChecked()
        self.win.db.close_incident(
            self.inc["id"], "found" if found else "written_off", note,
            found_lat=self.lat.value() if found else None, found_lon=self.lon.value() if found else None,
            status_after=self.status_after.currentData())
        self.win.refresh()
        if not self.win.session.store.dirty:
            self.win.flash(t("closed_msg", ref=ref(self.inc)), 10000)
        super().accept()


# ====================================================================== sheet
def sheet_html(window, inc, decimals: int | None) -> str:
    """The incident sheet: what is missing, where, and what responders must do."""
    rtl = is_rtl()
    lat, lon = inc["lat"], inc["lon"]
    if decimals is not None:
        lat, lon = round(lat, decimals), round(lon, decimals)
    nd = 5 if decimals is None else decimals
    cat = category_now(inc)
    align = "right" if rtl else "left"

    def ltr(text: str) -> str:  # numbers, units and dates keep their order in Arabic
        return _ltr(text, align)

    def rows(pairs) -> str:
        return "".join(f"<tr><td width='34%'><b>{k}</b></td><td>{v}</td></tr>" for k, v in pairs if v != "")

    def lines(*parts: str) -> str:  # room to write by hand
        return "<tr>" + "".join(f"<td>{p or '<br>'}<br></td>" for p in parts) + "</tr>"

    table = f"<table class='grid' width='100%' cellspacing='0' cellpadding='4' align='{align}'>"
    state = t(f"st_{inc['state']}")
    out = [f"<h2 style='color:{BANNER_BG}'>{t('sh_title')} — {ref(inc)}</h2>",
           table + rows([
               (t("sh_state"), f"<b>{state}</b>"), (t("sh_kind"), f"<b>{enum(inc['kind'])}</b>"),
               (t("sh_discovered"), ltr(_when(inc["discovered"]))),
               (t("sh_reported_by"), ltr(f"{escape(inc['user'])} · {_when(inc['ts'])}")),
               (t("sh_facility"), escape(inc["facility"])),
           ]) + "</table>",
           f"<h3>{t('sh_source')}</h3>"]
    src = [(t("sh_nuclide"), escape(inc["nuclide"])), (t("sh_serial"), escape(inc["serial"] or "—")),
           (t("sh_form"), enum(inc["form"])),
           (t("sh_cert"), ltr(f"{inc['activity']:g} {escape(inc['unit'])} ({inc['ref_date']})"))]
    if cat is not None:
        meaning = cat_text("c_meaning")[cat.category - 1]
        src += [(t("sh_today", d=date.today().isoformat()),
                 ltr(f"{cat.tbq_today:.4g} TBq ({cat.tbq_today / 0.037:.4g} Ci)")),
                (t("sh_ad"), f"{cat.ad:.3g}"),
                (t("sh_cat"), f"<b>{cat.category}</b> — {meaning}")]
    out.append(table + rows(src) + "</table>")
    out.append(f"<h3>{t('sh_where')}</h3>")
    out.append(table + rows([
        (t("sh_coords"), ltr(f"{lat:.{nd}f}° N, {lon:.{nd}f}° E")),
        (t("sh_note"), escape(inc["location_note"])),
        (t("sh_circ"), escape(inc["circumstances"]).replace("\n", "<br>")),
        (t("sh_to"), escape(inc["reported_to"])),
    ]) + "</table>")
    if inc["state"] == "open":
        where = t("sh_map_rounded") if decimals is not None else t("sh_map_facility") if _away(window, inc) else ""
        out.append(f"<p align='center'><img src='place' width='620'></p><p class='small'>{t('sh_map')} {where}</p>")
    if inc["state"] != "open":
        out.append(f"<h3>{t('sh_outcome')}</h3>")
        out.append(f"<p>{t('sh_closed', when=_when(inc['closed']), who=escape(inc['closed_by']))}<br>"
                   f"{escape(inc['outcome_note']).replace(chr(10), '<br>')}</p>")
    # the facts and their map on the first page; what to do, whom to call and the signatures on the next
    turn = " style='page-break-before: always'" if inc["state"] == "open" else ""
    out.append(f"<h3{turn}>{t('sh_do')}</h3><ol>" + "".join(f"<li>{x}</li>" for x in t("sh_do_list")) + "</ol>")
    out.append(f"<h3>{t('sh_cordons')}</h3><ul>"
               + "".join(f"<li>{tr(f'cordon_{k}')}</li>" for k in CORDONS) + "</ul>")
    out.append(f"<h3>{t('sh_looks')}</h3><p>{t('sh_looks_text')}</p>")
    # a telephone number reads from the left, also when its parts are apart
    calls = [(escape(name), f"\u2066{escape(number)}\u2069") for name, number in contacts(window.db)]
    calls = [(t("sh_rpo"), "<br>"), *(calls or [(name, "<br>") for name in t("sh_blank")])]
    out.append(f"<h3>{t('sh_calls')}</h3>" + paper.grid(
        [t("sh_name"), t("sh_number")], [f"<tr><td>{n}</td><td>{v}</td></tr>" for n, v in calls], widths=(55, 45)))
    out.append(f"<h3>{t('sh_signed')}</h3>" + paper.grid(
        [t(k) for k in ("sh_step", "sh_who", "sh_sign", "sh_when")],
        [lines(t("sh_made"), "", "", ""), lines(t("sh_got"), "", "", "")], widths=(16, 36, 26, 22)))
    return "".join(out)


CONTACTS_KEY = "emergency_contacts"


def contacts(db) -> list[tuple[str, str]]:
    """Who to call in an emergency and the telephone number, from the settings."""
    try:
        return [(str(name), str(number)) for name, number in json.loads(db.get_setting(CONTACTS_KEY) or "[]")]
    except (TypeError, ValueError):
        return []


def _away(window, inc) -> bool:
    """The source was last seen somewhere else than at its facility."""
    found = window._find(inc["facility_id"])
    return bool(found) and haversine_m(inc["lat"], inc["lon"], found[0].lat, found[0].lon) > 200


def place_map(window, inc, decimals: int | None) -> QImage:
    """The surroundings of the last known location, up to the nearest town; with rounded coordinates
    nothing on it tells the exact place."""
    lat, lon = inc["lat"], inc["lon"]
    radius = 3000.0
    view = RiskMapView()
    view.resize(780, 380)
    view.legend = False
    for name in ("population", "sites", "mobile"):
        view.set_layer(name, False)
    if decimals is not None:
        lat, lon = round(lat, decimals), round(lon, decimals)
        radius = max(radius, 111_000 * 10.0 ** -decimals)
    elif found := window._find(inc["facility_id"]):
        view.set_facilities([found])
        radius = max(radius, 1.2 * haversine_m(lat, lon, found[0].lat, found[0].lon))
    view.set_incidents([(inc["id"], lat, lon, "")])
    radius = max(radius, 1.2 * nearest_place(lat, lon)[1])
    view.zoom_to(Facility(name="", lat=lat, lon=lon), min(radius, 150_000))
    for b in (view.home_button, view.zoom_in_button, view.zoom_out_button):
        b.hide()
    return paper.picture(view)


def sheet_document(window, inc, decimals: int | None) -> QTextDocument:
    with theme.forced("light"):
        images = {"place": place_map(window, inc, decimals)} if inc["state"] == "open" else {}
        return paper.document(paper.head(window) + sheet_html(window, inc, decimals), images=images)


def _ask_precision(parent) -> int | None | bool:
    options = ExportOptionsDialog(parent, hint=tr("details_print_hint"), ok_text=tr("details_continue"))
    if not options.exec():
        return False
    return options.coordinate_decimals


def _log(window, action: str, target: str, inc, decimals: int | None) -> None:
    window.db.log(action, target, json.dumps({
        "incident": ref(inc), "coordinates": "exact" if decimals is None else "rounded",
        "decimal_places": decimals}, sort_keys=True, ensure_ascii=False))


def _may_print(parent, window) -> bool:
    if window.can("export"):
        return True
    QMessageBox.information(parent, t("b_sheet"), window.why_not("export"))
    return False


def print_sheet(parent, window, inc) -> None:
    if not _may_print(parent, window):
        return
    decimals = _ask_precision(parent)
    if decimals is False:
        return
    printer = paper.preview(parent, t("b_print"), f"{t('sh_title')} — {ref(inc)}", sheet_document(window, inc, decimals))
    if printer:
        _log(window, "incident_print", printer, inc, decimals)


def save_sheet_pdf(parent, window, inc, path: Path | None = None, decimals: int | None | bool = False) -> None:
    """``path`` / ``decimals`` given (tests) skip the questions."""
    if not _may_print(parent, window):
        return
    if decimals is False:
        decimals = _ask_precision(parent)
        if decimals is False:
            return
    paper.save(parent, t("b_pdf"), f"{t('sh_title')} — {ref(inc)}", window.db.path.with_name(f"{ref(inc)}.pdf"),
               lambda: sheet_document(window, inc, decimals),
               lambda p: _log(window, "incident_pdf", p.name, inc, decimals), path=path)


# ====================================================================== register
class IncidentsPage(Page):
    COLS = ("c_ref", "c_state", "c_kind", "c_source", "c_facility", "c_discovered", "c_closed")

    def __init__(self, window, select: int | None = None):
        super().__init__(window)
        self.head.addWidget(heading_label(t("reg_title")))
        self.head.addStretch(1)
        self.b_all = QPushButton(t("b_all_map"))
        self.b_all.clicked.connect(lambda: show_on_map(self.win))
        self.head.addWidget(self.b_all)
        table = plain_table([t(c) for c in self.COLS], stretch=4)
        table.setAccessibleName(t("reg_title"))
        self.add_table(table, t("reg_empty"))

        self.side = SidePanel()
        self.b_response = QPushButton(t("b_response"))
        self.b_response.setObjectName("PrimaryCommand")
        self.b_map = QPushButton(t("b_map"))
        self.b_print = QPushButton(t("b_print"))
        self.b_pdf = QPushButton(t("b_pdf"))
        self.b_close = QPushButton(t("b_close"))
        self.b_map.clicked.connect(lambda: show_on_map(self.win, self.current()))
        self.b_response.clicked.connect(lambda: response(self.win, self.current()))
        self.b_print.clicked.connect(lambda: print_sheet(self, self.win, self.current()))
        self.b_pdf.clicked.connect(lambda: save_sheet_pdf(self, self.win, self.current()))
        self.b_close.clicked.connect(self._close_incident)
        for row in ((self.b_response,), (self.b_map,), (self.b_print, self.b_pdf), (self.b_close,)):
            self.side.add_commands(*row)
        self.body.addWidget(self.side, 1)
        self.table.itemSelectionChanged.connect(self._update_side)
        self.fill(select)

    def refresh(self) -> None:
        self.fill()

    def fill(self, select: int | None = None) -> None:
        if select is None and self.current() is not None:
            select = self.current()["id"]
        self.rows = list(self.win.db.incidents())
        with bulk_fill(self.table):
            self.table.setRowCount(len(self.rows))
            for r, inc in enumerate(self.rows):
                closed = "" if inc["state"] == "open" else _when(inc["closed"])
                vals = (ref(inc), t(f"st_{inc['state']}"), enum(inc["kind"]),
                        f"{inc['nuclide']} {inc['serial'] or '—'}", inc["facility"], _when(inc["discovered"]), closed)
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(ltr_dates(v))
                    if c == 0:
                        strong(it, self.table)
                    if c == 1:
                        risk_gauge.set_tone(it, STATE_TONES[inc["state"]])
                    self.table.setItem(r, c, it)
        target = next((i for i, inc in enumerate(self.rows) if inc["id"] == select), 0 if self.rows else -1)
        if target >= 0:
            self.table.setCurrentCell(target, 0)
        self.show_empty()
        n_open = sum(inc["state"] == "open" for inc in self.rows)
        self.count.setText(t("reg_count", n=len(self.rows), open=n_open))
        allow(self.b_all, "" if n_open else t("none_open"))
        self._update_side()

    def current(self):
        r = self.table.currentRow()
        rows = getattr(self, "rows", [])
        return rows[r] if 0 <= r < len(rows) else None

    def _update_side(self) -> None:
        inc = self.current()
        nothing = "" if inc is not None else tr("why_row")
        for b in (self.b_map, self.b_response):
            allow(b, nothing)
        for b in (self.b_print, self.b_pdf):
            allow(b, self.win.why_not("export") or nothing)
        closed = t("is_closed") if inc is not None and inc["state"] != "open" else ""
        allow(self.b_close, self.win.why_not("close_incident") or nothing or closed)
        self.side.text.setText(rtl_html(self._side_html(inc)) if inc is not None else "")

    @staticmethod
    def _side_html(inc) -> str:
        """What happened, to which source, and how it ended (the exact place is on the map and the sheet)."""
        cat = category_now(inc)
        state = f"<b style='color:{theme.css('tone_' + STATE_TONES[inc['state']])}'>{t('st_' + inc['state'])}</b>"
        when = _when(inc["discovered"])
        if inc["state"] == "open":
            when += "<br>" + facility_panel.muted(t("since", ago=ago(inc["discovered"])))
        out = [facility_panel.heading(f"{ref(inc)} — {enum(inc['kind'])}", 13), f"<p style='margin:0 0 8px 0'>{state}</p>",
               facility_panel.rows((
            (t("sh_nuclide"), f"<b>{escape(inc['nuclide'])}</b>"), (t("sh_serial"), escape(inc["serial"] or "—")),
            (t("sh_cat"), str(cat.category) if cat else "—"), (t("c_facility"), escape(inc["facility"])),
            (t("c_discovered"), when)))]
        for key, value in (("sh_note", inc["location_note"]), ("sh_circ", inc["circumstances"]),
                           ("sh_to", inc["reported_to"])):
            if value:
                text = escape(value).replace("\n", "<br>")
                out.append(facility_panel.heading(t(key)) + f"<p style='margin:2px 0'>{text}</p>")
        if inc["state"] != "open":
            closed = t("sh_closed", when=_when(inc["closed"]), who=escape(inc["closed_by"]))
            outcome = escape(inc["outcome_note"]).replace("\n", "<br>")
            out.append(facility_panel.heading(t("sh_outcome")) + f"<p style='margin:2px 0'>{closed}<br>{outcome}</p>")
        return "".join(out)

    def _close_incident(self) -> None:
        inc = self.current()
        if inc is not None and CloseIncidentDialog(self.win, inc).exec():
            self.fill(inc["id"])


# ====================================================================== actions
def show_on_map(window, inc=None) -> None:
    """One incident (or all the open ones) on the map."""
    window.tabs.setCurrentWidget(window.map)
    if inc is not None:
        window.map.zoom_to(place(inc), 3000)
    else:
        window.map.fit_incidents()


def response(window, inc) -> None:
    if inc is None:
        return
    from .response_dialog import ResponseDialog
    dlg = ResponseDialog(window, place(inc))
    dlg.show()


def incident_menu(window, iid: int, global_pos) -> None:
    inc = window.db.incident(iid)
    if inc is None:
        return
    menu = QMenu(window)
    menu.addAction(t("b_response"), lambda: response(window, inc))
    a = menu.addAction(t("b_sheet"), lambda: print_sheet(window, window, inc))
    a.setEnabled(window.can("export"))
    menu.addAction(t("b_register"), lambda: window.show_incidents(iid))
    a = menu.addAction(t("b_close"), lambda: CloseIncidentDialog(window, inc).exec())
    a.setEnabled(window.can("close_incident"))
    menu.exec(global_pos)


class EmergencyBanner(QFrame):
    """Red strip across the main window while any incident is open."""

    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setObjectName("emergency_banner")
        self.setStyleSheet(f"QFrame#emergency_banner {{ background:{BANNER_BG}; }}"
                           "QFrame#emergency_banner QLabel { color:white; font-weight:bold; }"
                           "QFrame#emergency_banner QPushButton { background:transparent; color:white;"
                           " border:1px solid rgba(255,255,255,150); border-radius:7px; padding:5px 12px; }"
                           "QFrame#emergency_banner QPushButton:hover { background:rgba(255,255,255,40); }"
                           "QFrame#emergency_banner QPushButton:focus { border:2px solid white; }"
                           "QFrame#emergency_banner QPushButton#banner_first { background:white; color:#8e1f1b;"
                           " font-weight:bold; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 5, 10, 5)
        self.label = QLabel()
        self.label.setWordWrap(True)
        lay.addWidget(self.label, 1)
        self.b_map = QPushButton(t("b_map"))
        self.b_map.setObjectName("banner_first")
        self.b_response = QPushButton(t("b_response"))
        self.b_sheet = QPushButton(t("b_sheet"))
        self.b_register = QPushButton(t("b_register"))
        self.b_close = QPushButton(t("b_close"))
        self.b_map.clicked.connect(lambda: show_on_map(self.win, self.only()))
        self.b_response.clicked.connect(lambda: response(self.win, self.only()))
        self.b_sheet.clicked.connect(lambda: print_sheet(self.win, self.win, self.only()))
        self.b_register.clicked.connect(lambda: self.win.show_incidents(self.open[0]["id"] if self.open else None))
        self.b_close.clicked.connect(self._close_incident)
        for b in (self.b_map, self.b_response, self.b_sheet, self.b_register, self.b_close):
            b.setCursor(Qt.PointingHandCursor)
            lay.addWidget(b)
        self.open: list = []
        self.timer = QTimer(self)  # keeps "N min ago" current
        self.timer.setInterval(60 * 1000)
        self.timer.timeout.connect(self._text)
        self.setVisible(False)

    def only(self):
        return self.open[0] if len(self.open) == 1 else None

    def update_from_db(self) -> None:
        self.open = list(self.win.db.incidents(open_only=True))
        self.setVisible(bool(self.open))
        if self.open:
            self.timer.start()
        else:
            self.timer.stop()
        one = len(self.open) == 1
        self.b_response.setVisible(one)
        self.b_sheet.setVisible(one and self.win.can("export"))
        self.b_close.setVisible(one and self.win.can("close_incident"))
        self._text()

    def _text(self) -> None:
        if not self.open:
            self.label.clear()
            return
        if len(self.open) == 1:
            inc = self.open[0]
            cat = category_now(inc)
            self.label.setText("⚠ " + ltr_dates(t("banner_one", kind=enum(inc["kind"]), nuc=inc["nuclide"],
                                         sn=inc["serial"] or "—", cat=cat.category if cat else "—",
                                         when=_when(inc["discovered"]), ago=ago(inc["discovered"]),
                                         fac=inc["facility"])))
        else:
            items = "، ".join if is_rtl() else ", ".join
            self.label.setText("⚠ " + t("banner_many", n=counted(len(self.open), "open_incident"), list=items(
                f"{i['nuclide']} {i['serial'] or '—'} ({enum(i['kind'])})" for i in self.open)))

    def _close_incident(self) -> None:
        inc = self.only()
        if inc is not None:
            CloseIncidentDialog(self.win, inc).exec()
