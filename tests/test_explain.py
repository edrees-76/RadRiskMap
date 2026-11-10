"""explain() must always tell the same story as assess()."""

import itertools
from datetime import date

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess, explain

ON = date(2026, 1, 1)
SOURCE_SETS = [
    [],
    [Source("Co-60", 150, ref_date=date(2020, 1, 1))],
    [Source("Cs-137", 0.002, form="dispersible")],
    [Source("Ir-192", 2, mobile=True), Source("Am-241", 0.00001)],
]


@pytest.mark.parametrize("cfg", [RiskConfig(), RiskConfig(thresholds=[4, 6, 8], dispersible_modifier=2)])
def test_explain_matches_assess_for_every_combination(cfg):
    for sources, setting, security, threat, incidents in itertools.product(
        SOURCE_SETS,
        ("urban", "suburban", "rural", "remote"),
        ("adequate", "partial", "inadequate"),
        ("low", "medium", "high"),
        (False, True),
    ):
        fac = Facility("Fictional", 32, 13, setting=setting, security=security, threat=threat,
                       incidents=incidents, sources=sources)
        r, b = assess(fac, cfg, ON), explain(fac, cfg, ON)
        assert (b.ad, b.category, b.consequence, b.likelihood, b.level) == \
            (r.aggregate_ad, r.category, r.consequence, r.likelihood, r.level)
        assert b.score == r.score
        assert b.consequence_sum == b.category_points + b.setting_points + b.dispersible_points
        assert b.likelihood_sum == b.security_points + b.threat_points + b.mobile_points + b.incident_points


def test_explain_shows_clamping():
    fac = Facility("Fictional", 32, 13, setting="urban", security="inadequate", threat="high", incidents=True,
                   sources=[Source("Co-60", 150, ref_date=date(2020, 1, 1), mobile=True, form="dispersible")])
    b = explain(fac, RiskConfig(), ON)
    assert b.consequence_sum == 7 and b.consequence == 5
    assert b.likelihood_sum == 8 and b.likelihood == 5
    assert b.level == "very_high"
