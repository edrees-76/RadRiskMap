"""Regressions for the December 2026 review findings (fictional data only)."""
import os
import zipfile
from datetime import date

import numpy as np
import pytest

from radriskmap import backup, excel_io, export, lock, secure
from radriskmap.core.model import Facility, Source, is_ranked
from radriskmap.core.plan import PlanConfig, plan_item
from radriskmap.core.risk import assess
from radriskmap.geo import overlay
from radriskmap.gui.i18n import tr


def _rec(**kw):
    base = {"name": "Fictional Co (test)", "lat": 32.35, "lon": 15.1, "nuclide": "Ir-192", "activity": 3.2}
    base.update(kw)
    return base


# ---------------------------------------------------------------- import numbers
@pytest.mark.parametrize("text", ["1,500", "1,250,000", " 12,345 ", "1,500.5", "١,٥٠٠", "١،٥٠٠", "١٬٥٠٠"])
def test_thousands_comma_activity_is_refused_not_guessed(text):
    res = excel_io.build_facilities([(2, _rec(activity=text))])
    assert res.facilities == []
    assert res.errors == [(2, f"activity_ambiguous:{text.strip()}")]
    assert text.strip() in tr("xlsx_err_activity_ambiguous", detail=text.strip())


@pytest.mark.parametrize("text, value", [("2,5", 2.5), ("1500", 1500.0), ("1.5", 1.5), ("0,250", 0.25)])
def test_unambiguous_activity_still_reads(text, value):
    res = excel_io.build_facilities([(2, _rec(activity=text))])
    assert res.errors == []
    assert res.facilities[0].sources[0].activity == value


def test_decimal_comma_coordinates_still_read():
    res = excel_io.build_facilities([(2, _rec(lat="32,350", lon="15,100"))])
    assert res.errors == []
    assert (res.facilities[0].lat, res.facilities[0].lon) == (32.35, 15.1)


@pytest.mark.parametrize("flag", [True, False])
def test_boolean_cell_is_not_a_number(flag):
    assert excel_io._number(flag) is None
    res = excel_io.build_facilities([(2, _rec(activity=flag))])
    assert res.errors == [(2, "activity")]


# ---------------------------------------------------------------- open files
def test_workbook_is_closed_after_reading(tmp_path, monkeypatch):
    p = tmp_path / "reg.xlsx"
    excel_io.write_workbook(p, [], "en", template=True)
    closed = []
    real = excel_io.load_workbook

    def spy(*a, **kw):
        wb = real(*a, **kw)
        orig = wb.close
        wb.close = lambda: (closed.append(True), orig())[1]
        return wb

    monkeypatch.setattr(excel_io, "load_workbook", spy)
    excel_io.read_workbook(p)
    assert closed == [True]
    os.replace(p, tmp_path / "moved.xlsx")  # a still-open workbook blocks this on Windows


# ---------------------------------------------------------------- lost / stolen only
def _stolen_only():
    return Facility("Fictional stolen-only (test)", 32.1, 20.1, security="inadequate", incidents=True, id=7,
                    sources=[Source("Cs-137", 10.0, "TBq", date(2025, 1, 1), status="stolen")])


def test_facility_with_only_missing_sources_is_not_ranked():
    fac = _stolen_only()
    assert not is_ranked(fac)
    assert export.ranked([(fac, assess(fac))]) == []
    fac.sources.append(Source("Co-60", 1.0, "TBq", date(2025, 1, 1)))
    assert is_ranked(fac)
    assert len(export.ranked([(fac, assess(fac))])) == 1


@pytest.mark.parametrize("kind", ["csv", "geojson", "kml"])
def test_ranked_exports_omit_stolen_only_facility(kind, tmp_path, monkeypatch):
    monkeypatch.setattr(export, "_sites", lambda *a: {})
    monkeypatch.setattr(export, "population_within", lambda *a: 0)
    fac = _stolen_only()
    path = tmp_path / f"r.{kind}"
    getattr(export, f"to_{kind}")([(fac, assess(fac))], path)
    assert fac.name not in path.read_text(encoding="utf-8-sig")


# ---------------------------------------------------------------- Excel export of empty facilities
def test_facility_without_sources_survives_export_and_import(tmp_path):
    empty = Facility("Fictional empty (test)", 32.9, 13.2, type="medical", city="C", security="adequate")
    full = Facility("Fictional full (test)", 32.1, 20.1,
                    sources=[Source("Co-60", 5.0, "TBq", date(2025, 1, 1), serial="S-1")])
    for lang in ("en", "ar"):
        p = tmp_path / f"reg_{lang}.xlsx"
        excel_io.write_workbook(p, [empty, full], lang)
        res = excel_io.read_workbook(p)
        assert res.errors == []
        got = {f.name: f for f in res.facilities}
        assert set(got) == {empty.name, full.name}
        assert got[empty.name].sources == []
        assert (got[empty.name].type, got[empty.name].security) == ("medical", "adequate")
        assert len(got[full.name].sources) == 1


def test_row_with_some_source_fields_still_needs_the_rest():
    res = excel_io.build_facilities([(2, _rec(nuclide=None, activity=None, serial="S-9"))])
    assert {e for _, e in res.errors} == {"activity", "nuclide"}


