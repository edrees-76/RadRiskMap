"""Imported map layers: HotSpot dose / deposition contours (KML), any KML / KMZ or GeoJSON.

HotSpot (LLNL) writes its TEDE and deposition contours as KML for Google Earth.  Every
Placemark becomes a :class:`Shape`; closed LineStrings / LinearRings (the usual form of a
contour) are treated as areas, so the population, sensitive sites and facilities inside each
contour can be counted.
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

import numpy as np

if TYPE_CHECKING:
    from ..core.model import Facility

CLOSE_M = 50.0  # a line whose ends are this close is a closed contour
# largest KML text read, directly or unpacked from a KMZ: a small KMZ can unpack to gigabytes
MAX_KML_BYTES = 50 * 1024 * 1024
Point = tuple[float, float]  # lon, lat
PALETTE = ("#e03131", "#f08c00", "#fab005", "#2f9e44", "#1971c2", "#7048e8", "#c2255c")


@dataclass
class Shape:
    name: str
    kind: str  # "area", "line" or "point"
    parts: list[list[tuple[float, float]]]  # rings / lines of (lon, lat)
    color: str = ""
    description: str = ""

    @property
    def is_area(self) -> bool:
        return self.kind == "area"


@dataclass
class Overlay:
    name: str
    source: str
    shapes: list[Shape] = field(default_factory=list)
    id: int | None = None
    visible: bool = True

    def to_json(self) -> str:
        return json.dumps({"shapes": [asdict(s) for s in self.shapes]}, ensure_ascii=False)

    @classmethod
    def from_json(
        cls, name: str, source: str, text: str, id: int | None = None, visible: bool = True
    ) -> Overlay:
        d = json.loads(text)
        shapes = [
            Shape(
                s["name"],
                s["kind"],
                [[tuple(p) for p in part] for part in s["parts"]],
                s.get("color", ""),
                s.get("description", ""),
            )
            for s in d["shapes"]
        ]
        return cls(name, source, shapes, id, visible)

    def bounds(self) -> tuple[float, float, float, float] | None:
        pts = [p for s in self.shapes for part in s.parts for p in part]
        if not pts:
            return None
        lons, lats = zip(*pts, strict=False)
        return min(lons), min(lats), max(lons), max(lats)


# ---------------------------------------------------------------------- reading
def _dist_m(a: Point, b: Point) -> float:
    dx = (a[0] - b[0]) * 111_320 * math.cos(math.radians((a[1] + b[1]) / 2))
    dy = (a[1] - b[1]) * 111_320
    return math.hypot(dx, dy)


def _coords(text: str | None) -> list[tuple[float, float]]:
    out = []
    for tok in (text or "").split():
        parts = tok.split(",")
        if len(parts) >= 2:
            try:
                out.append((float(parts[0]), float(parts[1])))
            except ValueError:
                pass
    return out


def _kml_color(c: str | None) -> str:
    """KML aabbggrr -> #rrggbb."""
    c = (c or "").strip()
    if len(c) == 8:
        return f"#{c[6:8]}{c[4:6]}{c[2:4]}"
    return ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el: ET.Element, name: str) -> Iterator[ET.Element]:
    for e in el.iter():
        if _local(e.tag) == name:
            yield e


