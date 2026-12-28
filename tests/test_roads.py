import math
import random

import numpy as np

from radriskmap.geo import haversine_m
from radriskmap.geo.roads import Route, bearing_name, nearest_responders, network

TRIPOLI = (32.8872, 13.1913)
BENGHAZI = (32.1167, 20.0667)


def test_network_loaded():
    net = network()
    assert len(net) > 50_000
    assert net.classes[0] == "motorway"


def test_road_distance_is_longer_than_straight_line():
    r = network().route(*TRIPOLI, *BENGHAZI)
    straight = haversine_m(*TRIPOLI, *BENGHAZI)
    # coastal road Tripoli - Benghazi is about 1 000 km
    assert 950_000 < r.metres < 1_150_000
    assert r.metres > straight
    assert r.path[0] == TRIPOLI and r.path[-1] == BENGHAZI


def test_route_path_is_continuous():
    r = network().route(32.85, 13.05, 32.75, 12.73)
    for (a, b), (c, d) in zip(r.path, r.path[1:]):
        assert haversine_m(a, b, c, d) < 20_000


def test_nearest_responders_by_road():
    near = nearest_responders(32.85, 13.05)
    assert set(near) == {"hospital", "fire_station", "police"}
    for site, route in near.values():
        assert route.metres >= haversine_m(32.85, 13.05, site.lat, site.lon) - 1


def test_staging_points_outside_cordon_and_apart():
    pts = network().staging_points(32.85, 13.05, 300)
    assert len(pts) == 3
    for p in pts:
        assert p.distance_m >= 450
        assert p.route is not None
    bearings = [p.bearing for p in pts]
    for i in range(3):
        for j in range(i + 1, 3):
            assert abs((bearings[i] - bearings[j] + 180) % 360 - 180) >= 60


def test_staging_points_avoid_downwind():
    wind_from = 270.0  # wind from the west: the plume goes east
    for p in network().staging_points(32.85, 13.05, 300, wind_from):
        off = abs((p.bearing - wind_from + 180) % 360 - 180)
        assert off < 135


def test_rough_flag_and_bearing_names():
    assert Route(10_000, 3_000).rough and not Route(10_000, 500).rough
    assert bearing_name(0) == "N" and bearing_name(100) == "E" and bearing_name(350) == "N"
    assert math.isclose(network().nearest_node(*TRIPOLI)[1], network().nearest_node(*TRIPOLI)[1])


def _nearest_full_search(lat, lon, places):
    """The reference method (before v0.4): search until every candidate is reached, keep the least
    total, ties to the candidate nearer in a straight line."""
    import numpy as np

    from radriskmap.geo.roads import CANDIDATES
    net = network()
    lats = np.array([p[1] for p in places])
    lons = np.array([p[2] for p in places])
    near = np.argsort(net._dist(lat, lon, lats, lons))[:CANDIDATES]
    a, sa = net.nearest_node(lat, lon)
    snaps = {int(i): net.nearest_node(lats[i], lons[i]) for i in near}
    dist, _ = net._dijkstra(a, {n for n, _ in snaps.values()})
    best = None
    for i, (n, sb) in snaps.items():
        if n in dist and (best is None or dist[n] + sb < best[1]):
            best = (i, dist[n] + sb)
    return None if best is None else (places[best[0]][0], best[1] + sa)


def test_one_bounded_search_gives_the_same_nearest_responders_as_full_searches():
    import numpy as np

    from radriskmap.geo.sites import RESPONDERS, index
    idx = index()
    rng = np.random.default_rng(11)
    pts = [(32.85, 13.05), (32.1167, 20.0667), (27.05, 14.44), (24.2, 23.3)]
    pts += list(zip(rng.uniform(20, 33, 25), rng.uniform(10, 25, 25)))
    for lat, lon in pts:
        got = nearest_responders.__wrapped__(float(lat), float(lon))
        for t in RESPONDERS:
            named = (idx.kind == idx.types.index(t)) & idx.named  # nobody is sent to a place without a name
            places = [(i, idx.lat[i], idx.lon[i]) for i in np.nonzero(named)[0]]
            ref = _nearest_full_search(float(lat), float(lon), places)
            if ref is None:
                assert t not in got
                continue
            site, route = got[t]
            assert site == idx.site(int(ref[0]))
            assert math.isclose(route.metres, ref[1], rel_tol=0, abs_tol=1e-6)


def test_nearest_junction_is_the_one_found_by_measuring_all_of_them():
    """Only a strip of the network is measured; the result must be that of the whole of it."""
    net, r = network(), random.Random(7)
    places = [TRIPOLI, BENGHAZI, (24.18, 23.31), (20.0, 24.5), (33.5, 9.0)]  # the last ones far from a road
    places += [(r.uniform(20, 33.5), r.uniform(9, 25.5)) for _ in range(60)]
    for lat, lon in places:
        metres = net._dist(lat, lon, net.node_lat, net.node_lon)
        assert net.nearest_node(lat, lon) == (int(np.argmin(metres)), float(metres.min()))
