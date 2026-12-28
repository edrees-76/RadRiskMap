"""Shared register validation, independent of Qt and import formats.

The existing 19–34 N / 9–26 E import envelope is the hard limit. Points
outside the tighter national bounding rectangle need review, not rejection.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date

from .model import (
    ALL_SOURCE_STATUS,
    FACILITY_TYPES,
    FORMS,
    SECURITY_STATUS,
    SETTINGS,
    THREAT_LEVELS,
    Facility,
    Source,
)
from .nuclides import NUCLIDES, UNITS


class ValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(", ".join(errors))


def source_errors(src: Source, today: date | None = None) -> list[str]:
    errors = []
    if (
        isinstance(src.activity, bool)
        or not isinstance(src.activity, (int, float))
        or not math.isfinite(src.activity)
        or src.activity <= 0
    ):
        errors.append("activity")
    if type(src.ref_date) is not date or src.ref_date > (today or date.today()):
        errors.append("date")
    for key, allowed in (
        ("nuclide", NUCLIDES),
        ("unit", UNITS),
        ("form", FORMS),
        ("status", ALL_SOURCE_STATUS),
    ):
        if getattr(src, key) not in allowed:
            errors.append("nuclide" if key == "nuclide" else f"value:{key}={getattr(src, key)}")
    return errors


def validate_facility(fac: Facility, today: date | None = None) -> list[str]:
    """Raise on invalid data; return non-fatal warning keys for review."""
    errors = []
    if not isinstance(fac.name, str) or not fac.name.strip():
        errors.append("name")
    valid_coords = all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        for v in (fac.lat, fac.lon)
    )
    if not valid_coords or not (19 <= fac.lat <= 34 and 9 <= fac.lon <= 26):
        errors.append("coords")
    for key, allowed in (
        ("type", FACILITY_TYPES),
        ("setting", SETTINGS),
        ("security", SECURITY_STATUS),
        ("threat", THREAT_LEVELS),
    ):
        if getattr(fac, key) not in allowed:
            errors.append(f"value:{key}={getattr(fac, key)}")
    for src in fac.sources:
        errors.extend(source_errors(src, today))
    numbers = Counter(s.rais_no.casefold() for s in fac.sources if s.rais_no)
    errors.extend(f"rais_twice:{no.upper()}" for no, n in numbers.items() if n > 1)
    if errors:
        raise ValidationError(errors)
    return [] if 19.5 <= fac.lat <= 33.2 and 9.3 <= fac.lon <= 25.2 else ["coords_review"]
