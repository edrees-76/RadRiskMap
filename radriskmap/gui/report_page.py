"""Reports page: which report, about which part of the register, what it leaves out and in which
language, with a preview that follows every choice; saving, printing and the exports."""

from __future__ import annotations

from datetime import date
from types import ModuleType

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core import period as periods
from ..core.selection import Selection
from .forms import Field
from .i18n import LANGUAGES, counted, language, speaking, tr
from .pages import Page, Segments, heading_label, muted_label, scaled, section
from .report_choice import BOXES, Choice
from .report_choice import t as box_name
from .report_filter import PartFields
from .widgets import DateField, allow

KINDS = ("national", "inventory", "inspections", "changes", "facility")  # in the order of the bar
SOON = 250  # ms after a choice: a few ticks in a row are drawn once

_T = {
    "en": {
        "kind": "Kind of report",
        "national": "National report", "inventory": "Source inventory", "facility": "Facility file",
        "inspections": "Inspections and actions",
        "changes": "Period report",
        "changes_tip": "What changed in a period in the facilities, sources, inspections and incidents, compared "
                       "with another period",
        "national_tip": "Risk assessment of the register: the summary for the leadership or the full report",
        "inventory_tip": "All sources with their activity today, by city and facility, and the totals",
        "inspections_tip": "What was inspected and found in a period, the actions done and overdue, and the "
                           "facilities not inspected",
        "facility_tip": "Everything recorded about a facility; a PDF of its own for every facility",
        "preview_name": "Report preview",
        "period": "Period", "quarter": "This quarter", "last_quarter": "Last quarter", "year": "This year",
        "last_year": "Last year", "months": "Last 12 months", "own": "From one date to another",
        "from": "From", "to": "To", "compare": "Compared with", "previous": "The period before it",
        "year_before": "The same period last year",
        "version": "Content", "short": "Summary", "full": "Full",
        "part": "Part of the register", "reset": "Whole register",
        "count": "In the report: {n} of {all}", "none": "No facility meets all of these conditions.",
        "shown": "Shown in the report", "shown_hint": "Clear a box to leave the item out. The last line of the report "
                                                       "names what was left out.",
        "place": "Location", "exact": "Exact", "rounded": "Rounded to 0.01°", "hidden": "Not shown (city only)",
        "language": "Language of the report",
        "save": "Save PDF...", "print": "Print...",
        "one_only": "Choose one facility to print its file. For several, save the PDF files.",
        "other": "Other printouts", "other_tip": "Opens the page that prints it",
        "plan": "Inspection plan", "actions": "List of corrective actions", "review": "Minutes of the quarterly review",
        "incident": "Incident sheet", "card": "Facility card",
        "data": "Export the data", "data_tip": "The whole register, whatever part is chosen for the report",
        "xlsx": "Excel",
    },
    "ar": {
        "kind": "نوع التقرير",
        "national": "التقرير الوطني", "inventory": "جرد المصادر", "facility": "ملف المنشأة",
        "inspections": "التفتيش والإجراءات",
        "changes": "تقرير الفترة",
        "changes_tip": "ماذا تغيّر في فترة تختارها في المنشآت والمصادر والتفتيش والحوادث، بالمقارنة مع فترة أخرى",
        "national_tip": "تقييم مخاطر السجل: ملخص للقيادة أو التقرير الكامل",
        "inventory_tip": "كل المصادر ونشاطها اليوم حسب المدينة والمنشأة، مع المجاميع",
        "inspections_tip": "ما فُتّش وما وُجد في فترة تختارها، والإجراءات المنجزة والمتأخرة، والمنشآت التي لم تُفتَّش",
        "facility_tip": "كل ما هو مسجّل عن المنشأة، ولكل منشأة ملف PDF مستقل",
        "preview_name": "معاينة التقرير",
        "period": "الفترة", "quarter": "الربع الحالي", "last_quarter": "الربع الماضي", "year": "السنة الحالية",
        "last_year": "السنة الماضية", "months": "آخر 12 شهراً", "own": "من تاريخ إلى تاريخ",
        "from": "من", "to": "إلى", "compare": "المقارنة مع", "previous": "الفترة السابقة",
        "year_before": "الفترة نفسها من العام الماضي",
        "version": "المحتوى", "short": "ملخص للقيادة", "full": "كامل",
        "part": "أي جزء من السجل؟", "reset": "السجل كله",
        "count": "في التقرير: {n} من {all}", "none": "لا توجد منشأة تحقق كل هذه الشروط.",
        "shown": "البنود الظاهرة", "shown_hint": "أزل العلامة لإخفاء البند. يذكر آخر سطر في التقرير ما أُخفي.",
        "place": "الموقع", "exact": "دقيق", "rounded": "مقرّب إلى 0.01°", "hidden": "مخفي (المدينة فقط)",
        "language": "لغة التقرير",
        "save": "حفظ PDF...", "print": "طباعة...",
        "one_only": "اختر منشأة واحدة لطباعة ملفها. ولعدة منشآت احفظ ملفات PDF.",
        "other": "مطبوعات أخرى", "other_tip": "يفتح الصفحة التي تطبعه",
        "plan": "خطة التفتيش", "actions": "قائمة الإجراءات", "review": "محضر المراجعة الربعية",
        "incident": "ورقة الحادث", "card": "بطاقة المنشأة",
        "data": "تصدير البيانات", "data_tip": "السجل كله، مهما كان الجزء المختار للتقرير",
        "xlsx": "Excel",
    },
}


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"])[key]
    return v.format(**kw) if kw else v


