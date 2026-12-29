"""Reading what RAIS+ exports: its lists, its printed reports in both languages, and other tables."""
from datetime import date
from zipfile import ZipFile

import pytest
import rais_files as rf
from openpyxl import Workbook

from radriskmap.rais.lists import facility_type
from radriskmap.rais.reader import day_order, is_rais_file, read, read_amount, read_day

HOSPITAL = {"RAN": "FAC/0001", "Name": "City Hospital", "FacilityStatus": "In Operation", "District": "Tripoli",
            "Region": "West", "Address": "Airport Road", "LegalPerson": "Dr A",
            "Practices": "Radiotherapy, Nuclear Medicine", "Id": rf.rid(1)}
COBALT = {"RAN": "SS/0001", "Nuclide": "Co-60", "Activity": "2.2E+02 TBq", "CurrentRadioActivity": "1.0E+02 TBq",
          "ActivityDate": "13/03/2021", "SerialNumber": "TH-9", "Manufacturer": "Maker", "Id": rf.rid(11)}


def state(source, facility, status, day, n=21):
    return {"SealedSource": source, "Facility": facility, "SourceStatus": status, "StatusDate": day, "Id": rf.rid(n)}


@pytest.fixture
def book(tmp_path):
    def write(name, *rows, title="Report"):
        wb = Workbook()
        wb.active.title = title
        for row in rows:
            wb.active.append(row)
        wb.save(tmp_path / name)
        return tmp_path / name

    return write


# ------------------------------------------------------------------ the lists
def test_a_practice_with_an_ampersand(tmp_path):
    path = rf.facilities(tmp_path / "f.xlsx", {**HOSPITAL, "Practices": "Research & Teaching, Well Logging"})
    with ZipFile(path) as z:  # RAIS+ writes the sign twice over, once for the text and once for the file
        assert "<x:v> Research &amp;amp; Teaching, Well Logging</x:v>" in z.read("xl/worksheets/sheet1.xml").decode()
    [f] = read([path]).facilities.values()
    assert f.practices == ["Research & Teaching", "Well Logging"] and facility_type(f.practices) == "research"


def test_the_three_lists_are_joined(tmp_path):
    data = read([rf.facilities(tmp_path / "مرافق.xlsx", HOSPITAL), rf.sources(tmp_path / "مصادر.xlsx", COBALT),
                 rf.history(tmp_path / "تاريخ.xlsx", state("SS/0001", "City Hospital", "In Storage", "14/03/2021", 22),
                            state("SS/0001", "City Hospital", "In Use", "20/05/2023", 23))])
    [f], [s] = data.facilities.values(), data.sources.values()
    assert (f.no, f.name, f.rid, f.district, f.region, f.address, f.person, f.practices, f.status) == (
        "FAC/0001", "City Hospital", rf.rid(1), "Tripoli", "West", "Airport Road", "Dr A",
        ["Radiotherapy", "Nuclear Medicine"], "In Operation")
    assert (s.no, s.rid, s.nuclide, s.activity, s.unit, s.day, s.current, s.serial, s.maker) == (
        "SS/0001", rf.rid(11), "Co-60", 220.0, "TBq", date(2021, 3, 13), False, "TH-9", "Maker")
    # the last state counts, whatever the order of the rows; the facility is known by its number
    assert (s.status, s.since, s.facility, s.facility_no) == (
        "In Use", date(2023, 5, 20), "City Hospital", "FAC/0001")
    assert data.files == [("مرافق.xlsx", "facility", 1), ("مصادر.xlsx", "source", 1), ("تاريخ.xlsx", "history", 2)]
    assert data.all_sources and not data.problems and not data.order_unclear


