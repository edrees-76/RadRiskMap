"""Write what RAIS+ does not have yet, in the form that its import page takes.

The import page of RAIS+ only adds records.  It knows the values of its lists by their identifiers, not by
their names, and it makes the identifier of a new facility itself.  So the facilities go first; the list
that RAIS+ then exports brings their identifiers back, and with them the file of the sources is written.

Facilities and sources that RAIS+ has not numbered get a number of a series of this program
(RRM-FAC/0001, RRM-SS/0001), which can never meet the automatic numbers of RAIS+."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from ..core.model import Facility, Source
from ..db import RaisRecord
from ..files import replacing
from ..import_plan import rais_key
from ..register_import import locate_city
from ..safe_cells import xlsx_as_text
from .compare import Seen, readable
from .lists import IN_OPERATION, OUR_NUMBER, TO_RAIS, TYPE_PRACTICE, Ids, ids_of

SERIES = {"facility": "RRM-FAC/{:04d}", "source": "RRM-SS/{:04d}"}
# as text and as a date, RAIS+ reads the same day: the form in which it writes dates for itself
DATE_FORM = "mm/dd/yyyy hh:mm:ss"
# its import page refuses a file with a column that is no field of the list (SourceId is one of the sources)
FACILITY_FIELDS = (
    "RAN",
    "Name",
    "FacilityStatus",
    "Address",
    "District",
    "Region",
    "LegalPerson",
    "Practices",
)
SOURCE_FIELDS = ("SourceId", "RAN", "Nuclide", "Activity", "ActivityDate", "SerialNumber")
# RAIS+ writes the new source into the last column; without that column it is in none of its lists
HISTORY_FIELDS = (
    "ParentSourceId",
    "Facility",
    "SourceStatus",
    "StatusDate",
    "Comments",
    "SealedSourceId",
)
_SMALLER = {
    "TBq": "GBq",
    "GBq": "MBq",
    "MBq": "kBq",
    "kBq": "Bq",
    "kCi": "Ci",
    "Ci": "mCi",
    "mCi": "\u00b5Ci",
}
_COMMENT = {"disused": "Disused", "lost": "Reported lost", "stolen": "Reported stolen"}


def number(
    register: Iterable[Facility], facilities: Collection[int], sources: Collection[int]
) -> list[Facility]:
    """Copies of the facilities in which one of these facilities or sources (by id) got a number."""
    register = list(register)
    last = {"fac": 0, "ss": 0}
    given = [f.rais_no for f in register] + [s.rais_no for f in register for s in f.sources]
    for no in given:
        m = OUR_NUMBER.fullmatch(rais_key(no))
        if m:
            last[m[1]] = max(last[m[1]], int(m[2]))

    def new(kind: str) -> str:
        last[kind] += 1
        return SERIES["facility" if kind == "fac" else "source"].format(last[kind])

    out = []
    for f in register:
        copy = replace(f, sources=[replace(s) for s in f.sources])
        if f.id in facilities and not f.rais_no:
            copy.rais_no = new("fac")
        for s in copy.sources:
            if s.id in sources and not s.rais_no:
                s.rais_no = new("ss")
        if copy != f:
            out.append(copy)
    return out


# ------------------------------------------------------------------ sheets
def _sheet(
    book: Workbook, title: str, fields: Sequence[str], rows: Iterable[Mapping[str, object]]
) -> None:
    sheet = book.create_sheet(title)
    sheet.append(list(fields))
    for row in rows:
        sheet.append([row.get(k) for k in fields])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for i, name in enumerate(fields, start=1):
        sheet.column_dimensions[sheet.cell(1, i).column_letter].width = (
            44 if name in ("Name", "Activity") else 24
        )
        if name.endswith("Date"):
            for (cell,) in sheet.iter_rows(min_row=2, min_col=i, max_col=i):
                cell.number_format = DATE_FORM
    xlsx_as_text(sheet, min_row=2)


def _book(path: Path, sheets: Sequence[tuple[str, Sequence[str], list[dict]]]) -> None:
    book = Workbook()
    book.remove(book.active)
    for title, fields, rows in sheets:
        _sheet(book, title, fields, rows)
    with replacing(path) as part:
        book.save(part)


def _district(city: str, ids: Ids) -> str | None:
    """Identifier of the district of RAIS+ that stands for the town, if its list was read."""
    place = locate_city(city) if city else None
    known = ids.learned.get("District", {})
    return next((i for name, i in known.items() if place and locate_city(name) == place), None)


def write_facilities(path: Path, facilities: Iterable[Facility], ids: Ids) -> None:
    """The file for the import page of «Facility» in RAIS+; the facilities are numbered already."""
    rows = []
    for f in facilities:
        practice = TYPE_PRACTICE.get(f.type)
        rows.append(
            {
                "RAN": f.rais_no,
                "Name": f.name,
                "FacilityStatus": ids.of("FacilityStatus", IN_OPERATION),
                "Address": f.city or None,
                "District": _district(f.city, ids),
                "LegalPerson": f.operator or None,
                "Practices": ids.of("Practice", practice) if practice else None,
            }
        )
    # a column that RAIS+ would have to match by hand is left out when it holds nothing
    fields = [k for k in FACILITY_FIELDS if any(row.get(k) for row in rows)]
    _book(path, [("Records", fields, rows)])


def whole(value: float, unit: str) -> tuple[int, str]:
    """The same activity as a whole number: 3.7 GBq is 3700 MBq."""
    value, unit = readable(value, unit)
    amount = Decimal(f"{value:.12g}")
    while amount != amount.to_integral_value():
        if unit not in _SMALLER:  # what is left of a microcurie or of a becquerel
            return max(1, round(amount * (37_000 if unit.endswith("Ci") else 1))), "Bq"
        amount, unit = amount * 1000, _SMALLER[unit]
    return int(amount), unit


def activity_text(s: Source, ids: Ids) -> str:
    """ "37E2, 5f0c...": 3700, and the identifier of its unit.

    RAIS+ takes an activity only with an exponent, and reads it in the language of its user, where a
    decimal point or a minus may be another sign.  A whole number and the count of its zeros need neither."""
    value, unit = whole(s.activity, s.unit)
    digits = str(value).rstrip("0")
    return f"{digits}E{len(str(value)) - len(digits)}, {ids.of('ActivityUnit', unit)}"


def write_sources(
    path: Path,
    items: Iterable[tuple[Facility, Source]],
    seen: Seen,
    since: Mapping[tuple[str, str], str],
    today: date | None = None,
) -> None:
    """The file for the import page of «Sealed Source» in RAIS+: the sources, and where each one is.

    ``since``: when the status of a source was last changed here (:meth:`..db.Database.last_status_dates`)."""
    today = today or date.today()
    ids = ids_of(seen)
    homes: dict[str, RaisRecord] = {
        rais_key(no): r for (kind, no), r in seen.items() if kind == "facility"
    }
    records, history = [], []
    for n, (f, s) in enumerate(items, start=1):
        known = ids.nuclide(s.nuclide)
        assert known is not None
        records.append(
            {
                "SourceId": n,
                "RAN": s.rais_no,
                "Nuclide": known[1],
                "Activity": activity_text(s, ids),
                "ActivityDate": datetime.combine(s.ref_date, time()),
                "SerialNumber": s.serial.strip() or None,
            }
        )
        when = since.get((s.label.lower(), s.nuclide)) or today.isoformat()
        comments = [_COMMENT[s.status]] if s.status in _COMMENT else []
        if s.nuclide != known[0]:
            comments.append(s.nuclide)
        history.append(
            {
                "ParentSourceId": n,
                "Facility": homes[rais_key(f.rais_no)].rid,
                "SourceStatus": ids.of("SourceStatus", TO_RAIS[s.status]),
                "StatusDate": datetime.combine(date.fromisoformat(when[:10]), time()),
                "Comments": f"{' - '.join(comments)} (RadRiskMap)" if comments else None,
            }
        )
    fields = [
        k for k in SOURCE_FIELDS if k != "SerialNumber" or any(r["SerialNumber"] for r in records)
    ]
    _book(path, [("Records", fields, records), ("HistoryRecords", HISTORY_FIELDS, history)])


def write_table(
    path: Path, title: str, headings: Sequence[str], rows: Iterable[Sequence[str]], rtl: bool
) -> None:
    """A list to read while the changes are entered in RAIS+ by hand."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = title
    sheet.append(list(headings))
    for row in rows:
        sheet.append(list(row))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = 28
    sheet.freeze_panes = "A2"
    sheet.sheet_view.rightToLeft = rtl
    xlsx_as_text(sheet, min_row=2)
    with replacing(path) as part:
        book.save(part)
