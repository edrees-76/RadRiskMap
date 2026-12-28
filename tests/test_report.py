"""The national report: what the summary leaves out, rounded places, permission, audit and Cancel."""
from __future__ import annotations

import json
from datetime import date

import pytest

from radriskmap import export
from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess
from radriskmap.gui import app, i18n, report


@pytest.fixture(params=["en", "ar"])
def lang(request, monkeypatch):
    app.QApplication.instance() or app.QApplication([])
    monkeypatch.setattr(report, "sites_summary", lambda *a: ([], []))
    old = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(old)


def register(n: int = 30):
    facilities = [
        Facility(f"Fictional {i:02}", 32.123456, 13.654321, city=f"City {i % 18}", id=i, sources=[
            Source("Co-60", 1 + i, ref_date=date(2020, 1, 1), serial=f"SN-{i:02}"),
            Source("Cs-137", 1, ref_date=date(2020, 1, 1), serial=f"GONE-{i:02}", status="stolen")])
        for i in range(1, n + 1)
    ]
    return [(f, assess(f)) for f in facilities]


def text_of(rep) -> str:
    return "".join(report.parts(rep))


def test_the_summary_holds_no_places_and_no_serial_numbers(lang):
    items = register()
    text = text_of(report.Report(items, RiskConfig(), full=False))
    assert "SN-" not in text and "32.12" not in text and "13.65" not in text
    first = export.ranked(items)[0][0].name
    assert first in text and items[0][0].name not in text  # the 25 with the highest risk
    assert i18n.counted(30, "source") in text  # those still there, not the stolen ones
    assert report.t("more", n=i18n.counted(3, "city")) in text


def test_the_full_report_holds_everything_once_and_shows_the_weights_in_use(lang):
    items = register()
    cfg = RiskConfig(incident_modifier=5)
    text = text_of(report.Report(items, cfg, full=True))
    assert all(text.count(f"SN-{i:02}") == 1 for i in range(1, 31))
    assert "32.12346" in text and "{'1'" not in text  # no raw Python in the method section
    from radriskmap.gui.help_dialogs import _signed
    assert _signed(5) in text
    assert text.count(i18n.tr("rep_cordons")) == 1


def test_rounded_places_are_used_for_everything_that_is_calculated(lang, monkeypatch):
    seen = set()
    monkeypatch.setattr(report, "population_within", lambda lat, lon, m: seen.add((lat, lon)) or 0)

    class Window:
        items, cfg, overlays = register(3), RiskConfig(), []

    from radriskmap.gui import review_dialog, settings_dialog
    monkeypatch.setattr(review_dialog, "register_now", lambda w: {})
    monkeypatch.setattr(settings_dialog, "load_approval", lambda db: {})
    monkeypatch.setattr(report.paper, "head", lambda w: "")
    Window.db = None
    text = text_of(report.Report.of(Window, True, 2))
    assert "32.12 " in text and "32.123" not in text and "13.654" not in text
    assert seen == {(32.12, 13.65)}
    assert Window.items[0][0].lat == 32.123456  # the register itself is not touched


def test_cancel_leaves_no_file(lang, tmp_path):
    from radriskmap.gui.progress import Cancelled

    def stop(done, of):
        if done > of / 2:
            raise Cancelled

    path = tmp_path / "report.pdf"
    path.write_bytes(b"old")
    with pytest.raises(Cancelled):
        report.save_pdf(path, report.Report(register(3), RiskConfig()), stop)
    assert path.read_bytes() == b"old"
    for kind in ("csv", "geojson"):
        with pytest.raises(Cancelled):
            getattr(export, f"to_{kind}")(register(4), tmp_path / kind, step=stop)
        assert not (tmp_path / kind).exists()


# ------------------------------------------------------------------ in the main window
@pytest.fixture
def saving(window, tmp_path, monkeypatch):  # noqa: F811
    """What the program says and asks while it saves a file."""
    from radriskmap.gui import data_commands, export_dialog
    said = []
    out = tmp_path / "out.pdf"
    monkeypatch.setattr(data_commands.QFileDialog, "getSaveFileName", lambda *a: said.append(("ask", a[2])) or (str(out), ""))
    for kind in ("information", "critical"):
        monkeypatch.setattr(data_commands.QMessageBox, kind, lambda *a, k=kind: said.append((k, a[2])))
    choice = {"full": False, "decimals": 2, "ok": True}
    monkeypatch.setattr(export_dialog.ReportOptionsDialog, "exec", lambda d: (
        d.content.setCurrentIndex(int(choice["full"])),
        d.precision.setCurrentIndex(d.precision.findData(choice["decimals"])), choice["ok"])[-1])
    return out, said, choice


from test_gui_smoke import _three_facilities, window  # noqa: E402, F401


def test_saving_asks_what_and_how_exact_and_is_audited(window, saving):  # noqa: F811
    out, said, choice = saving
    _three_facilities(window)
    window.make_report()
    assert out.read_bytes().startswith(b"%PDF") and [s[0] for s in said] == ["ask", "information"]
    entry = window.db.audit(1)[0]
    assert entry["action"] == "report_pdf" and json.loads(entry["details"]) == {"facilities": 3, "part": "summary"}
    for decimals, words in ((2, "rounded"), (None, "exact")):
        choice.update(full=True, decimals=decimals)
        window.make_report()
        assert json.loads(window.db.audit(1)[0]["details"]) == {
            "facilities": 3, "part": "full", "coordinates": words, "decimal_places": decimals}
    before = len(window.db.audit(100))
    choice["ok"] = False
    window.make_report()
    assert len(window.db.audit(100)) == before and len(said) == 6


def test_a_viewer_reads_the_report_but_cannot_save_it(window, saving):  # noqa: F811
    out, said, _ = saving
    window.session.read_only = True
    window.make_report()
    window.session.read_only = False
    assert not out.exists() and not said


def test_a_cancelled_or_failed_report_says_so(window, saving, monkeypatch):  # noqa: F811
    from radriskmap.gui.progress import Cancelled
    out, said, _ = saving

    def fail(error):
        def save(*a):
            raise error
        monkeypatch.setattr(report, "save_pdf", save)
        window.make_report()

    fail(Cancelled())
    assert said[-1] == ("information", i18n.tr("export_cancelled")) and not out.exists()
    fail(PermissionError("open in another program"))
    assert said[-1][0] == "critical" and "open in another program" in said[-1][1]
    assert not [e for e in window.db.audit(100) if e["action"] == "report_pdf"]


def test_the_progress_bar_stops_when_cancel_is_pressed(window):  # noqa: F811
    from PySide6.QtWidgets import QProgressDialog

    from radriskmap.gui.progress import Cancelled, part, progress
    seen = []
    with pytest.raises(Cancelled), progress(window, "Title", "Text") as step:
        half = part(step, 0.5, 1)
        for i in range(10):
            half(i, 10)
            bar = window.findChild(QProgressDialog)
            seen.append(bar.value())
            if i == 3:
                bar.cancel()
    assert seen == [500, 550, 600, 650]
    app.QApplication.processEvents()
