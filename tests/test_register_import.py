from datetime import date

import pytest
from openpyxl import Workbook

from radriskmap import geo
from radriskmap import register_import as ri
from radriskmap.geo.population import PopulationGrid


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
    assert (6, "city:Nowhere") in res.errors  # the message can say which name it did not know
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


def test_without_the_city_box_a_missing_position_is_only_that(tmp_path):
    t = ri.read_table(_rais_like_csv(tmp_path))
    res = ri.convert(t, ri.guess_mapping(t.headers), use_city=False)
    assert not res.facilities and {e for _, e in res.errors} == {"coords", "nuclide"}


# ---------------------------------------------------------------- names of cities
def centre(en):
    [p] = [p for p in geo.places() if p.en == en]
    return p.lat, p.lon


@pytest.mark.parametrize("written, city", [
    ("طرابلس", "Tripoli"), ("Benghazi city", "Benghazi"),
    # the spellings of registers, maps and road signs
    ("Sebha", "Sabha"), ("Khoms", "Al Khums"), ("AL-KHOMS", "Al Khums"), ("Misurata", "Misrata"),
    ("Misratah", "Misrata"), ("Surt", "Sirte"), ("Sirt", "Sirte"), ("Tubruq", "Tobruk"), ("Darnah", "Derna"),
    ("El Beida", "Al Bayda"), ("Az-Zawiyah", "Zawiya"), ("Zawia", "Zawiya"), ("Houn", "Hun"),
    ("Gharian", "Gharyan"), ("Ghadamès", "Ghadames"), ("Awbari", "Ubari"), ("Murzuk", "Murzuq"),
    ("Sabrata", "Sabratha"), ("Ajdabiyah", "Ajdabiya"), ("Marsa Brega", "Brega"), ("Al Kufrah", "Kufra"),
    ("Bani Walid", "Bani Waleed"), ("Beni Walid", "Bani Waleed"), ("Al Qubbah", "Alqubba"),
    ("Qasr bin Ghashir", "Qasr Bin Ghasheer"), ("Tajura", "Tajoura"), ("Janzur", "Janzour"),
    ("Shahat", "Shahhat"), ("Awjila", "Aujala"), ("Es Sider", "Khaleej Assidra"),
    ("البيضا", "Al Bayda"), ("تاجورا", "Tajoura"), ("أبو سليم", "Abusliem"), ("القربولي", "Garabolli"),
    ("قصر خيار", "Qasr Akhyar"), ("بئر الأشهب", "Bir Alashhab"), ("السدرة", "Khaleej Assidra"),
    # towns the list did not have
    ("المرج", "Al Marj"), ("El Marj", "Al Marj"), ("زوارة", "Zuwara"), ("Zwara", "Zuwara"),
    ("Az Zuwaytinah", "Zueitina"), ("براك الشاطئ", "Brak"), ("Waddan", "Waddan"), ("Mizdah", "Mizda"),
    # the name with other words
    ("مدينة سرت", "Sirte"), ("بلدية غات", "Ghat"), ("Sebha, Libya", "Sabha"), ("مدينة الجميل", "Aljmail"),
    ("Benghazi Medical Centre", "Benghazi"), ("مستشفى المرج", "Al Marj"), ("Tripoli - Janzour", "Tripoli"),
    ("Zawia Oil Refinery", "Zawiya"), ("Ras Lanuf oil terminal", "Ras Lanuf"), ("ميناء الزويتينة النفطي", "Zueitina"),
    ("شارع طرابلس، مصراتة", "Misrata"),
    # another town in the name of a street or a company
    ("شارع طرابلس مصراتة", "Misrata"), ("مصراتة شارع طرابلس", "Misrata"), ("Tripoli Street Misrata", "Misrata"),
    ("Airport Road, Tripoli", "Tripoli"), ("طريق المطار طرابلس", "Tripoli"), ("شركة سرت للنفط البريقة", "Brega"),
    ("Sirte Oil Company Brega", "Brega"), ("Gulf of Sidra", "Khaleej Assidra"), ("مرسى سوسة", "Susa"),
])
def test_a_city_is_found_by_its_usual_names(written, city):
    assert ri.locate_city(written) == centre(city)


@pytest.mark.parametrize("text", [
    "", "NA", "N/A", "n.a.", "A", "Al", "-", "?", "101", "Atlantis", "Unknown", "Libya", "ليبيا", "مدينة", "City",
    "بن", "وادي", "قصر", "سوق", "Qasr", "المنطقة الشرقية", "Eastern region", "الساحل الغربي", "حقل زلطن",
    "شركة التميمي", "سوسة، تونس",
    "النقاط الخمس", "حوض سرت", "Sirte Basin", "حوض مرزق", "خليج سرت", "Gulf of Sirte", "شارع طرابلس", "Tripoli St.",
])
def test_words_that_name_no_city_place_nothing(text):
    """NA ("not available") used to be found inside "Derna", the eastern region in a southern town, and the district
    of Zuwara (النقاط الخمس) in Al Khums, 200 km from it."""
    assert ri.locate_city(text) is None


@pytest.mark.parametrize("en, hospital", [("Arrhaibat", (31.8782, 11.8977)), ("Alharaba", (31.8753, 11.5907))])
def test_the_town_stands_where_its_hospital_is(en, hospital):
    """The source had them 12 km to the south, where almost nobody lives."""
    assert geo.haversine_m(*centre(en), *hospital) < 1500


def test_every_name_leads_to_its_own_place_and_people_live_there():
    grid, owner = PopulationGrid(), {}
    for p in geo.places():
        for name in (p.en, p.ar, *p.aka):
            assert owner.setdefault("".join(ri._words(name)), p.en) == p.en, name
            assert ri.locate_city(name) == (p.lat, p.lon), name
        assert grid.within(p.lat, p.lon, 10_000) > 500, p.en
