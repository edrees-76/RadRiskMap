"""Suggested inspection plan (fictional data only)."""
from datetime import date

from radriskmap.core.model import Facility, Source
from radriskmap.core.plan import PlanConfig, add_months, plan, plan_item
from radriskmap.core.risk import assess

TODAY = date(2026, 11, 10)


def _fac(fid, security="adequate", **src):
    f = Facility(f"Fictional {fid}", 32, 20, security=security, city="C",
                 sources=[Source("Co-60", 100, ref_date=date(2026, 1, 1), **src)])
    f.id = fid
    return f


def _item(f, last, **kw):
    return plan_item(f, assess(f, on=TODAY), last, PlanConfig(), TODAY, **kw)


def test_interval_follows_the_risk_level():
    f = _fac(1)
    r = assess(f, on=TODAY)
    p = _item(f, date(2026, 6, 1))
    assert p.level == r.level and p.months == PlanConfig().months[r.level]
    assert p.due == add_months(date(2026, 6, 1), p.months) and p.reasons == ()


def test_conditions_only_shorten_and_are_explained():
    f = _fac(2, security="inadequate", status="disused")
    p = _item(f, date(2026, 1, 1))
    # very high is already every 6 months: no condition shortens it, so none is given as a reason
    assert p.level == "very_high" and p.months == 6 and p.reasons == ()
    slow = PlanConfig(months={"very_high": 24, "high": 24, "medium": 24, "low": 36})
    q = plan_item(f, assess(f, on=TODAY), date(2026, 1, 1), slow, TODAY)
    assert q.months == 6 and q.reasons == ("inadequate",)  # disused (12) is not the binding limit
    low = Facility("Fictional low", 32, 20, setting="remote", security="adequate",
                   sources=[Source("Cs-137", 0.0001, ref_date=TODAY, mobile=True)])
    low.id = 3
    m = _item(low, date(2026, 1, 1))
    assert m.level == "low" and m.months == 12 and m.reasons == ("mobile",)


def test_never_inspected_overdue_actions_and_incidents_are_due_now():
    f = _fac(4)
    assert _item(f, None).due == TODAY and _item(f, None).reasons[0] == "never"
    p = _item(f, date(2026, 10, 1), overdue_actions=True, open_incident=True)
    assert p.due == TODAY and p.reasons[:2] == ("incident", "overdue_actions")


def test_plan_orders_by_due_date_then_risk():
    a, b, c = _fac(5), _fac(6, security="partial"), _fac(7)
    items = [(f, assess(f, on=TODAY)) for f in (a, b, c)]
    out = plan(items, {5: "2026-10-01", 6: "2026-10-01", 7: "2027-01-01"}, PlanConfig(), TODAY,
               overdue_action_facilities={5})
    assert [p.facility_id for p in out][0] == 5  # due today
    assert next(p for p in out if p.facility_id == 7).reasons[0] == "never"  # a future date is ignored
    assert out[-1].due >= out[0].due


def test_config_round_trip_and_validation():
    cfg = PlanConfig(months={"very_high": 3, "high": 6, "medium": 12, "low": 24})
    assert PlanConfig.from_json(cfg.to_json()) == cfg
    assert PlanConfig.from_json('{"months": {"low": 0}}') == PlanConfig()  # out of range: defaults
    assert PlanConfig.from_json(None) == PlanConfig()
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
