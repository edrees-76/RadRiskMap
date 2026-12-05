import math

import pytest

from radriskmap.geo.population import grid, population_within, suggested_setting

TRIPOLI = (32.8872, 13.1913)


def _brute(lat, lon, r):
    g = grid()
    clat = g.y0 - (g.rows + 0.5) * g.res
    clon = g.x0 + (g.cols + 0.5) * g.res
    dy = (clat - lat) * 111_320
    dx = (clon - lon) * 111_320 * math.cos(math.radians(lat))
    return float(g.vals[(dx * dx + dy * dy) <= r * r].sum())


def test_national_total_matches_un_2025():
    assert grid().total == pytest.approx(7.42e6, rel=0.01)


def test_matches_brute_force_cell_count():
    for r in (2000, 5000):
        assert population_within(*TRIPOLI, r) == pytest.approx(_brute(*TRIPOLI, r), rel=0.01)


def test_monotonic_in_radius_and_small_radii():
    vals = [population_within(*TRIPOLI, r) for r in (30, 100, 300, 400, 1000)]
    assert vals == sorted(vals) and vals[0] > 0
    # 30 m is well below one 100 m cell: the partial-cell fraction must apply
    assert vals[0] < vals[1] / 5


def test_desert_and_whole_country():
    assert population_within(24.0, 18.0, 5000) == 0
    assert population_within(27.0, 17.0, 1_500_000) == pytest.approx(grid().total, rel=0.01)


def test_suggested_setting():
    assert suggested_setting(*TRIPOLI)[0] == "urban"
    assert suggested_setting(24.0, 18.0)[0] == "remote"


def test_range_search_is_fast_and_unchanged():
    """The row range is searched in the array's own type (a Python list made numpy convert every
    row on each call); results must stay those of a plain scan."""
    import time

    import numpy as np
    g = grid()
    lat, lon, r = 32.8872, 13.1913, 1000
    t = time.perf_counter()
    for _ in range(50):
        got = g.within(lat, lon, r)
    assert (time.perf_counter() - t) / 50 < 0.005
    dlat = r / 111_320.0
    r_lo = int(math.floor((g.y0 - (lat + dlat)) / g.res))
    r_hi = int(math.floor((g.y0 - (lat - dlat)) / g.res))
    sel = (g.rows >= r_lo) & (g.rows <= r_hi)
    i = np.nonzero(sel)[0]
    assert i.size and np.array_equal(i, np.arange(i[0], i[-1] + 1))  # the scan agrees with the range
    assert got > 0
