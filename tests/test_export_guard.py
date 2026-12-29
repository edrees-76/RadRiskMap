import csv
import json
import xml.etree.ElementTree as ET
from datetime import date

import pytest
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap import export
from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import assess
from radriskmap.files import replacing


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


def _break(*args, **kwargs):
    raise OSError(28, "No space left on device")


@pytest.mark.parametrize("kind", ["csv", "geojson", "kml"])
def test_a_failed_export_leaves_the_old_file_as_it_was(tmp_path, monkeypatch, kind):
    path = tmp_path / f"map.{kind}"
    path.write_text("the old file", encoding="utf-8")
    real = {name: getattr(export.Path, name) for name in ("write_bytes", "write_text")}

    def full(name):
        def write(self, data, *args, **kwargs):
            real[name](self, data[:10], *args, **kwargs)
            _break()
        return write

    for name in real:
        monkeypatch.setattr(export.Path, name, full(name))
    with pytest.raises(OSError):
        getattr(export, f"to_{kind}")([], path)
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == "the old file"
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_a_complete_file_takes_the_place_of_the_old_one(tmp_path):
    path = tmp_path / "table.csv"
    path.write_text("the old file", encoding="utf-8")
    with replacing(path) as part:
        part.write_text("new", encoding="utf-8")
        assert path.read_text(encoding="utf-8") == "the old file"
    assert path.read_text(encoding="utf-8") == "new" and [p.name for p in tmp_path.iterdir()] == [path.name]


@pytest.mark.parametrize("name", ["HistoryDialog", "WhatIfDialog"])
def test_a_table_open_in_excel_is_explained_and_stays_as_it_was(window, qtbot, tmp_path, monkeypatch, name):  # noqa: F811
    from radriskmap.gui import history_dialogs, whatif_dialog

    fac = window.db.save(Facility("Fictional A", 32.5, 13.5, sources=[Source("Co-60", 1000)]))
    window.refresh()
    module = history_dialogs if name == "HistoryDialog" else whatif_dialog
    dlg = getattr(module, name)(window, fac.id)
    qtbot.addWidget(dlg)
    path, said = tmp_path / "table.csv", []
    monkeypatch.setattr(module.QFileDialog, "getSaveFileName", lambda *a: (str(path), ""))
    monkeypatch.setattr(module.QMessageBox, "critical", lambda *a: said.append(a[2]))
    dlg._export()
    first = path.read_text(encoding="utf-8-sig")
    assert "Fictional A" in first and not said
    monkeypatch.setattr("radriskmap.lock.REPLACE_WAIT_S", 0)
    with path.open("rb"):  # as Excel does
        dlg._export()
    assert len(said) == 1 and path.read_text(encoding="utf-8-sig") == first
    assert len(window.db.audit()) and sum(r["action"].endswith("_export") for r in window.db.audit()) == 1
