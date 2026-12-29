"""Main road network of Libya: road distance, routes and responder staging points.

``libya_roads.npz`` is built by ``data/build_roads.py`` from the HOT OpenStreetMap roads export
(HDX, hotosm_lby_roads), © OpenStreetMap contributors, ODbL 1.0.  Only the main roads are kept
(motorway .. tertiary and unclassified); the stretch between a point and the nearest road is
counted as a straight line.  OpenStreetMap is incomplete and does not know closures or check
points, so a road distance is an estimate for planning, not a navigation result.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

DATA = Path(__file__).with_name("data") / "libya_roads.npz"
M_PER_DEG = 111_320.0
SOURCE = "OpenStreetMap (HOT export, HDX) - © OpenStreetMap contributors, ODbL 1.0"
FAR_SNAP_M = 2_000  # a point farther than this from a main road: the result is rough
Steps = dict[int, tuple[int, int]]  # node -> (the node before it, the edge between them)
CANDIDATES = 8  # sites tried by road, picked by straight-line distance


@dataclass
class Route:
    metres: float  # total: snap at both ends + along the road
    snap_m: float  # straight-line part (point <-> road, both ends)
    path: list[tuple[float, float]] = field(default_factory=list)  # (lat, lon) for drawing

    @property
    def rough(self) -> bool:
        return self.snap_m > FAR_SNAP_M


@dataclass
class StagingPoint:
    lat: float
    lon: float
    distance_m: float  # straight line from the facility
    bearing: float  # degrees from north, facility -> point
    upwind: bool | None  # None when no wind direction was given
    route: Route | None  # by road from the facility's road access


class RoadNetwork:
    def __init__(self, path: Path = DATA):
        d = np.load(path)
        self.classes = tuple(str(c) for c in d["classes"])
        self.node_lat, self.node_lon = d["node_lat"], d["node_lon"]
        u, v, m = d["edge_u"], d["edge_v"], d["edge_m"].astype(np.float64)
        self.edge_u, self.edge_v, self.edge_m = u, v, m
        self.edge_class, self.edge_start = d["edge_class"], d["edge_start"]
        self.lat, self.lon = d["lat"], d["lon"]
        # both directions, grouped by the start node (CSR)
        a = np.concatenate([u, v])
        b = np.concatenate([v, u])
        e = np.concatenate([np.arange(len(u)), np.arange(len(u))])
        order = np.argsort(a, kind="stable")
        self._ptr = np.searchsorted(a[order], np.arange(len(self.node_lat) + 1)).tolist()
        # plain lists: the searches read them one number at a time, which numpy does slowly
        self._to, self._edge, self._metres = (
            b[order].tolist(),
            e[order].tolist(),
            m[e[order]].tolist(),
        )
        self._south_north = np.argsort(self.node_lat, kind="stable")
        self._sorted_lat = self.node_lat[self._south_north]
        self._sorted_lon = self.node_lon[self._south_north]

    def __len__(self) -> int:
        return len(self.edge_u)

    def edge_shape(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        """(lat, lon) vertices of edge i, in the direction u -> v."""
        s = self.edge_start[i]
        e = self.edge_start[i + 1] if i + 1 < len(self.edge_start) else len(self.lat)
        return self.lat[s:e], self.lon[s:e]

    def _dist(self, lat: float, lon: float, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
        dy = (lats - lat) * M_PER_DEG
        dx = (lons - lon) * M_PER_DEG * math.cos(math.radians(lat))
        return np.hypot(dx, dy)

    def nearest_node(self, lat: float, lon: float) -> tuple[int, float]:
        """The road junction nearest to the point, and its distance.  Only a strip north and south of
        the point is measured; it grows until the nearest one in it is nearer than its edge."""
        reach = 5_000.0
        while True:
            strip = np.array(
                [lat - reach / M_PER_DEG, lat + reach / M_PER_DEG], dtype=self._sorted_lat.dtype
            )
            a, b = np.searchsorted(self._sorted_lat, strip)
            everything = b - a == len(self._sorted_lat)
            if b > a:
                d = self._dist(lat, lon, self._sorted_lat[a:b], self._sorted_lon[a:b])
                best = float(d.min())
                if best < reach * 0.99 or everything:  # 1 %: the edges are rounded
                    return int(self._south_north[a:b][d == best].min()), best
            reach *= 4

    def _dijkstra(
        self, src: int, targets: set[int] | None = None, limit_m: float = math.inf
    ) -> tuple[dict[int, float], Steps]:
        """Shortest road distances from src; stops when every target is settled or beyond limit_m."""
        dist = {src: 0.0}
        prev: dict[int, tuple[int, int]] = {}
        done = set()
        left = set(targets) if targets else None
        heap = [(0.0, src)]
        to, edge, ptr, metres = self._to, self._edge, self._ptr, self._metres
        while heap:
            d, n = heapq.heappop(heap)
            if n in done:
                continue
            if d > limit_m:
                break
            done.add(n)
            if left is not None:
                left.discard(n)
                if not left:
                    break
            for k in range(ptr[n], ptr[n + 1]):
                t = to[k]
                nd = d + metres[k]
                if nd < dist.get(t, math.inf):
                    dist[t] = nd
                    prev[t] = (n, edge[k])
                    heapq.heappush(heap, (nd, t))
        return {n: dist[n] for n in done}, prev

    def _path(self, prev: Steps, src: int, dst: int) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        n = dst
        while n != src:
            p, e = prev[n]
            la, lo = self.edge_shape(e)
            seg = list(zip(la.tolist(), lo.tolist(), strict=True))
            if self.edge_u[e] != p:  # edge stored as n -> p
                seg = seg[::-1]
            pts = seg[:-1] + pts if pts else seg
            n = p
        return pts or [(float(self.node_lat[src]), float(self.node_lon[src]))]

    def route(self, lat1: float, lon1: float, lat2: float, lon2: float) -> Route | None:
        a, sa = self.nearest_node(lat1, lon1)
        b, sb = self.nearest_node(lat2, lon2)
        dist, prev = self._dijkstra(a, {b})
        if b not in dist:
            return None
        return Route(
            dist[b] + sa + sb, sa + sb, [(lat1, lon1)] + self._path(prev, a, b) + [(lat2, lon2)]
        )

    def nearest_by_road(
        self, lat: float, lon: float, places: list[tuple[Any, float, float]]
    ) -> tuple[Any, Route] | None:
        """places: (anything, lat, lon).  -> (that thing, Route) nearest by road, or None."""
        return self.nearest_by_road_many(lat, lon, {0: places}).get(0)

    def nearest_by_road_many(self, lat: float, lon: float, groups: dict) -> dict:
        """groups: key -> places [(anything, lat, lon)].  -> key -> (that thing, Route) nearest by
        road, for every group that can be reached.

        Only the CANDIDATES of each group nearest in a straight line are tried: the nearest by road
        is almost always among them.  One search covers every group, and it stops as soon as the
        road distance reached is beyond the best total of every group: no candidate left can be
        nearer (a candidate's total is its road distance plus its snap, never less than the road
        distance).  Ties go, as before, to the candidate nearer in a straight line."""
        a, sa = self.nearest_node(lat, lon)
        cands: dict = {}  # key -> [(rank, i, node, snap)]
        coords: dict = {}
        by_node: dict[int, list] = {}
        for key, places in groups.items():
            if not places:
                continue
            lats = np.array([p[1] for p in places])
            lons = np.array([p[2] for p in places])
            coords[key] = (lats, lons)
            near = np.argsort(self._dist(lat, lon, lats, lons))[:CANDIDATES]
            for rank, i in enumerate(near):
                n, sb = self.nearest_node(lats[i], lons[i])
                cands.setdefault(key, []).append((rank, int(i), n, sb))
                by_node.setdefault(n, []).append((key, rank, int(i), sb))
        if not cands:
            return {}
        best: dict = {}  # key -> (total along road + far snap, rank, i, node, snap)

        def settle(n: int, d: float) -> None:
            for key, rank, i, sb in by_node.get(n, ()):
                cur = best.get(key)
                if cur is None or (d + sb, rank) < (cur[0], cur[1]):
                    best[key] = (d + sb, rank, i, n, sb)

        def beyond(d: float) -> bool:
            return len(best) == len(cands) and all(d > b[0] for b in best.values())

        prev = self._dijkstra_bounded(a, set(by_node), settle, beyond)
        out = {}
        for key, (total, _rank, i, n, sb) in best.items():
            lats, lons = coords[key]
            path = [(lat, lon)] + self._path(prev, a, n) + [(float(lats[i]), float(lons[i]))]
            out[key] = (groups[key][i][0], Route(total + sa, sa + sb, path))
        return out

    def _dijkstra_bounded(
        self,
        src: int,
        targets: set[int],
        on_settle: Callable[[int, float], None],
        beyond: Callable[[float], bool],
    ) -> Steps:
        """Like _dijkstra, and also stops when ``beyond(distance)`` is true for the next node."""
        dist = {src: 0.0}
        prev: dict[int, tuple[int, int]] = {}
        done = set()
        left = set(targets)
        heap = [(0.0, src)]
        to, edge, ptr, metres = self._to, self._edge, self._ptr, self._metres
        while heap:
            d, n = heapq.heappop(heap)
            if n in done:
                continue
            if beyond(d):
                break
            done.add(n)
            on_settle(n, d)
            left.discard(n)
            if not left:
                break
            for k in range(ptr[n], ptr[n + 1]):
                t = to[k]
                nd = d + metres[k]
                if nd < dist.get(t, math.inf):
                    dist[t] = nd
                    prev[t] = (n, edge[k])
                    heapq.heappush(heap, (nd, t))
        return prev

    def staging_points(
        self, lat: float, lon: float, cordon_m: float, wind_from: float | None = None, n: int = 3
    ) -> list[StagingPoint]:
        """Candidate staging points for responders: on a main road, outside the cordon.

        The points are road nodes between 1.5 and ~3 x the cordon radius (at least 150 m beyond
        it), spread around the facility, reachable by road from the facility's own road access.
        With a wind direction (degrees the wind blows FROM), points upwind come first and points
        within 45° of downwind are left out."""
        r_min = max(1.5 * cordon_m, cordon_m + 150)
        r_max = max(3 * cordon_m, r_min + 1_500)
        a, snap = self.nearest_node(lat, lon)
        cand = np.array([], dtype=int)
        d = self._dist(lat, lon, self.node_lat, self.node_lon)
        for _ in range(4):  # widen the ring where the network is sparse
            cand = np.nonzero((d >= r_min) & (d <= r_max))[0]
            if len(cand) >= n:
                break
            r_max *= 2
        if not len(cand):
            return []
        coslat = math.cos(math.radians(lat))
        bearings = (
            np.degrees(np.arctan2((self.node_lon[cand] - lon) * coslat, self.node_lat[cand] - lat))
            % 360
        )
        score = d[cand] / r_max  # nearer is better ...
        upwind = None
        if wind_from is not None:
            off = np.abs((bearings - wind_from + 180) % 360 - 180)  # 0 = straight upwind
            keep = off < 135
            cand, bearings, score, off = cand[keep], bearings[keep], score[keep], off[keep]
            upwind = off <= 90
            score = score + np.where(upwind, 0.0, 2.0) + off / 180.0  # ... and upwind first
        reach, prev = self._dijkstra(a, None, limit_m=8 * r_max + 20_000)
        out: list[StagingPoint] = []
        for k in np.argsort(score):
            node = int(cand[k])
            if node not in reach:
                continue
            b = float(bearings[k])
            if any(abs((b - p.bearing + 180) % 360 - 180) < 60 for p in out):
                continue  # keep the points apart (different access directions)
            route = Route(reach[node] + snap, snap, [(lat, lon)] + self._path(prev, a, node))
            out.append(
                StagingPoint(
                    float(self.node_lat[node]),
                    float(self.node_lon[node]),
                    float(d[node]),
                    b,
                    None if upwind is None else bool(upwind[k]),
                    route,
                )
            )
            if len(out) == n:
                break
        return out


@lru_cache(maxsize=1)
def network() -> RoadNetwork:
    return RoadNetwork()


def bearing_name(deg: float) -> str:
    """N, NE, E ... for a bearing in degrees."""
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((deg % 360 + 22.5) // 45) % 8]


@lru_cache(maxsize=4096)
def nearest_responders(lat: float, lon: float) -> dict:
    """type -> (Site, Route) for the hospital, fire station and police station nearest by road,
    among those that have a name."""
    from .sites import RESPONDERS, index

    idx = index()
    net = network()
    groups = {}
    for t in RESPONDERS:
        mask = (idx.kind == idx.types.index(t)) & idx.named
        groups[t] = [(i, idx.lat[i], idx.lon[i]) for i in np.nonzero(mask)[0]]
    hits = net.nearest_by_road_many(lat, lon, groups)  # one search for the three kinds
    return {t: (idx.site(int(hits[t][0])), hits[t][1]) for t in RESPONDERS if t in hits}
