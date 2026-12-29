"""What was chosen for a report on the reports page: the part of the register, what the report does not
mention, how exact the places are, and the language."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from html import escape

from ..core.model import ALL_SOURCE_STATUS, FACILITY_TYPES
from ..core.period import Period
from ..core.risk import LEVELS
from ..core.selection import UNRANKED, Selection
from .i18n import counted, enum, is_rtl, isolated, language, level

# what a report may leave out; each report names those that concern it
BOXES = ("serials", "location", "risk", "threat", "security", "people", "notes", "incidents")
# values with an order of their own; the others are sorted
ORDER = {"types": FACILITY_TYPES, "levels": (*reversed(LEVELS), UNRANKED), "statuses": ALL_SOURCE_STATUS}
NAMED = 3  # facilities written with their names in the line about the part

_T = {
    "en": {
        "serials": "Serial numbers", "location": "Exact location", "risk": "Risk level", "threat": "Threat level",
        "security": "Security measures", "people": "Names of persons", "notes": "Notes and findings",
        "incidents": "Incidents (lost and stolen sources)",
        "cities": "City", "types": "Facility type", "operators": "Operator", "levels": "Risk level",
        "categories": "Source category", "nuclides": "Radionuclide", "statuses": "Source status",
        "facilities": "Facilities by name",
        "whole": "The whole register", "part": "Part of the register: {what}",
        "chosen": "{n} chosen by name", "unranked": "Without sources",
        "left_out": "Items not mentioned in this copy: {what}.",
        "period": "Period: {a} to {b}", "compared": "compared with {a} to {b}",
    },
    "ar": {
        "serials": "الأرقام التسلسلية", "location": "الموقع الدقيق", "risk": "مستوى الخطر", "threat": "مستوى التهديد",
        "security": "إجراءات الأمن", "people": "أسماء الأشخاص", "notes": "الملاحظات وما وُجد",
        "incidents": "الحوادث (المصادر المفقودة والمسروقة)",
        "cities": "المدينة", "types": "نوع المنشأة", "operators": "الجهة المشغلة", "levels": "مستوى الخطر",
        "categories": "فئة المصدر", "nuclides": "النظير", "statuses": "حالة المصدر",
        "facilities": "منشآت بالاسم",
        "whole": "السجل كله", "part": "جزء من السجل: {what}",
        "chosen": "{n} مختارة بالاسم", "unranked": "بلا مصادر",
        "left_out": "بنود غير مذكورة في هذه النسخة: {what}.",
        "period": "الفترة: من {a} إلى {b}", "compared": "بالمقارنة مع: من {a} إلى {b}",
    },
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


def joined(texts) -> str:
    return ("، " if is_rtl() else ", ").join(texts)


@dataclass(frozen=True)
class Choice:
    lang: str
    selection: Selection = field(default_factory=Selection)
    hidden: frozenset[str] = frozenset()  # of BOXES
    decimals: int | None = None  # of the coordinates; None: as registered
    full: bool = False  # the national report: everything, not the summary
    period: Period | None = None  # of the reports about what happened in one
    compare: Period | None = None  # the other one, of a report that compares

    def shows(self, box: str) -> bool:
        return box not in self.hidden


def value_text(condition: str, value) -> str:
    """One value of a condition as the reader knows it."""
    if condition in ("types", "statuses"):
        return enum(value)
    if condition == "levels":
        return t(UNRANKED) if value == UNRANKED else level(value)
    return isolated(str(value)) or "—"


def part_text(selection: Selection, names: Mapping[int, str] | None = None) -> str:
    """The part of the register in words: "City: Tripoli · Facility type: Medical"."""
    out = []
    for name in selection.used:
        values = sorted(getattr(selection, name), key=ORDER[name].index if name in ORDER else None)
        if name == "facilities":
            if names and len(values) <= NAMED:
                out.append(joined(isolated(names[v]) for v in values if v in names))
            else:
                out.append(t("chosen", n=counted(len(values), "facility")))
        else:
            out.append(f"{t(name)}: {joined(value_text(name, v) for v in values)}")
    return t("part", what=" · ".join(out)) if out else t("whole")


def period_text(p: Period) -> str:
    return t("period", a=p.start, b=p.end)


def hidden_names(hidden) -> str:
    return joined(t(box) for box in BOXES if box in hidden)


def left_out(choice: Choice) -> str:
    """The closing line that names what this copy does not mention."""
    return f"<p><b>{escape(t('left_out', what=hidden_names(choice.hidden)))}</b></p>" if choice.hidden else ""
