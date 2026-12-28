"""Import an external source register (RAIS+ list export or any Excel / CSV) by column mapping.

RAIS+ is customized per country, so its export layout is not fixed.  The columns of the file
are matched to RadRiskMap's fields by name (English and Arabic synonyms); the user reviews the
mapping before the import.  The activity unit can come from a column, from the header
("Activity (GBq)") or from a default.  Rows without coordinates can be placed at the centre of
their city (marked as approximate).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .core.nuclides import UNITS
from .excel_io import COLUMNS, ImportResult, _norm, build_facilities
from .geo import Place, places

# field -> header spellings (compared after _norm, i.e. lower-case, unified Arabic letters)
SYNONYMS = {
    "name": ["facility", "facility name", "installation", "site", "site name", "licensee", "authorization holder",
             "authorisation holder", "organization", "organisation", "owner", "user", "holder",
             "المنشأة", "اسم المنشأة", "الجهة", "المرخص له", "الجهة المرخص لها", "المستخدم", "الموقع"],
    "operator": ["operator", "licensee", "company", "الجهة المشغلة", "الشركة", "المشغل"],
    "type": ["facility type", "practice", "application", "sector", "نوع المنشأة", "الممارسة", "الاستخدام", "القطاع"],
    "city": ["city", "town", "municipality", "address city", "location", "region", "المدينة", "البلدية", "المنطقة"],
    "lat": ["latitude", "lat", "y", "gps latitude", "خط العرض"],
    "lon": ["longitude", "lon", "long", "lng", "x", "gps longitude", "خط الطول"],
    "nuclide": ["radionuclide", "nuclide", "isotope", "radioisotope", "radionuclide name", "النظير",
                "النويدة", "النظير المشع"],
    "activity": ["activity", "current activity", "initial activity", "original activity", "reference activity",
                 "النشاط", "النشاط الاشعاعي"],
    "unit": ["unit", "activity unit", "units", "الوحدة", "وحدة النشاط"],
    "ref_date": ["reference date", "activity date", "calibration date", "date of activity", "manufacture date",
                 "manufacturing date", "تاريخ المرجع", "تاريخ النشاط", "تاريخ المعايرة", "تاريخ الصنع"],
    "serial": ["serial", "serial number", "serial no", "source serial number", "source id", "source number",
               "الرقم التسلسلي", "رقم المصدر"],
    "status": ["status", "source status", "state", "الحالة", "حالة المصدر"],
    "form": ["form", "physical form", "source type", "الشكل", "الشكل الفيزيائي"],
    "mobile": ["mobile", "portable", "متنقل"],
    "setting": ["surroundings", "setting", "البيئة المحيطة"],
    "security": ["security", "security measures", "إجراءات الأمن"],
    "threat": ["threat", "threat level", "مستوى التهديد"],
    "notes": ["notes", "remarks", "comments", "ملاحظات"],
}
FIELDS = [k for k, *_ in COLUMNS if k in SYNONYMS]
REQUIRED = ("name", "nuclide", "activity")
_UNIT_IN_HEADER = re.compile(r"[(\[]\s*(tbq|gbq|mbq|ci|mci)\s*[)\]]", re.I)


@dataclass
class Table:
    headers: list[str]
    rows: list[list]
    header_row: int = 1  # spreadsheet row number of the headers


@dataclass
class Mapping:
    columns: dict[str, int | None] = field(default_factory=dict)  # field -> column index
    unit_from_header: str | None = None


def read_table(path: Path) -> Table:
    """First sheet of an .xlsx / .xlsm, or a .csv (UTF-8 or Windows-1256); the header row is the
    first row with at least two non-empty cells."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "cp1256", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = [list(r) for r in csv.reader(io.StringIO(text), dialect)]
    else:
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True, read_only=True)
        try:  # read-only keeps the file open (locked on Windows) until closed
            rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
        finally:
            wb.close()
    for i, r in enumerate(rows):
        if sum(1 for v in r if v not in (None, "")) >= 2:
            headers = [str(v).strip() if v is not None else "" for v in r]
            body = [list(x) + [None] * (len(headers) - len(x)) for x in rows[i + 1:]]
            return Table(headers, body, i + 1)
    return Table([], [], 1)


