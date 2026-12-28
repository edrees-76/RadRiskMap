"""What a file holds and what importing it would add, shown before anything is saved.

The comparison with the register is in import_plan.py.  Repeated rows, and new sources of facilities
that are registered already, are imported only when the user ticks them."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Facility, Source
from ..excel_io import assumption_text
from ..import_plan import ImportPlan, Known, Repeat
from .forms import form_card, form_layout
from .i18n import fmt_km, is_rtl, isolated, language, ltr_dates, tr
from .pages import muted_label, plain_table, scaled
from .widgets import ResizableDialog, allow, bulk_fill

LONG = 40  # characters of a cell that may need more than one line
MOST_WRAPPED = 300  # with more long rows than this every row keeps one line (the tip has the text)
FAR_M = 1000  # a registered facility is "somewhere else" in the file beyond this distance

_T = {
    "en": {
        "intro": "Check what the file holds. Nothing is saved before you press “Import”.",
        "file": "File: {name} · rows read: {rows}",
        "facilities": "new facilities",
        "sources": "sources to add",
        "left": "rows left out",
        "there": "rows already registered",
        "tab_repeats": "Repeated rows ({n})",
        "repeats": "Each row here seems to repeat a source that is counted already: the same "
        "radionuclide and serial number, or, without a serial number, the same values throughout. "
        "A repeated row is imported only if you tick it.",
        "all_repeats": "Import all repeated rows",
        "col_row": "Row",
        "col_source": "Source",
        "col_facility": "Facility",
        "col_repeats": "Repeats",
        "of_row": "Row {row}",
        "of_facility": "Registered at: {name}",
        "tab_known": "Facilities already registered ({n})",
        "known": "The data of these facilities and their registered sources stay as they are. Tick "
        "a facility to add the new sources that the file has for it.",
        "all_known": "Add the new sources to all of these facilities",
        "col_new": "New sources in the file",
        "col_note": "Note",
        "none": "None",
        "far": "The place in the file is {distance} from the registered one.",
        "changed": "Another activity or date in the file for a registered source, not taken over "
        "(row {rows}).",
        "tab_errors": "Rows with errors ({n})",
        "errors": "These rows are not imported. Correct them in the file, then import it again.",
        "col_error": "Error",
        "tab_remarks": "To review ({n})",
        "remarks": "These rows can be imported, but check them: the program filled in missing "
        "values, or the location is close to the border. What it filled in is also written in the "
        "notes of the facility.",
        "col_remark": "Remark",
        "assumed": "Filled in: {detail}",
        "nothing": "There is nothing to import.",
        "import": "Import",
        "tick": "Import row {row}",
        "tick_known": "Add the new sources of {name}",
        "done": "The import is complete.",
        "done_facilities": "New facilities: {n}",
        "done_sources": "Sources added: {n}",
        "done_left": "Rows left out: {n}",
    },
    "ar": {
        "intro": "راجع ما في الملف. لا يُحفظ شيء قبل الضغط على «استيراد».",
        "file": "الملف: {name} · الصفوف المقروءة: {rows}",
        "facilities": "منشآت جديدة",
        "sources": "مصادر ستُضاف",
        "left": "صفوف لن تُستورد",
        "there": "صفوف مسجّلة من قبل",
        "tab_repeats": "صفوف مكررة ({n})",
        "repeats": "يبدو أن كل صف هنا يكرر مصدراً محسوباً من قبل: النظير والرقم التسلسلي نفسهما، أو "
        "القيم كلها نفسها إن لم يُكتب رقم تسلسلي. لا يُستورد الصف المكرر إلا إذا اخترته.",
        "all_repeats": "استيراد كل الصفوف المكررة",
        "col_row": "الصف",
        "col_source": "المصدر",
        "col_facility": "المنشأة",
        "col_repeats": "يكرر",
        "of_row": "الصف {row}",
        "of_facility": "مسجّل في: {name}",
        "tab_known": "منشآت مسجّلة من قبل ({n})",
        "known": "تبقى بيانات هذه المنشآت ومصادرها المسجّلة كما هي. اختر المنشأة لتُضاف إليها "
        "مصادرها الجديدة الموجودة في الملف.",
        "all_known": "إضافة المصادر الجديدة إلى كل هذه المنشآت",
        "col_new": "مصادر جديدة في الملف",
        "col_note": "ملاحظة",
        "none": "لا توجد",
        "far": "الموقع في الملف يبعد {distance} عن الموقع المسجّل.",
        "changed": "في الملف نشاط أو تاريخ مختلف لمصدر مسجّل، ولن يتغيّر المسجّل (الصف {rows}).",
        "tab_errors": "صفوف فيها أخطاء ({n})",
        "errors": "لا تُستورد هذه الصفوف. صحّحها في الملف ثم استورده مرة أخرى.",
        "col_error": "الخطأ",
        "tab_remarks": "للمراجعة ({n})",
        "remarks": "يمكن استيراد هذه الصفوف، لكن راجعها: أكمل البرنامج قيماً ناقصة فيها، أو وجد "
        "موقعاً قريباً من الحدود. ما أكمله البرنامج يُكتب أيضاً في ملاحظات المنشأة.",
        "col_remark": "الملاحظة",
        "assumed": "أكمل البرنامج: {detail}",
        "nothing": "لا شيء للاستيراد.",
        "import": "استيراد",
        "tick": "استيراد الصف {row}",
        "tick_known": "إضافة المصادر الجديدة إلى {name}",
        "done": "تم الاستيراد.",
        "done_facilities": "منشآت جديدة: {n}",
        "done_sources": "مصادر أُضيفت: {n}",
        "done_left": "صفوف لم تُستورد: {n}",
    },
}


def _t(key: str, **kw) -> str:
    return _T.get(language(), _T["en"])[key].format(**kw)


def error_text(error: str) -> str:
    """The message for one error of :class:`ImportResult`."""
    key, _, detail = error.partition(":")
    return tr(f"xlsx_err_{key}", detail=isolated(detail))


def source_text(s: Source) -> str:
    """One source in a few words, each part keeping its own direction."""
    parts = [s.nuclide, f"{s.activity:g} {s.unit}", s.ref_date.isoformat()]
    if s.serial:
        parts.append(s.serial)
    return " · ".join(f"\u2066{p}\u2069" for p in parts)


def _joined(parts: Sequence[object]) -> str:
    return ("، " if language() == "ar" else ", ").join(str(p) for p in parts)


class _List(QWidget):
    """One tab: an explanation, a table, and (when its rows can be chosen) a box that ticks them all."""

    changed = Signal()  # the user ticked something

    def __init__(self, explanation: str, titles: Sequence[str], stretch: int, all_text: str = ""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(muted_label(explanation))
        self.tickable = bool(all_text)
        self.table = plain_table([*([""] if all_text else []), *titles], stretch + self.tickable)
        lay.addWidget(self.table, 1)
        self._long: list[int] = []
        self._fit = QTimer(self)  # once after the columns got their width
        self._fit.setSingleShot(True)
        self._fit.timeout.connect(self._fit_rows)
        self.table.horizontalHeader().sectionResized.connect(lambda *_: self._fit.start(0))
        self.all = QCheckBox(all_text)
        self.all.setVisible(False)
        if all_text:
            self.all.clicked.connect(self._tick_all)
            self.table.itemChanged.connect(self._one_changed)
            self.table.cellClicked.connect(self._row_clicked)
            self.table.currentCellChanged.connect(self._stay_on_box)
            lay.addWidget(self.all)

    def fill(self, rows: Sequence[Sequence[str]], ticks: Sequence[str | None] = ()) -> None:
        """``ticks``: what ticking the row does (its accessible name), None when it has no box."""
        table = self.table
        long = [r for r, texts in enumerate(rows) if any("\n" in x or len(x) > LONG for x in texts)]
        self._long = long if len(long) <= MOST_WRAPPED else []
        table.setWordWrap(bool(self._long))
        with QSignalBlocker(table), bulk_fill(table):
            table.setRowCount(len(rows))
            for r, texts in enumerate(rows):
                for c, text in enumerate(texts, start=self.tickable):
                    item = QTableWidgetItem(ltr_dates(text))
                    item.setToolTip(ltr_dates(text))
                    table.setItem(r, c, item)
                if self.tickable:
                    box = QTableWidgetItem()
                    if ticks[r] is None:
                        box.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                    else:
                        box.setFlags(box.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        box.setCheckState(Qt.CheckState.Unchecked)
                        box.setData(Qt.ItemDataRole.AccessibleTextRole, ticks[r])
                    table.setItem(r, 0, box)
        if self.tickable:
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(0, scaled(38))
            self.all.setVisible(any(t is not None for t in ticks))
        self._fit_rows()

    def _fit_rows(self) -> None:
        """Rows with a long text are as high as it needs."""
        for r in self._long:
            self.table.setRowHeight(r, max(scaled(40), self.table.sizeHintForRow(r)))

    # ---- boxes
    def _boxes(self) -> list[tuple[int, QTableWidgetItem]]:
        items = ((r, self.table.item(r, 0)) for r in range(self.table.rowCount()))
        return [(r, i) for r, i in items if i and i.flags() & Qt.ItemFlag.ItemIsUserCheckable]

    def ticked(self) -> list[int]:
        if not self.tickable:
            return []
        return [r for r, i in self._boxes() if i.checkState() == Qt.CheckState.Checked]

    def _tick_all(self, on: bool) -> None:
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        with QSignalBlocker(self.table):
            for _, item in self._boxes():
                item.setCheckState(state)
        self.table.viewport().update()
        self.changed.emit()

    def _one_changed(self, *_) -> None:
        self.all.setChecked(len(self.ticked()) == len(self._boxes()))
        self.changed.emit()

    def _row_clicked(self, row: int, column: int) -> None:
        """A click anywhere in the row is a click on its box."""
        item = self.table.item(row, 0)
        if column and item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            on = item.checkState() == Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)

    def _stay_on_box(self, row: int, column: int, *_) -> None:
        if column > 0:  # so that the space bar ticks the row
            self.table.setCurrentCell(row, 0)


class ImportReviewDialog(ResizableDialog):
    def __init__(self, parent, title: str, plan: ImportPlan, filename: str):
        super().__init__(parent)
        self.plan = plan
        self.setWindowTitle(title)
        lay = form_layout(self, title, _t("intro"))

        card, box = form_card()
        box.setSpacing(6)
        file_line = QLabel(_t("file", name=f"\u2068{filename}\u2069", rows=f"{plan.result.rows:,}"))
        file_line.setObjectName("CardTitle")
        file_line.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(file_line)
        row = QHBoxLayout()
        self.figures: dict[str, QLabel] = {}
        # digits have no direction of their own: keep them beside their caption
        side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
        for key in ("facilities", "sources", "left", "there"):
            column = QVBoxLayout()
            column.setSpacing(0)
            value = QLabel()
            value.setObjectName("CardValue")
            value.setAlignment(side | Qt.AlignmentFlag.AlignAbsolute)
            value.setAccessibleName(_t(key))
            name = QLabel(_t(key))
            name.setObjectName("CardTitle")
            column.addWidget(value)
            column.addWidget(name)
            row.addLayout(column, 1)
            self.figures[key] = value
        box.addLayout(row)
        lay.addWidget(card)

        self.errors: dict[int, list[str]] = {}
        for r, e in plan.result.errors:
            self.errors.setdefault(r, []).append(error_text(e))
        self.repeats = self._repeats(plan.repeats)
        # what can be added first, then what is different, then the facilities with nothing new
        self.order = sorted(range(len(plan.known)), key=lambda i: self._rank(plan.known[i]))
        self.known = self._known([plan.known[i] for i in self.order])
        errors = _List(_t("errors"), [_t("col_row"), _t("col_error")], 1)
        errors.fill([(str(r), "\n".join(texts)) for r, texts in self.errors.items()])
        remarks = self._remarks()
        self.tabs = QTabWidget()
        self.tabs.setObjectName("FormTabs")
        for key, page in (
            ("repeats", self.repeats),
            ("known", self.known),
            ("errors", errors),
            ("remarks", remarks),
        ):
            page.setParent(self)
            page.hide()
            if page.table.rowCount():
                self.tabs.addTab(page, _t(f"tab_{key}", n=page.table.rowCount()))
        lists = self.tabs.count() > 0
        if lists:
            lay.addWidget(self.tabs, 1)
        else:
            self.tabs.setParent(self)
            self.tabs.hide()
        self.nothing = muted_label(_t("nothing"))
        lay.addWidget(self.nothing)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.go = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.go.setText(_t("import"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("btn_cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        for page in (self.repeats, self.known):
            page.changed.connect(self._count)
        self._count()
        self.resize(scaled(860), scaled(620) if lists else self.sizeHint().height())

    # ---- lists
    def _repeats(self, repeats: Sequence[Repeat]) -> _List:
        page = _List(
            _t("repeats"),
            [_t("col_row"), _t("col_source"), _t("col_facility"), _t("col_repeats")],
            2,
            _t("all_repeats"),
        )
        page.fill(
            [
                (
                    str(r.row),
                    source_text(r.source),
                    r.facility.name,
                    _t("of_facility", name=r.holder) if r.holder else _t("of_row", row=r.first_row),
                )
                for r in repeats
            ],
            [_t("tick", row=r.row) for r in repeats],
        )
        return page

    @staticmethod
    def _rank(k: Known) -> int:
        return 0 if k.new else 1 if k.changed else 2 if k.distance > FAR_M else 3

    def _known(self, known: Sequence[Known]) -> _List:
        page = _List(
            _t("known"),
            [_t("col_facility"), _t("col_new"), _t("col_note")],
            2,
            _t("all_known"),
        )
        rows = []
        for k in known:
            notes = []
            if k.distance > FAR_M:
                notes.append(_t("far", distance=fmt_km(k.distance)))
            if k.changed:
                notes.append(_t("changed", rows=_joined(k.changed)))
            rows.append(
                (
                    k.registered.name,
                    "\n".join(source_text(s) for _, s in k.new) or _t("none"),
                    "\n".join(notes),
                )
            )
        page.fill(
            rows, [_t("tick_known", name=k.registered.name) if k.new else None for k in known]
        )
        page.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        page.table.setColumnWidth(1, scaled(290))
        return page

    def _remarks(self) -> _List:
        result = self.plan.result
        rows = [
            (row, _t("assumed", detail=assumption_text(values)))
            for row, values in result.assumptions
        ]
        rows += [(row, tr(key)) for row, key in result.warnings]
        explanation = _t("remarks")
        if result.approximate:
            explanation += "\n" + tr("reg_approx_note", n=result.approximate)
        page = _List(explanation, [_t("col_row"), _t("col_remark")], 1)
        page.fill([(str(row), text) for row, text in sorted(rows)])
        return page

    # ---- outcome
    def approved_rows(self) -> list[int]:
        """The repeated rows that the user wants to import."""
        return [self.plan.repeats[i].row for i in self.repeats.ticked()]

    def facilities(self) -> list[Facility]:
        """What to save: new facilities, and registered ones with the sources to add."""
        known = [self.order[i] for i in self.known.ticked()]
        return self.plan.chosen(known, self.repeats.ticked())

    def _count(self, *_) -> None:
        facs = self.facilities()
        plan = self.plan
        added = sum(s.id is None for f in facs for s in f.sources)
        candidates = sum(len(f.sources) for f in plan.new) + sum(len(k.new) for k in plan.known)
        candidates += sum(r.known is not None for r in plan.repeats)
        self.numbers = {
            "facilities": sum(f.id is None for f in facs),
            "sources": added,
            "left": candidates - added + len(self.errors),
            "there": len(plan.result.origin) - candidates,
        }
        for key, value in self.numbers.items():
            self.figures[key].setText(f"{value:,}")
        allow(self.go, "" if facs else _t("nothing"))
        self.nothing.setVisible(not facs)

    def outcome(self) -> str:
        """The message after the import."""
        n = self.numbers
        lines = [
            _t("done_facilities", n=f"{n['facilities']:,}"),
            _t("done_sources", n=f"{n['sources']:,}"),
        ]
        if n["left"]:
            lines.append(_t("done_left", n=f"{n['left']:,}"))
        return _t("done") + "\n\n" + "\n".join(lines)
