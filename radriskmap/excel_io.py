"""Excel import / export of the facility and source register.

One row per radioactive source; the facility columns repeat on every row and
rows with the same facility name and location are grouped into one facility.
Headers and list values are accepted in English or Arabic (codes, English
labels or Arabic labels), so a template filled in either language imports.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .core.model import (
    FACILITY_TYPES,
    FORMS,
    SECURITY_STATUS,
    SETTINGS,
    SOURCE_STATUS,
    THREAT_LEVELS,
    Facility,
    Source,
)
from .core.nuclides import NUCLIDES, UNITS, unit_code
from .core.validate import ValidationError, validate_facility
from .files import replacing
from .gui.i18n import ENUMS, language, tr
from .typed import plain_decimal, read_moment, unclear_number

# key, English header, Arabic header, allowed values (None = free / numeric)
# start of the note on facilities placed at their city because coordinates were missing
APPROX_MARK = "Approximate location"

COLUMNS = [
    ("name", "Facility name", "اسم المنشأة", None),
    ("type", "Facility type", "نوع المنشأة", FACILITY_TYPES),
    ("operator", "Operator", "الجهة المشغلة", None),
    ("city", "City", "المدينة", None),
    ("lat", "Latitude (°N)", "خط العرض", None),
    ("lon", "Longitude (°E)", "خط الطول", None),
    ("setting", "Surroundings", "البيئة المحيطة", SETTINGS),
    ("security", "Security measures", "إجراءات الأمن", SECURITY_STATUS),
    ("threat", "Threat level", "مستوى التهديد", THREAT_LEVELS),
    ("incidents", "Previous incidents", "حوادث سابقة", ("no", "yes")),
    ("nuclide", "Radionuclide", "النظير", tuple(sorted(NUCLIDES))),
    ("activity", "Activity", "النشاط", None),
    ("unit", "Unit", "الوحدة", tuple(UNITS)),
    ("ref_date", "Reference date", "تاريخ المرجع", None),
    ("form", "Form", "الشكل", FORMS),
    ("mobile", "Mobile", "متنقل", ("no", "yes")),
    ("serial", "Serial No.", "الرقم التسلسلي", None),
    ("status", "Status", "الحالة", SOURCE_STATUS),
    ("notes", "Notes", "ملاحظات", None),
    # the mark keeps the plus sign on the right of RAIS+ in an Arabic sheet
    ("rais_facility", "Facility No. in RAIS+", "رقم المنشأة في RAIS+\u200e", None),
    ("rais_source", "Source No. in RAIS+", "رقم المصدر في RAIS+\u200e", None),
]
REQUIRED = ("name", "lat", "lon", "nuclide", "activity")
# the columns about the source of the row; the others describe its facility
SOURCE_FIELDS = (
    "nuclide",
    "activity",
    "unit",
    "ref_date",
    "form",
    "mobile",
    "serial",
    "status",
    "rais_source",
)
_YES_NO = {"yes": ("Yes", "نعم"), "no": ("No", "لا")}
_TRUE = {"yes", "y", "true", "1", "نعم", "x", "✓"}
_FALSE = {"no", "n", "false", "0", "لا", ""}


def _norm(s: object) -> str:
    s = re.sub("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", str(s or "")).strip().lower()
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", s)


_HEADER = {}
for key, en, ar, _ in COLUMNS:
    for h in (key, en, ar):
        _HEADER[_norm(h)] = key


def _label(value: str, lang: str) -> str:
    pair = ENUMS.get(value) or _YES_NO.get(value)
    if pair is None:
        return value
    return pair[1] if lang == "ar" else pair[0]


def _enum(raw: object, allowed: Iterable[str]) -> str | None:
    """Code for ``raw`` given as a code, English label or Arabic label."""
    n = _norm(raw)
    for code in allowed:
        pair = ENUMS.get(code) or _YES_NO.get(code) or (code, code)
        if n in (_norm(code), _norm(pair[0]), _norm(pair[1])):
            return code
    return None


def _is_sealed(raw: object) -> bool:
    """Register wordings of a sealed source ("Sealed radioactive source", "sealed (Cat. 3)" ...);
    "unsealed" / "non-sealed" mean the opposite and are left for the user to classify."""
    n = _norm(raw)
    return "seal" in n and not re.search(r"\b(un|non|not)[\s-]*seal", n)


def _number(raw: object) -> float | None:
    if isinstance(raw, bool):  # a ticked box is not a number
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = plain_decimal(str(raw or "")).strip()
    m = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*[°º]\s*(\d+(?:\.\d+)?)?\s*['′]?\s*(\d+(?:\.\d+)?)?\s*[\"″]?\s*[NEشق]?",
        s,
    )
    if m:  # degrees / minutes / seconds
        d, mi, se = (float(x) if x else 0.0 for x in m.groups())
        return d + mi / 60 + se / 3600
    try:
        return float(s)
    except ValueError:
        return None


def _date(raw: object) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    got = read_moment(str(raw or ""))
    return got[0] if got else None


@dataclass
class ImportResult:
    facilities: list[Facility] = field(default_factory=list)
    errors: list[tuple[int, str]] = field(default_factory=list)  # (row, message key + detail)
    rows: int = 0
    approximate: int = 0  # facilities placed at their city because coordinates were missing
    warnings: list[tuple[int, str]] = field(default_factory=list)
    assumptions: list[tuple[int, dict[str, str]]] = field(default_factory=list)
    origin: list[tuple[int, Facility, Source]] = field(
        default_factory=list
    )  # each source and its row

    def review_lines(self) -> list[str]:
        return [assumption_note(row, values) for row, values in self.assumptions] + [
            tr("import_warning", row=row, warning=tr(key)) for row, key in self.warnings
        ]

    @property
    def n_sources(self) -> int:
        return sum(len(f.sources) for f in self.facilities)


def assumption_text(values: dict[str, str]) -> str:
    labels = {k: ar if language() == "ar" else en for k, en, ar, _ in COLUMNS}
    return "; ".join(f"{labels[k]}={_label(v, language())}" for k, v in values.items())


def assumption_note(row: int, values: dict[str, str]) -> str:
    return tr("import_assumptions", row=row, detail=assumption_text(values))


def _missing(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# element names / spellings met in registers -> library symbol
_ELEMENTS = {
    "americium": "Am",
    "barium": "Ba",
    "cadmium": "Cd",
    "californium": "Cf",
    "carbon": "C",
    "cesium": "Cs",
    "caesium": "Cs",
    "cobalt": "Co",
    "curium": "Cm",
    "gadolinium": "Gd",
    "germanium": "Ge",
    "gold": "Au",
    "iodine": "I",
    "iridium": "Ir",
    "iron": "Fe",
    "krypton": "Kr",
    "molybdenum": "Mo",
    "nickel": "Ni",
    "palladium": "Pd",
    "phosphorus": "P",
    "plutonium": "Pu",
    "polonium": "Po",
    "promethium": "Pm",
    "radium": "Ra",
    "ruthenium": "Ru",
    "selenium": "Se",
    "strontium": "Sr",
    "technetium": "Tc",
    "thallium": "Tl",
    "thulium": "Tm",
    "tritium": "H",
    "ytterbium": "Yb",
    "سيزيوم": "Cs",
    "كوبالت": "Co",
    "إيريديوم": "Ir",
    "ايريديوم": "Ir",
    "أمريسيوم": "Am",
    "امريسيوم": "Am",
    "راديوم": "Ra",
    "سترونشيوم": "Sr",
    "سيلينيوم": "Se",
    "يود": "I",
    "تكنيشيوم": "Tc",
}


_BY_NAME = {_norm(n): n for n in NUCLIDES}


def nuclide_code(raw: object) -> str | None:
    """Library name for spellings such as 'Cs-137', 'Cs137', '137Cs', 'Cesium 137', 'Am-Be', 'Am-241/Be'."""
    text = str(raw or "").strip()
    if not text:
        return None
    direct = _BY_NAME.get(_norm(text))
    if direct:
        return direct
    t = text.lower().replace("ـ", "")
    be = bool(re.search(r"(/|-|\s)be\b|\bbe\b|beryllium|\b(am|pu)be\b", t))
    m = re.search(r"([a-z\u0600-\u06ff]+)\s*-?\s*(\d{1,3})(m?)\b", t) or re.search(
        r"(\d{1,3})(m?)\s*-?\s*([a-z\u0600-\u06ff]+)", t
    )
    if not m:
        if re.match(r"am(ericium)?[\s/()+-]*be(ryllium)?\b", t):  # not "amount to be measured"
            return "Am-241/Be"
        return None
    if m.group(1).isdigit():
        mass, meta, el = m.group(1), m.group(2), m.group(3)
    else:
        el, mass, meta = m.group(1), m.group(2), m.group(3)
    if be and el.endswith("be") and len(el) > 2:  # "AmBe 241"
        el = el[:-2]
    sym = _ELEMENTS.get(el, el.capitalize() if len(el) <= 2 else None)
    if not sym:
        return None
    name = f"{sym}-{mass}{meta}"
    if be and f"{name}/Be" in NUCLIDES:
        return f"{name}/Be"
    return name if name in NUCLIDES else None


def nuclides_in(raw: object) -> tuple[list[str], list[str]]:
    """The radionuclides of a cell, and the names that are not in the library.

    Commas separate the radionuclides of one source; "Cs-137/Ba-137m" is one with its daughter."""
    found: list[str] = []
    unknown: list[str] = []
    for part in re.split(r"[,;،؛\n+&]", str(raw or "")):
        code = nuclide_code(part)
        if code is not None and code not in found:
            found.append(code)
        elif code is None and part.strip():
            unknown.append(part.strip())
    return found, unknown


def most_dangerous(nuclides: list[str]) -> str:
    """The radionuclide with the smallest D-value: a source with several is assessed as if it were all this one."""
    return min(nuclides, key=lambda n: NUCLIDES[n].d_value_tbq)


_STATUS_ALIASES = {
    "in storage": "stored",
    "storage": "stored",
    "spent": "disused",
    "waste": "disused",
    "managed as waste": "disused",
    "in service": "in_use",
    "active": "in_use",
    "used": "in_use",
}


def _type_code(raw: object) -> str | None:
    """The facility type of a practice, as registers name it (Radiotherapy, Well Logging ...)."""
    from .rais.lists import facility_type

    return facility_type(re.split(r"[,;،؛\n]", str(raw)))


def build_facilities(
    records: Iterable[tuple[int, dict[str, Any]]],
    default_unit: str = "TBq",
    locate: Callable[[str], tuple[float, float] | None] | None = None,
) -> ImportResult:
    """Facilities from row records ``(row_number, {field: raw value})``.

    ``locate(city) -> (lat, lon) | None`` places a row that has no coordinates at its city;
    such facilities are marked in their notes so the location gets checked.
    """
    res = ImportResult()
    allowed = {k: a for k, _, _, a in COLUMNS if a is not None and k != "nuclide"}
    groups: dict[tuple, list[Facility]] = {}
    approx_note = f"{APPROX_MARK} (city centre) - check the coordinates."
    for r, rec in records:
        if all(v in (None, "") for v in rec.values()):
            continue
        res.rows += 1
        errs = []
        name = str(rec.get("name") or "").strip()
        lat, lon = _number(rec.get("lat")), _number(rec.get("lon"))
        approx = False
        if (lat is None or lon is None) and locate and rec.get("city"):
            hit = locate(str(rec.get("city")))
            if hit:
                lat, lon = hit
                approx = True
        act = _number(rec.get("activity"))
        # a facility registered before its sources (the export writes it as one such row)
        bare = all(_missing(rec.get(k)) for k in ("nuclide", "activity", "serial"))
        if not name:
            errs.append("name")
        if lat is None or lon is None:
            city = str(rec.get("city") or "").strip()
            errs.append(f"city:{city}" if locate and any(map(str.isalpha, city)) else "coords")
        if isinstance(rec.get("activity"), str) and unclear_number(rec["activity"]):
            act = None
            errs.append(f"activity_ambiguous:{str(rec.get('activity')).strip()}")
        elif act is None and not bare:
            errs.append("activity")
        vals = {}
        for k, opts in allowed.items():
            raw = rec.get(k)
            if _missing(raw):
                continue
            code = unit_code(raw) if k == "unit" else _enum(raw, opts)
            if code is None and k == "type":
                code = _type_code(raw)
            if code is None and k == "status":
                code = _STATUS_ALIASES.get(_norm(raw))
            if code is None and k == "form" and _is_sealed(raw):
                code = "sealed"
            if code is None:
                errs.append(f"value:{k}={raw}")
            vals[k] = code
        nuclides, _ = nuclides_in(rec.get("nuclide"))
        nuc = most_dangerous(nuclides) if nuclides else None
        if nuc is None and not bare:
            errs.append("nuclide")
        ref = _date(rec.get("ref_date")) if not _missing(rec.get("ref_date")) else date.today()
        if ref is None:
            errs.append("date")
        if errs:
            res.errors.extend((r, e) for e in errs)
            continue
        assert lat is not None and lon is not None and ref is not None  # or it is in ``errs``
        candidate = Facility(
            name=name,
            lat=lat,
            lon=lon,
            type=vals.get("type") or "other",
            setting=vals.get("setting") or "urban",
            security=vals.get("security") or "partial",
            threat=vals.get("threat") or "low",
            sources=[]
            if nuc is None or act is None  # ``bare``, or it is in ``errs``
            else [
                Source(
                    nuclide=nuc,
                    activity=act,
                    unit=vals.get("unit") or default_unit,
                    ref_date=ref,
                    form=vals.get("form") or "sealed",
                    mobile=vals.get("mobile") == "yes",
                    serial=str(rec.get("serial") or "").strip(),
                    status=vals.get("status") or "in_use",
                    rais_no=str(rec.get("rais_source") or "").strip(),
                )
            ],
        )
        try:
            res.warnings.extend((r, warning) for warning in validate_facility(candidate))
        except ValidationError as e:
            res.errors.extend((r, error) for error in e.errors)
            continue
        defaults = {
            "type": "other",
            "setting": "urban",
            "security": "partial",
            "threat": "low",
            "incidents": "no",
            "unit": default_unit,
            "ref_date": date.today().isoformat(),
            "form": "sealed",
            "mobile": "no",
            "status": "in_use",
        }
        if bare:  # no source on this row, so no source value was assumed
            for k in ("unit", "ref_date", "form", "mobile", "status"):
                defaults.pop(k)
        assumed = {k: v for k, v in defaults.items() if _missing(rec.get(k))}
        if approx:
            assumed.update(lat=str(lat), lon=str(lon))
        if len(nuclides) > 1:
            assumed["nuclide"] = f"{nuc} ({', '.join(nuclides)})"
        if assumed:
            res.assumptions.append((r, assumed))
        key = (_norm(name), round(lat, 4), round(lon, 4))
        number = str(rec.get("rais_facility") or "").strip()
        same = groups.setdefault(key, [])
        # two numbers of RAIS+ are two facilities, even with one name at one place (a city centre)
        fac = next((f for f in same if _norm(f.rais_no) == _norm(number)), None) or next(
            (f for f in same if not (f.rais_no and number)), None
        )
        if fac is None:
            notes = str(rec.get("notes") or "").strip()
            if approx:
                notes = (notes + "\n" if notes else "") + approx_note
                res.approximate += 1
            fac = Facility(
                name=name,
                lat=lat,
                lon=lon,
                type=vals.get("type") or "other",
                operator=str(rec.get("operator") or "").strip(),
                city=str(rec.get("city") or "").strip(),
                setting=vals.get("setting") or "urban",
                security=vals.get("security") or "partial",
                threat=vals.get("threat") or "low",
                incidents=vals.get("incidents") == "yes",
                notes=notes,
                rais_no=number,
            )
            same.append(fac)
        elif not fac.rais_no:
            fac.rais_no = number
        for k in ("type", "setting", "security", "threat"):
            if k in assumed:
                assumed[k] = getattr(fac, k)
        if "incidents" in assumed:
            assumed["incidents"] = "yes" if fac.incidents else "no"
        if assumed:
            fac.notes = (fac.notes + "\n" if fac.notes else "") + assumption_note(r, assumed)
        fac.sources.extend(candidate.sources)
        res.origin.extend((r, fac, s) for s in candidate.sources)
    res.facilities = [f for same in groups.values() for f in same]
    return res


def read_workbook(path: Path) -> ImportResult:
    """The program's own template / register layout (headers in English or Arabic)."""
    wb = load_workbook(path, data_only=True, read_only=True)
    try:  # a read-only workbook keeps the file open (locked on Windows) until closed
        rows = wb.active.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            res = ImportResult()
            res.errors.append((1, "empty"))
            return res
        cols = {i: _HEADER.get(_norm(h)) for i, h in enumerate(header)}
        missing = [k for k in REQUIRED if k not in cols.values()]
        if missing:
            res = ImportResult()
            res.errors.append((1, "missing_columns:" + ",".join(missing)))
            return res
        records = (
            (r, {column: v for i, v in enumerate(values) if (column := cols.get(i))})
            for r, values in enumerate(rows, start=2)
        )
        return build_facilities(records)
    finally:
        wb.close()


