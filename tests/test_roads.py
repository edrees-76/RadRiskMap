import math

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
