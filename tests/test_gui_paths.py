from functools import partial
from pathlib import Path
from types import SimpleNamespace

from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.gui import app, data_commands
from radriskmap.gui.app import MainWindow


def test_excel_open_dialog_starts_in_the_database_folder(monkeypatch, tmp_path):
    """Data > Import from Excel used to fail before the dialog opened (Path.with_name(''))."""
    asked = {}

    def open_name(parent, title, folder, filters):
        asked.update(folder=folder, filters=filters)
        return "", ""  # cancelled

    monkeypatch.setattr(app.QFileDialog, "getOpenFileName", staticmethod(open_name))
    MainWindow.import_excel(SimpleNamespace(db=SimpleNamespace(path=tmp_path / "radriskmap.rrm")))
    assert Path(asked["folder"]) == tmp_path and "*.xlsx" in asked["filters"]


def test_excel_save_dialog_proposes_a_name_next_to_the_database(monkeypatch, tmp_path):
    asked = {}

    def save_name(parent, title, start, filters):
        asked["start"] = start
        return "", ""  # cancelled

    monkeypatch.setattr(app.QFileDialog, "getSaveFileName", staticmethod(save_name))
    stub = SimpleNamespace(db=SimpleNamespace(path=tmp_path / "radriskmap.rrm"), items=[])
    stub._write = partial(MainWindow._write, stub)
    MainWindow.export_excel(stub)
    assert Path(asked["start"]) == tmp_path / "radriskmap_register.xlsx"


def test_a_workbook_that_is_open_in_excel_gives_a_message(window, monkeypatch, tmp_path):  # noqa: F811
    said = []
    out = tmp_path / "register.xlsx"
    out.write_bytes(b"old")

    def locked(*a, **k):
        raise PermissionError("used by another program")

    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    monkeypatch.setattr(data_commands.QMessageBox, "critical", lambda *a: said.append(a[2]))
    monkeypatch.setattr(data_commands.excel_io, "write_workbook", locked)
    window.export_excel()
    window.save_template()
    assert len(said) == 2 and all("used by another program" in s for s in said)
    assert out.read_bytes() == b"old" and not [e for e in window.db.audit(100) if e["action"] == "export_xlsx"]
