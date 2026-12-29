"""Bundled offline base map: Libya's national outline and cities / towns.

Data (``data/``):
  libya_admin0.geojson  national boundary, OCHA COD-AB Libya (CC BY-IGO)
  libya_places.json     main cities, plus the populated places of OCHA COD-AB
                        Libya (CC BY-IGO), ordered by importance (rank 1 first),
                        with their other usual spellings

Libya's former districts (sha'biyat) are no longer an administrative level, so
the map uses cities rather than internal boundaries.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

DATA = Path(__file__).with_name("data")
EARTH_RADIUS_M = 6_371_000.0


class Place(NamedTuple):
    en: str
    ar: str
    lat: float
    lon: float
    rank: int  # 1 = main city, 2 = town
    aka: tuple[str, ...] = ()  # other usual spellings: Sebha, Khoms
    alone: bool = False  # the name also means something else (الشرقية), so it counts only when it stands alone

    def name(self, lang: str) -> str:
        return self.ar if lang == "ar" else self.en


@lru_cache(maxsize=1)
def places() -> list[Place]:
    data = json.loads((DATA / "libya_places.json").read_text(encoding="utf-8"))
    return [
        Place(
            p["en"],
            p["ar"],
            p["lat"],
            p["lon"],
            p["rank"],
            tuple(p.get("aka", ())),
            p.get("alone", False),
        )
        for p in data["places"]
    ]


@lru_cache(maxsize=1)
def outline() -> list[list[tuple[float, float]]]:
    """Outer rings of the national boundary, [(lon, lat), ...]."""
    data = json.loads((DATA / "libya_admin0.geojson").read_text(encoding="utf-8"))
    rings = []
    for f in data["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings += [[(x, y) for x, y in poly[0]] for poly in polys]
    return rings


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def nearest_place(lat: float, lon: float) -> tuple[Place, float]:
    """Closest city / town and its distance in metres."""
    best = min(places(), key=lambda p: haversine_m(lat, lon, p.lat, p.lon))
    return best, haversine_m(lat, lon, best.lat, best.lon)


def nearest_city(lat: float, lon: float, lang: str = "en") -> str:
    return nearest_place(lat, lon)[0].name(lang)
