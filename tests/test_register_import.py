from datetime import date

from openpyxl import Workbook

from radriskmap import register_import as ri


def _rais_like_csv(tmp_path):
    p = tmp_path / "rais_export.csv"
    p.write_text(
        "Sealed Sources Register\n"
        "Licensee,City,Radionuclide,Activity (GBq),Activity Date,Source Serial Number,Source Status,Physical Form\n"
        "Oil Services Co,Brega,Am-241/Be,740,15/03/2012,AB-1001,In Use,Sealed\n"
        "Oil Services Co,Brega,Cs137,74,15/03/2012,CS-77,In Storage,Sealed source\n"
        "City Hospital,Tripoli,Cobalt 60,222000,01/03/2021,TH-9,In Use,Sealed\n"
        "Unknown Place,Nowhere,Ir-192,3000,01/07/2026,IR-5,In Use,Sealed\n"
        "Bad Row,Tripoli,Unobtainium-1,5,01/01/2020,X,In Use,Sealed\n", encoding="utf-8")
    return p


def test_guess_mapping_rais_headers(tmp_path):
    t = ri.read_table(_rais_like_csv(tmp_path))
    assert t.header_row == 2 and len(t.rows) == 5
    m = ri.guess_mapping(t.headers)
    col = {f: (t.headers[i] if i is not None else None) for f, i in m.columns.items()}
    assert col["name"] == "Licensee" and col["city"] == "City" and col["nuclide"] == "Radionuclide"
    assert col["activity"] == "Activity (GBq)" and col["ref_date"] == "Activity Date"
    assert col["serial"] == "Source Serial Number" and col["status"] == "Source Status"
    assert col["form"] == "Physical Form" and col["lat"] is None
    assert m.unit_from_header == "GBq"


def test_convert_with_city_locations(tmp_path):
    t = ri.read_table(_rais_like_csv(tmp_path))
    res = ri.convert(t, ri.guess_mapping(t.headers))
    names = sorted(f.name for f in res.facilities)
    assert names == ["City Hospital", "Oil Services Co"]
    oil = next(f for f in res.facilities if f.name == "Oil Services Co")
    assert [s.nuclide for s in oil.sources] == ["Am-241/Be", "Cs-137"]
    assert oil.sources[0].unit == "GBq" and oil.sources[0].activity == 740
    assert oil.sources[0].ref_date == date(2012, 3, 15) and oil.sources[1].status == "stored"
    assert 30 < oil.lat < 31 and "Approximate" in oil.notes
    assert res.approximate == 2
    bad_rows = {r for r, _ in res.errors}
    assert bad_rows == {6, 7}            # unknown city (no coordinates), unknown nuclide
    assert [r for r, _ in res.assumptions] == [3, 4, 5]
    assert res.assumptions[0][1]["unit"] == "GBq"
    assert "lat" in res.assumptions[0][1]
    assert len(res.review_lines()) == 3


def test_arabic_xlsx_with_coordinates(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["الجهة المرخص لها", "النظير", "النشاط", "الوحدة", "خط العرض", "خط الطول", "الحالة"])
    ws.append(["مستشفى", "سيزيوم 137", 1500, "Ci", 32.1, 20.08, "مخزّن"])
    p = tmp_path / "ar.xlsx"
    wb.save(p)
    t = ri.read_table(p)
    m = ri.guess_mapping(t.headers)
    res = ri.convert(t, m)
    [f] = res.facilities
    assert f.sources[0].nuclide == "Cs-137" and f.sources[0].unit == "Ci" and f.sources[0].status == "stored"
    assert f.lat == 32.1 and res.approximate == 0 and not res.errors


def test_locate_city():
    assert ri.locate_city("طرابلس") == ri.locate_city("Tripoli")
    assert ri.locate_city("Benghazi city") is not None
    assert ri.locate_city("Atlantis") is None
