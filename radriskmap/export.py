"""Export assessed facilities for ArcGIS Pro / QGIS / Google Earth (CSV, GeoJSON, KML)."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from xml.sax.saxutils import escape

from .core.model import Facility, held, is_ranked
from .core.risk import CORDONS, LEVEL_COLORS, FacilityRisk
from .files import replacing
from .geo import sites
from .geo.population import population_within
from .safe_cells import csv_row

Items = list[tuple[Facility, FacilityRisk]]
# done, of; it may raise to stop: nothing is written before the end
Step = Callable[[int, int], None]

FIELDS = (
    "id",
    "name",
    "type",
    "operator",
    "city",
    "lat",
    "lon",
    "n_sources",
    "aggregate_ad",
    "category",
    "consequence",
    "likelihood",
    "score",
    "level",
    "pop_400m",
    "pop_1km",
    "pop_5km",
    "sensitive_1km",
    "sensitive_5km",
    "hospital_km",
    "fire_station_km",
    "police_km",
    "hospital_road_km",
    "fire_station_road_km",
    "police_road_km",
)


def _row(f: Facility, r: FacilityRisk) -> dict:
    return {
        "id": f.id,
        "name": f.name,
        "type": f.type,
        "operator": f.operator,
        "city": f.city,
        "lat": f.lat,
        "lon": f.lon,
        "n_sources": len(held(f.sources)),
        "aggregate_ad": round(r.aggregate_ad, 4),
        "category": r.category,
        "consequence": r.consequence,
        "likelihood": r.likelihood,
        "score": r.score,
        "level": r.level,
        # WorldPop 2025 estimates around the facility
        "pop_400m": round(population_within(f.lat, f.lon, 400)),
        "pop_1km": round(population_within(f.lat, f.lon, 1000)),
        "pop_5km": round(population_within(f.lat, f.lon, 5000)),
        # OpenStreetMap sites around the facility
        **_sites(f.lat, f.lon),
    }


def _sites(lat: float, lon: float) -> dict:
    idx = sites.index()
    out: dict[str, float | None] = {
        f"sensitive_{r // 1000}km": sum(idx.counts_within(lat, lon, r).values())
        for r in (1000, 5000)
    }
    for t in sites.RESPONDERS:
        hit = idx.nearest(lat, lon, t)
        out[f"{t}_km"] = round(hit[1] / 1000, 2) if hit else None
    from .geo.roads import nearest_responders

    by_road = nearest_responders(lat, lon)
    for t in sites.RESPONDERS:
        out[f"{t}_road_km"] = round(by_road[t][1].metres / 1000, 2) if t in by_road else None
    return out


def ranked(items: Items) -> Items:
    """Operational priority list; empty register entries have no source risk to rank."""
    return sorted(
        (it for it in items if is_ranked(it[0])), key=lambda it: (-it[1].score, -it[1].aggregate_ad)
    )


def _export_items(items: Items, coordinate_decimals: int | None) -> Items:
    if coordinate_decimals is not None and (
        type(coordinate_decimals) is not int or not 0 <= coordinate_decimals <= 6
    ):
        raise ValueError("coordinate_decimals must be an integer from 0 to 6, or None")
    return [
        (
            replace(
                f, lat=round(f.lat, coordinate_decimals), lon=round(f.lon, coordinate_decimals)
            ),
            r,
        )
        if coordinate_decimals is not None
        else (f, r)
        for f, r in ranked(items)
    ]


def _rows(items: Items, step: Step | None) -> Iterator[tuple[Facility, FacilityRisk, dict]]:
    """Every facility with its row; the people and sites around it take most of the time."""
    for i, (f, r) in enumerate(items, 1):
        yield f, r, _row(f, r)
        if step:
            step(i, len(items))


def to_csv(
    items: Items,
    path: Path,
    *,
    coordinate_decimals: int | None = None,
    step: Step | None = None,
) -> None:
    items = _export_items(items, coordinate_decimals)
    text = io.StringIO(newline="")
    w = csv.DictWriter(text, fieldnames=FIELDS)
    w.writeheader()
    for _f, _r, row in _rows(items, step):
        w.writerow(csv_row(row))
    # utf-8-sig so Excel shows Arabic names correctly
    with replacing(path) as part:
        part.write_bytes(text.getvalue().encode("utf-8-sig"))


def to_geojson(
    items: Items,
    path: Path,
    *,
    coordinate_decimals: int | None = None,
    step: Step | None = None,
) -> None:
    items = _export_items(items, coordinate_decimals)
    feats = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [f.lon, f.lat]},
            "properties": {
                **row,
                "color": LEVEL_COLORS[r.level],
                **{f"cordon_{k}_m": v for k, v in CORDONS.items()},
            },
        }
        for f, r, row in _rows(items, step)
    ]
    text = json.dumps(
        {"type": "FeatureCollection", "features": feats}, ensure_ascii=False, indent=1
    )
    with replacing(path) as part:
        part.write_text(text, encoding="utf-8")


def _kml_color(hex_rgb: str) -> str:
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"ff{b}{g}{r}"  # KML is aabbggrr


def to_kml(
    items: Items,
    path: Path,
    *,
    coordinate_decimals: int | None = None,
    step: Step | None = None,
) -> None:
    items = _export_items(items, coordinate_decimals)
    styles = "".join(
        f'<Style id="{lv}"><IconStyle><color>{_kml_color(c)}</color></IconStyle></Style>'
        for lv, c in LEVEL_COLORS.items()
    )
    marks = "".join(
        f"<Placemark><name>{escape(f.name)}</name><styleUrl>#{r.level}</styleUrl>"
        f"<description>{escape(f'{r.level} | A/D={r.aggregate_ad:.3g} | cat {r.category}')}</description>"
        f"<Point><coordinates>{f.lon},{f.lat},0</coordinates></Point></Placemark>"
        for f, r in items
    )
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document>{styles}{marks}</Document></kml>'
    )
    with replacing(path) as part:
        part.write_text(text, encoding="utf-8")
