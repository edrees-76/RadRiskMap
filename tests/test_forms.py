"""The shared pieces of the form windows and the windows built from them."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractSpinBox, QLabel, QLineEdit, QScrollArea, QTabWidget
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
        edit = dlg.table.cellWidget(0, column).lineEdit()
        margins = edit.textMargins()
        room = edit.width() - margins.left() - margins.right() - 8
        assert room >= edit.fontMetrics().horizontalAdvance(edit.text())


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
