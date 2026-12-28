"""The RAIS+ page: what comes from RAIS+, what goes to it, and what it does not have yet.

Records may be entered in both programs.  RAIS+ has no way in for other programs but its own export and
import of lists, so the exchange goes through files that the user takes from one to the other."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Facility
from ..rais.compare import Change, Pending, pending
from ..rais.reader import RaisFacility
from .forms import ErrorLabel, Field
from .i18n import counted, isolated, language, tr
from .import_dialog import source_text
from .manual import open_manual
from .pages import Page, Segments, heading_label, muted_label, plain_table, section
from .rais_dialog import change_texts, number_text
from .whole_texts import WholeTexts
from .widgets import allow

ADDRESS = "https://localhost:5001"  # where RAIS+ answers on the computer that it is installed on
EXPORT = "/api/Export/ExportEntityRecordsToExcel/"  # what "Export" of its lists opens
LISTS = ("Facility", "SealedSource", "SealedSourceStatusHistory")
_T = {
    "en": {
        "intro": "Facilities and sources can be entered in RAIS+, in RadRiskMap or in both. Here you make the "
        "two registers equal.",
        "guide": "How does it work?",
        "from": "From RAIS+ to your register",
        "address": "Address of RAIS+ in the browser",
        "open": "Open RAIS+",
        "step1": "1. Save these three lists. Your browser fetches each one from RAIS+; if it asks you to sign "
        "in, sign in and press the button again.",
        "Facility": "Facilities",
        "SealedSource": "Sealed sources",
        "SealedSourceStatusHistory": "History of sources",
        "step2": "2. Choose the three files together (they are in your Downloads folder). Nothing changes before "
        "you have seen it.",
        "import": "Import from RAIS+...",
        "last": "Last import: {date}. RAIS+ then had {facilities} and {sources}.",
        "never": "Nothing has been imported from RAIS+ yet. If RAIS+ has records already, import them first: the "
        "program then recognises what is in both registers.",
        "to": "From your register to RAIS+",
        "facilities_line": "1. Facilities that RAIS+ does not have:",
        "sources_line": "2. Sources ready for RAIS+:",
        "changes_line": "3. To be entered in RAIS+ by hand:",
        "b_facilities": "Save the facilities file...",
        "b_sources": "Save the sources file...",
        "b_changes": "Save this list...",
        "waiting": "Another {n} wait for their facilities: import the facilities file in RAIS+, then import the "
        "facilities list from RAIS+ here.",
        "to_note": "In RAIS+, open the list (Facilities or Sealed Sources), press the three dots, then “Import "
        "File”. After choosing the file, tick “File Contains Header ?”.",
        "equal": "RAIS+ has everything that is in your register.",
        "missing": "Not in RAIS+ yet",
        "g_facilities": "Facilities",
        "g_sources": "Sources",
        "g_changes": "By hand",
        "col_no": "Number",
        "col_what": "Facility or source",
        "col_where": "Place",
        "col_need": "What is needed",
        "none": "Nothing here.",
        "need_file": "Save the facilities file and import it in RAIS+.",
        "need_read": "Its number is given. Import the facilities list from RAIS+ after it is there.",
        "need_list": "It has a number of RAIS+: import the lists from RAIS+.",
        "need_ready": "Ready for the sources file.",
        "need_facility": "Its facility comes first.",
        "need_nuclide": "A new source, but RAIS+ does not have its radionuclide: add that to its list of nuclides, then "
        "enter the source.",
        "need_unsealed": "A new source that is not sealed: enter it in RAIS+ among the unsealed sources, then write its "
        "number in the facility window here.",
        "differs": "{what}: “{ours}” here, “{theirs}” in RAIS+",
        "removed": "It is in RAIS+ and not in your register: record there that it left, or import it here.",
        "moved": "Facility: here at “{ours}”, in RAIS+ at “{theirs}”",
        "bad_address": "Write the address as in the browser, for example {example}",
        "no_browser": "The browser could not be opened.",
        "nothing_to_save": "There is nothing to save here.",
        "changes_file": "RAIS_by_hand.xlsx",
        "saved_facilities": "The file was saved with {n}:\n{path}\n\nNow, in RAIS+:\n1. Open the list Facilities, "
        "press the three dots, then “Import File”.\n2. Choose the file, and tick “File Contains Header ?”.\n3. Press "
        "“Next”, change nothing, then press “Finish”.\n\nThen import the facilities list from RAIS+ here. After that "
        "the file of their sources can be saved.",
        "saved_sources": "The file was saved with {n}:\n{path}\n\nNow, in RAIS+:\n1. Open the list Sealed Sources, "
        "press the three dots, then “Import File”.\n2. Choose the file, and tick “File Contains Header ?”.\n3. Press "
        "“Next”, change nothing, then press “Finish”.\n\nThen import the three lists from RAIS+ here, so that the "
        "program knows that they are there.",
        "saved_changes": "The list was saved with {n}:\n{path}\n\nEnter each row in RAIS+ by hand, then import "
        "the three lists from RAIS+ here: what was entered leaves the list.",
    },
    "ar": {
        "intro": "يمكن إدخال المنشآت والمصادر في RAIS+\u200e أو في RadRiskMap أو في البرنامجين معاً. من هنا "
        "تجعل السجلين متطابقين.",
        "guide": "كيف أعمل بينهما؟",
        "from": "من RAIS+\u200e إلى سجلك",
        "address": "عنوان RAIS+\u200e في المتصفح",
        "open": "فتح RAIS+\u200e",
        "step1": "1. احفظ هذه القوائم الثلاث. يجلب متصفحك كل قائمة من RAIS+\u200e. إن طلب منك تسجيل الدخول "
        "فسجّل الدخول ثم اضغط الزر مرة أخرى.",
        "Facility": "مرافق",
        "SealedSource": "مصادر مختومة",
        "SealedSourceStatusHistory": "تاريخ المصدر المختوم",
        "step2": "2. اختر الملفات الثلاثة معاً (تجدها في مجلد «التنزيلات»). لا يتغيّر شيء قبل أن تراه.",
        "import": "استيراد من RAIS+\u200e...",
        "last": "آخر استيراد: {date}. كان في RAIS+\u200e {facilities} و{sources}.",
        "never": "لم يُستورد شيء من RAIS+\u200e بعد. إن كانت فيها بيانات فاستوردها أولاً، ليعرف البرنامج ما هو "
        "موجود في السجلين.",
        "to": "من سجلك إلى RAIS+\u200e",
        "facilities_line": "1. منشآت ليست في RAIS+\u200e\u200f:",
        "sources_line": "2. مصادر جاهزة لـ RAIS+\u200e\u200f:",
        "changes_line": "3. ما يُدخَل في RAIS+\u200e باليد:",
        "b_facilities": "حفظ ملف المنشآت...",
        "b_sources": "حفظ ملف المصادر...",
        "b_changes": "حفظ هذه القائمة...",
        "waiting": "وتنتظر منشآتها مصادر أخرى عددها {n}: استورد ملف المنشآت في RAIS+\u200e، ثم استورد هنا قائمة "
        "المنشآت منها.",
        "to_note": "في RAIS+\u200e افتح القائمة («مرافق» أو «مصادر مختومة»)، واضغط النقاط الثلاث، ثم "
        "«استيراد ملف». بعد اختيار الملف علّم «الملف يحتوي على رأس؟».",
        "equal": "كل ما في سجلك موجود في RAIS+\u200e.",
        "missing": "ليس في RAIS+\u200e بعد",
        "g_facilities": "منشآت",
        "g_sources": "مصادر",
        "g_changes": "باليد",
        "col_no": "الرقم",
        "col_what": "المنشأة أو المصدر",
        "col_where": "المكان",
        "col_need": "ما يلزم",
        "none": "لا شيء هنا.",
        "need_file": "احفظ ملف المنشآت واستورده في RAIS+\u200e.",
        "need_read": "أُعطي رقماً. بعد استيراده في RAIS+\u200e استورد هنا قائمة المنشآت منها.",
        "need_list": "له رقم من RAIS+\u200e\u200f: استورد القوائم منها.",
        "need_ready": "جاهز لملف المصادر.",
        "need_facility": "منشأته أولاً.",
        "need_nuclide": "مصدر جديد نظيره ليس في RAIS+\u200e\u200f: أضف النظير إلى قائمة النويدات هناك، ثم أدخل "
        "المصدر.",
        "need_unsealed": "مصدر جديد غير مختوم: أدخله في RAIS+\u200e مع المصادر غير المختومة، ثم اكتب رقمه هنا في "
        "نافذة المنشأة.",
        "differs": "{what}: هنا «{ours}»، وفي RAIS+\u200e «{theirs}»",
        "removed": "في RAIS+\u200e وليس في سجلك: سجّل هناك أنه خرج، أو استورده هنا.",
        "moved": "المنشأة: هنا في «{ours}»، وفي RAIS+\u200e في «{theirs}»",
        "bad_address": "اكتب العنوان كما في المتصفح، مثل {example}",
        "no_browser": "تعذّر فتح المتصفح.",
        "nothing_to_save": "لا شيء للحفظ هنا.",
        "changes_file": "RAIS_by_hand.xlsx",
        "saved_facilities": "حُفظ الملف وفيه {n}:\n{path}\n\nالآن في RAIS+\u200e\u200f:\n1. افتح قائمة «مرافق»، واضغط "
        "النقاط الثلاث، ثم «استيراد ملف».\n2. اختر الملف، وعلّم «الملف يحتوي على رأس؟».\n3. اضغط «التالي»، ولا تغيّر "
        "شيئاً، ثم اضغط «إنهاء».\n\nثم استورد هنا قائمة «مرافق» من RAIS+\u200e. بعدها يمكن حفظ ملف مصادرها.",
        "saved_sources": "حُفظ الملف وفيه {n}:\n{path}\n\nالآن في RAIS+\u200e\u200f:\n1. افتح قائمة «مصادر مختومة»، "
        "واضغط النقاط الثلاث، ثم «استيراد ملف».\n2. اختر الملف، وعلّم «الملف يحتوي على رأس؟».\n3. اضغط «التالي»، ولا "
        "تغيّر شيئاً، ثم اضغط «إنهاء».\n\nثم استورد هنا القوائم الثلاث من RAIS+\u200e، ليعرف البرنامج أنها صارت هناك.",
        "saved_changes": "حُفظت القائمة وفيها {n}:\n{path}\n\nأدخل كل صف في RAIS+\u200e باليد، ثم استورد هنا "
        "القوائم الثلاث منها: ما أُدخل يخرج من القائمة.",
    },
}


def t(key: str, **kw: object) -> str:
    return _T.get(language(), _T["en"])[key].format(**kw)


def clean_address(text: str) -> str:
    """The address of RAIS+ without what follows its name and port; "" when it is none."""
    text = text.strip()
    url = QUrl(text if "://" in text else f"https://{text}", QUrl.ParsingMode.StrictMode)
    if not text or not url.isValid() or url.scheme() not in ("https", "http") or not url.host():
        return ""
    if url.userName() or url.password():
        return ""
    port = f":{url.port()}" if url.port() > 0 else ""
    return f"{url.scheme()}://{url.host()}{port}"


def correction_line(c: Change) -> str:
    """What has to be changed in RAIS+, in one line."""
    if c.what == "removed":
        return t("removed")
    what, ours, theirs = change_texts(c)
    if c.what == "moved":
        return t("moved", ours=ours, theirs=getattr(c.rais, "facility", "") or theirs)
    return t("differs", what=what, ours=ours, theirs=theirs)


def about(c: Change) -> str:
    """The source of a correction, as this register has it or, when it is gone, as RAIS+ does."""
    if isinstance(c.rais, RaisFacility):
        return c.facility.name
    if c.source is not None and c.what != "removed":
        return source_text(c.source)
    return isolated(" · ".join(x for x in (c.rais.nuclide, c.rais.serial) if x))


def headings() -> list[str]:
    return [t(k) for k in ("col_no", "col_what", "col_where", "col_need")]


def hand_rows(p: Pending) -> list[tuple[Facility, str, str, str, str]]:
    """What has to be entered in RAIS+ by hand, as :meth:`RaisPage._rows` gives it."""
    rows = [
        (c.facility, c.rais.no, about(c), c.facility.name if c.source else c.facility.city, correction_line(c))
        for c in p.corrections
    ]
    for need, sources in (("need_nuclide", p.unknown), ("need_unsealed", p.unsealed)):
        rows += [(f, s.rais_no, source_text(s), f.name, t(need)) for f, s in sources]
    return rows


class RaisPage(Page):
    def __init__(self, window):
        super().__init__(window)
        self.head.addWidget(heading_label(tr("rais_supported_short")))
        self.head.addWidget(muted_label(t("intro")), 1)
        self.b_guide = QPushButton(t("guide"))
        self.b_guide.clicked.connect(lambda: open_manual(None, self))
        self.head.addWidget(self.b_guide)

        whole = QWidget()
        column = QVBoxLayout(whole)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        cards = QHBoxLayout()
        cards.setSpacing(16)
        cards.addWidget(self._from_card(), 1)
        cards.addWidget(self._to_card(), 1)
        column.addLayout(cards)
        column.addWidget(self._missing_card(), 1)
        self.body.addWidget(whole, 1)
        self.refresh()

    # ---- cards
    def _from_card(self) -> QFrame:
        card, lay = section()
        lay.addWidget(heading_label(t("from")))
        row = QHBoxLayout()
        self.address = QLineEdit(str(self.win.settings.value("rais/address", ADDRESS)))
        self.address.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.address.editingFinished.connect(self._keep_address)
        row.addWidget(Field(t("address"), self.address), 1)
        self.b_open = QPushButton(t("open"))
        self.b_open.clicked.connect(lambda: self._open(""))
        row.addWidget(Field(" ", self.b_open))
        lay.addLayout(row)
        self.error = ErrorLabel()
        lay.addWidget(self.error)
        lay.addWidget(self._text(t("step1")))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.downloads: dict[str, QPushButton] = {}
        for name in LISTS:
            button = QPushButton(t(name))
            button.clicked.connect(lambda _=False, n=name: self._open(EXPORT + n))
            row.addWidget(button, 1)
            self.downloads[name] = button
        lay.addLayout(row)
        lay.addWidget(self._text(t("step2")))
        self.b_import = QPushButton(t("import"))
        self.b_import.setObjectName("PrimaryCommand")
        self.b_import.clicked.connect(lambda: self.win.import_rais())
        lay.addWidget(self.b_import)
        self.last = muted_label()
        lay.addWidget(self.last)
        lay.addStretch()
        return card

    def _to_card(self) -> QFrame:
        card, lay = section()
        lay.addWidget(heading_label(t("to")))
        self.lines: dict[str, tuple[QLabel, QPushButton]] = {}
        for key in ("facilities", "sources", "changes"):
            row = QHBoxLayout()
            label = self._text("")
            button = QPushButton(t(f"b_{key}"))
            button.clicked.connect(lambda _=False, k=key: self.win.export_rais(k))
            row.addWidget(label, 1)
            row.addWidget(button)
            lay.addLayout(row)
            self.lines[key] = label, button
            if key == "sources":
                self.waiting = muted_label()
                lay.addWidget(self.waiting)
        lay.addWidget(muted_label(t("to_note")))
        lay.addStretch()
        return card

    @staticmethod
    def _text(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def _missing_card(self) -> QFrame:
        card, lay = section()
        lay.setContentsMargins(12, 8, 12, 10)
        row = QHBoxLayout()
        row.addWidget(heading_label(t("missing")))
        self.which = Segments(t("missing"))
        for key in ("facilities", "sources", "changes"):
            self.which.add(t(f"g_{key}"), t(f"g_{key}"), key)
        self.which.currentIndexChanged.connect(lambda _: self._fill())
        row.addWidget(self.which)
        row.addStretch()
        lay.addLayout(row)
        self.table = plain_table(headings(), 3)
        self._whole = WholeTexts(self.table, 3)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._show(r))
        lay.addWidget(self.table, 1)
        self.empty = muted_label(t("none"))
        lay.addWidget(self.empty, 1)
        return card

    # ---- RAIS+ in the browser
    def _keep_address(self) -> str:
        address = clean_address(self.address.text())
        self.error.setText("" if address else t("bad_address", example=number_text(ADDRESS)))
        if address:
            self.address.setText(address)
            self.win.settings.setValue("rais/address", address)
        return address

    def _open(self, path: str) -> None:
        """A page or a list of RAIS+, in the browser of the user, who signs in there."""
        address = self._keep_address()
        if address and not QDesktopServices.openUrl(QUrl(address + path)):
            self.error.setText(t("no_browser"))

    # ---- what is shown
    def refresh(self) -> None:
        win = self.win
        seen = win.db.rais_records()
        facilities = [f for f, _ in win.items]
        self.pending: Pending = pending(facilities, seen, found_again=win.db.found_sources())
        p = self.pending
        counts = {"facilities": len(p.facilities), "sources": len(p.sources), "changes": p.by_hand}
        for key, (label, button) in self.lines.items():
            label.setText(f"{t(f'{key}_line')} <b>{counts[key]:,}</b>")
            allow(button, win.why_not("export") or ("" if counts[key] else t("nothing_to_save")))
        self.waiting.setText(t("waiting", n=f"{len(p.waiting):,}"))
        self.waiting.setVisible(bool(p.waiting))
        allow(self.b_import, win.why_not("import"))
        read = [r for (kind, _), r in seen.items() if kind in ("facility", "source")]
        if read:
            text = t(
                "last",
                date=isolated(max(r.seen for r in read)),
                facilities=counted(sum(r.kind == "facility" for r in read), "facility"),
                sources=counted(sum(r.kind == "source" for r in read), "source"),
            )
        else:
            text = t("never")
        self.last.setText(text)
        homes = sum(s is None for _, s in p.unread)
        self.which.set_count(0, counts["facilities"] + homes)
        self.which.set_count(1, counts["sources"] + len(p.waiting) + len(p.unread) - homes)
        self.which.set_count(2, counts["changes"])
        self._fill()

    def _rows(self) -> list[tuple[Facility, str, str, str, str]]:
        """(facility, number, what it is, where it is, what is needed) of the chosen group."""
        p, group = self.pending, self.which.currentData()
        if group == "facilities":
            rows = [(f, "need_read" if f.rais_no else "need_file") for f in p.facilities]
            rows += [(f, "need_list") for f, s in p.unread if s is None]
            return [(f, f.rais_no, f.name, f.city, t(need)) for f, need in rows]
        if group == "sources":
            return [
                (f, s.rais_no, source_text(s), f.name, t(need))
                for need, rows in (
                    ("need_ready", p.sources),
                    ("need_facility", p.waiting),
                    ("need_list", [(f, s) for f, s in p.unread if s is not None]),
                )
                for f, s in rows
            ]
        return hand_rows(p)

    def _fill(self) -> None:
        rows = self._rows()
        self.table.setRowCount(len(rows))
        self._shown = [f for f, *_ in rows]
        for r, (_f, no, *texts) in enumerate(rows):
            for c, text in enumerate((number_text(no), *texts)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(r, c, item)
        self._whole.measure()
        self.table.setVisible(bool(rows))
        self.empty.setText(t("equal" if self.win.items and not self.pending else "none"))
        self.empty.setVisible(not rows)

    def _show(self, row: int) -> None:
        """The facility of a row, in its details window."""
        fid = self._shown[row].id
        if fid is not None:
            self.win.show_facility_details(fid)
