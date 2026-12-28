"""Errors of Windows and of the libraries, told in the user's language."""
from zipfile import BadZipFile

import pytest
from test_gui_smoke import window  # noqa: F401  (fixture)
from test_import_review import lang  # noqa: F401  (fixture)

from radriskmap.backup import CopyDiffersError
from radriskmap.gui import paper, reasons
from radriskmap.gui.i18n import shown_path
from radriskmap.gui.reasons import reason
from radriskmap.secure import FileFormatError

DISK = "E:\\copies"


@pytest.mark.parametrize("error, word, path", [
    (FileNotFoundError(2, "No such file or directory", DISK), "away", DISK),
    (OSError(22, "The device is not ready", DISK, 21), "away", DISK),
    (OSError(22, "The network location cannot be reached", "\\\\server\\share", 1231), "away", "\\\\server\\share"),
    (PermissionError(13, "Permission denied", "C:\\report.pdf"), "refused", "C:\\report.pdf"),
    (OSError(22, "Access is denied", "C:\\a.part", 5, "C:\\a.rrm"), "refused", "C:\\a.rrm"),
    (OSError(28, "No space left on device"), "full", None),
    (OSError(22, "The media is write protected", DISK, 19), "protected", DISK),
    (BadZipFile("File is not a zip file"), "not_excel", None),
    (KeyError("There is no item named 'xl/workbook.xml' in the archive"), "not_excel", None),
    (FileFormatError("not a RadRiskMap secure file"), "not_rrm", None),
    (CopyDiffersError("backup verification failed"), "differs", None),
])
def test_an_error_is_told_in_words(lang, error, word, path):  # noqa: F811
    assert reason(error) == reasons._T[lang][word].format(at=f" ({shown_path(path)})" if path else "")


def test_an_error_that_is_not_known_is_shown_as_it_came(lang):  # noqa: F811
    assert reasons._T["en"].keys() == reasons._T["ar"].keys()
    for error in (OSError(5, "Input/output error"), ValueError("something else")):
        assert reason(error) == str(error)


def test_a_report_that_is_open_in_another_program(window, told, tmp_path, monkeypatch):  # noqa: F811
    """The usual case: the PDF of a moment ago is still open."""
    def refuse(path, *a):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(paper, "write_pdf", refuse)
    paper.save(window, "Report", "Report", tmp_path, lambda: [], lambda p: pytest.fail("not written"), path=tmp_path / "r.pdf")
    [(kind, text)] = told
    assert kind == "critical" and "Errno" not in text and "r.pdf" in text
