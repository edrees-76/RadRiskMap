"""The files for the import page of RAIS+: numbers, identifiers instead of names, dates, and safe texts."""
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from radriskmap.core.model import Facility, Source
from radriskmap.db import RaisRecord
from radriskmap.rais import writer
from radriskmap.rais.lists import built_in

DAY = date(2024, 5, 6)
TODAY = date(2026, 12, 28)
IDS = built_in()


def fac(name="A", *sources, **kw):
    return Facility(name, 32.88, 13.19, **{"city": "Tripoli", **kw}, sources=list(sources))


def rows_of(path, sheet="Records"):
    head, *rows = load_workbook(path)[sheet].iter_rows(values_only=True)
    return [dict(zip(head, r, strict=True)) for r in rows]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "file.xlsx"


def test_numbers_continue_their_own_series_and_change_nothing_else():
    register = [fac("A", Source("Co-60", 1, id=1), Source("Co-60", 2, id=2, rais_no="SS/0009"), id=1),
                fac("B", Source("Co-60", 3, id=3, rais_no="rrm-ss/0007"), id=2, rais_no="RRM-FAC/0004"),
                fac("C", Source("Co-60", 4, id=4), id=3), fac("D", id=4)]
    out = writer.number(register, {1, 2, 3}, {1, 2, 3})
    assert [(f.name, f.rais_no, [s.rais_no for s in f.sources]) for f in out] == [
        ("A", "RRM-FAC/0005", ["RRM-SS/0008", "SS/0009"]), ("C", "RRM-FAC/0006", [""])]
    assert register[0].rais_no == "" and register[0].sources[0].rais_no == ""
    assert writer.number(out, {1, 3}, {1}) == []  # a number is given once


def test_the_facilities_file(path):
    seen = {("District", "طرابلس"): RaisRecord("District", "طرابلس", "id-tripoli"),
            ("Practice", "Well Logging"): RaisRecord("Practice", "Well Logging", "changed-there")}
    register = [fac("Hospital", rais_no="RRM-FAC/0001", type="medical", operator="Dr A"),
                fac("Wells", rais_no="RRM-FAC/0002", type="oil_gas", city="Brega")]
    writer.write_facilities(path, register, writer.ids_of(seen))
    assert load_workbook(path).sheetnames == ["Records"]
    assert rows_of(path) == [
        {"RAN": "RRM-FAC/0001", "Name": "Hospital", "FacilityStatus": IDS["FacilityStatus"]["In Operation"],
         "Address": "Tripoli", "District": "id-tripoli", "LegalPerson": "Dr A", "Practices": None},
        {"RAN": "RRM-FAC/0002", "Name": "Wells", "FacilityStatus": IDS["FacilityStatus"]["In Operation"],
         "Address": "Brega", "District": None, "LegalPerson": None, "Practices": "changed-there"}]
    # what no facility has gets no column: RAIS+ would ask which field it is
    writer.write_facilities(path, [fac("Lab", rais_no="RRM-FAC/0003", city="")], writer.ids_of({}))
    assert list(rows_of(path)[0]) == ["RAN", "Name", "FacilityStatus"]


def test_the_sources_file(path):
    seen = {("facility", "FAC/0001"): RaisRecord("facility", "FAC/0001", "id-home")}
    home = fac("Hospital", rais_no="fac/0001")
    items = [Source("Co-60", 222, "TBq", DAY, serial=" CO-7 ", rais_no="RRM-SS/0001"),
             Source("Am-241/Be", 3.7e-8, "TBq", DAY, rais_no="RRM-SS/0002", status="disused"),
             Source("Cs-137", 5, "\u00b5Ci", DAY, rais_no="RRM-SS/0003", status="stolen")]
    since = {("co-7", "Co-60"): "2025-02-03T10:11:12", ("rrm-ss/0002", "Am-241/Be"): "2025-04-05T10:11:12"}
    writer.write_sources(path, [(home, s) for s in items], seen, since, TODAY)
    unit = IDS["ActivityUnit"]
    micro = next(v for k, v in unit.items() if k.endswith("Ci") and k not in ("Ci", "mCi", "kCi"))
    assert rows_of(path) == [
        {"SourceId": 1, "RAN": "RRM-SS/0001", "Nuclide": IDS["Nuclide"]["Co-60"], "Activity": f"222E0, {unit['TBq']}",
         "ActivityDate": datetime(2024, 5, 6), "SerialNumber": "CO-7"},
        {"SourceId": 2, "RAN": "RRM-SS/0002", "Nuclide": IDS["Nuclide"]["Am-241"], "Activity": f"37E0, {unit['kBq']}",
         "ActivityDate": datetime(2024, 5, 6), "SerialNumber": None},
        {"SourceId": 3, "RAN": "RRM-SS/0003", "Nuclide": IDS["Nuclide"]["Cs-137"], "Activity": f"5E0, {micro}",
         "ActivityDate": datetime(2024, 5, 6), "SerialNumber": None}]
    status = IDS["SourceStatus"]
    assert rows_of(path, "HistoryRecords") == [
        {"ParentSourceId": 1, "Facility": "id-home", "SourceStatus": status["In Use"],
         "StatusDate": datetime(2025, 2, 3), "Comments": None, "SealedSourceId": None},
        {"ParentSourceId": 2, "Facility": "id-home", "SourceStatus": status["In Storage"],
         "StatusDate": datetime(2025, 4, 5), "Comments": "Disused - Am-241/Be (RadRiskMap)",
         "SealedSourceId": None},
        {"ParentSourceId": 3, "Facility": "id-home", "SourceStatus": status["Lost / Theft"],
         "StatusDate": datetime(2026, 12, 28), "Comments": "Reported stolen (RadRiskMap)",
         "SealedSourceId": None}]
    writer.write_sources(path, [(home, items[1])], seen, since, TODAY)
    assert "SerialNumber" not in rows_of(path)[0]