def _header_row(ws: Any, lang: str) -> None:
    ws.append([ar if lang == "ar" else en for _, en, ar, _ in COLUMNS])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B3D63")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30
    for i, (key, *_rest) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = (
            26 if key in ("name", "operator", "notes") else 15
        )
    ws.freeze_panes = "A2"
    ws.sheet_view.rightToLeft = lang == "ar"


def _rows(fac: Facility, lang: str) -> Iterator[dict[str, Any]]:
    base = {
        "name": fac.name,
        "type": _label(fac.type, lang),
        "operator": fac.operator,
        "city": fac.city,
        "lat": fac.lat,
        "lon": fac.lon,
        "setting": _label(fac.setting, lang),
        "security": _label(fac.security, lang),
        "threat": _label(fac.threat, lang),
        "incidents": _label("yes" if fac.incidents else "no", lang),
        "notes": fac.notes,
        "rais_facility": fac.rais_no,
    }
    if not fac.sources:  # a facility with no sources yet is still part of the register
        yield {
            **base,
            "nuclide": None,
            "activity": None,
            "unit": None,
            "ref_date": None,
            "form": None,
            "mobile": None,
            "serial": None,
            "status": None,
            "rais_source": None,
        }
    for s in fac.sources:
        yield {
            **base,
            "nuclide": s.nuclide,
            "activity": s.activity,
            "unit": s.unit,
            "ref_date": s.ref_date,
            "form": _label(s.form, lang),
            "mobile": _label("yes" if s.mobile else "no", lang),
            "serial": s.serial,
            "status": _label(s.status, lang),
            "rais_source": s.rais_no,
        }


