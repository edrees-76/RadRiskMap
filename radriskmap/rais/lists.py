"""The value lists of RAIS+: what each value means in this program, and its identifier for the import page.

The lists that come with RAIS+ are in ``core/data/rais_lists.json``.  Lists that every country fills in
itself (regions, districts), and changed ones, are learned from the files that RAIS+ exports."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

from ..core.nuclides import unit_code
from ..db import RaisRecord

DATA = Path(__file__).parent.parent / "core" / "data" / "rais_lists.json"
# lists whose identifiers can be learned, by the name of the sheet in which RAIS+ exports them
LISTS = (
    "ActivityUnit",
    "FacilityStatus",
    "SourceStatus",
    "Practice",
    "Nuclide",
    "Region",
    "District",
)

# status of a source in RAIS+ -> status here
STATUS = {
    "In Use": "in_use",
    "In Storage": "stored",
    "Managed as Waste": "disused",
    # still at the facility, but RAIS+ does not say in which state: to be checked
    "Imported": "in_use",
    "In Transport": "in_use",
    "In-Process": "in_use",
    "Unknown": "in_use",
}
UNSURE = ("Imported", "In Transport", "In-Process", "Unknown")
LOST = "Lost / Theft"
# the source is not at the facility any more (or never came)
GONE = (
    "Transferred",
    "Exported",
    "Returned to Supplier Manufacturer",
    "Returned to Supplier/Manufacturer Domestic",
    "Cleared",
    "Not Imported",
)
DRAFT = "Draft"
IN_OPERATION = "In Operation"
# the numbers that this program gives (writer.py), as :func:`..import_plan.rais_key` writes them
OUR_NUMBER = re.compile(r"rrm-(fac|ss)/(\d+)")

# a disused source is "In Storage" for RAIS+, which has no word for it; the comment says so
TO_RAIS = {
    "in_use": "In Use",
    "stored": "In Storage",
    "disused": "In Storage",
    "lost": LOST,
    "stolen": LOST,
}
# values of RAIS+ that do not contradict a status here
AGREES = {
    "in_use": {"In Use", *UNSURE},
    "stored": {"In Storage", *UNSURE},
    "disused": {"In Storage", "Managed as Waste", *UNSURE},
    "lost": {LOST},
    "stolen": {LOST},
}

PRACTICE_TYPE = {
    "Radiotherapy": "medical",
    "Nuclear Medicine": "medical",
    "Diagnostic and Interventional Radiology": "medical",
    "Dental Xray": "medical",
    "Well Logging": "oil_gas",
    "Industrial Radiography": "industrial",
    "Industrial Irradiation": "industrial",
    "Fixed Nuclear Gauges": "industrial",
    "Mobile Nuclear Gauges": "industrial",
    "Isotope Production": "industrial",
    "Radioactive Waste Management": "storage",
    "Research & Teaching": "research",
    "Training Services": "research",
    "Analytical Techniques": "research",
    "Non Medical Applications Involving Unsealed Sources": "research",
}
# only the types that name one practice; the others are chosen by hand in RAIS+
TYPE_PRACTICE = {
    "oil_gas": "Well Logging",
    "storage": "Radioactive Waste Management",
    "research": "Research & Teaching",
}


def _key(name: object) -> str:
    return re.sub(r"\W+", "", str(name or "").casefold())


@lru_cache(maxsize=1)
def built_in() -> dict[str, dict[str, str]]:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def value_of(name: object, values: Mapping[str, object] | tuple[str, ...]) -> str | None:
    """The value of a list for a name written with other capitals, spaces or signs."""
    key = _key(name)
    return next((v for v in values if _key(v) == key), None) if key else None


@lru_cache(maxsize=256)
def status_of(name: str) -> str | None:
    """A source status of RAIS+ as its list writes it."""
    return value_of(name, tuple(built_in()["SourceStatus"]))


def rais_nuclide(name: str) -> str | None:
    """How RAIS+ calls a radionuclide of this program: neutron sources go by their radionuclide."""
    plain = name.removesuffix("/Be")
    return plain if plain in built_in()["Nuclide"] else None


def same_nuclide(ours: str, theirs: str) -> bool:
    return ours == theirs or rais_nuclide(ours) == rais_nuclide(theirs) is not None


def facility_type(practices: Iterable[str]) -> str | None:
    """The facility type for its practices in RAIS+: the first one that says something."""
    known = (value_of(p, PRACTICE_TYPE) for p in practices)
    return next((PRACTICE_TYPE[p] for p in known if p), None)


class Ids:
    """Identifiers of list values: those learned from exported lists first, then the built-in ones."""

    def __init__(self, learned: Mapping[str, Mapping[str, str]] | None = None):
        self.learned = {k: dict(v) for k, v in (learned or {}).items()}

    def of(self, name: str, value: str) -> str | None:
        for values in (self.learned.get(name, {}), built_in().get(name, {})):
            if name == "ActivityUnit":  # the micro sign has two codes
                hit = next((v for v in values if unit_code(v) == unit_code(value)), None)
            else:
                hit = value_of(value, values)
            if hit:
                return values[hit]
        return None

    def nuclide(self, name: str) -> tuple[str, str] | None:
        """(its name in RAIS+, its identifier) of a radionuclide, or None when RAIS+ does not have it: as
        this program calls it, if that was added to the list of RAIS+, else without "/Be"."""
        for known in (name, name.removesuffix("/Be")):
            rid = self.of("Nuclide", known)
            if rid:
                return known, rid
        return None


def ids_of(seen: Mapping[tuple[str, str], RaisRecord]) -> Ids:
    """The identifiers of list values, with those that RAIS+ exported before."""
    learned: dict[str, dict[str, str]] = {}
    for (kind, name), record in seen.items():
        if kind in LISTS and record.rid:
            learned.setdefault(kind, {})[name] = record.rid
    return Ids(learned)
