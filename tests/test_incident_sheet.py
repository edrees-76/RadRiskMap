"""The sheet of a lost source: its map, the numbers to call and the signatures."""
import json
from datetime import datetime

import pytest
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.gui import incident_dialogs as sheet
from radriskmap.gui import theme
from radriskmap.gui.incident_dialogs import (
    CONTACTS_KEY,
    contacts,
    place_map,
    sheet_document,
    sheet_html,
    t,
)


@pytest.fixture
def lost(window):  # noqa: F811
    theme.heading_font()  # the fonts of Windows, also off screen
    fac = window.db.save(Facility("Fictional holder", 32.5, 13.5, city="Alpha", sources=[Source("Ir-192", 1.5, serial="S1")]))
    iid = window.db.report_incident(fac, fac.sources[0], "lost", datetime(2026, 11, 10, 10), 32.61234, 13.61234)
    window.refresh()
    return window.db.incident(iid)


def spy_map(monkeypatch):
    """The views made for the sheet."""
    seen = []

    class Seen(sheet.RiskMapView):
        def __init__(self):
            super().__init__()
            seen.append(self)
    monkeypatch.setattr(sheet, "RiskMapView", Seen)
    return seen


def test_the_map_shows_the_place_and_the_facility(window, lost, monkeypatch):  # noqa: F811
    seen = spy_map(monkeypatch)
    image = place_map(window, lost, None)
    view = seen[0]
    assert (image.width(), image.height()) == (1560, 760) and view._legend_rect().isEmpty()
    inside = view.viewport().rect()
    marks = [*view._markers.values(), *view._incidents]
    assert len(marks) == 2 and all(inside.contains(view.mapFromScene(m.pos())) for m in marks)


def test_rounded_coordinates_are_rounded_on_the_map_too(window, lost, monkeypatch):  # noqa: F811
    seen = spy_map(monkeypatch)
    place_map(window, lost, 1)
    from radriskmap.gui.map_view import project
    view = seen[0]
    assert not view._markers and view._incidents[0].pos() == project(32.6, 13.6)
    assert view.mapToScene(view.viewport().rect()).boundingRect().height() > 20_000  # no close view of a rounded place
    html = sheet_html(window, lost, 1)
    assert t("sh_map_rounded") in html and t("sh_map_facility") not in html and "13.61" not in html
    assert t("sh_map_facility") in sheet_html(window, lost, None)


def test_numbers_to_call(window, lost):  # noqa: F811
    assert contacts(window.db) == []
    html = sheet_html(window, lost, None)
    assert all(name in html for name in [t("sh_rpo"), *t("sh_blank")])  # lines to fill in by hand
    window.db.set_setting(CONTACTS_KEY, json.dumps([["Fictional duty room", "+000 00 000"]]))
    html = sheet_html(window, lost, None)
    assert "Fictional duty room" in html and "\u2066+000 00 000\u2069" in html and t("sh_rpo") in html
    assert t("sh_blank")[0] + "</td>" not in html
    text = sheet_document(window, lost, None).toPlainText()
    assert t("sh_sign") in text and t("sh_got") in text


def test_a_closed_incident_has_no_map(window, lost):  # noqa: F811
    window.db.close_incident(lost["id"], "found", "Fictional outcome")
    closed = window.db.incident(lost["id"])
    assert "<img" not in sheet_html(window, closed, None) and t("sh_signed") in sheet_html(window, closed, None)


def test_the_numbers_are_written_in_the_settings(window, qtbot):  # noqa: F811
    from radriskmap.gui.settings_dialog import CALLS, SettingsDialog
    dlg = SettingsDialog(window)
    qtbot.addWidget(dlg)
    assert len(dlg.calls) == CALLS and not any(field.text() for row in dlg.calls for field in row)
    dlg.calls[0][0].setText(" Fictional duty room ")
    dlg.calls[0][1].setText("+000 00 000")
    dlg.calls[2][0].setText("Fictional: civil defence")
    dlg._save()
    assert contacts(window.db) == [("Fictional duty room", "+000 00 000"), ("Fictional: civil defence", "")]
    changes = [a for a in window.db.audit() if a["target"] == CONTACTS_KEY]
    assert len(changes) == 1
    again = SettingsDialog(window)
    qtbot.addWidget(again)
    assert again.calls[1][0].text() == "Fictional: civil defence"
    again._save()  # nothing changed
    assert len([a for a in window.db.audit() if a["target"] == CONTACTS_KEY]) == 1