def test_the_cells_are_read_as_a_real_rais_wrote_them(tmp_path):
    """Its present activity had a unit and no number yet, its nuclide began with a space, and a state that was
    linked to no source stood in the history: it belongs to nothing."""
    path = rf.sources(tmp_path / "s.xlsx", {"RAN": "SS/0001", "Nuclide": "Cs-137", "Activity": rf.amount(3700, "MBq"),
                                            "ActivityDate": "10/06/2016", "SealedCategory": "Category 4", "Id": rf.rid(11)})
    with ZipFile(path) as z:
        cells = z.read("xl/worksheets/sheet1.xml").decode()
    assert all(f"<x:v>{c}</x:v>" in cells for c in ("3.7E+03 MBq", " MBq", " Cs-137", " ", ""))
    data = read([path, rf.history(tmp_path / "h.xlsx", state("", "City Hospital", "In Storage", "28/12/2026", 22),
                                  state("SS/0001", "City Hospital", "In Storage", "28/12/2026", 23))])
    [s] = data.sources.values()
    assert (s.no, s.nuclide, s.activity, s.unit, s.day, s.current, s.status, s.since) == (
        "SS/0001", "Cs-137", 3700.0, "MBq", date(2016, 6, 10), False, "In Storage", date(2026, 12, 28))
    assert not data.problems and data.order_unclear and data.likely  # 10/06 is asked about, 28/12 suggests


def test_the_order_of_the_files_makes_no_difference(tmp_path):
    files = [rf.facilities(tmp_path / "f.xlsx", HOSPITAL), rf.sources(tmp_path / "s.xlsx", COBALT),
             rf.history(tmp_path / "h.xlsx", state("SS/0001", "City Hospital", "In Use", "20/05/2023"))]
    one, other = read(files), read(files[::-1])
    assert one.facilities == other.facilities
    assert [vars(s) | {"seen_in": ""} for s in one.sources.values()] == \
        [vars(s) | {"seen_in": ""} for s in other.sources.values()]


def test_a_transfer_leaves_the_source_at_its_new_facility(tmp_path):
    data = read([rf.history(tmp_path / "h.xlsx", state("SS/0001", "New", "In Use", "20/05/2023", 1),
                            state("SS/0001", "Old", "Transferred", "20/05/2023", 2))])
    [s] = data.sources.values()
    assert (s.facility, s.status) == ("New", "In Use")


def test_a_calculated_activity_is_used_only_without_that_of_the_certificate(tmp_path):
    only = {k: v for k, v in COBALT.items() if k not in ("Activity", "ActivityDate")}
    [s] = read([rf.sources(tmp_path / "s.xlsx", only)]).sources.values()
    assert (s.activity, s.day, s.current) == (100.0, date.today(), True)
    [s] = read([rf.sources(tmp_path / "s.xlsx", only), rf.sources(tmp_path / "t.xlsx", COBALT)]).sources.values()
    assert (s.activity, s.day, s.current) == (220.0, date(2021, 3, 13), False)


def test_two_facilities_with_one_name_are_not_confused(tmp_path):
    other = HOSPITAL | {"RAN": "FAC/0002", "Id": rf.rid(2)}
    data = read([rf.facilities(tmp_path / "f.xlsx", HOSPITAL, other),
                 rf.history(tmp_path / "h.xlsx", state("SS/0001", "City Hospital", "In Use", "20/05/2023"))])
    [s] = data.sources.values()
    assert s.facility == "City Hospital" and not s.facility_no
    assert set(data.facilities) == {"fac/0001", "fac/0002", "name:cityhospital"}


def test_rows_that_cannot_be_used_are_named_and_the_others_read(tmp_path):
    bad = [COBALT | {"RAN": f"SS/000{n}", "Activity": a, "ActivityDate": d, "Id": rf.rid(n)} for n, a, d in (
        (2, "about 5", "13/03/2021"), (3, "5 XBq", "13/03/2021"), (4, "5 TBq", "31/02/2021"), (5, "1,234 TBq", "13/03/2021"))]
    data = read([rf.sources(tmp_path / "s.xlsx", COBALT, *bad)])
    assert [(p.where, p.key, p.detail) for p in data.problems] == [
        ("s.xlsx: 3", "activity", "SS/0002: about 5"), ("s.xlsx: 4", "unit", "SS/0003: 5 XBq"),
        ("s.xlsx: 5", "date", "SS/0004: 31/02/2021"), ("s.xlsx: 6", "activity_unclear", "SS/0005: 1,234 TBq")]
    assert set(data.sources) == {"ss/0001"} and data.refused == {f"ss/000{n}" for n in (2, 3, 4, 5)}


