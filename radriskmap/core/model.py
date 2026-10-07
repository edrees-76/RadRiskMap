"""Facilities and the radioactive sources they hold."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

FACILITY_TYPES = ("medical", "industrial", "oil_gas", "research", "storage", "other")
SETTINGS = ("urban", "suburban", "rural", "remote")
SECURITY_STATUS = ("adequate", "partial", "inadequate")
THREAT_LEVELS = ("low", "medium", "high")
FORMS = ("sealed", "dispersible")
SOURCE_STATUS = ("in_use", "stored", "disused")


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
    id: Optional[int] = None
    facility_id: Optional[int] = None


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
    id: Optional[int] = None
