"""Sensitive sites and response facilities around a point (OpenStreetMap data).

``libya_sites.json`` holds hospitals, clinics, schools, kindergartens, universities, colleges,
police and fire stations of Libya, extracted from the HOT OpenStreetMap export (HDX,
hotosm_lby_points_of_interest), © OpenStreetMap contributors, ODbL 1.0.  Polygons were reduced to
their centre.  OpenStreetMap coverage is incomplete: a missing site is not proof of absence.
What OpenStreetMap files as a hospital, fire station or police station is not always one: see
``data/clean_sites.py``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).with_name("data") / "libya_sites.json"
M_PER_DEG = 111_320.0

# sites whose presence raises the consequences of an event nearby
SENSITIVE = ("school", "kindergarten", "university", "college", "hospital", "clinic")
# facilities the response relies on
RESPONDERS = ("hospital", "fire_station", "police")


@dataclass(frozen=True)
class Site:
    type: str
    lat: float
    lon: float
    name_ar: str
    name_en: str

    def name(self, lang: str) -> str:
        return (self.name_ar or self.name_en) if lang == "ar" else (self.name_en or self.name_ar)


class SiteIndex:
    def __init__(self, path: Path = DATA):
        d = json.loads(path.read_text(encoding="utf-8"))
        self.types = tuple(d["types"])
        rows = d["sites"]
        self.source = d["source"]
        self.kind = np.array([r[0] for r in rows], dtype=np.int16)
        self.lat = np.array([r[1] for r in rows])
        self.lon = np.array([r[2] for r in rows])
        self.names = [(r[3], r[4]) for r in rows]
        self.named = np.array([any(n) for n in self.names])

    def __len__(self) -> int:
        return len(self.names)

    def site(self, i: int) -> Site:
        return Site(
            self.types[self.kind[i]], float(self.lat[i]), float(self.lon[i]), *self.names[i]
        )

    def _dist(self, lat: float, lon: float) -> np.ndarray:
        dy = (self.lat - lat) * M_PER_DEG
        dx = (self.lon - lon) * M_PER_DEG * math.cos(math.radians(lat))
        return np.hypot(dx, dy)

    def _mask(self, types: Iterable[str]) -> np.ndarray:
        codes = [self.types.index(t) for t in types]
        return np.isin(self.kind, codes)

    def counts_within(
        self, lat: float, lon: float, radius_m: float, types: tuple[str, ...] = SENSITIVE
    ) -> dict[str, int]:
        inside = (self._dist(lat, lon) <= radius_m) & self._mask(types)
        out = {t: 0 for t in types}
        for k in self.kind[inside]:
            out[self.types[k]] += 1
        return out

    def within(
        self, lat: float, lon: float, radius_m: float, types: tuple[str, ...] = SENSITIVE
    ) -> list[tuple[Site, float]]:
        d = self._dist(lat, lon)
        idx = np.nonzero((d <= radius_m) & self._mask(types))[0]
        return sorted(((self.site(int(i)), float(d[i])) for i in idx), key=lambda x: x[1])

    def nearest(
        self, lat: float, lon: float, type_: str, named: bool = True
    ) -> tuple[Site, float] | None:
        """The nearest place of a kind that has a name (``named=False``: that has none)."""
        mask = self._mask((type_,)) & (self.named == named)
        if not mask.any():
            return None
        d = np.where(mask, self._dist(lat, lon), np.inf)
        i = int(np.argmin(d))
        return self.site(i), float(d[i])

    def nearer_unnamed(
        self, lat: float, lon: float, type_: str, than_m: float
    ) -> tuple[Site, float] | None:
        """A place without a name, clearly (1 km) nearer than the one that has a name: worth a check,
        but nobody can be sent there on the word of the map alone."""
        hit = self.nearest(lat, lon, type_, named=False)
        return hit if hit and hit[1] + 1000 <= than_m else None


@lru_cache(maxsize=1)
def index() -> SiteIndex:
    return SiteIndex()