def test_lists_of_values_are_kept_with_their_identifiers(tmp_path):
    path = rf.export(tmp_path / "المناطق.xlsx", "District", ("Name", "Region", "Id"),
                     [{"Name": "Tripoli", "Region": "West", "Id": rf.rid(7).upper()}, {"Name": " ", "Id": rf.rid(8)}])
    data = read([path])
    assert data.lists == {"District": {"Tripoli": rf.rid(7)}} and not data.facilities and not data.problems


def test_coordinates_written_in_the_address(tmp_path):
    rows = [HOSPITAL | {"RAN": f"FAC/{n}", "Name": f"F{n}", "Address": a} for n, a in enumerate((
        "32.8872, 13.1913", "Airport Road (32.8872 N ؛ 13.1913 E)", "٣٢٫٨٨٧٢، ١٣٫١٩١٣", "Building 12, floor 3", " "))]
    places = [f.place for f in read([rf.facilities(tmp_path / "f.xlsx", *rows)]).facilities.values()]
    assert places == [(32.8872, 13.1913)] * 3 + [None, None]


# ------------------------------------------------------------------ the printed reports
EN = ([None, "Regulatory body (fictional)"], [], [None, "Sealed Sources in a Category"], [None, "Category", "1"], [],
      ["#", "Regulatory Authority Source No", None, "Nuclide", "Current Activity", "Facility Name", "Source Status",
       "Status Date", "Security Level", "Serial Number"],
      [1, "SS/0001", None, "Co-60", "1.01E+02 TBq", "City Hospital (FAC/0001)", "In Use", "03/02/2021", "B", "TH-9"],
      [2, "SS/0002", None, "Am-241", "7.2E-01 TBq", "Wells Co (FAC/0002)", "In Storage", "03/20/2020", "C", "AB-1"],
      [], [None, "Printed by:", "SomeUser1", None, "Print Date:", "12/24/2026"], [None, "Page 1 of 1"])
AR = ([None, "هيئة رقابية وهمية"], [None, "مصادر مختومة في فئة"], [],
      ["هيئة التنظيم المصدر رقم", "نوكليد", "النشاط الحالي", "إسم المنشأة", "حالة المصدر", "تاريخ الحالة", "رقم سري"],
      ["SS/0001", "Co-60", "1.01E+02 TBq", "مستشفى وهمي (FAC/0001)", "In Use", "02/03/2021", "TH-9"],
      ["SS/0002", "Am-241", "7.2E-01 TBq", "شركة آبار وهمية (FAC/0002)", "In Storage", "20/03/2020", "AB-1"],
      ["طبع بواسطة", "SomeUser1", "تاريخ الطباعة", "24/12/2026"], ["صفحة 1"])


@pytest.mark.parametrize("rows, names", [(EN, ["City Hospital", "Wells Co"]), (AR, ["مستشفى وهمي", "شركة آبار وهمية"])])
def test_a_printed_report_in_either_language(book, rows, names):
    data = read([book("report.xlsx", *rows)])
    assert [(f.no, f.name) for f in data.facilities.values()] == [("FAC/0001", names[0]), ("FAC/0002", names[1])]
    assert [(s.no, s.nuclide, s.activity, s.day, s.current, s.serial, s.status, s.since, s.facility_no)
            for s in data.sources.values()] == [
        ("SS/0001", "Co-60", 101.0, date(2026, 12, 24), True, "TH-9", "In Use",
         date(2021, 3, 2), "FAC/0001"),
        ("SS/0002", "Am-241", 0.72, date(2026, 12, 24), True, "AB-1", "In Storage",
         date(2020, 3, 20), "FAC/0002")]
    assert not data.problems and not data.order_unclear and not data.all_sources  # a report may tell of some only


