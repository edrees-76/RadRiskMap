"""A part of the register: the conditions a report is limited to.

Within one condition any of the chosen values will do (Tripoli or Zawiya); all conditions together
must hold (hospitals in Tripoli).  The three conditions about sources must hold for the same source."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from .model import Facility, Source, is_ranked
from .risk import FacilityRisk, category_for, source_ad

UNRANKED = "unranked"  # the level of a facility without sources
OF_SOURCES = ("categories", "nuclides", "statuses")
CONDITIONS = ("cities", "types", "operators", "levels", *OF_SOURCES, "facilities")


@dataclass(frozen=True)
class Selection:
    """Every condition is empty (no condition) or holds the values that pass."""

    cities: frozenset[str] = frozenset()
    types: frozenset[str] = frozenset()
    operators: frozenset[str] = frozenset()
    levels: frozenset[str] = frozenset()
    categories: frozenset[int] = frozenset()
    nuclides: frozenset[str] = frozenset()
    statuses: frozenset[str] = frozenset()
    facilities: frozenset[int] = frozenset()

    @property
    def used(self) -> tuple[str, ...]:
        """The conditions that leave something out."""
        return tuple(name for name in CONDITIONS if getattr(self, name))

    def without(self, name: str) -> Selection:
        return replace(self, **{name: frozenset()})

    def has_source(self, s: Source) -> bool:
        return (
            (not self.nuclides or s.nuclide in self.nuclides)
            and (not self.statuses or s.status in self.statuses)
            and (not self.categories or category_for(source_ad(s)) in self.categories)
        )

    def sources(self, f: Facility) -> list[Source]:
        return [s for s in f.sources if self.has_source(s)]

    def has(self, f: Facility, r: FacilityRisk) -> bool:
        return (
            (not self.facilities or f.id in self.facilities)
            and (not self.cities or f.city in self.cities)
            and (not self.types or f.type in self.types)
            and (not self.operators or f.operator in self.operators)
            and (not self.levels or level_of(f, r) in self.levels)
            and (not any(getattr(self, n) for n in OF_SOURCES) or bool(self.sources(f)))
        )

    def of(
        self, items: Iterable[tuple[Facility, FacilityRisk]]
    ) -> list[tuple[Facility, FacilityRisk]]:
        return [(f, r) for f, r in items if self.has(f, r)]


def level_of(f: Facility, r: FacilityRisk) -> str:
    return r.level if is_ranked(f) else UNRANKED