# ---------------------------------------------------------------- inspection plan reasons
def test_plan_keeps_every_reason_with_the_same_cap():
    fac = Facility("Fictional multi (test)", 32.1, 20.1, setting="remote", security="partial", threat="low",
                   sources=[Source("Cs-137", 0.005, "TBq", date(2025, 1, 1), status="disused"),
                            Source("Cs-137", 0.005, "TBq", date(2025, 1, 1), mobile=True)])
    risk = assess(fac, on=date(2026, 1, 1))
    item = plan_item(fac, risk, date(2025, 6, 1), PlanConfig(), date(2026, 1, 1))
    assert PlanConfig().months[risk.level] > 12
    assert item.months == 12
    assert set(item.reasons) == {"partial", "disused", "mobile"}


def test_plan_reason_that_does_not_shorten_is_still_dropped():
    fac = Facility("Fictional vh (test)", 32.1, 20.1, security="partial",
                   sources=[Source("Co-60", 5000, "TBq", date(2025, 1, 1))])
    risk = assess(fac, on=date(2026, 1, 1))
    item = plan_item(fac, risk, date(2025, 6, 1), PlanConfig(), date(2026, 1, 1))
    assert item.months == min(PlanConfig().months[risk.level], PlanConfig().max_months["partial"])
    if PlanConfig().months[risk.level] <= PlanConfig().max_months["partial"]:
        assert "partial" not in item.reasons


# ---------------------------------------------------------------- overlays
RING_KML = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>Ring</name><Polygon>
<outerBoundaryIs><LinearRing><coordinates>0,0,0 10,0,0 10,10,0 0,10,0 0,0,0</coordinates></LinearRing></outerBoundaryIs>
<innerBoundaryIs><LinearRing><coordinates>2,2,0 8,2,0 8,8,0 2,8,0 2,2,0</coordinates></LinearRing></innerBoundaryIs>
</Polygon></Placemark></Document></kml>"""


def _inside(shape, lon, lat):
    return bool(overlay.points_in_rings(np.array([lon]), np.array([lat]), shape.parts)[0])


def test_kml_polygon_hole_is_outside():
    shape = overlay.read_kml_bytes(RING_KML, "ring").shapes[0]
    assert len(shape.parts) == 2
    assert not _inside(shape, 5.0, 5.0)
    assert _inside(shape, 1.0, 1.0)


def test_geojson_polygon_and_multipolygon_holes_are_outside():
    outer = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    hole = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]
    for geom in ({"type": "Polygon", "coordinates": [outer, hole]},
                 {"type": "MultiPolygon", "coordinates": [[outer, hole]]}):
        shape = overlay.read_geojson({"type": "Feature", "geometry": geom, "properties": {}}, "g").shapes[0]
        assert not _inside(shape, 5.0, 5.0)
        assert _inside(shape, 1.0, 1.0)


@pytest.mark.parametrize("geom", [
    {"type": "Polygon", "coordinates": []},
    {"type": "Polygon", "coordinates": [[]]},
    {"type": "MultiPolygon", "coordinates": [[]]},
    {"type": "LineString", "coordinates": []},
    {"type": "Point", "coordinates": []},
    {"type": "Polygon"},
])
def test_empty_geojson_geometry_is_skipped(geom):
    ov = overlay.read_geojson({"type": "Feature", "geometry": geom, "properties": {}}, "e")
    assert ov.shapes == []


def test_oversized_kml_inside_kmz_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(overlay, "MAX_KML_BYTES", 1000)
    p = tmp_path / "big.kmz"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", RING_KML + b" " * 5000)  # compresses to almost nothing
    with pytest.raises(ValueError, match="too large"):
        overlay.read_file(p)
    small = tmp_path / "ok.kmz"
    with zipfile.ZipFile(small, "w") as z:
        z.writestr("doc.kml", RING_KML)
    assert overlay.read_file(small).shapes


def test_oversized_kml_file_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(overlay, "MAX_KML_BYTES", 1000)
    p = tmp_path / "big.kml"
    p.write_bytes(RING_KML + b" " * 5000)
    with pytest.raises(ValueError, match="too large"):
        overlay.read_file(p)


# ---------------------------------------------------------------- Windows replace retry
def test_replace_waits_out_a_brief_sharing_violation(tmp_path, monkeypatch):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_text("new")
    real, calls = os.replace, []

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("sharing violation")
        real(a, b)

    monkeypatch.setattr(lock.os, "replace", flaky)
    monkeypatch.setattr(lock, "REPLACE_WAIT_S", 0)
    lock.replace_retrying(src, dst)
    assert dst.read_text() == "new" and len(calls) == 3


def test_replace_gives_up_after_the_last_try(tmp_path, monkeypatch):
    monkeypatch.setattr(lock.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError("busy")))
    monkeypatch.setattr(lock, "REPLACE_WAIT_S", 0)
    with pytest.raises(PermissionError):
        lock.replace_retrying(tmp_path / "a", tmp_path / "b")


def test_save_and_backup_use_the_retrying_replace():
    assert secure.replace_retrying is lock.replace_retrying
    assert backup.replace_retrying is lock.replace_retrying
