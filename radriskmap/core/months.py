"""The figures of a month: what a later report compares the register with.

The register itself only knows how it is today.  One small record for every facility and month keeps
its risk level and its number of sources, with its city and type as they were, so that a part of the
register can be compared too, and a facility that was deleted since is still counted."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .model import Facility, held, is_ranked
from .risk import FacilityRisk


@dataclass(frozen=True)
class MonthFigure:
    facility_id: int
    facility: str
    city: str
    type: str
    level: str  # empty: no sources, so no risk level
    score: int
    category: int
    sources: int


def month_figures(items: Iterable[tuple[Facility, FacilityRisk]]) -> list[MonthFigure]:
    """The figures of the assessed register, in the order of the facilities' numbers."""
    out = []
    for f, r in items:
        if f.id is None:
            continue
        ranked = is_ranked(f)
        out.append(
            MonthFigure(
                f.id,
                f.name,
                f.city,
                f.type,
                r.level if ranked else "",
                r.score if ranked else 0,
                (r.category or 0) if ranked else 0,
                len(held(f.sources)),
            )
        )
    return sorted(out, key=lambda m: m.facility_id)
