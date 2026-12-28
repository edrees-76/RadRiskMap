"""The window "Import External Register": columns, unit, city box, refusals, and the whole way into the register."""
import pytest
from openpyxl import Workbook
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog, QPushButton
from test_gui_smoke import window  # noqa: F401  (fixture)
from test_import_review import lang  # noqa: F401  (fixture)

from radriskmap.excel_io import APPROX_MARK
from radriskmap.gui.i18n import tr
from radriskmap.gui.import_dialog import ImportReviewDialog
from radriskmap.gui.register_dialog import RegisterImportDialog
from radriskmap.register_import import FIELDS, REQUIRED

HEAD = "Licensee;City;Radionuclide;Activity (GBq);Serial number;Reference date"
ROW = "Hospital A;Sebha;Co-60;5;S-1;2022-03-05"


@pytest.fixture
def write(tmp_path):
    def file(name, *lines):
        path = tmp_path / name
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    return file


@pytest.fixture
def dlg(qtbot, lang, tmp_path, told):  # noqa: F811  (told: no message box may wait for a click)
    d = RegisterImportDialog(None, str(tmp_path))
    qtbot.addWidget(d)
    d.show()
    return d


def go(d):
    return d.bb.button(QDialogButtonBox.Ok)


def shown(d, field, column):
    return d.map_table.item(FIELDS.index(field), column).text()


def test_the_columns_are_matched_and_their_first_values_shown(dlg, write):
    assert not go(dlg).isEnabled() and go(dlg).toolTip() == tr("reg_no_file")
    assert dlg.load(write("rais.csv", HEAD, ROW, "Hospital A;Sebha;Cs-137;7;S-2;2021-01-02"))
    assert [dlg.combos[f].currentText() for f in ("name", "city", "nuclide", "activity", "lat")] == \
        ["Licensee", "City", "Radionuclide", "Activity (GBq)", "—"]
    assert [shown(dlg, f, 2) for f in ("name", "activity", "serial", "lat")] == ["Hospital A", "5", "S-1", ""]
    assert "rais.csv" in dlg.file_label.text()
    assert dlg.preview.text() == tr("reg_preview", rows=2, facs=1, srcs=2, approx=1, errors=0)
    assert go(dlg).isEnabled() and not go(dlg).toolTip()
    [f] = dlg.result.facilities
    assert [(s.nuclide, s.activity, s.unit, s.serial, s.ref_date.isoformat()) for s in f.sources] == \
        [("Co-60", 5, "GBq", "S-1", "2022-03-05"), ("Cs-137", 7, "GBq", "S-2", "2021-01-02")]


def test_columns_that_are_not_recognised_are_named_and_chosen_by_hand(dlg, write):
    dlg.load(write("own.csv", "Inhaber;Ort;Isotop;Wert (Ci)", "Hospital A;Sebha;Co-60;5"))
    assert dlg.result is None and not go(dlg).isEnabled()
    for field, column in (("name", "Inhaber"), ("nuclide", "Isotop"), ("activity", "Wert (Ci)"), ("city", "Ort")):
        name = shown(dlg, field, 0)
        assert name.endswith(" *") is (field in REQUIRED)
        assert (name.removesuffix(" *") in dlg.preview.text()) is (field in REQUIRED)
        dlg.combos[field].setCurrentText(column)
    assert go(dlg).isEnabled() and shown(dlg, "name", 2) == "Hospital A"
    [f] = dlg.result.facilities
    assert (f.city, f.sources[0].unit, dlg.unit.currentText()) == ("Sebha", "Ci", "Ci")


def test_the_unit_is_asked_only_when_the_file_does_not_say_it(dlg, write):
    def unit(header):
        dlg.load(write("u.csv", f"Licensee;City;Radionuclide;{header}", "Hospital A;Sebha;Co-60;5"))
        return dlg.result.facilities[0].sources[0].unit, dlg.unit.currentText(), dlg.unit.isEnabled(), dlg.unit_note.text()

    assert unit("Activity (MBq)") == ("MBq", "MBq", False, tr("reg_unit_from_header", unit="MBq"))
    assert unit("Activity") == ("TBq", "TBq", True, "")  # not the unit of the file before: 5 MBq is not 5 TBq
    dlg.unit.setCurrentText("GBq")
    assert dlg.result.facilities[0].sources[0].unit == "GBq"
    assert unit("Activity (Ci)")[:3] == ("Ci", "Ci", False)
    assert unit("Activity")[:3] == ("GBq", "GBq", True)  # the user's own choice


def test_the_city_box_decides_about_rows_without_coordinates(dlg, write):
    dlg.load(write("c.csv", HEAD, ROW, "B;Khoms;Co-60;5;S-2;", "C;Atlantis;Co-60;5;S-3;"))
    assert dlg.preview.text() == tr("reg_preview", rows=3, facs=2, srcs=2, approx=2, errors=1)
    dlg.use_city.click()
    assert not dlg.result.facilities and not go(dlg).isEnabled()


