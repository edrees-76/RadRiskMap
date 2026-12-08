"""Suggested inspection plan: how often each facility should be inspected, from its risk level,
brought forward by what needs attention (the Decide step of OODA).

Proposed intervals, to be approved by the technical committee together with the weights:
very high every 6 months, high 12, medium 24, low 36.  An interval is shortened (never
lengthened) by inadequate or partial security, disused sources and mobile sources in use; a
facility never inspected, with overdue corrective actions or an open lost / stolen source
incident is due at once."""

from __future__ import annotations

import calendar
import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date

from .model import Facility, held
from .risk import LEVELS, FacilityRisk

MIN_MONTHS, MAX_MONTHS = 1, 60
# reasons, in the order they are explained
REASONS = ("incident", "never", "overdue_actions", "inadequate", "partial", "disused", "mobile")


@dataclass
class PlanConfig:
    months: dict[str, int] = field(
        default_factory=lambda: {"very_high": 6, "high": 12, "medium": 24, "low": 36}
    )
    unranked_months: int = 36  # facilities holding no source
    # the interval is at most this many months when the condition holds
    max_months: dict[str, int] = field(
        default_factory=lambda: {"inadequate": 6, "partial": 12, "disused": 12, "mobile": 12}
    )

    @classmethod
    def from_dict(cls, data: dict) -> PlanConfig:
        if not isinstance(data, dict):
            raise ValueError("inspection plan must be an object")
        d = cls()

        def months(v: object) -> int:
            if type(v) is not int or not MIN_MONTHS <= v <= MAX_MONTHS:
                raise ValueError(f"months must be integers in {MIN_MONTHS}..{MAX_MONTHS}")
            return v

        m = data.get("months", d.months)
        caps = data.get("max_months", d.max_months)
        if not isinstance(m, dict) or not isinstance(caps, dict):
            raise ValueError("months and max_months must be objects")
        return cls(
            months={k: months(m.get(k, v)) for k, v in d.months.items()},
            unranked_months=months(data.get("unranked_months", d.unranked_months)),
            max_months={k: months(caps.get(k, v)) for k, v in d.max_months.items()},
        )

    @classmethod
    def from_json(cls, text: str | None) -> PlanConfig:
        if not text:
            return cls()
        try:
            return cls.from_dict(json.loads(text))
        except (ValueError, TypeError) as e:
            logging.getLogger(__name__).warning("Invalid inspection plan; using defaults: %s", e)
            return cls()

    def to_json(self) -> str:
        return json.dumps(asdict(self))


@dataclass(frozen=True)
class PlanItem:
    facility_id: int
    name: str
    city: str
    level: str | None  # None: holds no source
    score: int
    last: date | None
    months: int
    due: date
    reasons: tuple[str, ...]

    def days_late(self, today: date) -> int:
        """Positive when overdue, negative: days left."""
        return (today - self.due).days


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def plan_item(
    fac: Facility,
    risk: FacilityRisk,
    last: date | None,
    cfg: PlanConfig,
    today: date,
    *,
    overdue_actions: bool = False,
    open_incident: bool = False,
    mobile_in_use: bool | None = None,
) -> PlanItem:
    sources = held(fac.sources)
    lvl = risk.level if sources else None
    months = cfg.months[lvl] if lvl else cfg.unranked_months
    reasons: list[str] = []
    caps = cfg.max_months
    if fac.security in ("inadequate", "partial"):
        reasons.append(fac.security)
    if any(s.status == "disused" for s in sources):
        reasons.append("disused")
    if mobile_in_use is None:
        mobile_in_use = any(s.mobile and s.status == "in_use" for s in sources)
    if mobile_in_use:
        reasons.append("mobile")
    # the reasons shown are the ones that set the interval: the shortest cap, if it is shorter
    # than the level's own interval; several reasons with that same cap are all shown
    shortest = min((caps[r] for r in reasons), default=months)
    if shortest < months:
        months = shortest
        reasons = [r for r in reasons if caps[r] == shortest]
    else:
        reasons = []
    due = add_months(last, months) if last else today
    if last is None:
        reasons.insert(0, "never")
    if overdue_actions:
        reasons.insert(0, "overdue_actions")
        due = min(due, today)
    if open_incident:
        reasons.insert(0, "incident")
        due = min(due, today)
    ordered = tuple(sorted(reasons, key=REASONS.index))
    return PlanItem(
        fac.id or 0,
        fac.name,
        fac.city,
        lvl,
        risk.consequence + risk.likelihood if lvl else 0,
        last,
        months,
        due,
        ordered,
    )


def plan(
    items: Iterable[tuple[Facility, FacilityRisk]],
    last_inspections: Mapping[int, str],
    cfg: PlanConfig,
    today: date,
    *,
    overdue_action_facilities: frozenset[int] | set[int] = frozenset(),
    incident_facilities: frozenset[int] | set[int] = frozenset(),
) -> list[PlanItem]:
    """Every facility with its next inspection date, the most urgent first."""
    out = []
    for fac, risk in items:
        raw = last_inspections.get(fac.id) if fac.id is not None else None
        try:
            last = date.fromisoformat(raw) if raw else None
        except ValueError:
            last = None
        if last is not None and last > today:  # a future date is not a completed inspection
            last = None
        out.append(
            plan_item(
                fac,
                risk,
                last,
                cfg,
                today,
                overdue_actions=fac.id in overdue_action_facilities,
                open_incident=fac.id in incident_facilities,
            )
        )
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    out.sort(key=lambda p: (p.due, -rank.get(p.level or "", -1), -p.score, p.name))
    return out
