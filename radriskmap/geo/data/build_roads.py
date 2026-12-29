"""Build libya_roads.npz: the main road network of Libya for display and road-distance routing.

    python radriskmap/geo/data/build_roads.py ROADS_GPKG

ROADS_GPKG: hotosm_lby_roads_osm.gpkg (Humanitarian OpenStreetMap Team export on HDX),
(c) OpenStreetMap contributors, ODbL 1.0.

Kept: motorway / trunk / primary / secondary / tertiary (and their links) and unclassified
roads.  Residential streets, tracks and paths are left out (size); the last stretch from a
point to the network is therefore added as a straight line by the router.

Every road is split at its junctions into edges; an edge carries its simplified shape, so the
same arrays draw the map and the routes.

Output arrays
  node_lon, node_lat        graph nodes (junctions and ends of roads)
  edge_u, edge_v, edge_m    edges with their length along the road (metres, before simplification)
  edge_class, edge_start    road class and first vertex index of every edge
  lon, lat                  edge vertices (float32)
"""

from __future__ import annotations

import math
import sqlite3
import struct
import sys
from pathlib import Path

import numpy as np

OUT = Path(__file__).with_name("libya_roads.npz")
CLASSES = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified")
CLASS_OF = {c: i for i, c in enumerate(CLASSES)}
for c in ("motorway", "trunk", "primary", "secondary", "tertiary"):
    CLASS_OF[c + "_link"] = CLASS_OF[c]
SIMPLIFY_M = 15.0
Point = tuple[float, float]  # lon, lat
Q = 1e5  # coordinate quantisation for node identity (~1 m)


def _gpkg_wkb(blob: bytes) -> bytes:
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return blob[8 + env :]


class _Skip(Exception):
    pass


def _lines(wkb: bytes) -> list[list[Point]]:
    """LineString / MultiLineString WKB -> list of [(lon, lat), ...]."""
    out: list[list[Point]] = []

    def read(off: int) -> int:
        bo = "<" if wkb[off] == 1 else ">"
        gtype = struct.unpack_from(bo + "I", wkb, off + 1)[0] % 1000
        off += 5
        if gtype == 2:
            n = struct.unpack_from(bo + "I", wkb, off)[0]
            off += 4
            pts = struct.unpack_from(bo + "d" * (2 * n), wkb, off)
            out.append(list(zip(pts[0::2], pts[1::2], strict=True)))
            return off + 16 * n
        if gtype == 5:
            n = struct.unpack_from(bo + "I", wkb, off)[0]
            off += 4
            for _ in range(n):
                off = read(off)
            return off
        raise _Skip  # areas (e.g. highway=rest_area polygons) are not part of the network

    try:
        read(0)
    except _Skip:
        return []
    return out


def _metres(a: Point, b: Point) -> float:
    dx = (b[0] - a[0]) * 111_320 * math.cos(math.radians((a[1] + b[1]) / 2))
    dy = (b[1] - a[1]) * 111_320
    return math.hypot(dx, dy)


def _simplify(pts: list[Point], tol: float) -> list[Point]:
    """Douglas-Peucker in metres (keeps the end points)."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        a, b = pts[i], pts[j]
        ab = _metres(a, b)
        best, idx = 0.0, None
        for k in range(i + 1, j):
            if ab == 0:
                d = _metres(a, pts[k])
            else:
                # distance of k from the chord, via the triangle area
                ak, bk = _metres(a, pts[k]), _metres(b, pts[k])
                s = (ab + ak + bk) / 2
                d = 2 * math.sqrt(max(s * (s - ab) * (s - ak) * (s - bk), 0)) / ab
            if d > best:
                best, idx = d, k
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [p for p, k in zip(pts, keep, strict=True) if k]


def build(gpkg: Path) -> dict:
    con = sqlite3.connect(gpkg)
    lines, classes = [], []
    for geom, hw in con.execute("SELECT geom, highway FROM roads"):
        if hw not in CLASS_OF or geom is None:
            continue
        for ln in _lines(_gpkg_wkb(geom)):
            if len(ln) >= 2:
                lines.append(ln)
                classes.append(CLASS_OF[hw])
    # graph nodes: line ends and every vertex shared by two lines (junctions)
    count: dict[tuple[int, int], int] = {}
    for ln in lines:
        for i, p in enumerate(ln):
            k = (round(p[0] * Q), round(p[1] * Q))
            count[k] = count.get(k, 0) + (2 if i in (0, len(ln) - 1) else 1)
    node_id: dict[tuple[int, int], int] = {}
    node_lon: list[float] = []
    node_lat: list[float] = []
    lon: list[float] = []
    lat: list[float] = []
    eu, ev, em, ec, starts = [], [], [], [], []
    for ln, cls in zip(lines, classes, strict=True):
        seg, seg_len = [ln[0]], 0.0
        for a, b in zip(ln, ln[1:], strict=False):
            seg_len += _metres(a, b)
            seg.append(b)
            kb = (round(b[0] * Q), round(b[1] * Q))
            if count[kb] >= 2:  # a junction (or the end of the road): close the edge
                ids = []
                for p in (seg[0], b):
                    k = (round(p[0] * Q), round(p[1] * Q))
                    if k not in node_id:
                        node_id[k] = len(node_lon)
                        node_lon.append(p[0])
                        node_lat.append(p[1])
                    ids.append(node_id[k])
                simple = _simplify(seg, SIMPLIFY_M)
                eu.append(ids[0])
                ev.append(ids[1])
                em.append(seg_len)
                ec.append(cls)
                starts.append(len(lon))
                lon += [p[0] for p in simple]
                lat += [p[1] for p in simple]
                seg, seg_len = [b], 0.0
    return {
        "node_lon": np.array(node_lon, np.float64),
        "node_lat": np.array(node_lat, np.float64),
        "edge_u": np.array(eu, np.int32),
        "edge_v": np.array(ev, np.int32),
        "edge_m": np.array(em, np.float32),
        "edge_class": np.array(ec, np.int8),
        "edge_start": np.array(starts, np.int32),
        "lon": np.array(lon, np.float32),
        "lat": np.array(lat, np.float32),
        "classes": np.array(CLASSES),
    }


if __name__ == "__main__":
    data = build(Path(sys.argv[1]))
    np.savez_compressed(OUT, **data)
    print(
        f"{len(data['lon'])} vertices, {len(data['node_lon'])} nodes, "
        f"{len(data['edge_u'])} edges -> {OUT} ({OUT.stat().st_size // 1024} KB)"
    )
