"""D-values pinned to the official IAEA tables (checked 2026-10-07).

RS-G-1.9 (2005) Annex II, Table II-2, column "D" in TBq; Ba-133 and C-14 from
EPR-D-VALUES 2006 (not in Table II-2).  A change here must come from the IAEA
documents, not from code.
"""
import pytest

from radriskmap.core.nuclides import NUCLIDES

OFFICIAL_TBQ = {
    "Am-241": 0.06, "Am-241/Be": 0.06, "Au-198": 0.2, "Cd-109": 20, "Cf-252": 0.02, "Cm-244": 0.05,
    "Co-57": 0.7, "Co-60": 0.03, "Cs-137": 0.1, "Fe-55": 800, "Gd-153": 1, "Ge-68": 0.07, "H-3": 2000,
    "I-125": 0.2, "I-131": 0.2, "Ir-192": 0.08, "Kr-85": 30, "Mo-99": 0.3, "Ni-63": 60, "P-32": 10,
    "Pd-103": 90, "Pm-147": 40, "Po-210": 0.06, "Pu-238": 0.06, "Pu-239/Be": 0.06, "Ra-226": 0.04,
    "Ru-106": 0.3, "Se-75": 0.2, "Sr-90": 1, "Tc-99m": 0.7, "Tl-204": 20, "Tm-170": 20, "Yb-169": 0.3,
    # EPR-D-VALUES 2006
    "Ba-133": 0.2, "C-14": 50,
}


def test_library_matches_official_tables():
    assert set(OFFICIAL_TBQ) <= set(NUCLIDES)
    for name, d in OFFICIAL_TBQ.items():
        assert NUCLIDES[name].d_value_tbq == pytest.approx(d), name


@pytest.mark.parametrize("name,d", [("Cs-134", 0.04), ("Na-22", 0.03), ("Eu-152", 0.06), ("Ba-133m", 0.3),
                                    ("Xe-133", 3), ("Pu-239", 0.06), ("U-235", 8e-5)])
def test_epr_d_values_spot_checks(name, d):
    """Further radionuclides from EPR-D-VALUES 2006 (D column, TBq)."""
    assert NUCLIDES[name].d_value_tbq == pytest.approx(d)


def test_extended_library():
    assert len(NUCLIDES) >= 340
    assert all(n.half_life_days > 0 and n.d_value_tbq > 0 for n in NUCLIDES.values())


@pytest.mark.parametrize("name,days", [("Co-60", 1925.3), ("Cs-137", 10987), ("Ir-192", 73.83),
                                       ("Am-241", 158000), ("Se-75", 119.78), ("Ge-68", 270.95)])
def test_half_lives(name, days):
    assert NUCLIDES[name].half_life_days == pytest.approx(days, rel=0.01)
