import pytest

from radriskmap.geo.sites import RESPONDERS, SENSITIVE, index

TRIPOLI = (32.8872, 13.1913)


def test_data_loaded():
    idx = index()
    assert len(idx) > 5000
    assert set(SENSITIVE + RESPONDERS) <= set(idx.types)


def test_counts_grow_with_radius():
    a = sum(index().counts_within(*TRIPOLI, 1000).values())
    b = sum(index().counts_within(*TRIPOLI, 5000).values())
    assert 0 < a <= b


def test_within_sorted_and_consistent():
    near = index().within(*TRIPOLI, 3000)
    assert near and all(near[i][1] <= near[i + 1][1] for i in range(len(near) - 1))
    assert len(near) == sum(index().counts_within(*TRIPOLI, 3000).values())


def test_nearest_responders():
    for t in RESPONDERS:
        site, dist = index().nearest(*TRIPOLI, t)
        assert site.type == t and dist < 20_000
    # in the deep desert the nearest hospital is far away
    _, far = index().nearest(22.5, 21.0, "hospital")
    assert far > 50_000


def test_unknown_type_raises():
    with pytest.raises(ValueError):
        index().counts_within(*TRIPOLI, 1000, types=("airport",))
