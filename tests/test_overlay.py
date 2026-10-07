import json
import math
import zipfile

import numpy as np
import pytest

from radriskmap.core.model import Facility
from radriskmap.geo.overlay import Overlay, area_stats, points_in_rings, read_file
from radriskmap.geo.population import population_within

LAT, LON = 32.8872, 13.1913


def circle(r_m, n=180, close=True):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        pts.append((LON + r_m * math.cos(a) / (111_320 * math.cos(math.radians(LAT))),
                    LAT + r_m * math.sin(a) / 111_320))
    if close:
        pts.append(pts[0])
    return pts


def kml(placemarks: str) -> str:
    return ('<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            '<Style id="red"><LineStyle><color>ff0000ff</color></LineStyle></Style>'
            f'{placemarks}</Document></kml>')


def line_pm(name, pts, style="#red"):
    c = " ".join(f"{x},{y},0" for x, y in pts)
    return f"<Placemark><name>{name}</name><styleUrl>{style}</styleUrl><LineString><coordinates>{c}</coordinates></LineString></Placemark>"


def poly_pm(name, pts):
    c = " ".join(f"{x},{y},0" for x, y in pts)
    return (f"<Placemark><name>{name}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>{c}"
            "</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>")


def test_hotspot_style_contours(tmp_path):
    p = tmp_path / "TEDE_contours.kml"
    p.write_text(kml(line_pm("0.01 Sv", circle(3000)) + line_pm("0.1 Sv", circle(1000))
                     + line_pm("path", circle(500)[:90]) + poly_pm("zone", circle(800))), encoding="utf-8")
    ov = read_file(p)
    assert ov.source == "hotspot"
    kinds = {s.name: s.kind for s in ov.shapes}
    assert kinds == {"0.01 Sv": "area", "0.1 Sv": "area", "path": "line", "zone": "area"}
    assert ov.shapes[0].color == "#ff0000"           # KML aabbggrr -> #rrggbb
    assert len([s for s in ov.shapes if s.name == "zone"]) == 1   # polygon ring not read twice


def test_population_inside_contour_matches_radius():
    pts = circle(2000, n=360)
    from radriskmap.geo.overlay import Shape
    stats = area_stats(Shape("c", "area", [pts]))
    assert stats.population == pytest.approx(population_within(LAT, LON, 2000), rel=0.03)
    assert sum(stats.sites.values()) > 0


def test_facilities_inside():
    from radriskmap.geo.overlay import Shape
    inside = Facility("in", LAT, LON)
    outside = Facility("out", LAT + 0.2, LON)
    stats = area_stats(Shape("c", "area", [circle(1500)]), [inside, outside])
    assert stats.facilities == ["in"]


def test_point_in_polygon_square():
    ring = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    lon = np.array([5, 15, -1, 9.9])
    lat = np.array([5, 5, 5, 0.1])
    assert points_in_rings(lon, lat, [ring]).tolist() == [True, False, False, True]


def test_geojson_kmz_and_json_roundtrip(tmp_path):
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "بلدية تجريبية"},
         "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in circle(5000)]]}}]}
    p = tmp_path / "b.geojson"
    p.write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    ov = read_file(p)
    assert ov.source == "geojson" and ov.shapes[0].kind == "area" and ov.shapes[0].color
    back = Overlay.from_json(ov.name, ov.source, ov.to_json())
    assert back.shapes[0].parts == ov.shapes[0].parts and back.shapes[0].name == "بلدية تجريبية"
    kmz = tmp_path / "c.kmz"
    with zipfile.ZipFile(kmz, "w") as z:
        z.writestr("doc.kml", kml(line_pm("1 rem", circle(700))))
    assert read_file(kmz).shapes[0].kind == "area"


def test_rejects_empty_and_unknown(tmp_path):
    p = tmp_path / "e.kml"
    p.write_text(kml(""), encoding="utf-8")
    with pytest.raises(ValueError):
        read_file(p)
    q = tmp_path / "x.shp"
    q.write_bytes(b"")
    with pytest.raises(ValueError):
        read_file(q)


def test_overlays_stored_in_database(tmp_path):
    from radriskmap.db import Database
    from radriskmap.geo.overlay import Shape
    db = Database(tmp_path / "o.db")
    ov = Overlay("سيناريو 1", "hotspot", [Shape("0.01 Sv", "area", [circle(1000)], "#ff0000")])
    db.save_overlay(ov, "test")
    ov.visible = False
    db.save_overlay(ov)
    [back] = db.overlays()
    assert back.name == "سيناريو 1" and not back.visible and back.shapes[0].kind == "area"
    db.delete_overlay(back.id, back.name)
    assert db.overlays() == []
    assert [r["action"] for r in db.audit()][:2] == ["overlay_delete", "overlay_import"]