# ------------------------------------------------------------------ dates and amounts
def test_the_dates_of_a_file_tell_their_own_order(tmp_path):
    day = rf.history(tmp_path / "day.xlsx", state("SS/0001", "A", "In Use", "02/03/2021"),
                     state("SS/0002", "A", "In Use", "25/03/2021", 22))
    month = rf.history(tmp_path / "month.xlsx", state("SS/0003", "A", "In Use", "02/03/2021"),
                       state("SS/0004", "A", "In Use", "03/25/2021", 22))
    data = read([day, month])  # two files, made with different settings
    assert [s.since for s in data.sources.values()] == [
        date(2021, 3, 2), date(2021, 3, 25), date(2021, 2, 3), date(2021, 3, 25)]
    assert not data.order_unclear


def test_dates_that_can_be_read_both_ways_are_asked_about(tmp_path):
    path = rf.history(tmp_path / "h.xlsx", state("SS/0001", "A", "In Use", "02/03/2021"))
    data = read([path])
    assert data.order_unclear and data.example == "02/03/2021"
    for day_first, day in ((True, date(2021, 3, 2)), (False, date(2021, 2, 3))):
        data = read([path], day_first)
        assert data.order_unclear and data.day_first is day_first  # still asked: the answer was the user's
        assert [s.since for s in data.sources.values()] == [day]
    same = read([rf.history(tmp_path / "h.xlsx", state("SS/0001", "A", "In Use", "03/03/2021"))])
    assert not same.order_unclear  # both ways give one day


@pytest.mark.parametrize("told, day_first", [("25/03/2021", True), ("03/25/2021", False)])
def test_a_file_without_an_order_is_asked_about_and_the_other_file_suggests_the_answer(tmp_path, told, day_first):
    """It took the order of the other file without a word: 4 March became 3 April."""
    clear = rf.history(tmp_path / "a.xlsx", state("SS/0003", "A", "In Use", "02/03/2021"),
                       state("SS/0004", "A", "In Use", told, 22))
    unclear = rf.history(tmp_path / "h.xlsx", state("SS/0001", "A", "In Use", "03/04/2020"))
    data = read([unclear, clear])
    assert data.order_unclear and data.example == "03/04/2020"
    assert data.likely is data.day_first is day_first
    for answer, day in ((True, date(2020, 4, 3)), (False, date(2020, 3, 4))):
        data = read([unclear, clear], answer)
        since = {s.no: s.since for s in data.sources.values()}
        assert since["SS/0001"] == day
        assert since["SS/0004"] == date(2021, 3, 25)  # its own file told it


# ------------------------------------------------------------------ facilities of one name
@pytest.mark.parametrize("last", ["", "FAC/0001"])
@pytest.mark.parametrize("turned", [False, True])
def test_a_row_with_the_name_alone_keeps_the_number_of_the_facility(book, last, turned):
    """Two hospitals of one name: a row without the number made a third one, and the source moved to it."""
    head = ["Regulatory Authority Source No", "Nuclide", "Facility Name", "Source Status", "Status Date"]
    first = ["SS/0001", "Cs-137", "City Hospital (FAC/0001)", "In Use", "25/03/2020"]
    later = ["SS/0001", "Cs-137", "City Hospital" + (f" ({last})" if last else ""), "In Storage", "25/03/2021"]
    other = ["SS/0002", "Cs-137", "City Hospital (FAC/0002)", "In Use", "25/03/2020"]
    rows = [later, other, first] if turned else [first, other, later]
    data = read([book("report.xlsx", head, *rows)])
    assert sorted(f.no for f in data.facilities.values()) == ["FAC/0001", "FAC/0002"]
    source = next(s for s in data.sources.values() if s.no == "SS/0001")
    assert (source.facility_no, source.status) == ("FAC/0001", "In Storage")


def test_a_source_that_moved_to_a_facility_named_alone_does_not_keep_the_old_number(book):
    head = ["Regulatory Authority Source No", "Nuclide", "Facility Name", "Source Status", "Status Date"]
    data = read([book("report.xlsx", head,
                      ["SS/0001", "Cs-137", "City Hospital (FAC/0001)", "In Use", "25/03/2020"],
                      ["SS/0001", "Cs-137", "Wells Co", "In Use", "25/03/2021"])])
    [source] = data.sources.values()
    assert (source.facility, source.facility_no) == ("Wells Co", "")


