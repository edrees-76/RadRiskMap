"""What the files of RAIS+ hold, compared with the register, before anything is saved.

The comparison is in rais/compare.py.  New facilities and sources, and what was changed in RAIS+ since
it was read the last time, are ticked already; the user decides about the rest."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
)

from ..core.model import Facility, Source
from ..db import RaisRecord
from ..geo import places
from ..rais.compare import Change, NewFacility, NewSource, Outcome, Plan, area_of, compare
from ..rais.reader import Problem, RaisData, RaisFacility, read, read_day
from .forms import Field, form_card, form_layout
from .i18n import enum, is_rtl, isolated, language, tr
from .import_dialog import _List, error_text, source_text
from .pages import muted_label, scaled
from .widgets import ResizableDialog, searchable

FILTER = " (*.xlsx *.xlsm *.csv)"
CHOICES = ("facilities", "sources", "changes")  # the tabs with boxes
_T = {
    "en": {
        "title": "Import from RAIS+",
        "intro": "Check what the files hold. Nothing is saved before you press “Import”.",
        "files": "Files",
        "kind_facility": "facilities: {n}",
        "kind_source": "sources: {n}",
        "kind_history": "states and places of sources: {n}",
        "kind_list": "list {name}: {n}",
        "add": "Add files...",
        "choose": "Choose the files of RAIS+",
        "order": "The files have dates such as {date}, which can be read in two ways. Which one is right?",
        "day_first": "The day first: {date}",
        "month_first": "The month first: {date}",
        "facilities": "new facilities",
        "sources": "new sources",
        "changes": "changes to take over",
        "here": "to be entered in RAIS+",
        "tab_facilities": "New facilities ({n})",
        "about_facilities": "These facilities are in RAIS+ but not in your register. Only ticked ones are "
        "imported. A facility needs a place on the map: choose its town if the files do not tell it.",
        "all_facilities": "Import all facilities whose place is known",
        "tab_sources": "New sources ({n})",
        "about_sources": "These sources are in RAIS+ but not in your register. Only ticked ones are imported.",
        "all_sources": "Import all of these sources",
        "tab_changes": "Changes in RAIS+ ({n})",
        "about_changes": "RAIS+ says something else about these than your register. A ticked change "
        "is taken over from RAIS+. Without a tick your value stays, and it is then listed as one to be "
        "entered in RAIS+.",
        "all_changes": "Take over all changes",
        "tab_here": "To be entered in RAIS+ ({n})",
        "about_here": "These values were changed in your register and not in RAIS+. Enter them there. The "
        "RAIS+ page has the whole list.",
        "tab_attention": "To look at ({n})",
        "about_attention": "The import changes nothing here. Look at each of these yourself.",
        "tab_problems": "Rows left out ({n})",
        "about_problems": "These rows could not be used. The other rows are imported all the same.",
        "tab_links": "Recognised ({n})",
        "about_links": "These facilities and sources are in both registers. The import only notes their RAIS+ "
        "number, by which they are found from now on.",
        "col_no": "Number",
        "col_facility": "Facility",
        "col_source": "Source",
        "col_place": "Place",
        "col_note": "Note",
        "col_about": "Facility or source",
        "col_what": "What differs",
        "col_ours": "In your register",
        "col_theirs": "In RAIS+",
        "col_where": "File and row",
        "col_why": "Reason",
        "col_known": "In both registers",
        "col_by": "Recognised by",
        "town": "{city} (town centre)",
        "address": "{city} (coordinates in the address)",
        "no_place": "Not known",
        "need_place": "Choose its town.",
        "home_needs_place": "Choose the town of its facility first.",
        "similar": "It may be the registered facility “{detail}”.",
        "facility_status": "Its status in RAIS+: {detail}.",
        "dropped": "It was left out before, or deleted from your register.",
        "no_sources": "These files have no source for it.",
        "nuclide_part": "Radionuclides that the program does not know are left out: {detail}.",
        "several": "It has several radionuclides and is assessed as the most dangerous one: {detail}.",
        "current": "This activity was calculated by RAIS+ for {detail}; it is not the one of the certificate.",
        "no_day": "The activity has no date: {detail} is used.",
        "lost": "Reported lost or stolen in RAIS+. If this is right, report it in the Emergency menu after the "
        "import.",
        "unsure": "Its status in RAIS+ is “{detail}”. It is imported as “in use”: check it.",
        "like": "A registered source of this facility is the same but for its serial number: {detail}. It may "
        "be the same source.",
        "what_status": "Status",
        "what_amount": "Activity",
        "what_serial": "Serial number",
        "what_moved": "Facility",
        "what_gone": "It left the facility",
        "what_name": "Name of the facility",
        "what_operator": "Operator of the facility",
        "side_there": "Changed in RAIS+ since the last import.",
        "side_both": "Changed in both registers: choose the right one.",
        "side_first": "Nobody knows which one is newer: choose the right one.",
        "side_empty": "Your register has none.",
        "row": "{name}, row {row}",
        "at": "registered here",
        "missing": "RAIS+ does not list it any more. It may have been deleted there.",
        "elsewhere": "Its address in RAIS+ was “{was}” and is now “{now}”. Check its place on the map.",
        "by_name": "the same name",
        "by_hand": "your choice",
        "by_serial": "the serial number",
        "by_amount": "radionuclide and activity, at the same facility",
        "p_not_rais": "Not a file of RAIS+, or no list that the program knows.",
        "p_unreadable": "The file cannot be opened. It has to be an Excel (xlsx) or CSV file without a password.",
        "p_activity": "Activity not understood: {detail}",
        "p_unit": "Unknown unit of activity: {detail}",
        "p_activity_unclear": "The activity can be read in two ways: {detail}",
        "p_date": "Date not understood: {detail}",
        "p_nuclide": "Radionuclide not known to the program: {detail}",
        "p_no_activity": "Without an activity: {detail}. Add the file “Sealed Sources”.",
        "p_zero": "The activity is zero: {detail}",
        "p_future": "The date is in the future: {detail}",
        "p_draft": "Only a draft in RAIS+: {detail}",
        "p_no_facility": "Nothing tells its facility: {detail}. Add the file “Sealed Source History”.",
        "nothing": "Nothing new to import. Press “Import” all the same: the program then knows what RAIS+ has.",
        "unticked": "Nothing is ticked. If you press “Import”, your register stays as it is, and the program "
        "knows what RAIS+ has.",
        "import": "Import",
        "town_button": "Choose the town...",
        "town_title": "Town of the facility",
        "town_text": "Where is “{name}”? It is placed at the centre of the town, and you can correct its place "
        "later.",
        "town_area": "The same town is used for all facilities of the district “{area}”.",
        "town_label": "Town",
        "link_button": "It is a registered facility...",
        "link_title": "Registered facility",
        "link_text": "Which facility of your register is “{name}”? Its data stay as they are; only its RAIS+ "
        "number is noted.",
        "link_label": "Facility",
        "tick_facility": "Import the facility {name}",
        "tick_source": "Import the source {name}",
        "tick_change": "Take over the change of {name}",
        "done": "The import is complete.",
        "done_facilities": "New facilities: {n}",
        "done_sources": "New sources: {n}",
        "done_changes": "Changes taken over: {n}",
        "done_links": "RAIS+ numbers noted: {n}",
        "done_here": "Not in RAIS+ yet, or different there: {n}. The RAIS+ page has the list.",
        "lists_kept": "The lists of values were read:\n{lists}\n\nThe files that you save for RAIS+ use them "
        "from now on.",
        "ActivityUnit": "activity units",
        "FacilityStatus": "facility statuses",
        "SourceStatus": "source statuses",
        "Practice": "practices",
        "Nuclide": "nuclides",
        "Region": "regions",
        "District": "districts",
        "ok": "OK",
    },
    "ar": {
        "title": "استيراد من RAIS+\u200e",
        "intro": "راجع ما في الملفات. لا يُحفظ شيء قبل الضغط على «استيراد».",
        "files": "الملفات",
        "kind_facility": "منشآت: {n}",
        "kind_source": "مصادر: {n}",
        "kind_history": "حالات المصادر وأماكنها: {n}",
        "kind_list": "قائمة {name}: {n}",
        "add": "إضافة ملفات...",
        "choose": "اختر ملفات RAIS+\u200e",
        "order": "في الملفات تواريخ مثل {date} تُقرأ بطريقتين. أيهما الصحيحة؟",
        "day_first": "اليوم أولاً: {date}",
        "month_first": "الشهر أولاً: {date}",
        "facilities": "منشآت جديدة",
        "sources": "مصادر جديدة",
        "changes": "تغييرات ستُؤخذ",
        "here": "تُدخَل في RAIS+\u200e",
        "tab_facilities": "منشآت جديدة ({n})",
        "about_facilities": "هذه المنشآت في RAIS+\u200e وليست في سجلك. تُستورد المنشآت المختارة فقط. تحتاج كل "
        "منشأة إلى موقع على الخريطة: اختر مدينتها إن لم تُذكر في الملفات.",
        "all_facilities": "استيراد كل المنشآت المعروف موقعها",
        "tab_sources": "مصادر جديدة ({n})",
        "about_sources": "هذه المصادر في RAIS+\u200e وليست في سجلك. تُستورد المصادر المختارة فقط.",
        "all_sources": "استيراد كل هذه المصادر",
        "tab_changes": "تغييرات في RAIS+\u200e\u200f ({n})",
        "about_changes": "تذكر RAIS+\u200e هنا شيئاً غير الذي في سجلك. التغيير الذي تختاره يُؤخذ من "
        "RAIS+\u200e. وما لا تختاره تبقى قيمته عندك، ثم يظهر في قائمة ما يُدخَل في RAIS+\u200e.",
        "all_changes": "أخذ كل التغييرات",
        "tab_here": "تُدخَل في RAIS+\u200e\u200f ({n})",
        "about_here": "هذه القيم غُيّرت في سجلك ولم تتغيّر في RAIS+\u200e. أدخلها هناك. القائمة كاملة في صفحة "
        "RAIS+\u200e.",
        "tab_attention": "للنظر فيها ({n})",
        "about_attention": "لا يغيّر الاستيراد شيئاً هنا. راجع كل ما في هذه القائمة بنفسك.",
        "tab_problems": "صفوف لم تُؤخذ ({n})",
        "about_problems": "تعذّر استخدام هذه الصفوف. أما بقية الصفوف فتُستورد.",
        "tab_links": "معروفة في السجلين ({n})",
        "about_links": "هذه المنشآت والمصادر موجودة في السجلين. يكتفي الاستيراد بتسجيل رقمها في RAIS+\u200e، "
        "وبه يعرفها البرنامج من الآن.",
        "col_no": "الرقم",
        "col_facility": "المنشأة",
        "col_source": "المصدر",
        "col_place": "الموقع",
        "col_note": "ملاحظة",
        "col_about": "المنشأة أو المصدر",
        "col_what": "ما اختلف",
        "col_ours": "في سجلك",
        "col_theirs": "في RAIS+\u200e",
        "col_where": "الملف والصف",
        "col_why": "السبب",
        "col_known": "في السجلين",
        "col_by": "عُرف من",
        "town": "{city} (مركز المدينة)",
        "address": "{city} (إحداثيات مكتوبة في العنوان)",
        "no_place": "غير معروف",
        "need_place": "اختر مدينتها.",
        "home_needs_place": "اختر مدينة منشأته أولاً.",
        "similar": "قد تكون هي المنشأة المسجّلة «{detail}».",
        "facility_status": "حالتها في RAIS+\u200e\u200f: {detail}.",
        "dropped": "لم تُؤخذ في مرة سابقة، أو حُذفت من سجلك.",
        "no_sources": "لا مصادر لها في هذه الملفات.",
        "nuclide_part": "لم تُؤخذ نظائر لا يعرفها البرنامج: {detail}.",
        "several": "فيه أكثر من نظير، ويُقيَّم بأخطرها: {detail}.",
        "current": "هذا نشاط حسبته RAIS+\u200e ليوم {detail}، وليس نشاط الشهادة.",
        "no_day": "ليس للنشاط تاريخ، فاستُخدم {detail}.",
        "lost": "أُبلغ في RAIS+\u200e عن فقدانه أو سرقته. إن كان ذلك صحيحاً فأبلغ عنه من قائمة «طوارئ» بعد "
        "الاستيراد.",
        "unsure": "حالته في RAIS+\u200e\u200f: {detail}. يُستورد «قيد الاستخدام»، فراجعه.",
        "like": "في هذه المنشأة مصدر مسجّل مثله لا يختلف إلا في الرقم التسلسلي: {detail}. قد يكون هو نفسه.",
        "what_status": "الحالة",
        "what_amount": "النشاط",
        "what_serial": "الرقم التسلسلي",
        "what_moved": "المنشأة",
        "what_gone": "خرج من المنشأة",
        "what_name": "اسم المنشأة",
        "what_operator": "الجهة المشغّلة",
        "side_there": "تغيّر في RAIS+\u200e بعد آخر استيراد.",
        "side_both": "تغيّر في السجلين: اختر الصحيح.",
        "side_first": "لا يُعرف أيهما الأحدث: اختر الصحيح.",
        "side_empty": "غير مسجّل عندك.",
        "row": "{name}، الصف {row}",
        "at": "مسجّل هنا",
        "missing": "لم يعد في قائمة RAIS+\u200e. ربما حُذف هناك.",
        "elsewhere": "كان عنوانها في RAIS+\u200e «{was}» وصار «{now}». راجع موقعها على الخريطة.",
        "by_name": "الاسم نفسه",
        "by_hand": "اختيارك",
        "by_serial": "الرقم التسلسلي",
        "by_amount": "النظير والنشاط في المنشأة نفسها",
        "p_not_rais": "ليس ملفاً من RAIS+\u200e، أو ليس فيه قائمة يعرفها البرنامج.",
        "p_unreadable": "تعذّر فتح الملف. يجب أن يكون ملف Excel (xlsx) أو CSV بلا كلمة مرور.",
        "p_activity": "النشاط غير مفهوم: {detail}",
        "p_unit": "وحدة النشاط غير معروفة: {detail}",
        "p_activity_unclear": "النشاط يُقرأ بطريقتين: {detail}",
        "p_date": "التاريخ غير مفهوم: {detail}",
        "p_nuclide": "نظير لا يعرفه البرنامج: {detail}",
        "p_no_activity": "بلا نشاط: {detail}. أضف ملف «مصادر مختومة».",
        "p_zero": "النشاط صفر: {detail}",
        "p_future": "التاريخ في المستقبل: {detail}",
        "p_draft": "ما زال مسودة في RAIS+\u200e\u200f: {detail}",
        "p_no_facility": "لا يُعرف في أي منشأة هو: {detail}. أضف ملف «تاريخ المصدر المختوم».",
        "nothing": "لا جديد للاستيراد. اضغط «استيراد» مع ذلك ليعرف البرنامج ما يوجد في RAIS+\u200e.",
        "unticked": "لم تختر شيئاً. إن ضغطت «استيراد» بقي سجلك كما هو، وعرف البرنامج ما يوجد في RAIS+\u200e.",
        "import": "استيراد",
        "town_button": "اختيار المدينة...",
        "town_title": "مدينة المنشأة",
        "town_text": "أين توجد «{name}»؟ توضع في مركز المدينة، ويمكنك تصحيح موقعها بعد ذلك.",
        "town_area": "تُستخدم المدينة نفسها لكل منشآت الحي أو البلدية «{area}».",
        "town_label": "المدينة",
        "link_button": "هي منشأة مسجّلة عندي...",
        "link_title": "المنشأة المسجّلة",
        "link_text": "أي منشأة في سجلك هي «{name}»؟ تبقى بياناتها كما هي، ويُسجَّل رقمها في RAIS+\u200e فقط.",
        "link_label": "المنشأة",
        "tick_facility": "استيراد المنشأة {name}",
        "tick_source": "استيراد المصدر {name}",
        "tick_change": "أخذ التغيير في {name}",
        "done": "تم الاستيراد.",
        "done_facilities": "منشآت جديدة: {n}",
        "done_sources": "مصادر جديدة: {n}",
        "done_changes": "تغييرات أُخذت: {n}",
        "done_links": "أرقام RAIS+\u200e سُجّلت: {n}",
        "done_here": "ما ليس في RAIS+\u200e بعد أو يختلف فيها: {n}. القائمة في صفحة RAIS+\u200e.",
        "lists_kept": "قُرئت قوائم القيم:\n{lists}\n\nستستخدمها من الآن الملفات التي تحفظها لـ RAIS+\u200e.",
        "ActivityUnit": "وحدات النشاط",
        "FacilityStatus": "حالات المنشآت",
        "SourceStatus": "حالات المصادر",
        "Practice": "الممارسات",
        "Nuclide": "النويدات",
        "Region": "الأقاليم",
        "District": "المناطق",
        "ok": "موافق",
    },
}


def t(key: str, **kw: object) -> str:
    return _T.get(language(), _T["en"])[key].format(**kw)


def number_text(no: str) -> str:
    """FAC/0001 keeps its order inside an Arabic text."""
    return f"\u2066{no}\u2069" if no else "\u2014"


def day_text(day: date) -> str:
    """A day with the name of its month: 3 April 2021."""
    month = QLocale(language()).standaloneMonthName(day.month)
    return f"{day.day} {month} {day.year}"


def where_text(p: Problem) -> str:
    """The file, and the row in it: "Sealed Sources.xlsx, row 7"."""
    name, _, row = p.where.rpartition(": ")
    return t("row", name=isolated(name), row=row) if name and row.isdigit() else isolated(p.where)


def problem_text(p: Problem) -> str:
    if p.key == "invalid":  # "SS/0001: message of the register"
        no, _, error = p.detail.partition(": ")
        return f"{number_text(no)}: {error_text(error)}"
    return t(f"p_{p.key}", detail=isolated(p.detail))


def change_texts(c: Change) -> tuple[str, str, str]:
    """(what differs, the value here, the value in RAIS+)."""
    what = t(f"what_{c.what}")
    s, fresh = c.source, c.fresh
    if isinstance(c.rais, RaisFacility):
        ours, theirs = getattr(c.facility, c.what), c.rais.name if c.what == "name" else c.rais.person
        return what, ours or "\u2014", theirs or "\u2014"
    if c.what == "status" and s and fresh:
        return what, enum(s.status), f"{enum(fresh.status)} ({isolated(getattr(c.rais, 'status', ''))})"
    if c.what == "serial" and s and fresh:
        return what, isolated(s.serial) if s.serial else "\u2014", isolated(fresh.serial)
    if c.what == "amount" and s and fresh:
        return what, amount_line(s), amount_line(fresh)
    if c.what == "moved":
        target = c.target.facility if isinstance(c.target, NewFacility) else c.target
        return what, c.facility.name, target.name if target else getattr(c.rais, "facility", "")
    return what, t("at"), isolated(getattr(c.rais, "status", ""))


def amount_line(s: Source) -> str:
    parts = (s.nuclide, f"{s.activity:g} {s.unit}", s.ref_date.isoformat())
    return " · ".join(f"\u2066{p}\u2069" for p in parts)


def choose_files(parent, start: str) -> list[Path]:
    chosen, _ = QFileDialog.getOpenFileNames(parent, t("choose"), start, tr("reg_filter") + FILTER)
    return [Path(p) for p in chosen]


class ChoiceDialog(QDialog):
    """One choice from a long list, which can also be typed."""

    def __init__(self, parent, title: str, text: str, label: str, names: Sequence[str], at: int = -1):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = form_layout(self, title, text)
        self.box = QComboBox()
        self.box.addItems(list(names))
        self.box.setMinimumWidth(scaled(380))
        self.box.setCurrentIndex(at)
        searchable(self.box)
        if at < 0:
            self.box.setEditText("")
        lay.addWidget(Field(label, self.box))
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t("ok"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("btn_cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.box.editTextChanged.connect(self._check)
        self._check()

    def chosen(self) -> int:
        """Index of the choice; -1 while the text is no name of the list."""
        return self.box.findText(self.box.currentText().strip(), Qt.MatchFlag.MatchFixedString)

    def _check(self, *_: object) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.chosen() >= 0)


@dataclass
class Register:
    """What the files are compared with."""

    facilities: Sequence[Facility]
    seen: Mapping[tuple[str, str], RaisRecord]
    found_again: set[int] = field(default_factory=set)


class RaisImportDialog(ResizableDialog):
    def __init__(
        self, parent, paths: Sequence[Path], data: RaisData, register: Register, day_first: bool = True
    ):
        super().__init__(parent)
        self.paths, self.data, self.register = list(paths), data, register
        self.links: dict[str, int] = {}
        self.places = {
            no: (float(r.data["lat"]), float(r.data["lon"]))
            for (kind, no), r in register.seen.items()
            if kind == "place"
        }
        self._known_places = set(self.places)
        self._answered = False  # the question about the order in the dates
        self._said: dict[tuple[str, object], bool] = {}  # boxes that the user changed
        self.setWindowTitle(t("title"))
        lay = form_layout(self, t("title"), t("intro"))
        lay.addWidget(self._head())
        self.order_card = self._order(day_first)
        lay.addWidget(self.order_card)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("FormTabs")
        lay.addWidget(self.tabs, 1)
        note, why = [t("col_note")], [t("col_why")]
        source = [t("col_no"), t("col_source"), t("col_facility")]
        differs = [t("col_no"), t("col_about"), t("col_what"), t("col_ours"), t("col_theirs")]
        self.facilities = _List(
            t("about_facilities"),
            [t("col_no"), t("col_facility"), t("col_place"), *note],
            3,
            t("all_facilities"),
        )
        self.sources = _List(t("about_sources"), [*source, *note], 3, t("all_sources"))
        self.changes = _List(t("about_changes"), [*differs, *note], 5, t("all_changes"))
        self.pages = {
            "facilities": self.facilities,
            "sources": self.sources,
            "changes": self.changes,
            "here": _List(t("about_here"), differs, 1),
            "attention": _List(t("about_attention"), [*source, *note], 3),
            "problems": _List(t("about_problems"), [t("col_where"), *why], 1),
            "links": _List(t("about_links"), [t("col_no"), t("col_known"), t("col_by")], 1),
        }
        self._facility_buttons()
        for key, page in self.pages.items():
            page.setParent(self)
            page.hide()
            page.changed.connect(lambda k=key: self._ticked(k))
        self.nothing = muted_label(t("nothing"))
        lay.addWidget(self.nothing)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.go = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.go.setText(t("import"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("btn_cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.resize(scaled(1080), scaled(820))
        self._fill()

    # ---- the parts of the window
    def _head(self):
        card, box = form_card()
        box.setSpacing(6)
        row = QHBoxLayout()
        self.files_label = muted_label()
        self.files_label.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.files_label, 1)
        self.b_add = QPushButton(t("add"))
        self.b_add.setAutoDefault(False)
        self.b_add.clicked.connect(self._add_files)
        row.addWidget(self.b_add, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(row)
        row = QHBoxLayout()
        self.figures: dict[str, QLabel] = {}
        side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
        for key in ("facilities", "sources", "changes", "here"):
            column = QVBoxLayout()
            column.setSpacing(0)
            value = QLabel()
            value.setObjectName("CardValue")
            value.setAlignment(side | Qt.AlignmentFlag.AlignAbsolute)
            value.setAccessibleName(t(key))
            name = QLabel(t(key))
            name.setObjectName("CardTitle")
            column.addWidget(value)
            column.addWidget(name)
            row.addLayout(column, 1)
            self.figures[key] = value
        box.addLayout(row)
        return card

    def _order(self, day_first: bool):
        """The question whether the day or the month comes first, for files that do not tell it."""
        card, box = form_card()
        row = QHBoxLayout()
        self.order_text = QLabel()
        self.order_text.setWordWrap(True)
        row.addWidget(self.order_text, 1)
        self.order = QButtonGroup(self)
        for n in (1, 0):  # the identifier of a button is its answer to "the day first?"
            button = QRadioButton()
            self.order.addButton(button, n)
            row.addWidget(button)
        box.addLayout(row)
        self.order.button(int(day_first)).setChecked(True)
        self.order.idClicked.connect(self._order_chosen)
        return card

    def _order_chosen(self, _id: int) -> None:
        self._answered = True
        self._read()

    @property
    def day_first(self) -> bool:
        return bool(self.order.checkedId())

    def _facility_buttons(self) -> None:
        row = QHBoxLayout()
        self.b_town, self.b_link = QPushButton(t("town_button")), QPushButton(t("link_button"))
        for button, slot in ((self.b_town, self._choose_town), (self.b_link, self._choose_link)):
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch()
        self.facilities.layout().addLayout(row)
        self.facilities.table.itemSelectionChanged.connect(self._sync_buttons)

    # ---- reading
    def _add_files(self) -> None:
        paths = choose_files(self, str(self.paths[-1].parent) if self.paths else "")
        self.paths += [p for p in paths if p not in self.paths]
        if paths:
            self._read()

    def _read(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.data = read(self.paths)
            if self.data.order_unclear:
                if self.data.likely is not None and not self._answered:  # a file added now suggests it
                    self.order.button(int(self.data.likely)).setChecked(True)
                self.data = read(self.paths, self.day_first)
            self._fill()
        finally:
            QApplication.restoreOverrideCursor()

    # ---- showing
    def _fill(self) -> None:
        """Compare and show; what the user ticked stays as it is."""
        reg, data = self.register, self.data
        self.plan: Plan = compare(
            data, reg.facilities, reg.seen, self.links, self.places, found_again=reg.found_again
        )
        parts = []
        for name, kind, rows in data.files:
            known = f"kind_{kind}" in _T["en"]
            text = t(f"kind_{kind}", n=rows) if known else t("kind_list", name=t(kind), n=rows)
            parts.append(f"{isolated(name)} ({text})")
        self.files_label.setText(f"{t('files')}: {' · '.join(parts)}")
        self.order_card.setVisible(data.order_unclear)
        if data.order_unclear:
            self.order_text.setText(t("order", date=number_text(data.example)))
            for n, key in ((1, "day_first"), (0, "month_first")):
                day = read_day(data.example, bool(n))
                self.order.button(n).setText(t(key, date=day_text(day) if day else "\u2014"))
        self._fill_facilities()
        self._fill_sources()
        self._fill_changes()
        self._fill_rest()
        current = self.tabs.currentWidget()
        self.tabs.clear()
        for key, page in self.pages.items():
            if page.table.rowCount():
                self.tabs.addTab(page, t(f"tab_{key}", n=f"{page.table.rowCount():,}"))
        self.tabs.setCurrentIndex(max(0, self.tabs.indexOf(current)) if current else 0)
        self.tabs.setVisible(self.tabs.count() > 0)
        self._sync_buttons()
        self._count()

    def _takes(self, item: NewFacility | NewSource | Change) -> bool:
        """Whether an item is ticked: as the user said, else as the comparison proposes.  Nothing goes to
        a new facility that stays out."""
        if isinstance(item, NewFacility):
            return bool(item.how) and self._said.get(("facilities", item.key), item.wanted)
        page, home = ("sources", item.home) if isinstance(item, NewSource) else ("changes", item.target)
        wanted = self._said.get((page, item.key), item.wanted)
        return wanted and (not isinstance(home, NewFacility) or self._takes(home))

    @staticmethod
    def _notes(remarks: Sequence[tuple[str, str]]) -> list[str]:
        return [t(key, detail=isolated(detail)) for key, detail in remarks]

    def _fill_facilities(self) -> None:
        rows, ticks, ticked = [], [], []
        for i, n in enumerate(self.plan.facilities):
            place = {"": t("no_place"), "address": t("address", city=n.facility.city)}
            notes = self._notes(n.remarks)
            if not n.how:
                notes.insert(0, t("need_place"))
            rows.append(
                (
                    number_text(n.rais.no),
                    n.facility.name,
                    place.get(n.how, t("town", city=n.facility.city)),
                    "\n".join(notes),
                )
            )
            ticks.append(t("tick_facility", name=n.facility.name) if n.how else None)
            if self._takes(n):
                ticked.append(i)
        self.facilities.fill(rows, ticks, ticked)

    def _fill_sources(self) -> None:
        rows, ticks, ticked = [], [], []
        for i, n in enumerate(self.plan.sources):
            home = n.home.facility if isinstance(n.home, NewFacility) else n.home
            notes = self._notes(n.remarks)
            placed = not isinstance(n.home, NewFacility) or bool(n.home.how)
            if not placed:
                notes.insert(0, t("home_needs_place"))
            rows.append((number_text(n.rais.no), source_text(n.source), home.name, "\n".join(notes)))
            ticks.append(t("tick_source", name=n.rais.no) if placed else None)
            if self._takes(n):
                ticked.append(i)
        self.sources.fill(rows, ticks, ticked)

    def _change_row(self, c: Change) -> tuple[str, ...]:
        about = source_text(c.source) if c.source else c.facility.name
        return (number_text(c.rais.no), about, *change_texts(c))

    def _fill_changes(self) -> None:
        rows, ticks, ticked = [], [], []
        for i, c in enumerate(self.plan.changes):
            empty = c.side == "first" and c.wanted  # nothing here that could be the right value
            rows.append((*self._change_row(c), t("side_empty" if empty else f"side_{c.side}")))
            possible = not isinstance(c.target, NewFacility) or bool(c.target.how)
            ticks.append(t("tick_change", name=c.rais.no) if possible else None)
            if self._takes(c):
                ticked.append(i)
        self.changes.fill(rows, ticks, ticked)

    def _fill_rest(self) -> None:
        plan = self.plan
        self.pages["here"].fill([self._change_row(c) for c in plan.newer_here])
        look = [
            (number_text(c.rais.no), source_text(c.source), c.facility.name, t("lost"))
            for c in plan.lost
            if c.source
        ]
        look += [(number_text(s.rais_no), source_text(s), f.name, t("missing")) for f, s in plan.missing]
        look += [
            (number_text(f.rais_no), "\u2014", f.name, t("elsewhere", was=isolated(was), now=isolated(now)))
            for f, was, now in plan.elsewhere
        ]
        self.pages["attention"].fill(look)
        self.pages["problems"].fill([(where_text(p), problem_text(p)) for p in plan.problems])
        self.pages["links"].fill(
            [
                (
                    number_text(x.rais.no),
                    f"{source_text(x.source)} \u2014 {x.facility.name}" if x.source else x.facility.name,
                    t(f"by_{x.by}"),
                )
                for x in plan.links
            ]
        )

    # ---- choices
    def _ticked(self, page: str) -> None:
        """A box was changed: what depends on it follows, but only the user's own choice is remembered.
        So a facility that is unticked and ticked again has the same sources as before."""
        on = set(self.pages[page].ticked())
        changed = [
            (i, x) for i, x in enumerate(getattr(self.plan, page)) if (i in on) != (i in self._shown[page])
        ]
        for i, item in changed:
            home = getattr(item, "home", getattr(item, "target", None))
            if i in on and isinstance(home, NewFacility) and not self._takes(home):
                self._bring(home)
        for i, item in changed:
            self._said[(page, item.key)] = i in on
        for name in CHOICES:
            items = getattr(self.plan, name)
            on = {i for i, item in enumerate(items) if self._takes(item)}
            self.pages[name].tick(on, True)
            self.pages[name].tick(set(range(len(items))) - on, False)
        self._count()

    def _bring(self, home: NewFacility) -> None:
        """Take a facility for the source that was ticked: its others stay as the user sees them."""
        self._said[("facilities", home.key)] = True
        for name, of in (("sources", "home"), ("changes", "target")):
            for i, item in enumerate(getattr(self.plan, name)):
                if getattr(item, of) is home:
                    self._said[(name, item.key)] = i in self._shown[name]

    def _row(self) -> NewFacility | None:
        row = self.facilities.table.currentRow()
        return self.plan.facilities[row] if 0 <= row < len(self.plan.facilities) else None

    def _sync_buttons(self) -> None:
        n = self._row()
        self.b_town.setEnabled(n is not None and n.how != "address")
        self.b_link.setEnabled(n is not None and any(not f.rais_no for f in self.register.facilities))

    def _choose_town(self) -> None:
        n = self._row()
        if n is None:
            return
        towns = places()
        names = [p.name(language()) for p in towns]
        text = t("town_text", name=isolated(n.rais.name))
        area = area_of(n.rais)
        if area:
            text += "\n" + t("town_area", area=isolated(n.rais.district))
        dialog = ChoiceDialog(self, t("town_title"), text, t("town_label"), names)
        if dialog.exec() and dialog.chosen() >= 0:
            town = towns[dialog.chosen()]
            self.places[area or n.key] = (town.lat, town.lon)
            if area:
                self.places.pop(n.key, None)
            self._said[("facilities", n.key)] = True  # who gives it a place wants it
            self._fill()

    def _choose_link(self) -> None:
        n = self._row()
        if n is None:
            return
        free = sorted((f for f in self.register.facilities if not f.rais_no), key=lambda f: f.name)
        taken = set(self.links.values())
        free = [f for f in free if f.id not in taken]
        names = [f"{f.name} \u2014 {f.city}" if f.city else f.name for f in free]
        at = next((i for i, f in enumerate(free) if n.similar and f is n.similar[0]), -1)
        text = t("link_text", name=isolated(n.rais.name))
        dialog = ChoiceDialog(self, t("link_title"), text, t("link_label"), names, at)
        if dialog.exec() and dialog.chosen() >= 0:
            chosen = free[dialog.chosen()].id
            if chosen is not None:
                self.links[n.key] = chosen
                self._fill()

    def _count(self) -> None:
        self._shown = {name: set(self.pages[name].ticked()) for name in CHOICES}
        self.outcome: Outcome = self.plan.outcome(
            *(
                [getattr(self.plan, name)[i].key for i in sorted(rows)]
                for name, rows in self._shown.items()
            )
        )
        numbers = {
            "facilities": self.outcome.new_facilities,
            "sources": self.outcome.new_sources,
            "changes": len(self.outcome.changes),
            "here": len(self.plan.newer_here),
        }
        for key, value in numbers.items():
            self.figures[key].setText(f"{value:,}")
        picked = any(numbers[k] for k in CHOICES)
        offered = self.plan.facilities or self.plan.sources or self.plan.changes
        self.nothing.setText(t("unticked" if offered else "nothing"))
        self.nothing.setVisible(not picked)

    # ---- outcome
    def records(self) -> list[RaisRecord]:
        """What RAIS+ said, and the towns that the user chose for its districts."""
        out = self.plan.records()
        seen = date.today().isoformat()
        for no, (lat, lon) in self.places.items():
            if no.startswith("area:") and no not in self._known_places:
                out.append(RaisRecord("place", no, "", {"lat": lat, "lon": lon}, seen))
        return out

    def message(self) -> str:
        """What the user reads after the import."""
        o = self.outcome
        lines = [t("done_facilities", n=f"{o.new_facilities:,}"), t("done_sources", n=f"{o.new_sources:,}")]
        if o.changes:
            lines.append(t("done_changes", n=f"{len(o.changes):,}"))
        if o.links:
            lines.append(t("done_links", n=f"{o.links:,}"))
        return t("done") + "\n\n" + "\n".join(lines)