def write_workbook(
    path: Path, facilities: list[Facility], lang: str, template: bool = False
) -> None:
    """The register (or, with ``template``, an empty sheet with drop-down lists)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sources" if lang != "ar" else "المصادر"
    _header_row(ws, lang)
    for fac in facilities:
        for row in _rows(fac, lang):
            ws.append([row[k] for k, *_ in COLUMNS])
    for row in ws.iter_rows(min_row=2):
        row[[k for k, *_ in COLUMNS].index("ref_date")].number_format = "yyyy-mm-dd"
    from .safe_cells import xlsx_as_text

    xlsx_as_text(ws, min_row=2)

    # drop-down lists from a separate sheet
    lists = wb.create_sheet("Lists" if lang != "ar" else "القوائم")
    last = max(ws.max_row, 500 if template else ws.max_row)
    col = 1
    for i, (_key, en, ar, allowed) in enumerate(COLUMNS, start=1):
        if allowed is None:
            continue
        labels = [_label(v, lang) for v in allowed]
        lists.cell(1, col, ar if lang == "ar" else en).font = Font(bold=True)
        for j, lab in enumerate(labels, start=2):
            lists.cell(j, col, lab)
        letter = lists.cell(1, col).column_letter
        dv = DataValidation(
            type="list",
            formula1=f"'{lists.title}'!${letter}$2:${letter}${len(labels) + 1}",
            allow_blank=True,
        )
        ws.add_data_validation(dv)
        target = ws.cell(2, i).column_letter
        dv.add(f"{target}2:{target}{last}")
        col += 1
    lists.sheet_view.rightToLeft = lang == "ar"
    with replacing(path) as part:
        wb.save(part)