@pytest.mark.parametrize("texts, order", [
    (["25/03/2021"], True), (["03/25/2021"], False), (["02/03/2021", ""], None), (["25/03/2021", "03/25/2021"], None),
    (["2021-03-25"], None)])
def test_day_order(texts, order):
    assert day_order(texts) is order


@pytest.mark.parametrize("text, day", [
    ("01/03/2021 00:00:00", date(2021, 3, 1)), ("2021-03-01T10:00", date(2021, 3, 1)), ("1-3-2021", date(2021, 3, 1)),
    ("٠١/٠٣/٢٠٢١", date(2021, 3, 1)), ("01/03/2021 12:00:00 AM", date(2021, 3, 1)), ("31/02/2021", None), ("", None),
    ("soon", None), ("01/03/1021", None)])
def test_read_day(text, day):
    assert read_day(text, True) == day


@pytest.mark.parametrize("value, unit, amount", [
    ("3.2E+00 TBq", "", (3.2, "TBq", "")), ("5E-01 Ci", "", (0.5, "Ci", "")), ("12 kBq", "", (12.0, "kBq", "")),
    ("7 \u03bcCi", "", (7.0, "\u00b5Ci", "")), ("0.5", "GBq", (0.5, "GBq", "")), (4, "MBq", (4.0, "MBq", "")),
    ("5", "", (5.0, "", "unit")), ("5 parsec", "", (None, "", "unit")), ("?", "", (None, "", "activity")),
    (True, "TBq", (None, "", "activity")), (None, "", (None, "", "")), (" ", "TBq", (None, "", "")),
    (" MBq", "", (None, "", "")), ("1.23456789012E-05 TBq", "", (1.23456789012e-05, "TBq", ""))])
def test_read_amount(value, unit, amount):
    assert read_amount(value, unit) == amount


# ------------------------------------------------------------------ which files these are
def test_only_files_of_rais_are_recognised(tmp_path, book):
    from radriskmap import excel_io
    from radriskmap.core.model import Facility, Source
    ours = Facility("A", 32.8, 13.1, rais_no="FAC/0001", sources=[
        Source("Co-60", 1, "GBq", date(2024, 1, 1), rais_no="SS/0001")])
    excel_io.write_workbook(tmp_path / "ours.xlsx", [ours], "en")
    csv = tmp_path / "other.csv"
    csv.write_text("Licensee;Nuclide;Activity (GBq)\nA;Co-60;5\n", encoding="utf-8")
    assert is_rais_file(rf.facilities(tmp_path / "f.xlsx", HOSPITAL))
    assert is_rais_file(rf.sources(tmp_path / "s.xlsx", COBALT))
    assert is_rais_file(rf.history(tmp_path / "h.xlsx", state("SS/0001", "A", "In Use", "02/03/2021")))
    assert is_rais_file(book("en.xlsx", *EN)) and is_rais_file(book("ar.xlsx", *AR))
    for other in (tmp_path / "ours.xlsx", csv, book("o.xlsx", ["Name", "City"], ["a", "b"]), tmp_path / "none.xlsx"):
        assert not is_rais_file(other), other.name


def test_files_that_are_something_else_are_named(tmp_path, book):
    damaged = tmp_path / "damaged.xlsx"
    damaged.write_bytes(b"not a workbook")
    data = read([damaged, book("other.xlsx", ["Name", "City"], ["a", "b"]), rf.facilities(tmp_path / "f.xlsx", HOSPITAL)])
    assert [(p.where, p.key) for p in data.problems] == [("damaged.xlsx", "unreadable"), ("other.xlsx", "not_rais")]
    assert len(data.facilities) == 1


def test_a_list_saved_again_as_csv(tmp_path):
    path = tmp_path / "f.csv"
    path.write_text("Name,FacilityStatus,RAN,Practices\nCity Hospital,In Operation,FAC/0001,\"Radiotherapy, Dental Xray\"\n",
                    encoding="utf-8-sig")
    [f] = read([path]).facilities.values()
    assert (f.no, f.practices, f.rid) == ("FAC/0001", ["Radiotherapy", "Dental Xray"], "")