def read_kml_bytes(data: bytes, name: str) -> Overlay:
    if len(data) > MAX_KML_BYTES:
        raise ValueError("the KML file is too large")
    root = ET.fromstring(data)
    styles = {}
    for st in _find(root, "Style"):
        sid = st.get("id")
        color = ""
        for tag in ("LineStyle", "PolyStyle", "IconStyle"):
            for sub in _find(st, tag):
                for c in _find(sub, "color"):
                    color = color or _kml_color(c.text)
        if sid:
            styles["#" + sid] = color
    for sm in _find(root, "StyleMap"):  # normal style of a StyleMap
        for pair in _find(sm, "Pair"):
            key = next((k.text for k in _find(pair, "key")), "")
            url = next((u.text for u in _find(pair, "styleUrl")), "") or ""
            sid = sm.get("id")
            if key == "normal" and sid:
                styles["#" + sid] = styles.get(url, "")
    ov = Overlay(name, "kml")
    for pm in _find(root, "Placemark"):
        pname = next((n.text or "" for n in pm if _local(n.tag) == "name"), "").strip()
        desc = next((n.text or "" for n in pm if _local(n.tag) == "description"), "").strip()
        color = ""
        for su in pm:
            if _local(su.tag) == "styleUrl":
                color = styles.get((su.text or "").strip(), "")
        for c in _find(pm, "color"):
            color = _kml_color(c.text) or color
        in_polygon: set[int] = set()  # rings of a Polygon (outer or inner boundary)
        for poly in _find(pm, "Polygon"):
            in_polygon.update(id(r) for r in _find(poly, "LinearRing"))
            # outer boundary and holes: the even-odd rule (analysis and drawing) leaves a hole out
            rings = [
                _coords(c.text)
                for tag in ("outerBoundaryIs", "innerBoundaryIs")
                for boundary in _find(poly, tag)
                for c in _find(boundary, "coordinates")
            ]
            rings = [r for r in rings if len(r) >= 3]
            if rings:
                ov.shapes.append(Shape(pname, "area", rings, color, desc))
        for tag in ("LineString", "LinearRing"):
            for line in _find(pm, tag):
                if id(line) in in_polygon:
                    continue
                pts = next((_coords(c.text) for c in _find(line, "coordinates")), [])
                if len(pts) < 2:
                    continue
                closed = len(pts) >= 4 and _dist_m(pts[0], pts[-1]) <= CLOSE_M
                ov.shapes.append(Shape(pname, "area" if closed else "line", [pts], color, desc))
        for pt in _find(pm, "Point"):
            pts = next((_coords(c.text) for c in _find(pt, "coordinates")), [])
            if pts:
                ov.shapes.append(Shape(pname, "point", [pts[:1]], color, desc))
    return ov


def _gj_line(points: object) -> list[tuple[float, float]]:
    """(lon, lat) pairs of a GeoJSON position list, skipping malformed positions."""
    if not isinstance(points, list):
        return []
    return [
        (float(p[0]), float(p[1]))
        for p in points
        if isinstance(p, list) and len(p) >= 2 and all(isinstance(v, (int, float)) for v in p[:2])
    ]


def read_geojson(data: dict, name: str) -> Overlay:
    ov = Overlay(name, "geojson")
    feats = data["features"] if data.get("type") == "FeatureCollection" else [data]
    for f in feats:
        g, props = f.get("geometry") or {}, f.get("properties") or {}
        pname = str(props.get("name") or props.get("Name") or props.get("label") or "")
        color = str(props.get("color") or props.get("stroke") or "")
        t, c = g.get("type"), g.get("coordinates")
        if not isinstance(c, list) or not c:
            continue  # empty or missing geometry: nothing to draw
        if t == "Polygon":  # every ring: the first is the outline, the others are holes
            rings = [r for r in (_gj_line(ring) for ring in c) if len(r) >= 3]
            if rings:
                ov.shapes.append(Shape(pname, "area", rings, color))
        elif t == "MultiPolygon":
            rings = [
                r
                for poly in c
                if isinstance(poly, list)
                for r in (_gj_line(ring) for ring in poly)
                if len(r) >= 3
            ]
            if rings:
                ov.shapes.append(Shape(pname, "area", rings, color))
        elif t == "LineString":
            pts = _gj_line(c)
            if len(pts) >= 2:
                closed = len(pts) >= 4 and _dist_m(pts[0], pts[-1]) <= CLOSE_M
                ov.shapes.append(Shape(pname, "area" if closed else "line", [pts], color))
        elif t == "MultiLineString":
            lines = [ln for ln in (_gj_line(line) for line in c) if len(ln) >= 2]
            if lines:
                ov.shapes.append(Shape(pname, "line", lines, color))
        elif t == "Point":
            pts = _gj_line([c])
            if pts:
                ov.shapes.append(Shape(pname, "point", [pts], color))
    return ov


