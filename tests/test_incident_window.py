"""The window that reports a lost or stolen source: nothing is chosen for the user."""
from datetime import date

import pytest
from PySide6.QtCore import QPoint, Qt
from test_forms import lang  # noqa: F401  (fixture)
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.gui.i18n import enum
from radriskmap.gui.incident_dialogs import ReportIncidentDialog, t


@pytest.fixture
def places(window):  # noqa: F811
    """One facility with a single source, one with two."""
    one = window.db.save(Facility("Fictional clinic", 32.1, 20.1, sources=[
        Source("Ir-192", 100, serial="IR-1", ref_date=date(2026, 1, 1))]))
    two = window.db.save(Facility("Fictional plant", 32.8, 13.1, sources=[
        Source("Cs-137", 5, serial="CS-1"), Source("Am-241", 2, serial="AM-1")]))
    window.refresh()
    return one, two


def opened(window):  # noqa: F811
    return window.findChild(ReportIncidentDialog)


def test_nothing_is_chosen_for_the_user(lang, window, places, qtbot):  # noqa: F811
    """Found in the simulation: opened from the red button with no facility selected, the window named
    the first facility of the list, its first source and "stolen": one click declared a false theft."""
    assert window.selected_id() is None
    window.a_report_incident.trigger()
    dlg = opened(window)
    assert dlg.fac() is None and dlg.src() is None and dlg.kind.checkedButton() is None
    assert dlg.facility.currentText() == "" and dlg.facility.placeholderText() == t("rep_choose_facility")
    assert not dlg.source.isEnabled() and not dlg.place_card.isEnabled() and not dlg.ok.isEnabled()
    assert dlg.lat.text() == dlg.lon.text() == ""
    for what in ("rep_facility", "rep_source", "rep_kind"):
        assert t(what).rstrip(":") in dlg.left.text()
    dlg.accept()  # Enter must not do what the button does not
    assert dlg.isVisible() and window.db.incidents() == []

    one, two = places
    dlg.facility.setCurrentIndex(dlg.facility.findData(two.id))
    assert dlg.src() is None and t("rep_source").rstrip(":") in dlg.left.text()  # two sources: which one?
    assert t("rep_facility").rstrip(":") not in dlg.left.text()
    dlg.facility.setCurrentIndex(dlg.facility.findData(one.id))
    assert dlg.src().serial == "IR-1"  # the only one there is
    assert (dlg.lat.value(), dlg.lon.value()) == (32.1, 20.1) and dlg.lat.text().startswith("32.1")
    assert not dlg.ok.isEnabled()
    dlg.kind.buttons()[1].click()
    assert dlg.ok.isEnabled() and dlg.left.text() == ""
    qtbot.mouseClick(dlg.ok, Qt.LeftButton)
    incident = window.db.incidents()[0]
    assert (incident["facility"], incident["serial"]) == ("Fictional clinic", "IR-1")
    assert enum(incident["kind"]) == dlg.kind.buttons()[1].text()


def test_the_selected_facility_is_kept(window, places):  # noqa: F811
    window.select_facility(places[1].id)
    window.a_report_incident.trigger()
    dlg = opened(window)
    assert dlg.fac().id == places[1].id and dlg.src() is None and not dlg.ok.isEnabled()
    dlg.reject()


@pytest.mark.parametrize("end", ["click", "esc", "page", "again"])
def test_the_window_steps_aside_while_a_place_is_picked(window, places, qtbot, end):  # noqa: F811
    """It covered 94 % of the map while the user was asked to click on it."""
    window.select_facility(places[0].id)
    window.a_report_incident.trigger()
    dlg = opened(window)
    dlg.circumstances.setPlainText("typed before")
    dlg.kind.buttons()[0].click()
    qtbot.mouseClick(dlg.pick, Qt.LeftButton)
    assert not dlg.isVisible() and window.map.picking() and window.map.hint.isVisible()
    assert window.map.hint.text() == t("pick_status")
    if end == "click":
        qtbot.mouseClick(window.map.viewport(), Qt.LeftButton, pos=QPoint(200, 200))
        assert dlg.where.currentData() is None and dlg.lat.isEnabled()
        assert (dlg.lat.value(), dlg.lon.value()) != (32.1, 20.1)
    elif end == "esc":
        qtbot.keyClick(window.map, Qt.Key_Escape)
    elif end == "page":
        window.tabs.setCurrentWidget(window.farmer)
    else:
        window.a_report_incident.trigger()
    assert dlg.isVisible() and not window.map.picking() and not window.map.hint.isVisible()
    assert opened(window) is dlg and dlg.circumstances.toPlainText() == "typed before"
    if end != "click":
        assert (dlg.lat.value(), dlg.lon.value()) == (32.1, 20.1)
    dlg.reject()


def test_a_typed_place_is_not_replaced_by_choosing_the_source(window, places, qtbot):  # noqa: F811
    """Found when the simulation was repeated: the source chosen last put the place back to the facility,
    without a word, and the response plan was made for the wrong place."""
    one, two = places
    window.select_facility(two.id)
    window.a_report_incident.trigger()
    dlg = opened(window)
    other = dlg.where.count() - 1
    dlg.where.setCurrentIndex(other)
    for box, typed in ((dlg.lat, "30,43"), (dlg.lon, "19.73")):
        box.selectAll()
        qtbot.keyClicks(box, typed)
    dlg.source.setCurrentIndex(1)
    assert dlg.where.currentData() is None and dlg.lat.isEnabled()
    assert (dlg.lat.value(), dlg.lon.value()) == (30.43, 19.73)
    dlg.facility.setCurrentIndex(dlg.facility.findData(one.id))  # the wrong facility was named
    assert (dlg.lat.value(), dlg.lon.value()) == (30.43, 19.73) and dlg.where.currentData() is None
    dlg.kind.buttons()[1].click()
    dlg.accept()
    incident = window.db.incidents()[0]
    assert (incident["lat"], incident["lon"], incident["serial"]) == (30.43, 19.73, "IR-1")


def test_a_place_nobody_typed_follows_the_facility(window, places):  # noqa: F811
    one, two = places
    window.select_facility(two.id)
    window.a_report_incident.trigger()
    dlg = opened(window)
    dlg.where.setCurrentIndex(dlg.where.count() - 1)  # other coordinates, but none typed
    dlg.facility.setCurrentIndex(dlg.facility.findData(one.id))
    assert (dlg.lat.value(), dlg.lon.value()) == (32.1, 20.1)
    dlg.reject()


def test_the_window_is_never_larger_than_the_screen(window, places):  # noqa: F811
    window.a_report_incident.trigger()
    dlg = opened(window)
    room = dlg.screen().availableSize()
    dlg.hide()
    dlg.resize(room.width() + 500, room.height() + 500)
    dlg.show()
    assert dlg.width() <= room.width() and dlg.height() <= room.height()
    dlg.reject()


def test_esc_ends_picking_a_new_facility(window, qtbot):  # noqa: F811
    window.pick_on_map()
    assert window.map.picking() and window.map.hint.isVisible()
    qtbot.keyClick(window.map, Qt.Key_Escape)
    assert not window.map.picking() and not window.map.hint.isVisible()
    assert window.db.facilities() == []
