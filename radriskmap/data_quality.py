"""Register completeness indicators; these do not modify risk methodology."""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from .core.model import Facility, held
from .core.nuclides import get_nuclide
from .excel_io import APPROX_MARK
from .gui.i18n import STRINGS


@dataclass(frozen=True)
class DataQualityCounts:
    approximate_facilities: int = 0
    assumed_facilities: int = 0
    stale_inspection_facilities: int = 0
    old_sources: int = 0


def summarize(
    facilities: Iterable[Facility], last_inspections: Mapping[int, str], on: date | None = None
) -> DataQualityCounts:
    today = on or date.today()
    cutoff = today.replace(
        year=today.year - 1, day=min(today.day, monthrange(today.year - 1, today.month)[1])
    )
    # P1 persists assumption provenance as localized note lines. Recognize both
    # stored languages regardless of the language currently selected in the UI.
    prefixes = tuple(
        strings["import_assumptions"].split("{row}", 1)[0] for strings in STRINGS.values()
    )
    from_rais = re.compile(
        "|".join(  # "RAIS+ FAC/0001: assumed values ...", the number stands inside
            re.escape(strings["rais_assumptions"].split("{detail}", 1)[0].strip()).replace(
                r"\{no\}", ".+?"
            )
            for strings in STRINGS.values()
        )
    )
    approximate = assumed = stale = old_sources = 0
    for facility in facilities:
        notes = facility.notes or ""
        approximate += APPROX_MARK in notes
        assumed += any(
            line.strip().startswith(prefixes) or from_rais.match(line.strip())
            for line in notes.splitlines()
        )
        raw = last_inspections.get(facility.id) if facility.id is not None else None
        try:
            inspected = date.fromisoformat(raw) if raw else None
        except (ValueError, TypeError):
            inspected = None
        # Never/invalid/future inspection records do not establish a completed
        # visit within the preceding twelve calendar months.
        stale += inspected is None or inspected < cutoff or inspected > today
        for source in held(facility.sources):  # nobody can measure a lost source again
            elapsed = (today - source.ref_date).days
            old_sources += elapsed > 20 * get_nuclide(source.nuclide).half_life_days
    return DataQualityCounts(approximate, assumed, stale, old_sources)