def kind_name(kind: str) -> str:
    return t(kind) if kind in KINDS else kind


def report_module(kind: str) -> ModuleType:
    """Every report is a module with ``boxes``, ``DECIMALS``, ``chosen``, ``documents``, ``save_pdf``
    and ``fill_preview``; loaded when it is first needed.  One with ``ONE_EACH`` makes a PDF for every
    facility, with ``save_one``; one with ``PERIOD`` is about a period, and
    with ``COMPARES`` beside another one."""
    from . import changes_report, facility_report, inspections_report, inventory_report, report

    return {"national": report, "inventory": inventory_report, "inspections": inspections_report,
            "changes": changes_report,
            "facility": facility_report}[kind]


def of_period(kind: str) -> str:
    """The period a report about one starts with, nothing for the others."""
    return getattr(report_module(kind), "PERIOD", "")


def compares(kind: str) -> bool:
    return getattr(report_module(kind), "COMPARES", False)


def one_each(kind: str) -> bool:
    return getattr(report_module(kind), "ONE_EACH", False)


def _day(field: DateField) -> date:
    day = field.date()
    return date(day.year(), day.month(), day.day())


def _set_days(since: DateField, until: DateField, p: periods.Period) -> None:
    for field, value in ((since, p.start), (until, p.end)):
        field.setDate(QDate(value.year, value.month, value.day))


