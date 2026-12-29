import csv
from datetime import date

import openpyxl

from radriskmap import excel_io, export
from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess
from radriskmap.safe_cells import csv_row, csv_value

EVIL = '=HYPERLINK("http://example.invalid","click")'


def _fac(name=EVIL):
    return Facility(name, 32.8, 13.1, city="+Tripoli", notes="@SUM(A1)",
                    sources=[Source("Cs-137", 1, "TBq", date(2020, 1, 1), serial="-12")])


def test_csv_value():
    assert csv_value(EVIL) == "'" + EVIL
    for v in ("+1", "-x", "@a", "\tz"):
        assert csv_value(v).startswith("'")
    assert csv_value("Tripoli") == "Tripoli"
    assert csv_value(-5) == -5 and csv_value(None) is None
    assert csv_row({"a": "=1", "b": 2}) == {"a": "'=1", "b": 2}


def test_xlsx_export_stores_text_not_formulas_and_round_trips(tmp_path):
    p = tmp_path / "x.xlsx"
    excel_io.write_workbook(p, [_fac()], "en")
    ws = openpyxl.load_workbook(p).active
    cells = [c for row in ws.iter_rows(min_row=2) for c in row if isinstance(c.value, str)]
    assert any(c.value == EVIL for c in cells)
    assert all(c.data_type != "f" for c in cells)
    # importing the file back gives the same text (stored as text, not apostrophe-prefixed)
    back = excel_io.read_workbook(p).facilities
    assert [f.name for f in back] == [EVIL]


def test_csv_export_neutralises_formulas(tmp_path):
    p = tmp_path / "x.csv"
    f = _fac()
    export.to_csv([(f, assess(f, RiskConfig()))], p)
    with open(p, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for v in rows[0].values():
        assert not v.startswith(("=", "+", "@")), v


def test_spaces_in_front_of_a_formula_do_not_hide_it():
    assert csv_value(" =1+1") == "' =1+1" and csv_value("\u00a0@SUM(A1)") == "'\u00a0@SUM(A1)"
    assert csv_value(" plain text") == " plain text" and csv_value("") == ""
