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


def names(kind):
    idx = index()
    return [" ".join(idx.names[i]) for i in range(len(idx)) if idx.types[idx.kind[i]] == kind]


def test_responders_are_what_their_name_says():
    """Found in the simulation: the "nearest police station" of 87 facilities was a checkpoint, a barracks,
    a prison or a militia; a minefield was listed among the fire stations, pharmacies among the hospitals."""
    for word in ("بواب", "تفتيش", "عسكري", "كتيبة", "سجن", "ليشيا", "مرور", "جوازات البيضاء", "الحرس البلدي"):
        assert not [n for n in names("police") if word in n], word
    assert not [n for n in names("fire_station") if "ألغام" in n or "حقل أبوالطفل" in n]
    assert not [n for n in names("hospital") if "صيدلي" in n or "بيطري" in n or "الأسنان" in n]
    # and the real ones are still there
    assert "مركز شرطة غات" in " ".join(names("police")) and "طرابلس الطبي" in " ".join(names("hospital"))
    assert "مطافي نالوت" in " ".join(names("fire_station"))  # it was filed as police


def test_cleaning_the_list_again_changes_nothing():
    from radriskmap.geo.data import clean_sites
    idx = index()
    for i in range(len(idx)):
        ar, en = idx.names[i]
        kind = idx.types[idx.kind[i]]
        assert clean_sites.kind_of(kind, clean_sites.plain(ar or en)) == kind


def test_a_place_without_a_name_is_shown_apart():
    """Ras Lanuf: the nearest hospital with a name is far away, a nearer one has no name on the map."""
    here = (30.5, 18.57)
    site, far = index().nearest(*here, "hospital")
    assert site.name("ar")
    unnamed, near = index().nearer_unnamed(*here, "hospital", far)
    assert not unnamed.name("ar") and near + 1000 <= far
    assert index().nearer_unnamed(*here, "hospital", near + 500) is None  # not clearly nearer
