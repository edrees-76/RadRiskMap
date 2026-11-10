"""Risk engine: source categorization (RS-G-1.9), consequence and likelihood
scores, and Farmer-style risk classification.  See docs/DESIGN_ar.md §2.

All weights and thresholds live in :class:`RiskConfig` so a technical
committee can tune them (``risk_config.json``) without touching code.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from .model import Facility, Source, held
from .nuclides import decay_corrected, get_nuclide, to_tbq

LEVELS = ("low", "medium", "high", "very_high")
LEVEL_COLORS = {"low": "#3aa655", "medium": "#f2d024", "high": "#f28c28", "very_high": "#e03131"}

# IAEA EPR-First Responders, suggested inner cordoned area radius (m)
CORDONS = {
    "unshielded": 30,
    "spill": 100,
    "fire": 300,
    "rdd": 400,
}


@dataclass
class RiskConfig:
    category_consequence: dict[str, int] = field(
        default_factory=lambda: {"1": 5, "2": 4, "3": 3, "4": 2, "5": 1}
    )
    setting_modifier: dict[str, int] = field(
        default_factory=lambda: {"urban": 1, "suburban": 0, "rural": 0, "remote": -1}
    )
    dispersible_modifier: int = 1
    security_base: dict[str, int] = field(
        default_factory=lambda: {"adequate": 1, "partial": 3, "inadequate": 4}
    )
    threat_modifier: dict[str, int] = field(
        default_factory=lambda: {"low": 0, "medium": 1, "high": 2}
    )
    mobile_modifier: int = 1
    incident_modifier: int = 1
    # lower bound of L + C for medium, high, very high
    thresholds: list[int] = field(default_factory=lambda: [5, 7, 9])

    @classmethod
    def from_dict(cls, data: dict) -> RiskConfig:
        if not isinstance(data, dict):
            raise ValueError("risk configuration must be an object")
        defaults = asdict(cls())
        logger = logging.getLogger(__name__)
        for key in data.keys() - defaults.keys():
            logger.warning("Ignoring unknown risk configuration key: %s", key)
        values = {}
        for key, default in defaults.items():
            value = data.get(key, default)
            if isinstance(default, dict):
                if not isinstance(value, dict):
                    raise ValueError(f"{key} must be an object")
                for unknown in value.keys() - default.keys():
                    logger.warning("Ignoring unknown risk configuration key: %s.%s", key, unknown)
                value = {k: value.get(k, v) for k, v in default.items()}
                lo, hi = (1, 5) if key in ("category_consequence", "security_base") else (-3, 5)
                if any(type(v) is not int or not lo <= v <= hi for v in value.values()):
                    raise ValueError(f"invalid integer/range for {key}")
            elif key == "thresholds":
                if (
                    not isinstance(value, list)
                    or len(value) != 3
                    or any(type(v) is not int or not 2 <= v <= 10 for v in value)
                    or not value[0] < value[1] < value[2]
                ):
                    raise ValueError("thresholds must be three ascending integers in 2..10")
            elif type(value) is not int or not -3 <= value <= 5:
                raise ValueError(f"invalid integer/range for {key}")
            values[key] = value
        return cls(**values)

    @classmethod
    def from_json(cls, text: str) -> RiskConfig:
        try:
            return cls.from_dict(json.loads(text))
        except (ValueError, TypeError) as e:
            logging.getLogger(__name__).warning("Invalid risk configuration; using defaults: %s", e)
            return cls()

    @classmethod
    def load(cls, path: Path) -> RiskConfig:
        if not path.exists():
            return cls()
        return cls.from_json(path.read_text(encoding="utf-8"))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def category_for(ad: float) -> int:
    if ad >= 1000:
        return 1
    if ad >= 10:
        return 2
    if ad >= 1:
        return 3
    if ad >= 0.01:
        return 4
    return 5


def source_activity_tbq(src: Source, on: date | None = None) -> float:
    nuc = get_nuclide(src.nuclide)
    return decay_corrected(to_tbq(src.activity, src.unit), nuc, src.ref_date, on or date.today())


def source_ad(src: Source, on: date | None = None) -> float:
    return source_activity_tbq(src, on) / get_nuclide(src.nuclide).d_value_tbq


def _clamp(v: int) -> int:
    return max(1, min(5, v))


@dataclass
class FacilityRisk:
    aggregate_ad: float
    category: int | None  # None when the facility holds no active source
    consequence: int
    likelihood: int
    level: str

    @property
    def score(self) -> int:
        return self.consequence + self.likelihood

    @property
    def frequency(self) -> float:
        """Annual frequency for the Farmer chart."""
        return 10.0 ** (self.likelihood - 6)

    @property
    def severity(self) -> float:
        """Relative consequence magnitude for the Farmer chart."""
        return 10.0 ** (self.consequence - 1)


def level_for(score: int, cfg: RiskConfig) -> str:
    level = "low"
    for name, lower in zip(LEVELS[1:], cfg.thresholds, strict=False):
        if score >= lower:
            level = name
    return level


def assess(fac: Facility, cfg: RiskConfig | None = None, on: date | None = None) -> FacilityRisk:
    cfg = cfg or RiskConfig()
    # disused sources stay in: orphaned/disused material is a prime security concern;
    # lost / stolen ones are out (an open incident covers them, not the facility)
    active = held(fac.sources)
    ad = sum(source_ad(s, on) for s in active)
    category = category_for(ad) if active else None

    # TODO(methodology): Committee approval is needed before replacing the legacy
    # numerical result for an empty/hypothetical source list. Presentation excludes
    # actual empty facilities from ranking; approved scoring remains unchanged here.
    c = cfg.category_consequence[str(category or 5)]
    c += cfg.setting_modifier.get(fac.setting, 0)
    if any(s.form == "dispersible" for s in active):
        c += cfg.dispersible_modifier
    c = _clamp(c)

    lk = cfg.security_base.get(fac.security, 3)
    lk += cfg.threat_modifier.get(fac.threat, 0)
    if any(s.mobile for s in active):
        lk += cfg.mobile_modifier
    if fac.incidents:
        lk += cfg.incident_modifier
    lk = _clamp(lk)

    return FacilityRisk(ad, category, c, lk, level_for(c + lk, cfg))


@dataclass(frozen=True)
class Breakdown:
    """Every term of :func:`assess`, for the "Why this level?" explanation."""

    ad: float
    category: int | None
    category_points: int
    setting: str
    setting_points: int
    dispersible: bool
    dispersible_points: int
    consequence_sum: int
    consequence: int
    security: str
    security_points: int
    threat: str
    threat_points: int
    mobile: bool
    mobile_points: int
    incidents: bool
    incident_points: int
    likelihood_sum: int
    likelihood: int
    score: int
    level: str
    thresholds: tuple[int, int, int]


def explain(fac: Facility, cfg: RiskConfig | None = None, on: date | None = None) -> Breakdown:
    """The same calculation as :func:`assess`, term by term (kept equal by the tests)."""
    cfg = cfg or RiskConfig()
    active = held(fac.sources)
    ad = sum(source_ad(s, on) for s in active)
    category = category_for(ad) if active else None
    dispersible = any(s.form == "dispersible" for s in active)
    mobile = any(s.mobile for s in active)
    cat_pts = cfg.category_consequence[str(category or 5)]
    set_pts = cfg.setting_modifier.get(fac.setting, 0)
    disp_pts = cfg.dispersible_modifier if dispersible else 0
    c_sum = cat_pts + set_pts + disp_pts
    sec_pts = cfg.security_base.get(fac.security, 3)
    thr_pts = cfg.threat_modifier.get(fac.threat, 0)
    mob_pts = cfg.mobile_modifier if mobile else 0
    inc_pts = cfg.incident_modifier if fac.incidents else 0
    l_sum = sec_pts + thr_pts + mob_pts + inc_pts
    c, lk = _clamp(c_sum), _clamp(l_sum)
    t = cfg.thresholds
    return Breakdown(
        ad,
        category,
        cat_pts,
        fac.setting,
        set_pts,
        dispersible,
        disp_pts,
        c_sum,
        c,
        fac.security,
        sec_pts,
        fac.threat,
        thr_pts,
        mobile,
        mob_pts,
        fac.incidents,
        inc_pts,
        l_sum,
        lk,
        c + lk,
        level_for(c + lk, cfg),
        (t[0], t[1], t[2]),
    )


# ---------------------------------------------------------------------- what-if
def what_if(
    fac: Facility,
    cfg: RiskConfig | None = None,
    on: date | None = None,
    *,
    security: str | None = None,
    threat: str | None = None,
    setting: str | None = None,
    incidents: bool | None = None,
    remove: tuple[int, ...] = (),
) -> FacilityRisk:
    """Risk of ``fac`` after hypothetical changes; ``remove`` lists indexes of sources taken away
    (for example disused sources sent to central storage).  ``fac`` itself is not modified."""
    from dataclasses import replace

    changed = replace(
        fac,
        security=fac.security if security is None else security,
        threat=fac.threat if threat is None else threat,
        setting=fac.setting if setting is None else setting,
        incidents=fac.incidents if incidents is None else incidents,
        sources=[s for i, s in enumerate(fac.sources) if i not in set(remove)],
    )
    return assess(changed, cfg, on)


@dataclass
class Improvement:
    facility: Facility
    now: FacilityRisk
    secured: FacilityRisk  # security measures made adequate
    disused_removed: FacilityRisk  # disused sources taken away
    both: FacilityRisk

    @property
    def best_gain(self) -> int:
        return self.now.score - self.both.score


def improvements(
    items: Iterable[tuple[Facility, FacilityRisk]],
    cfg: RiskConfig | None = None,
    on: date | None = None,
) -> list[Improvement]:
    """Gain of the two standard measures for every facility, largest gain (then highest risk) first."""
    out = []
    for fac, now in items:
        disused = tuple(i for i, s in enumerate(fac.sources) if s.status == "disused")
        out.append(
            Improvement(
                fac,
                now,
                what_if(fac, cfg, on, security="adequate"),
                what_if(fac, cfg, on, remove=disused),
                what_if(fac, cfg, on, security="adequate", remove=disused),
            )
        )
    return sorted(out, key=lambda m: (-m.best_gain, -m.now.score))
