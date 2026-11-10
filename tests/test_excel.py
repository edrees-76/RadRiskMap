from datetime import date

import pytest

from openpyxl import Workbook, load_workbook

from radriskmap import excel_io
from radriskmap.core.model import Facility, Source


def _facs():
    return [
        Facility("مستشفى أ", 32.87, 13.17, type="medical", city="طرابلس", setting="urban",
                 security="adequate", threat="medium", incidents=True,
                 sources=[Source("Co-60", 200, "TBq", date(2021, 3, 1)),
                          Source("Cs-137", 50, "Ci", date(2019, 1, 1), form="dispersible", mobile=True,
                                 serial="X-1", status="stored")]),
        Facility("Radiography Co", 30.43, 19.6, type="industrial", setting="remote",
                 sources=[Source("Ir-192", 2.5, "TBq", date(2026, 7, 1), mobile=True)]),
    ]


def test_roundtrip_both_languages(tmp_path):
    for lang in ("ar", "en"):
        p = tmp_path / f"reg_{lang}.xlsx"
        excel_io.write_workbook(p, _facs(), lang)
        res = excel_io.read_workbook(p)
        assert res.errors == []
        assert [f.name for f in res.facilities] == ["مستشفى أ", "Radiography Co"]
        a = res.facilities[0]
        assert (a.type, a.setting, a.security, a.threat, a.incidents) == \
            ("medical", "urban", "adequate", "medium", True)
        s = a.sources[1]
        assert (s.nuclide, s.activity, s.unit, s.ref_date, s.form, s.mobile, s.serial, s.status) == \
            ("Cs-137", 50, "Ci", date(2019, 1, 1), "dispersible", True, "X-1", "stored")
        assert res.n_sources == 3


def test_template_has_dropdowns(tmp_path):
    p = tmp_path / "t.xlsx"
    excel_io.write_workbook(p, [], "ar", template=True)
    wb = load_workbook(p)
    assert len(wb.worksheets) == 2
    assert wb.worksheets[0].data_validations.dataValidation
    assert excel_io.read_workbook(p).facilities == []


def test_hand_filled_sheet_with_errors(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["اسم المنشأة", "خط العرض", "خط الطول", "النظير", "النشاط", "الوحدة", "الشكل", "متنقل",
               "تاريخ المرجع"])
    ws.append(["مصنع", "32°53'14\"", 13.19, "co-60", 5, "GBq", "قابل للانتشار", "نعم", "01/02/2020"])
    ws.append(["مصنع", 32.8872, 13.19, "Cs-137", 1, "TBq", None, None, None])   # same facility
    ws.append(["", 32.0, 13.0, "Co-60", 1, None, None, None, None])             # no name
    ws.append(["بعيد", 45.0, 13.0, "Co-60", 1, None, None, None, None])         # outside Libya
    ws.append(["خطأ", 32.0, 13.0, "Xx-999", 1, None, None, None, None])         # unknown nuclide
    ws.append(["خطأ2", 32.0, 13.0, "Co-60", 1, "kg", None, None, None])         # bad unit
    p = tmp_path / "h.xlsx"
    wb.save(p)
    res = excel_io.read_workbook(p)
    assert res.rows == 6
    [f] = res.facilities
    assert len(f.sources) == 2
    s = f.sources[0]
    assert (s.nuclide, s.unit, s.form, s.mobile, s.ref_date) == \
        ("Co-60", "GBq", "dispersible", True, date(2020, 2, 1))
    assert {r for r, _ in res.errors} == {4, 5, 6, 7}


def test_missing_columns(tmp_path):
    wb = Workbook()
    wb.active.append(["Facility name", "Activity"])
    p = tmp_path / "m.xlsx"
    wb.save(p)
    res = excel_io.read_workbook(p)
    assert res.errors and res.errors[0][1].startswith("missing_columns")


def test_defaults_are_traced_per_row_and_kept_in_notes(tmp_path):
    rec = dict(name="A", lat=32, lon=13, nuclide="Co-60", activity=1)
    res = excel_io.build_facilities([(2, rec), (3, {**rec, "ref_date": "2020-01-01"})])
    assert len(res.assumptions) == 2
    row, values = res.assumptions[0]
    assert row == 2 and values["ref_date"] == date.today().isoformat()
    assert values["security"] == "partial" and values["setting"] == "urban"
    assert "ref_date" not in res.assumptions[1][1]
    assert len(res.review_lines()) == 2
    notes = res.facilities[0].notes
    assert all(line in notes for line in res.review_lines())
    p = tmp_path / "roundtrip.xlsx"
    excel_io.write_workbook(p, res.facilities, "en")
    back = excel_io.read_workbook(p)
    assert not back.assumptions and back.facilities[0].notes == notes


@pytest.mark.parametrize("raw,code", [
    ("Cs-137", "Cs-137"), ("Cs137", "Cs-137"), ("137Cs", "Cs-137"), ("Cesium 137", "Cs-137"),
    ("caesium-137", "Cs-137"), ("Co 60", "Co-60"), ("Am-Be", "Am-241/Be"), ("AmBe 241", "Am-241/Be"),
    ("Am-241/Be", "Am-241/Be"), ("99mTc", "Tc-99m"), ("Ra226", "Ra-226"), ("tritium 3", "H-3"),
    ("سيزيوم 137", "Cs-137"), ("كوبالت-60", "Co-60"), ("Xx-1", None), ("", None)])
def test_nuclide_spellings(raw, code):
    assert excel_io.nuclide_code(raw) == code


def test_sealed_wordings_from_registers():
    from radriskmap.excel_io import _is_sealed
    for text in ("Sealed source", "Sealed radioactive source", "SEALED (cat. 3)", "sealed sources"):
        assert _is_sealed(text), text
    for text in ("Unsealed", "unsealed source", "Non-sealed", "non sealed", "not sealed", "liquid"):
        assert not _is_sealed(text), text
