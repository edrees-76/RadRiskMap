"""The shared pieces of the form windows and the windows built from them."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QTabWidget,
)
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.gui import i18n
from radriskmap.gui.forms import ErrorLabel, Field, FormScroll


@pytest.fixture(params=["en", "ar"])
def lang(request, qapp):
    before = i18n.language()
    i18n.set_language(request.param)
    qapp.setLayoutDirection(Qt.RightToLeft if request.param == "ar" else Qt.LeftToRight)
    yield request.param
    i18n.set_language(before)
    qapp.setLayoutDirection(Qt.LeftToRight)


@pytest.fixture
def facility(window):  # noqa: F811
    fac = window.db.save(Facility("Fictional form facility", 32.4, 15.1, sources=[Source("Co-60", 5)]))
    window.refresh(select_id=fac.id)
    return fac


def test_field_names_its_input_and_error_takes_no_room(qtbot):
    edit = QLineEdit()
    field = Field("Name:", edit)
    qtbot.addWidget(field)
    assert field.label.buddy() is edit and field.label.text() == "Name"
    error = ErrorLabel()
    qtbot.addWidget(error)
    assert error.isHidden()
    error.setText("wrong")
    assert not error.isHidden()
    error.setText("")
    assert error.isHidden()


def test_clicking_an_inspection_opens_it_for_editing(lang, window, facility, qtbot):  # noqa: F811
    from radriskmap.gui.history_dialogs import InspectionDialog
    for day in ("2026-01-10", "2026-05-20"):
        window.db.save_inspection({"facility_id": facility.id, "date": day, "findings": day})
    dlg = InspectionDialog(window, facility.id)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    assert not dlg.b_del.isEnabled()  # a new inspection: nothing to delete
    for row in (0, 1):
        spot = dlg.table.visualItemRect(dlg.table.item(row, 0)).center()
        qtbot.mouseClick(dlg.table.viewport(), Qt.LeftButton, pos=spot)
        assert dlg.b_del.isEnabled()
        assert dlg.findings.toPlainText() == dlg.rows[row]["findings"]
        assert dlg.findings.toPlainText() in dlg.form_title.text()


def test_facility_form_assesses_while_typing(lang, window, facility, qtbot):  # noqa: F811
    from radriskmap.gui.facility_dialog import FacilityDialog
    dlg = FacilityDialog(facility, window.cfg, window)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    before = dlg.preview.text()
    dlg.security.setCurrentIndex(dlg.security.findData("inadequate"))
    dlg.threat.setCurrentIndex(dlg.threat.findData("high"))
    assert dlg.preview.text() != before
    assert "1" in dlg.sources_title.text()
    for spin in dlg.findChildren(QAbstractSpinBox):  # the number stays readable without arrows
        if spin.property("plain"):
            assert spin.lineEdit().width() > 20
    for column in (1, 3):  # activity and reference date: no digit is cut at the edge of the cell
        cell = dlg.table.cellWidget(0, column)
        edit = cell.lineEdit() if column == 1 else cell
        margins = edit.textMargins()
        room = edit.width() - margins.left() - margins.right() - 8
        assert room >= edit.fontMetrics().horizontalAdvance(edit.text())


def test_a_radionuclide_typed_after_a_click_replaces_the_one_there(window, facility, qtbot):  # noqa: F811
    from radriskmap.gui.facility_dialog import FacilityDialog
    facility.sources = [Source("Co-60", 1.0), Source("Cs-137", 1.0)]
    dlg = FacilityDialog(facility, window.cfg, window)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.activateWindow()
    qtbot.waitUntil(dlg.isActiveWindow)
    first, second = (dlg.table.item(r, 8) for r in (0, 1))
    was = second.text()
    box = dlg.table.cellWidget(0, 0)
    QTest.mouseClick(box.lineEdit(), Qt.LeftButton)
    qtbot.keyClicks(box.lineEdit(), "ir-1")
    assert (first.text(), second.text()) == ("—", was)  # each row shows its own figure while a name is typed
    qtbot.keyClicks(box.lineEdit(), "92")
    dlg.name.setFocus()
    assert dlg._sources()[0].nuclide == "Ir-192"
    assert first.text() not in ("—", was)


def test_the_serial_number_stays_readable_with_little_room(lang, window, facility, qtbot):  # noqa: F811
    """Found while 0.5.1 was prepared: with large text the other columns left it a few pixels."""
    from radriskmap.gui.facility_dialog import COLS, FacilityDialog
    dlg = FacilityDialog(facility, window.cfg, window)
    qtbot.addWidget(dlg)
    dlg.show()
    header, bar = dlg.table.horizontalHeader(), dlg.table.horizontalScrollBar()
    title = dlg.table.fontMetrics().horizontalAdvance(i18n.tr(COLS[6]))
    dlg.resize(dlg.minimumWidth(), dlg.height())
    qtbot.waitUntil(lambda: bar.maximum() > 0)  # what has no room is reached by scrolling
    narrow = header.sectionSize(6)
    assert narrow > title
    dlg.resize(dlg.minimumWidth() + 700, dlg.height())
    qtbot.waitUntil(lambda: bar.maximum() == 0)
    assert header.sectionSize(6) > narrow and header.length() == dlg.table.viewport().width()


def test_settings_keep_their_values_and_scroll_only_the_long_tab(lang, window, qtbot):  # noqa: F811
    from radriskmap.gui.settings_dialog import SettingsDialog
    dlg = SettingsDialog(window)
    qtbot.addWidget(dlg)
    assert dlg.config() == window.cfg and dlg.plan_config() == dlg.plan_start
    dlg.findChild(QTabWidget).setCurrentIndex(1)
    dlg.resize(dlg.width(), 420)
    dlg.show()
    qtbot.waitExposed(dlg)
    area = dlg.findChild(FormScroll)
    qtbot.waitUntil(lambda: area.verticalScrollBar().maximum() > 0)
    for spin in dlg.cat.values():  # scrolled, never squeezed
        assert spin.height() >= spin.minimumSizeHint().height()


def test_incident_form_fits_its_window(lang, window, facility, qtbot):  # noqa: F811
    from radriskmap.gui.incident_dialogs import ReportIncidentDialog
    dlg = ReportIncidentDialog(window, facility.id)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    assert dlg.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
    assert all(label.buddy() for label in dlg.findChildren(QLabel, "FieldLabel")
               if label.text() and label.parent().layout().itemAt(1).widget())


def test_dates_keep_their_order_in_arabic(window, facility, qtbot):  # noqa: F811
    from radriskmap.gui.auth_dialogs import AuditDialog
    i18n.set_language("ar")
    try:
        dlg = AuditDialog(window.session)
        qtbot.addWidget(dlg)
        cell = dlg.table.item(0, 0).text()
        assert date.today().isoformat() in cell and not cell[0].isdigit()  # led by a direction mark
    finally:
        i18n.set_language("en")


@pytest.fixture
def said(monkeypatch):
    """The messages shown, and the answer given to a question."""
    class Said(list):
        answer = QMessageBox.No
    out = Said()
    for name in ("question", "information", "warning"):
        monkeypatch.setattr(QMessageBox, name, lambda parent, title, text, *more: (out.append(text), out.answer)[1])
    return out


def test_a_new_facility_has_no_place_until_one_is_given(lang, window, said, qtbot):  # noqa: F811
    from radriskmap import geo
    from radriskmap.gui.facility_dialog import FacilityDialog
    dlg = FacilityDialog(None, window.cfg, window)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.name.setText("Fictional")
    assert dlg.lat.text().strip() == "" and dlg.city.currentText() == ""
    dlg._accept()
    assert said == [i18n.tr("fd_no_place")] and dlg.isVisible()
    for field, text in ((dlg.lat, "32,37"), (dlg.lon, "15.09")):
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, text)
    assert (dlg.lat.value(), dlg.lon.value()) == (32.37, 15.09)
    assert dlg.city.currentText() == geo.nearest_city(32.37, 15.09, lang)
    dlg.city.lineEdit().textEdited.emit("")  # written by hand: it no longer follows the place
    dlg.city.setCurrentText("")
    dlg.lat.setValue(32.8)
    assert dlg.city.currentText() == ""
    dlg._accept()
    assert said[1:] == [i18n.tr("fd_no_city")] and dlg.isVisible()
    said.answer = QMessageBox.Yes
    dlg._accept()
    assert dlg.result_facility.city == "" and not dlg.isVisible()


def test_a_registered_source_is_named_before_it_is_removed(lang, window, said, qtbot):  # noqa: F811
    from radriskmap.gui.facility_dialog import FacilityDialog
    fac = window.db.save(Facility("Fictional", 32.4, 15.1, sources=[Source("Co-60", 5, serial="SN-1"),
                                                                    Source("Ir-192", 5, serial="SN-2")]))
    dlg = FacilityDialog(fac, window.cfg, window)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.table.clearSelection()
    dlg.table.setCurrentCell(-1, -1)
    dlg._remove_row()  # no row was chosen: the last one is not taken for it
    assert dlg.table.rowCount() == 2 and said == [i18n.tr("fd_pick_source")]
    dlg.table.setCurrentCell(0, 0)
    dlg._remove_row()
    assert dlg.table.rowCount() == 2 and "Co-60 SN-1" in said[-1] and "SN-2" not in said[-1]
    said.answer = QMessageBox.Yes
    dlg._remove_row()
    assert [s.serial for s in dlg._sources()] == ["SN-2"]
    dlg._add_row(Source("Cs-137", 1))
    asked = len(said)
    dlg.table.setCurrentCell(1, 0)
    dlg._remove_row()  # added by mistake a moment ago: nothing to ask
    assert [s.serial for s in dlg._sources()] == ["SN-2"] and len(said) == asked