def test_a_date_reads_the_same_as_a_date_and_as_a_text(path):
    seen = {("facility", "FAC/0001"): RaisRecord("facility", "FAC/0001", "id-home")}
    writer.write_sources(path, [(fac(rais_no="FAC/0001"), Source("Co-60", 1, "TBq", DAY, rais_no="X"))], seen, {}, TODAY)
    book = load_workbook(path)
    for sheet, column in (("Records", "ActivityDate"), ("HistoryRecords", "StatusDate")):
        [cell] = [c for c in book[sheet][2] if book[sheet].cell(1, c.column).value == column]
        assert cell.is_date and cell.number_format == "mm/dd/yyyy hh:mm:ss"  # as RAIS+ writes it for itself


@pytest.mark.parametrize("value, unit, number, smaller", [
    (3.7, "GBq", "37E2", "MBq"), (0.5, "GBq", "5E2", "MBq"), (1e-7, "TBq", "1E2", "kBq"), (123456789.0, "MBq", "123456789E0", "MBq"),
    (3.0, "kCi", "3E0", "kCi"), (0.1 + 0.2, "TBq", "3E2", "GBq"), (2.25, "Ci", "225E1", "mCi"), (0.0125, "\u00b5Ci", "462E0", "Bq"),
    (1 / 3, "Ci", "12333333333E0", "Bq"), (0.2, "Bq", "1E0", "Bq"), (185.0, "TBq", "185E0", "TBq")])
def test_an_activity_has_an_exponent_and_no_sign(value, unit, number, smaller):
    """RAIS+ refuses "3700", and a decimal point or a minus is not the same sign in all its languages."""
    text = writer.activity_text(Source("Co-60", value, unit, DAY), writer.ids_of({}))
    assert text == f"{number}, {IDS['ActivityUnit'][smaller]}"


@pytest.mark.parametrize("name", ["=1+1", "@SUM(A1)", "+cmd", "-2+3"])
def test_a_name_never_becomes_a_formula(path, name):
    writer.write_facilities(path, [fac(name, rais_no="RRM-FAC/0001")], writer.ids_of({}))
    cell = load_workbook(path)["Records"]["B2"]
    assert cell.data_type == "s" and cell.value == name


def test_the_list_of_changes(path):
    writer.write_table(path, "تعديلات", ["الرقم", "ما يلزم"], [["SS/0001", "=x"]], rtl=True)
    sheet = load_workbook(path)["تعديلات"]
    assert [[c.value for c in row] for row in sheet.rows] == [["الرقم", "ما يلزم"], ["SS/0001", "=x"]]
    assert sheet.sheet_view.rightToLeft and sheet.freeze_panes == "A2" and sheet["B2"].data_type == "s"


def test_every_nuclide_unit_and_status_of_ours_has_its_identifier():
    from radriskmap.core.model import SOURCE_STATUS
    from radriskmap.core.nuclides import NUCLIDES, UNITS
    from radriskmap.rais.lists import TO_RAIS, TYPE_PRACTICE, rais_nuclide
    ids = writer.ids_of({})
    assert all(ids.of("ActivityUnit", u) for u in UNITS)
    assert all(ids.of("SourceStatus", TO_RAIS[s]) for s in SOURCE_STATUS)
    assert all(ids.of("Practice", p) for p in TYPE_PRACTICE.values())
    without = {n for n in NUCLIDES if rais_nuclide(n) is None}
    assert without == {"Ar-39", "Kr-87", "Rn-222", "Xe-122", "Xe-123", "Xe-127", "Xe-131m", "Xe-135"}
    assert all(ids.of("Nuclide", rais_nuclide(n)) for n in NUCLIDES if n not in without)