def unit_in_header(header: str) -> str | None:
    """The unit in a header such as "Activity (GBq)"."""
    u = _UNIT_IN_HEADER.search(header)
    return next(k for k in UNITS if k.lower() == u.group(1).lower()) if u else None


def guess_mapping(headers: list[str]) -> Mapping:
    """Best column for every field: exact synonym first, then a synonym contained in the header."""
    m = Mapping({f: None for f in FIELDS})
    norm = [_norm(_UNIT_IN_HEADER.sub("", h)) for h in headers]
    used = set()
    for exact in (True, False):
        for f in FIELDS:
            if m.columns[f] is not None:
                continue
            for syn in SYNONYMS[f]:
                s = _norm(syn)
                hit = next((i for i, h in enumerate(norm) if i not in used and h and
                            (h == s if exact else (len(s) > 3 and s in h))), None)
                if hit is not None:
                    m.columns[f] = hit
                    used.add(hit)
                    break
    act = m.columns.get("activity")
    if act is not None:
        m.unit_from_header = unit_in_header(headers[act])
    return m


_ARTICLES = {"al", "el", "ar", "er", "as", "es", "ash", "esh", "at", "et", "ad", "ed", "az", "ez", "an", "en"}
_CITY_WORDS = {"city", "town", "municipality", "libya", "مدينه", "بلديه", "ليبيا"}
_BETWEEN_NAMES = re.compile(r"[,،;؛/|()–—-]")
# A street, a basin, a gulf, a company or the district of Zuwara called after a town, which is somewhere else.
_CALLED_AFTER = re.compile(r"(?:شارع|طريق|حوض|خليج|شركة|النقاط|\bgulf of)\s+\w+"
                           r"|\w+\s+(?:street|st|road|rd|basin|oil co(?:mpany)?)\b", re.I)


def _words(name: str) -> list[str]:
    """The words of a place name without what makes no other place of it: capitals, accents, hyphens, the English
    article (El-Beida) and the habits of transcription (ou / oo / u, ee / i, doubled letters, a final h)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))
    s = re.sub("['’‘`ʼʿʾءـ]", "", s).replace("ة", "ه").replace("ى", "ي")
    words = [w for w in re.findall(r"[^\W_]+", s) if w not in _CITY_WORDS]
    if len(words) > 1:
        words = [w for w in words if w not in _ARTICLES]
    for i, w in enumerate(words):
        if w.isascii():
            w = re.sub(r"(.)\1+", r"\1", re.sub("ou|oo", "u", w).replace("ee", "i"))
            words[i] = re.sub("(?<=..)ah$", "a", w)
    return words


@lru_cache(maxsize=1)
def _known_names() -> list[tuple[Place, list[list[str]]]]:
    return [(p, [_words(n) for n in (p.ar, p.en, *p.aka)]) for p in places()]


@lru_cache(maxsize=4096)
def locate_city(name: str) -> tuple[float, float] | None:
    """Centre of a city or town of the bundled list, by any of its usual Arabic and English names.

    First the name alone ("Sebha", "مدينة سرت"), then as one of several names ("Tripoli - Janzour": the first in the
    list, where main cities come first), then among other words ("Benghazi Medical Centre"), but not as the name of
    something else ("Tripoli Street Misrata" is in Misrata).  Only whole words count: "NA" (not available) is not
    Derna."""
    whole = "".join(_words(name))
    parts = {"".join(_words(p)) for p in _BETWEEN_NAMES.split(name)}
    said = f" {' '.join(_words(_CALLED_AFTER.sub(' ', name)))} "
    ways = (lambda p, n: "".join(n) == whole,
            lambda p, n: not p.alone and "".join(n) in parts,
            lambda p, n: not p.alone and f" {' '.join(n)} " in said)
    hit = next((p for way in ways for p, names in _known_names() if any(way(p, n) for n in names)), None)
    return (hit.lat, hit.lon) if hit else None


def convert(table: Table, mapping: Mapping, default_unit: str = "TBq", use_city: bool = True) -> ImportResult:
    unit = mapping.unit_from_header or default_unit
    cols = {f: i for f, i in mapping.columns.items() if i is not None}

    def records():
        for n, row in enumerate(table.rows, start=table.header_row + 1):
            yield n, {f: row[i] if i < len(row) else None for f, i in cols.items()}

    return build_facilities(records(), default_unit=unit, locate=locate_city if use_city else None)