def read_file(path: Path) -> Overlay:
    path = Path(path)
    name = path.stem
    suffix = path.suffix.lower()
    if suffix == ".kmz":
        with zipfile.ZipFile(path) as z:
            kml = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if kml is None:
                raise ValueError("no KML inside the KMZ")
            if z.getinfo(kml).file_size > MAX_KML_BYTES:
                raise ValueError("the KML inside the KMZ is too large")
            with z.open(kml) as fh:  # the declared size can lie: never read past the limit
                data = fh.read(MAX_KML_BYTES + 1)
            ov = read_kml_bytes(data, name)
    elif suffix == ".kml":
        if path.stat().st_size > MAX_KML_BYTES:
            raise ValueError("the KML file is too large")
        ov = read_kml_bytes(path.read_bytes(), name)
    elif suffix in (".geojson", ".json"):
        ov = read_geojson(json.loads(path.read_text(encoding="utf-8")), name)
    else:
        raise ValueError(f"unsupported file type: {suffix}")
    if not ov.shapes:
        raise ValueError("the file contains no shapes")
    if _looks_like_hotspot(ov):
        ov.source = "hotspot"
    for i, s in enumerate(ov.shapes):
        if not s.color:
            s.color = PALETTE[i % len(PALETTE)]
    return ov


def _looks_like_hotspot(ov: Overlay) -> bool:
    text = " ".join(s.name + " " + s.description for s in ov.shapes).lower()
    return "hotspot" in text or bool(re.search(r"\b(m?rem|[mµu]?sv|tede|deposition)\b", text))


# ---------------------------------------------------------------------- analysis
def points_in_rings(
    lon: np.ndarray, lat: np.ndarray, rings: Sequence[Sequence[Point]]
) -> np.ndarray:
    """Even-odd point-in-polygon for many points against one or more rings."""
    inside = np.zeros(lon.shape, dtype=bool)
    for ring in rings:
        xs = np.array([p[0] for p in ring])
        ys = np.array([p[1] for p in ring])
        xj, yj = np.roll(xs, 1), np.roll(ys, 1)
        for x1, y1, x2, y2 in zip(xs, ys, xj, yj, strict=True):
            crosses = (y1 > lat) != (y2 > lat)
            with np.errstate(divide="ignore", invalid="ignore"):
                xcross = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            inside ^= crosses & (lon < xcross)
    return inside


@dataclass
class AreaStats:
    population: float
    sites: dict[str, int]
    facilities: list[str]


def area_stats(shape: Shape, facilities: Sequence[Facility] = ()) -> AreaStats:
    """People (WorldPop), sensitive sites and registered facilities inside an area shape."""
    from .population import grid
    from .sites import SENSITIVE, index

    rings = shape.parts
    lons = [p[0] for r in rings for p in r]
    lats = [p[1] for r in rings for p in r]
    lo_lon, hi_lon, lo_lat, hi_lat = min(lons), max(lons), min(lats), max(lats)

    g = grid()
    r_lo = int((g.y0 - hi_lat) / g.res) - 1
    r_hi = int((g.y0 - lo_lat) / g.res) + 1
    i0, i1 = np.searchsorted(g.rows, [r_lo, r_hi + 1])
    rows, cols, vals = g.rows[i0:i1], g.cols[i0:i1], g.vals[i0:i1]
    clon = g.x0 + (cols + 0.5) * g.res
    clat = g.y0 - (rows + 0.5) * g.res
    box = (clon >= lo_lon) & (clon <= hi_lon)
    pop = float(vals[box][points_in_rings(clon[box], clat[box], rings)].sum()) if box.any() else 0.0

    idx = index()
    counts = {t: 0 for t in SENSITIVE}
    sel = (idx.lon >= lo_lon) & (idx.lon <= hi_lon) & (idx.lat >= lo_lat) & (idx.lat <= hi_lat)
    if sel.any():
        ids = np.nonzero(sel)[0]
        hit = ids[points_in_rings(idx.lon[ids], idx.lat[ids], rings)]
        for k in idx.kind[hit]:
            t = idx.types[k]
            if t in counts:
                counts[t] += 1
    names = []
    if facilities:
        flon = np.array([f.lon for f in facilities])
        flat = np.array([f.lat for f in facilities])
        for f, ok in zip(facilities, points_in_rings(flon, flat, rings), strict=True):
            if ok:
                names.append(f.name)
    return AreaStats(pop, counts, names)