class ReportPage(Page):
    def __init__(self, window):
        super().__init__(window)
        self.kinds = Segments(t("kind"))
        for kind in KINDS:
            self.kinds.add(t(kind), f"{t(kind)}: {t(f'{kind}_tip')}", kind)
        self.head.addWidget(self.kinds)
        self.head.addStretch(1)
        self.count = muted_label()
        self.count.setWordWrap(False)
        self.head.addWidget(self.count)

        card, lay = section()
        self.view = QTextBrowser()
        self.view.setObjectName("Paper")  # white in both themes, like the printed sheet
        self.view.setAccessibleName(t("preview_name"))
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        paper = self.view.palette()
        paper.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
        self.view.setPalette(paper)
        lay.addWidget(self.view)
        self.body.addWidget(card, 3)
        self.body.addWidget(self._build_side(), 0)

        self._comparing = self.compare.currentData()
        self._shown: tuple | None = None  # what the preview was made from
        self._waiting = False  # hidden before the last choice was drawn
        self._timer = QTimer(self)  # draws after the page itself is on screen
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._preview)
        self.kinds.currentIndexChanged.connect(self._kind_changed)
        self.versions.currentIndexChanged.connect(self._changed)
        self.languages.currentIndexChanged.connect(self._changed)
        self.part.changed.connect(self._changed)
        self.period.currentIndexChanged.connect(self._changed)
        self.compare.currentIndexChanged.connect(self._compare_changed)
        for day in (self.since, self.until, self.since2, self.until2):
            day.dateChanged.connect(self._changed)
        self.place.currentIndexChanged.connect(self._changed)
        for box in self.boxes.values():
            box.toggled.connect(self._changed)
        self._kind_changed()

    # ------------------------------------------------------------ the side card
    def _build_side(self) -> QFrame:
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(10)
        self.versions = Segments(t("version"))
        self.versions.add(t("short"), tr("report_short"), False)
        self.versions.add(t("full"), tr("report_full"), True)
        self.version_field = Field(t("version"), self.versions)
        lay.addWidget(self.version_field)

        self.period = QComboBox()
        for name in periods.KINDS:
            self.period.addItem(t(name), name)
        self.period_field = Field(t("period"), self.period)
        lay.addWidget(self.period_field)
        today = date.today()
        self.since, self.until = DateField(QDate(today.year, 1, 1)), DateField(QDate(today.year, today.month, today.day))
        self.dates = self._two_dates(self.since, self.until)
        lay.addWidget(self.dates)
        self.compare = QComboBox()
        for name in periods.COMPARED:
            self.compare.addItem(t(name), name)
        self.compare_field = Field(t("compare"), self.compare)
        lay.addWidget(self.compare_field)
        self.since2, self.until2 = DateField(QDate(today.year - 1, 1, 1)), DateField(QDate(today.year - 1, 12, 31))
        self.dates2 = self._two_dates(self.since2, self.until2)
        lay.addWidget(self.dates2)

        self.reset = QPushButton(t("reset"))
        self.reset.setObjectName("Chip")
        self.reset.clicked.connect(self._whole)
        keep = self.reset.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # the fields below stay where they are
        self.reset.setSizePolicy(keep)
        self.part = PartFields()
        lay.addLayout(self._title(t("part"), self.reset))
        lay.addWidget(self.part)

        lay.addLayout(self._title(t("shown")))
        self.place = QComboBox()
        for key, value in (("exact", None), ("rounded", 2), ("hidden", "hidden")):
            self.place.addItem(t(key), value)
        self.place_field = Field(t("place"), self.place)
        lay.addWidget(self.place_field)
        ticks = QVBoxLayout()
        ticks.setSpacing(2)
        self.boxes = {name: QCheckBox(box_name(name)) for name in BOXES if name != "location"}
        for box in self.boxes.values():
            box.setChecked(True)
            ticks.addWidget(box)
        lay.addLayout(ticks)
        lay.addWidget(muted_label(t("shown_hint")))

        lay.addStretch(1)

        side = QFrame()
        side.setObjectName("Card")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(scaled(330))
        outer = QVBoxLayout(side)
        outer.setContentsMargins(4, 8, 4, 12)
        outer.setSpacing(8)
        scroll = QScrollArea()
        scroll.setObjectName("PanelScroll")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self.languages = Segments(t("language"))
        for code, name in LANGUAGES.items():
            self.languages.add(name, name, code)
        self.languages.setCurrentIndex(list(LANGUAGES).index(language()))
        field = Field(t("language"), self.languages)  # always in sight, like the buttons
        field.setContentsMargins(12, 0, 12, 4)
        outer.addWidget(field)

        self.b_save = QPushButton(t("save"))
        self.b_save.setObjectName("PrimaryCommand")
        self.b_save.clicked.connect(lambda: self.win.save_chosen_report(self.kind, self.choice()))
        self.b_print = QPushButton(t("print"))
        self.b_print.clicked.connect(lambda: self.win.print_chosen_report(self.kind, self.choice()))
        self.b_other = QPushButton(t("other"))
        self.b_other.setToolTip(t("other_tip"))
        self.b_other.setMenu(self._other_menu())
        self.b_export = QPushButton(t("data"))
        self.b_export.setMenu(self._export_menu())
        for b in (self.b_other, self.b_export):
            b.setObjectName("MenuButton")
        for pair in ((self.b_save, self.b_print), (self.b_other, self.b_export)):
            row = QHBoxLayout()
            row.setContentsMargins(12, 0, 12, 0)
            row.setSpacing(6)
            for b in pair:
                b.setMinimumWidth(1)
                row.addWidget(b, 1)
            outer.addLayout(row)
        return side

    @staticmethod
    def _two_dates(since: DateField, until: DateField) -> QWidget:
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        for name, day in (("from", since), ("to", until)):
            row.addWidget(Field(t(name), day), 1)
        return both

    @staticmethod
    def _title(text: str, button: QPushButton | None = None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 6, 0, 0)
        row.addWidget(heading_label(text), 1)
        if button is not None:
            row.addWidget(button)
        return row

    def _other_menu(self) -> QMenu:
        """What is printed on its own page."""
        menu, win = QMenu(self), self.win
        for key, show in (("plan", win.show_plan), ("actions", win.show_actions), ("review", win.show_review),
                          ("incident", win.show_incidents), ("card", self._facility_card)):
            menu.addAction(t(key)).triggered.connect(lambda _=False, go=show: go())
        return menu

    def _facility_card(self) -> None:
        """The card of the facility selected in the list; without one, the list is where to choose it."""
        if self.win.selected_id() is None:
            self.win.tabs.setCurrentWidget(self.win.map)
            self.win.flash(tr("select_facility_first"))
        else:
            self.win.show_facility_details()

    def _export_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(t("xlsx")).triggered.connect(lambda: self.win.export_excel())
        for text, kind in (("CSV", "csv"), ("GeoJSON", "geojson"), ("KML", "kml")):
            menu.addAction(text).triggered.connect(lambda _=False, k=kind: self.win.export(k))
        return menu

    # ------------------------------------------------------------ the choices
    @property
    def kind(self) -> str:
        return self.kinds.currentData()

    def choice(self) -> Choice:
        """What is chosen, as far as it concerns this report."""
        full = self.kind == "national" and self.versions.currentData()
        concerns = report_module(self.kind).boxes(full)
        hidden = {name for name, box in self.boxes.items() if name in concerns and not box.isChecked()}
        place = self.place.currentData()
        if place == "hidden":
            place = None
            if "location" in concerns:
                hidden.add("location")
        when = self._period()
        return Choice(self.languages.currentData(), self.part.selection(), frozenset(hidden), place, full, when,
                      self._compared(when))

    def _period(self) -> periods.Period | None:
        if not of_period(self.kind):
            return None
        return periods.period(self.period.currentData(), date.today(), _day(self.since), _day(self.until))

    def _compared(self, when: periods.Period | None) -> periods.Period | None:
        if when is None or not compares(self.kind):
            return None
        return periods.compared(self.compare.currentData(), when, _day(self.since2), _day(self.until2))

    def _compare_changed(self, _=None) -> None:
        """Own dates start with those that were compared until now."""
        kind, when = self.compare.currentData(), self._period()
        if kind == "own" and self._comparing != "own" and when is not None:
            _set_days(self.since2, self.until2, periods.compared(self._comparing, when))
        self._comparing = kind
        self._changed()

    def _kind_changed(self, _=None) -> None:
        """Another report starts with everything shown; the part and the language stay."""
        for box in self.boxes.values():
            box.setChecked(True)
        self.place.setCurrentIndex(self.place.findData(report_module(self.kind).DECIMALS))
        self.version_field.setVisible(self.kind == "national")
        if of_period(self.kind):
            self.period.setCurrentIndex(self.period.findData(of_period(self.kind)))
        self.compare.setCurrentIndex(0)
        self.view.verticalScrollBar().setValue(0)
        self.refresh()

    def _whole(self) -> None:
        self.part.set_selection(Selection())
        self._changed()

    def _changed(self, _=None) -> None:
        self._follow()
        self._timer.start(SOON)

    def _follow(self) -> None:
        """The boxes of this report, the values on offer and the number of facilities."""
        concerns = report_module(self.kind).boxes(self.choice().full)
        for name, box in self.boxes.items():
            box.setVisible(name in concerns)
        self.place_field.setVisible("location" in concerns)
        self.period_field.setVisible(bool(of_period(self.kind)))
        self.dates.setVisible(bool(of_period(self.kind)) and self.period.currentData() == "own")
        self.compare_field.setVisible(compares(self.kind))
        self.dates2.setVisible(compares(self.kind) and self.compare.currentData() == "own")
        choice, items = self.choice(), self.win.items
        self.part.fill(items, choice.hidden)
        selection = self.part.selection()
        self.reset.setVisible(bool(selection.used))
        found = len(selection.of(items))
        self.count.setText(t("none") if items and not found else
                           t("count", n=counted(found, "facility"), all=f"{len(items):,}"))
        why = self.win.why_not("export")  # what leaves the program needs the same permission
        each = one_each(self.kind)
        allow(self.b_save, why or (t("none") if each and not found else ""))
        allow(self.b_print, why or (t("one_only") if each and found != 1 else ""))

    # ------------------------------------------------------------ the preview
    def hideEvent(self, ev) -> None:
        """Nothing is drawn for a page that was left: the window may close its database next.  When the
        page is opened again, ``refresh`` draws what was chosen last."""
        if not ev.spontaneous():  # a minimized window goes on
            self._waiting = self._timer.isActive()
            self._timer.stop()
        super().hideEvent(ev)

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        if self._waiting:  # back from the lock screen, where the page was not left: no ``refresh``
            self._waiting = False
            self._timer.start(0)

    def refresh(self) -> None:
        allow(self.b_export, self.win.why_not("export"), t("data_tip"))
        self._follow()
        now = self._source()
        if self._shown is None or self._shown[0] is not now[0] or self._shown[1:] != now[1:]:
            self._timer.start(0)

    def _source(self) -> tuple:
        """What the preview is made from: the register, the layers, the approval and the choices."""
        from .settings_dialog import load_approval

        win = self.win
        layers = tuple(ov.name for ov in win.overlays if ov.visible)
        return win.items, layers, load_approval(win.db).get("ref", ""), self.kind, self.choice()

    def _preview(self) -> None:
        before, self._shown = self._shown, self._source()
        module, choice = report_module(self.kind), self.choice()
        bar = self.view.verticalScrollBar()
        spot = bar.value() if before and before[3] == self.kind else 0
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            with speaking(choice.lang):
                width = self.view.viewport().width() - 40
                module.fill_preview(self.view.document(), module.chosen(self.win, choice), width)
        finally:
            QApplication.restoreOverrideCursor()
        bar.setValue(spot)  # a tick at the side does not lose the place in the text

    # ------------------------------------------------------------ rebuilt window (theme, text size, language)
    def draft(self) -> dict | None:
        choice = self.choice()
        state = {"kind": self.kind, "choice": choice}
        return None if state == {"kind": KINDS[0], "choice": Choice(language(), decimals=choice.decimals)} else state

    def set_draft(self, draft: dict) -> None:
        choice = draft["choice"]
        self.kinds.setCurrentIndex(KINDS.index(draft["kind"]))
        self.versions.setCurrentIndex(int(choice.full))
        self.languages.setCurrentIndex(list(LANGUAGES).index(choice.lang))
        for name, box in self.boxes.items():
            box.setChecked(choice.shows(name))
        self.place.setCurrentIndex(self.place.findData(choice.decimals if choice.shows("location") else "hidden"))
        if choice.period:
            self.period.setCurrentIndex(self.period.findData(choice.period.kind))
            _set_days(self.since, self.until, choice.period)
        if choice.compare:
            self.compare.setCurrentIndex(self.compare.findData(choice.compare.kind))
            _set_days(self.since2, self.until2, choice.compare)
        self.part.set_selection(choice.selection)
        self._changed()
