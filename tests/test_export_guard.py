import csv
import json
import xml.etree.ElementTree as ET
from datetime import date

import pytest

from radriskmap import export
from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import assess


@pytest.mark.parametrize("kind", ["csv", "geojson", "kml"])
@pytest.mark.parametrize("decimals,expected", [(2, (32.88, 13.18)), (None, (32.876543, 13.179876))])
def test_all_coordinate_representations_and_statistics_use_selected_precision(tmp_path, monkeypatch, kind, decimals, expected):
    fac = Facility("Fictional export", 32.876543, 13.179876,
                   sources=[Source("Co-60", 1, ref_date=date(2020, 1, 1))])
    calls = []
    def population(lat, lon, radius):
        calls.append((lat, lon))
        return 0
    def sites(lat, lon):
        calls.append((lat, lon))
        return {}
    monkeypatch.setattr(export, "population_within", population)
    monkeypatch.setattr(export, "_sites", sites)
    path = tmp_path / f"export.{kind}"
    getattr(export, f"to_{kind}")([(fac, assess(fac))], path, coordinate_decimals=decimals)
    if kind == "csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            row = next(csv.DictReader(stream))
        assert (float(row["lat"]), float(row["lon"])) == expected
    elif kind == "geojson":
        feature = json.loads(path.read_text(encoding="utf-8"))["features"][0]
        assert feature["geometry"]["coordinates"] == list(reversed(expected))
        assert (feature["properties"]["lat"], feature["properties"]["lon"]) == expected
    else:
        point = ET.fromstring(path.read_text(encoding="utf-8")).find(".//{*}coordinates").text
        lon, lat, _ = map(float, point.split(","))
        assert (lat, lon) == expected
    if kind != "kml":
        assert calls and set(calls) == {expected}
    assert (fac.lat, fac.lon) == (32.876543, 13.179876)
    if decimals == 2:
        assert "32.876543" not in path.read_text(encoding="utf-8-sig")
        assert "13.179876" not in path.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("precision", [-1, 7, True, "2"])
def test_invalid_precision_rejected_before_touching_output(tmp_path, precision):
    path = tmp_path / "keep.csv"
    path.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError):
        export.to_csv([], path, coordinate_decimals=precision)
    assert path.read_text(encoding="utf-8") == "keep"
