"""Read the files that RAIS+ exports: its lists (facilities, sealed sources, status history, regions ...)
and its printed reports saved as Excel.

Nothing has to be changed in a file.  Its columns are recognised by their headings, in the internal
spelling of the list exports and in the English and Arabic headings of the reports, and several files
are joined by the numbers that RAIS+ gives to facilities and sources (FAC/0001, SS/0001)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from html import unescape
from pathlib import Path

from ..core.nuclides import unit_code
from ..import_plan import rais_key as key_of
from ..typed import latin_number, plain_decimal, unclear_number
from .lists import GONE, LISTS, status_of

# heading -> what the column holds; compared without capitals, spaces and signs (:func:`_plain`)
HEADINGS = {
    "id": ["Id"],
    "ran": ["RAN", "جرى"],  # of the facility or of the source, as the other columns tell
    "source_no": [
        "Regulatory Authority Source No",
        "Regulatory Authority Source Number",
        "SealedSource",
        "هيئة التنظيم المصدر رقم",
        "مصدر مختوم",
    ],
    "facility_no": [
        "Regulatory Authority Number",
        "Facility Number",
        "رقم هيئة التنظيم",
        "رقم المنشأة",
    ],
    "facility": ["Facility", "Facility Name", "منشأة", "المنشأة", "إسم المنشأة", "اسم المنشأة"],
    "name": ["Name", "اسم", "الاسم"],
    "facility_status": ["Facility Status", "حالة المنشأة"],
    "region": ["Region", "منطقة", "المنطقة"],
    "district": ["District", "يصرف", "اسم الحي", "الحي", "البلدية"],
    "address": ["Address", "تبوك", "العنوان"],
    "person": ["Legal Person", "شخص قانوني", "الشخص القانوني"],
    "practices": ["Practices", "Practice(s)", "Practice", "الممارسات", "الممارسة (ق)", "يمارس"],
    "nuclide": ["Nuclide", "Nuclides", "نوكليد", "النويدات", "النويدة", "النظير"],
    "activity": ["Activity", "نشاط", "النشاط"],
    "current": [
        "Current Activity",
        "Current Radio Activity",
        "CurrentRadioActivity",
        "النشاط الحالي",
    ],
    "activity_date": ["Activity Date", "تاريخ النشاط"],
    "unit": ["Activity Unit", "وحدة النشاط"],
    "serial": ["Serial Number", "Sr. No.", "رقم سري", "الأب رقم.", "الرقم التسلسلي"],
    "maker": ["Manufacturer", "الصانع", "الشركة المصنعة"],
    "model": ["Sealed Model", "Sealed Source Model", "نموذج مختوم", "نموذج المصدر المختوم"],
    "status": ["Source Status", "Sealed Source Status", "حالة المصدر", "حالة المصدر المختوم"],
    "status_date": ["Status Date", "تاريخ الحالة"],
}
_PRINTED = ("print date", "printed on", "date printed", "printing date", "تاريخ الطباعة", "طبع في")
_FOOT = (*_PRINTED, "printed by", "طبع بواسطة")
_SIGNS = re.compile(r"[\W_]+")
_LETTERS = str.maketrans("أإآىة", "ااايه")
_AMOUNT = re.compile(r"([+-]?[\d.,]+(?:[eE][+-]?\d+)?)\s*([^\W\d_]+)?")
_DAY = re.compile(
    r"(\d{1,4})[-/. ](\d{1,2})[-/. ](\d{1,4})(?:[T ]+\d{1,2}:\d\d(?::\d\d(?:\.\d+)?)?\s*(?:[ap]\.?m\.?|[صم])?)?",
    re.I,
)
# "City Hospital (FAC/0001)", as the reports write a facility
_NUMBERED = re.compile(r"(.*\S)\s*[(\[]\s*([^()\[\]]*\d[^()\[\]]*)[)\]]", re.S)
_PLACE = re.compile(
    r"(?<![\d.])(\d{2}\.\d{2,})\s*°?\s*[NnSs]?\s*[,،;؛/ ]\s*(\d{1,2}\.\d{2,})(?![\d.])"
)
HEADING_ROWS = 40  # the titles of a report stand above its headings
FOOT_ROWS = 20  # and who printed it when below its last row


def _plain(text: object) -> str:
    return _SIGNS.sub("", str(text or "").casefold().translate(_LETTERS))


_KIND_OF = {_plain(h): kind for kind, names in HEADINGS.items() for h in names}
# what only RAIS+ calls its columns: "facility number" may stand in any register
_OWN_WORDS = {
    _plain(h)
    for h in (
        "RAN",
        "Regulatory Authority Source No",
        "Regulatory Authority Source Number",
        "Regulatory Authority Number",
        "SealedSource",
        "هيئة التنظيم المصدر رقم",
        "رقم هيئة التنظيم",
    )
}


def text_of(value: object) -> str:
    """A cell as text, without the direction marks of an Arabic document."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]", "", str(value)).strip()


