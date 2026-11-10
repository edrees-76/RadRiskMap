from pathlib import Path
from types import SimpleNamespace

from radriskmap.gui import app
from radriskmap.gui.app import MainWindow


def test_excel_open_dialog_starts_in_the_database_folder(monkeypatch, tmp_path):
    """Data > Import from Excel used to fail before the dialog opened (Path.with_name(''))."""
    asked = {}

    def open_name(parent, title, folder, filters):
        asked.update(folder=folder, filters=filters)
        return str(tmp_path / "register.xlsx"), ""

    monkeypatch.setattr(app.QFileDialog, "getOpenFileName", staticmethod(open_name))
    window = SimpleNamespace(db=SimpleNamespace(path=tmp_path / "radriskmap.rrm"))
    assert MainWindow._xlsx_path(window, False, "") == tmp_path / "register.xlsx"
    assert Path(asked["folder"]) == tmp_path and "*.xlsx" in asked["filters"]


def test_excel_save_dialog_proposes_a_name_next_to_the_database(monkeypatch, tmp_path):
    asked = {}

    def save_name(parent, title, start, filters):
        asked["start"] = start
        return "", ""  # cancelled

    monkeypatch.setattr(app.QFileDialog, "getSaveFileName", staticmethod(save_name))
    window = SimpleNamespace(db=SimpleNamespace(path=tmp_path / "radriskmap.rrm"))
    assert MainWindow._xlsx_path(window, True, "register.xlsx") is None
    assert Path(asked["start"]) == tmp_path / "register.xlsx"