def test_when_no_row_can_be_taken_the_reasons_are_told(dlg, write):
    """The next window, which lists the errors, cannot be opened then."""
    dlg.load(write("bad.csv", HEAD, "A;Atlantis;Co-60;5;S-1;", "B;Sebha;Xx-1;5;S-2;", "C;-;Co-60;5;S-3;", "D;Sebha;Co-60;;S-4;"))
    assert not go(dlg).isEnabled()
    counts, *why = dlg.preview.text().split("\n")
    assert counts == tr("reg_preview", rows=4, facs=0, srcs=0, approx=0, errors=4)
    assert len(why) == 3 and "2" in why[0] and "Atlantis" in why[0]
    assert tr("xlsx_err_nuclide") in why[1] and tr("xlsx_err_coords") in why[2]
    assert go(dlg).toolTip() == why[0]
    dlg.load(write("headings.csv", HEAD))
    assert not go(dlg).isEnabled() and go(dlg).toolTip() == tr("xlsx_nothing")


def test_a_file_that_cannot_be_read_leaves_the_window_as_it_was(dlg, write, told, tmp_path):
    good = write("good.csv", HEAD, ROW)
    dlg.load(good)
    before = dlg.preview.text()
    damaged, empty = tmp_path / "damaged.xlsx", tmp_path / "empty.xlsx"
    damaged.write_bytes(b"not a workbook")
    Workbook().save(empty)
    assert not dlg.load(damaged) and not dlg.load(empty) and not dlg.load(tmp_path / "gone.csv")
    (_, text), warning, (_, gone) = told
    assert text.startswith(tr("xlsx_unreadable", err="")) and "zip" not in text
    assert warning == ("warning", tr("xlsx_err_empty"))
    assert "gone.csv" in gone and "Errno" not in gone
    assert dlg.path == good and dlg.preview.text() == before and go(dlg).isEnabled()


def test_the_file_is_looked_for_in_the_folder_of_the_register(dlg, write, tmp_path, monkeypatch):
    asked, answers = [], iter(["", str(write("r.csv", HEAD, ROW))])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: asked.append(a) or (next(answers), ""))
    [pick] = [b for b in dlg.findChildren(QPushButton) if b.text() == tr("btn_reg_pick")]
    pick.click()  # and cancelled
    assert dlg.path is None and not go(dlg).isEnabled()
    pick.click()
    assert dlg.path.name == "r.csv" and go(dlg).isEnabled()
    assert asked[0][2] == str(tmp_path) and "*.xlsx" in asked[0][3] and "*.csv" in asked[0][3]


def test_continue_and_cancel(dlg, write, qtbot):
    with qtbot.waitSignal(dlg.rejected):
        dlg.bb.button(QDialogButtonBox.Cancel).click()
    dlg.show()
    dlg.load(write("r.csv", HEAD, ROW))
    with qtbot.waitSignal(dlg.accepted):
        go(dlg).click()


def test_from_the_file_into_the_register(window, write, told, monkeypatch):  # noqa: F811
    path = write("rais.csv", HEAD, ROW, ROW, "Clinic B;Atlantis;Cs-137;7;S-2;2022-03-05")
    reviews = []

    def review(d):
        reviews.append((d.numbers, d.go.isEnabled(), [t for texts in d.errors.values() for t in texts]))
        return d.go.isEnabled()

    monkeypatch.setattr(RegisterImportDialog, "exec", lambda d: d.load(path))
    monkeypatch.setattr(ImportReviewDialog, "exec", review)
    window.import_register()
    [(fac, _)] = window.items
    assert (fac.name, fac.city, [s.serial for s in fac.sources]) == ("Hospital A", "Sebha", ["S-1"])
    assert APPROX_MARK in fac.notes
    numbers, _, [error] = reviews[0]
    assert numbers == {"facilities": 1, "sources": 1, "left": 2, "there": 0}  # the row twice, and an unknown city
    assert "Atlantis" in error
    [entry] = window.db.audit(1)
    assert (entry["action"], entry["target"], entry["details"]) == ("import_register", "1", "rais.csv")
    assert told[-1][0] == "information"
    window.import_register()  # the same file again
    assert not reviews[1][1] and len(window.items) == 1 and window.db.audit(1)[0]["id"] == entry["id"]


def test_nothing_happens_when_the_columns_are_cancelled(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(RegisterImportDialog, "exec", lambda d: False)
    monkeypatch.setattr(ImportReviewDialog, "exec", lambda d: pytest.fail("no review"))
    window.import_register()
    assert not window.items
