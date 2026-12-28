"""Facilities and the radioactive sources they hold."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

FACILITY_TYPES = ("medical", "industrial", "oil_gas", "research", "storage", "other")
SETTINGS = ("urban", "suburban", "rural", "remote")
SECURITY_STATUS = ("adequate", "partial", "inadequate")
THREAT_LEVELS = ("low", "medium", "high")
FORMS = ("sealed", "dispersible")
SOURCE_STATUS = ("in_use", "stored", "disused")
# set only through an incident report (Emergency menu), never by editing or import
MISSING_STATUS = ("lost", "stolen")
ALL_SOURCE_STATUS = SOURCE_STATUS + MISSING_STATUS
# corrective actions from inspections: done by the facility, then verified by an inspector
ACTION_STATUS = ("open", "in_progress", "done", "verified")
PENDING_ACTION = ("open", "in_progress")


@dataclass
class Source:
    nuclide: str
    activity: float
    unit: str = "TBq"
    ref_date: date = field(default_factory=date.today)
    form: str = "sealed"
    mobile: bool = False
    serial: str = ""
    status: str = "in_use"
    id: int | None = None
    facility_id: int | None = None
    rais_no: str = ""  # its number in RAIS+ (Regulatory Authority Source No)

    @property
    def label(self) -> str:
        """What names the source in lists and in its history: the serial number, else its number in RAIS+."""
        return self.serial.strip() or self.rais_no


@dataclass
class Facility:
    name: str
    lat: float
    lon: float
    type: str = "other"
    operator: str = ""
    city: str = ""
    setting: str = "urban"
    security: str = "partial"
    threat: str = "low"
    incidents: bool = False
    notes: str = ""
    sources: list[Source] = field(default_factory=list)
    id: int | None = None
    rais_no: str = ""  # its number in RAIS+ (Regulatory Authority Number)


def held(sources: list[Source]) -> list[Source]:
    """Sources still at the facility: lost or stolen ones are no longer there."""
    return [s for s in sources if s.status not in MISSING_STATUS]


def is_ranked(fac: Facility) -> bool:
    """Whether the facility takes part in risk ranking: it still holds a source.

    A facility whose only sources are lost or stolen has nothing on site to rank
    (an open incident covers those), exactly like one with no sources at all."""
    return bool(held(fac.sources))