@dataclass
class RaisFacility:
    """A facility as RAIS+ gives it."""

    no: str
    name: str = ""
    rid: str = ""
    status: str = ""
    region: str = ""
    district: str = ""
    address: str = ""
    person: str = ""
    practices: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return key_of(self.no) or "name:" + _plain(self.name)

    def data(self) -> dict:
        return {k: v for k, v in vars(self).items() if v and k not in ("no", "rid")}

    @classmethod
    def of(cls, no: str, rid: str, data: dict) -> RaisFacility:
        return cls(no=no, rid=rid, **{k: v for k, v in data.items() if k in cls.__annotations__})

    @property
    def place(self) -> tuple[float, float] | None:
        """Coordinates written into the address, which RAIS+ has no field for: 32.8872, 13.1913."""
        m = _PLACE.search(latin_number(self.address))
        return (float(m[1]), float(m[2])) if m else None


@dataclass
class RaisSource:
    """A sealed source as RAIS+ gives it."""

    no: str
    rid: str = ""
    nuclide: str = ""
    activity: float | None = None
    unit: str = ""
    day: date | None = None  # of the activity
    current: bool = False  # the activity is the one of ``day``, not of the certificate
    serial: str = ""
    maker: str = ""
    model: str = ""
    status: str = ""
    since: date | None = None  # date of the status
    facility: str = ""  # name of its facility
    facility_no: str = ""
    seen_in: str = ""  # file and row, for messages

    @property
    def key(self) -> str:
        return key_of(self.no)

    @property
    def home(self) -> str:
        """The key of its facility."""
        return key_of(self.facility_no) or (
            "name:" + _plain(self.facility) if self.facility else ""
        )

    def data(self) -> dict:
        out = {}
        for k, v in vars(self).items():
            if v not in ("", None, False) and k not in ("no", "rid", "seen_in"):
                out[k] = v.isoformat() if isinstance(v, date) else v
        return out

    @classmethod
    def of(cls, no: str, rid: str, data: dict) -> RaisSource:
        known = {k: v for k, v in data.items() if k in cls.__annotations__}
        for k in ("day", "since"):
            if known.get(k):
                known[k] = date.fromisoformat(known[k])
        return cls(no=no, rid=rid, **known)


@dataclass
class Problem:
    """A row or a file that could not be used: ``key`` is a message of the import window."""

    where: str
    key: str
    detail: str = ""


@dataclass
class RaisData:
    facilities: dict[str, RaisFacility] = field(default_factory=dict)  # by :attr:`RaisFacility.key`
    sources: dict[str, RaisSource] = field(default_factory=dict)
    lists: dict[str, dict[str, str]] = field(default_factory=dict)  # list -> value -> identifier
    files: list[tuple[str, str, int]] = field(default_factory=list)  # name, kind, rows
    problems: list[Problem] = field(default_factory=list)
    refused: set[str] = field(default_factory=set)  # sources of rows that could not be used
    all_sources: bool = False  # the list of all sources was read, not only a report about some
    order_unclear: bool = False  # in some file no date tells whether the day or the month is first
    example: str = ""  # such a date
    likely: bool | None = None  # the order in the other files: a suggestion, not an answer
    day_first: bool = True


# ------------------------------------------------------------------ sheets
def sheets_of(path: Path) -> Iterator[tuple[str, list[list]]]:
    """(sheet name, rows) of an Excel file, or the rows of a CSV file."""
    if path.suffix.lower() == ".csv":
        from ..register_import import csv_rows

        yield path.stem, csv_rows(path)
        return
    from openpyxl import load_workbook

    book = load_workbook(path, data_only=True, read_only=True)
    try:  # read-only keeps the file open (locked on Windows) until closed
        for sheet in book.worksheets:
            yield sheet.title, [list(r) for r in sheet.iter_rows(values_only=True)]
    finally:
        book.close()


def columns_of(row: Sequence[object]) -> dict[str, int]:
    """What the columns below this row of headings hold; the first of two equal headings counts."""
    found: dict[str, int] = {}
    for i, cell in enumerate(row):
        kind = _KIND_OF.get(_plain(cell)) if isinstance(cell, str) else None
        if kind:
            found.setdefault(kind, i)
    return found


