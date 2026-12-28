"""Radionuclide library: D-values and half-lives, plus decay correction.

``data/nuclides.json`` (built by data/build_nuclides.py) holds every radionuclide
with a finite D-value: RS-G-1.9 (2005) Annex II Table II-2 for the common source
nuclides, IAEA EPR-D-VALUES 2006 for the others (349 in all), with half-lives
from SandiaDecay.  tests/test_nuclides.py pins the values against the IAEA tables.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DAY = 1.0
YEAR = 365.25 * DAY
HOUR = DAY / 24.0


@dataclass(frozen=True)
class Nuclide:
    name: str
    d_value_tbq: float
    half_life_days: float


DATA = Path(__file__).with_name("data") / "nuclides.json"


def _load() -> dict[str, Nuclide]:
    rows = json.loads(DATA.read_text(encoding="utf-8"))["nuclides"]
    return {n: Nuclide(n, float(d), float(t)) for n, d, t in rows}


NUCLIDES: dict[str, Nuclide] = _load()

# activity unit -> factor to TBq
UNITS: dict[str, float] = {
    "TBq": 1.0,
    "GBq": 1e-3,
    "MBq": 1e-6,
    "kBq": 1e-9,
    "Bq": 1e-12,
    "kCi": 37.0,
    "Ci": 3.7e-2,
    "mCi": 3.7e-5,
    "\u00b5Ci": 3.7e-8,
}


def unit_code(text: object) -> str | None:
    """The unit as written in :data:`UNITS`: capitals, and the two micro signs or a "u", make no difference."""
    t = str(text or "").strip().lower().replace("\u03bc", "\u00b5")
    t = "\u00b5ci" if t in ("uci", "microci") else t
    return next((u for u in UNITS if u.lower() == t), None)


def get_nuclide(name: str) -> Nuclide:
    try:
        return NUCLIDES[name]
    except KeyError:
        raise KeyError(f"unknown radionuclide: {name}") from None


def to_tbq(activity: float, unit: str) -> float:
    try:
        return activity * UNITS[unit]
    except KeyError:
        raise KeyError(f"unknown activity unit: {unit}") from None


def decay_corrected(activity: float, nuclide: Nuclide, ref: date, on: date) -> float:
    """Activity on ``on`` given ``activity`` on ``ref`` (same unit)."""
    elapsed = (on - ref).days
    return activity * math.exp(-math.log(2) * elapsed / nuclide.half_life_days)
