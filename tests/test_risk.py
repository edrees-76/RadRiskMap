from datetime import date, timedelta

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.nuclides import get_nuclide, decay_corrected, to_tbq
from radriskmap.core.risk import RiskConfig, assess, category_for, level_for, source_ad
from radriskmap.db import Database
from radriskmap import export

TODAY = date(2026, 1, 1)


@pytest.mark.parametrize("ad,cat", [(5000, 1), (1000, 1), (999, 2), (10, 2), (9.9, 3), (1, 3),
                                    (0.5, 4), (0.01, 4), (0.009, 5)])
def test_category_thresholds(ad, cat):
    assert category_for(ad) == cat


def test_decay_one_half_life():
    co = get_nuclide("Co-60")
    later = TODAY + timedelta(days=round(co.half_life_days))
    assert decay_corrected(100.0, co, TODAY, later) == pytest.approx(50.0, rel=1e-3)


def test_units():
    assert to_tbq(1, "Ci") == pytest.approx(0.037)
    assert to_tbq(500, "GBq") == pytest.approx(0.5)


def test_teletherapy_co60_is_category_1():
    s = Source("Co-60", 200, "TBq", TODAY)
    assert source_ad(s, TODAY) == pytest.approx(200 / 0.03)
    f = Facility("Hospital", 32.9, 13.2, setting="urban", security="partial", sources=[s])
    r = assess(f, on=TODAY)
    assert r.category == 1
    assert r.consequence == 5          # 5 + urban 1, clamped
    assert r.likelihood == 3
    assert r.level == "high"           # 8


def test_aggregate_ad_raises_category():
    # each Ir-192 source alone: 0.5 / 0.08 = 6.25 -> cat 3; two together 12.5 -> cat 2
    srcs = [Source("Ir-192", 0.5, "TBq", TODAY) for _ in range(2)]
    r = assess(Facility("Store", 30, 20, sources=srcs), on=TODAY)
    assert r.category == 2


def test_mobile_threat_incidents_raise_likelihood():
    s = Source("Ir-192", 3, "TBq", TODAY, mobile=True)
    f = Facility("Radiography", 30.4, 19.6, setting="remote", security="inadequate",
                 threat="high", incidents=True, sources=[s])
    r = assess(f, on=TODAY)
    assert r.likelihood == 5
    assert r.consequence == 3          # cat 2 -> 4, remote -1
    assert r.level == "high"


def test_no_sources():
    r = assess(Facility("Empty", 30, 20, setting="remote", security="adequate"), on=TODAY)
    assert r.category is None and r.level == "low"


def test_custom_thresholds():
    cfg = RiskConfig(thresholds=[3, 4, 5])
    assert level_for(5, cfg) == "very_high"
    assert level_for(2, cfg) == "low"


def test_config_roundtrip(tmp_path):
    cfg = RiskConfig(mobile_modifier=2)
    p = tmp_path / "risk_config.json"
    cfg.save(p)
    assert RiskConfig.load(p).mobile_modifier == 2


def test_config_merges_missing_keys_and_logs_unknown(caplog):
    cfg = RiskConfig.from_dict({"future": 1, "security_base": {"adequate": 2, "future": 9}})
    assert cfg.security_base == {"adequate": 2, "partial": 3, "inadequate": 4}
    assert cfg.thresholds == [5, 7, 9]
    assert "future" in caplog.text


@pytest.mark.parametrize("data", [{"thresholds": [7, 5, 9]}, {"thresholds": [5, 7]},
                                    {"thresholds": [1, 7, 9]}, {"mobile_modifier": True},
                                    {"mobile_modifier": 1.5}, {"incident_modifier": "1"},
                                    {"security_base": {"partial": 9}}, {"setting_modifier": []},
                                    {"category_consequence": {"1": 0}}])
def test_config_invalid_values_rejected_and_load_falls_back(data, tmp_path, caplog):
    import json
    with pytest.raises(ValueError):
        RiskConfig.from_dict(data)
    p = tmp_path / "risk_config.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    assert RiskConfig.load(p) == RiskConfig()
    assert "using defaults" in caplog.text


@pytest.mark.parametrize("text", ["{", "[]", "null", "true"])
def test_config_malformed_json_safe(text):
    assert RiskConfig.from_json(text) == RiskConfig()


def test_encrypted_setting_loader_uses_tolerant_config_loader():
    from radriskmap.gui.settings_dialog import load_config
    from types import SimpleNamespace
    db = SimpleNamespace(get_setting=lambda key: '{"mobile_modifier": 2, "unknown": 1}')
    assert load_config(db).mobile_modifier == 2


def test_db_roundtrip_and_export(tmp_path):
    db = Database(tmp_path / "t.db")
    f = Facility("مستشفى تجريبي", 32.9, 13.2, city="طرابلس",
                 sources=[Source("Cs-137", 50, "TBq", TODAY, form="dispersible", mobile=True)])
    db.save(f)
    f.name = "renamed"
    f.sources.append(Source("Am-241/Be", 0.7, "TBq", TODAY))
    db.save(f)
    [g] = db.facilities()
    assert g.name == "renamed" and len(g.sources) == 2
    assert g.sources[0].form == "dispersible" and g.sources[0].mobile is True
    items = [(g, assess(g, on=TODAY))]
    export.to_csv(items, tmp_path / "o.csv")
    export.to_geojson(items, tmp_path / "o.geojson")
    export.to_kml(items, tmp_path / "o.kml")
    assert "renamed" in (tmp_path / "o.kml").read_text(encoding="utf-8")
    db.delete(g.id)
    assert db.facilities() == []
    db.close()


def test_what_if_and_improvements():
    from radriskmap.core.risk import improvements, what_if
    store = Facility("Store", 32.7, 12.7, setting="suburban", security="inadequate", threat="medium",
                     sources=[Source("Co-60", 15, "TBq", TODAY, status="disused"),
                              Source("Cs-137", 0.05, "TBq", TODAY)])
    now = assess(store, on=TODAY)
    secured = what_if(store, on=TODAY, security="adequate")
    assert secured.likelihood < now.likelihood and secured.consequence == now.consequence
    emptied = what_if(store, on=TODAY, remove=(0,))
    assert emptied.category > now.category and emptied.consequence < now.consequence
    assert store.security == "inadequate" and len(store.sources) == 2      # original untouched
    good = Facility("Good", 30, 20, setting="remote", security="adequate",
                    sources=[Source("Cs-137", 0.05, "TBq", TODAY)])
    ranked = improvements([(store, now), (good, assess(good, on=TODAY))], on=TODAY)
    assert ranked[0].facility is store and ranked[0].best_gain > 0 and ranked[1].best_gain == 0