def headings(rows: Sequence[Sequence[object]]) -> tuple[int, dict[str, int]]:
    """(index of the row of headings, its columns): the row with the most known headings."""
    best: tuple[int, dict[str, int]] = (0, {})
    for i, row in enumerate(rows[:HEADING_ROWS]):
        found = columns_of(row)
        if len(found) > len(best[1]):
            best = (i, found)
    return best


def kind_of(sheet: str, columns: dict[str, int]) -> str:
    """What the rows of a sheet are: a "facility", a "source", its "history", the values of a list of
    RAIS+ (then its name), or nothing that is known here ("")."""
    listed = next((n for n in LISTS if _plain(n) == _plain(sheet)), "")
    if listed and "name" in columns and "id" in columns:
        return listed
    about_source = {"nuclide", "status", "current", "activity", "serial", "model"} & columns.keys()
    if "source_no" in columns and about_source:
        return "source" if "nuclide" in columns or "facility_no" in columns else "history"
    if "ran" in columns and "nuclide" in columns:
        return "source"
    if "ran" in columns and ("facility_status" in columns or "practices" in columns):
        return "facility"
    if "facility_no" in columns and ("name" in columns or "facility" in columns):
        return "facility"
    return ""


def is_rais_file(path: Path) -> bool:
    """Whether a file comes from RAIS+ (for the import of other registers, which asks for every column)."""
    try:
        for name, rows in sheets_of(path):
            at, columns = headings(rows)
            if kind_of(name, columns) and _OWN_WORDS & {_plain(c) for c in rows[at]}:
                return True
    except Exception:  # noqa: BLE001 - not a readable file: the caller says so
        return False
    return False


# ------------------------------------------------------------------ cells
def parts_of_day(text: str) -> tuple[int, int, int] | None:
    m = _DAY.fullmatch(re.sub(r"\s+", " ", latin_number(text)).strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def day_order(texts: Iterable[str]) -> bool | None:
    """Whether the day comes before the month, as far as the dates themselves tell; else None."""
    first = second = False
    for text in texts:
        p = parts_of_day(text)
        if p and p[0] < 1000:
            first |= p[0] > 12
            second |= p[1] > 12
    return None if first == second else first


def read_day(value: object, day_first: bool) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    p = parts_of_day(text_of(value))
    if p is None:
        return None
    y, m, d = p if p[0] > 999 else (p[2], p[1], p[0]) if day_first else (p[2], p[0], p[1])
    try:
        return date(y, m, d) if 1900 <= y <= 2100 else None
    except ValueError:
        return None


def read_amount(value: object, unit: str = "") -> tuple[float | None, str, str]:
    """(number, unit, problem) of "3.2E+00 TBq", or of a number whose unit is known otherwise."""
    if isinstance(value, bool):
        return None, "", "activity"
    if isinstance(value, (int, float)):
        return float(value), unit, "" if unit else "unit"
    text = latin_number(text_of(value))
    if not text or unit_code(text):  # RAIS+ writes the unit also when there is no number
        return None, "", ""
    m = _AMOUNT.fullmatch(text)
    if m is None:
        return None, "", "activity"
    if unclear_number(m[1]):
        return None, "", "activity_unclear"
    try:
        number = float(plain_decimal(m[1]))
    except ValueError:
        return None, "", "activity"
    if m[2] and unit_code(m[2]) is None:
        return None, "", "unit"
    unit = unit_code(m[2]) or unit
    return number, unit, "" if unit else "unit"


def split_name(text: str) -> tuple[str, str]:
    """(name, number) of "City Hospital (FAC/0001)"; the number is empty when there is none."""
    m = _NUMBERED.fullmatch(text)
    return (m[1].strip(), m[2].strip()) if m else (text, "")


# ------------------------------------------------------------------ files
@dataclass
class _Sheet:
    file: str
    kind: str
    first: int  # number of the first row below the headings, as Excel counts
    columns: dict[str, int]
    rows: list[list]
    printed: object = None  # the date of a report, as it is written
    made: date = field(default_factory=date.today)
    unit: str = ""  # from the heading of the activity: "Activity (GBq)"

    def cell(self, row: Sequence[object], kind: str) -> object:
        i = self.columns.get(kind)
        return row[i] if i is not None and i < len(row) else None

    def text(self, row: Sequence[object], kind: str) -> str:
        return text_of(self.cell(row, kind))


def _printed(rows: Iterable[Sequence[object]]) -> object:
    """The date that a report says it was printed on: in the cell of its label, or in the next one."""
    for row in rows:
        cells = [c for c in row if c not in (None, "")]
        for i, cell in enumerate(cells):
            text = text_of(cell).casefold()
            label = next((p for p in _PRINTED if p in text), "")
            if label:
                rest = text.split(label, 1)[1].strip(" :：")
                m = _DAY.search(latin_number(rest))
                if m:
                    return m[0]
                if i + 1 < len(cells):
                    return cells[i + 1]
    return None


def _open(path: Path) -> tuple[list[_Sheet], list[Problem]]:
    out: list[_Sheet] = []
    for name, rows in sheets_of(path):
        at, columns = headings(rows)
        kind = kind_of(name, columns)
        if not kind:
            continue
        made = min(date.fromtimestamp(path.stat().st_mtime), date.today())
        printed = _printed((*rows[:at], *rows[at + 1 :][-FOOT_ROWS:]))
        sheet = _Sheet(path.name, kind, at + 2, columns, rows[at + 1 :], printed, made)
        out.append(sheet)
    return out, [] if out else [Problem(path.name, "not_rais")]


def read(paths: Iterable[Path], day_first: bool | None = None) -> RaisData:
    """The facilities and sources of one or more files exported at about the same time.

    ``day_first``: the order in the dates, when the user had to say it; otherwise the dates tell it."""
    data = RaisData()
    opened: list[_Sheet] = []
    for path in paths:
        try:
            found, problems = _open(Path(path))
        except Exception:  # noqa: BLE001 - damaged, protected or not a workbook: say so, read the others
            found, problems = [], [Problem(Path(path).name, "unreadable")]
        data.problems += problems
        opened += found
    # each file by its own dates first: two files may have been made with different settings
    orders: dict[str, bool | None] = {}  # only the files with dates that could be read both ways
    for s in opened:
        texts = [s.text(r, k) for r in s.rows for k in ("activity_date", "status_date")]
        texts.append(text_of(s.printed))
        both_ways = [t for t in texts if read_day(t, True) != read_day(t, False)]
        if both_ways and orders.get(s.file) is None:
            orders[s.file] = day_order(texts)
            if orders[s.file] is None:
                data.example = data.example or both_ways[0]
    told = {o for o in orders.values() if o is not None}
    # another file may have been made with other settings: it suggests an answer, no more
    data.order_unclear = None in orders.values()
    data.likely = told.pop() if len(told) == 1 else None
    general = day_first if day_first is not None else data.likely
    data.day_first = True if general is None else general
    for s in opened:
        own = orders.get(s.file)
        first = data.day_first if own is None else own
        if s.kind in LISTS:
            _read_list(s, data)
        elif s.kind == "facility":
            _read_facilities(s, data)
        else:
            _read_sources(s, data, first)
        data.files.append((s.file, s.kind, len(s.rows)))
        data.all_sources |= s.kind == "source" and "id" in s.columns
    _join(data)
    return data


def _read_list(s: _Sheet, data: RaisData) -> None:
    values = data.lists.setdefault(s.kind, {})
    for row in s.rows:
        name, rid = s.text(row, "name"), s.text(row, "id")
        if name and rid:
            values[name] = rid.lower()


def _no_record(no: str, row: Sequence[object]) -> bool:
    """An empty row, or the foot of a report: who printed it and when, the number of the page."""
    if not any(c.isdigit() for c in no):
        return True
    return any(
        word in text_of(cell).casefold() for cell in row if isinstance(cell, str) for word in _FOOT
    )


def _filled[T: (RaisFacility, RaisSource)](old: T, new: T) -> T:
    """``old`` with its empty fields taken from ``new``."""
    return replace(old, **{k: v for k, v in vars(new).items() if not getattr(old, k) and v})


def _read_facilities(s: _Sheet, data: RaisData) -> None:
    for row in s.rows:
        no = s.text(row, "ran") or s.text(row, "facility_no")
        name = s.text(row, "name") or s.text(row, "facility")
        if not name or _no_record(no, row):
            continue
        f = RaisFacility(
            no=no,
            name=name,
            rid=s.text(row, "id").lower(),
            status=s.text(row, "facility_status"),
            region=s.text(row, "region"),
            district=s.text(row, "district"),
            address=s.text(row, "address"),
            person=s.text(row, "person"),
            # the list export writes "Research &amp; Teaching" where several values share a cell
            practices=[
                p.strip()
                for p in re.split(r"[,;،\n]", unescape(s.text(row, "practices")))
                if p.strip()
            ],
        )
        old = data.facilities.get(f.key)
        data.facilities[f.key] = _filled(old, f) if old else f


def _newer(old: RaisSource, new: RaisSource) -> bool:
    """Whether ``new`` tells a later state of the source.  A transfer ends at the old facility and
    begins at the new one on the same day: the place where it is counts."""
    if not new.status:
        return False
    if not old.status or old.since is None:
        return True
    if new.since is None or new.since != old.since:
        return new.since is not None and new.since > old.since
    return not (status_of(new.status) in GONE and status_of(old.status) not in GONE)


def _read_sources(s: _Sheet, data: RaisData, day_first: bool) -> None:
    made = read_day(s.printed, day_first) or s.made
    for at, row in enumerate(s.rows, start=s.first):
        no = s.text(row, "source_no") or s.text(row, "ran")
        if not (s.text(row, "nuclide") or s.text(row, "status")) or _no_record(no, row):
            continue
        where = f"{s.file}: {at}"
        unit = unit_code(s.text(row, "unit")) or ""
        number, its_unit, wrong = read_amount(s.cell(row, "activity"), unit)
        day, current = read_day(s.cell(row, "activity_date"), day_first), False
        written = s.text(row, "activity_date")
        if number is None and not wrong and "current" in s.columns:
            number, its_unit, wrong = read_amount(s.cell(row, "current"), unit)
            day, current, written = made, True, ""
        if wrong:
            shown = s.text(row, "activity") or s.text(row, "current")
            data.problems.append(Problem(where, wrong, f"{no}: {shown}"))
            data.refused.add(key_of(no))
            continue
        if written and day is None:
            data.problems.append(Problem(where, "date", f"{no}: {written}"))
            data.refused.add(key_of(no))
            continue
        since = read_day(s.cell(row, "status_date"), day_first)
        facility, facility_no = s.text(row, "facility"), ""
        if "id" not in s.columns:  # the lists give the name alone, which may end with "(2)"
            facility, facility_no = split_name(facility)
        r = RaisSource(
            no=no,
            rid=s.text(row, "id").lower() if s.kind == "source" else "",
            nuclide=s.text(row, "nuclide"),
            activity=number,
            unit=its_unit if number is not None else "",
            day=day if number is not None else None,
            current=current,
            serial=s.text(row, "serial"),
            maker=s.text(row, "maker"),
            model=s.text(row, "model"),
            status=s.text(row, "status"),
            since=since,
            facility=facility,
            facility_no=s.text(row, "facility_no") or facility_no,
            seen_in=where,
        )
        old = data.sources.get(r.key)
        data.sources[r.key] = _merged(old, r) if old else r


def _number_of(place: RaisSource, other: RaisSource) -> str:
    """The number of the facility in ``place``; a row that gives only its name has it from ``other``."""
    same = _plain(place.facility) == _plain(other.facility)
    return place.facility_no or (other.facility_no if same else "")


def _merged(old: RaisSource, new: RaisSource) -> RaisSource:
    state = ("status", "since", "facility", "facility_no")
    amount = ("activity", "unit", "day", "current")
    if _newer(old, new):
        old = replace(old, status=new.status, since=new.since)
        if new.facility or new.facility_no:
            old = replace(old, facility=new.facility, facility_no=_number_of(new, old))
    elif not old.home and new.home:
        old = replace(old, facility=new.facility, facility_no=new.facility_no)
    else:
        old = replace(old, facility_no=_number_of(old, new))
    # the activity of the certificate is worth more than a calculated one
    if new.activity is not None and (old.activity is None or (old.current and not new.current)):
        old = replace(old, **{k: getattr(new, k) for k in amount})
    rest = replace(new, **{k: getattr(old, k) for k in (*state, *amount)})
    return _filled(old, rest)


def _join(data: RaisData) -> None:
    """Give every source the number of its facility, and make the facilities that only a report names."""
    by_name: dict[str, list[RaisFacility]] = {}
    for f in data.facilities.values():
        by_name.setdefault(_plain(f.name), []).append(f)
    for s in data.sources.values():
        if not s.facility_no and s.facility:
            same = by_name.get(_plain(s.facility), [])
            if len(same) == 1:
                s.facility_no = same[0].no
        if s.home and s.home not in data.facilities:
            f = RaisFacility(no=s.facility_no, name=s.facility)
            data.facilities[s.home] = f
            by_name.setdefault(_plain(f.name), []).append(f)
        elif s.home and not s.facility:
            s.facility = data.facilities[s.home].name
