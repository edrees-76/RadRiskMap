"""The response plan: the whole table at every text size, and a map that shows what the lists say."""
import pytest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox
from test_forms import lang  # noqa: F401  (fixture)
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import CORDONS
from radriskmap.gui import theme
from radriskmap.gui.i18n import tr
from radriskmap.gui.map_view import project
from radriskmap.gui.response_dialog import ResponseDialog


@pytest.fixture
def facility(window):  # noqa: F811
    fac = window.db.save(Facility("Fictional field office", 30.42, 18.58, sources=[Source("Co-60", 5)]))
    window.refresh(select_id=fac.id)
    return fac


@pytest.mark.parametrize("size", [100, 115, 130])
def test_no_row_is_cut(window, facility, qtbot, size):  # noqa: F811
    """Found in the simulation: at 115 % the police row was cut in half."""
    app = QApplication.instance()
    theme.set_scale(size)
    theme.apply(app)
    try:
        dlg = ResponseDialog(window, facility)
        qtbot.addWidget(dlg)
        dlg.show()
        qtbot.waitExposed(dlg)
        assert dlg.resp.rowCount() == 4  # three kinds, and a nearer hospital without a name
        for table in (dlg.resp, dlg.stage):
            last = table.visualItemRect(table.item(table.rowCount() - 1, 0))
            assert table.verticalScrollBar().maximum() == 0 and last.bottom() < table.viewport().height()
        names = [dlg.resp.item(r, 1).text() for r in range(4)]
        assert names.count(tr("unnamed_check")) == 1 and all(names)
    finally:
        theme.set_scale(100)
        theme.apply(app)


def test_places_no_main_road_leads_to_are_still_named(window, qtbot):  # noqa: F811
    """The nearest road here is a short one that joins no other: the table was empty."""
    fac = window.db.save(Facility("Fictional pump station", 30.5, 18.57, sources=[Source("Co-60", 5)]))
    window.refresh(select_id=fac.id)
    dlg = ResponseDialog(window, fac)
    qtbot.addWidget(dlg)
    assert not dlg.responders
    kinds = [dlg.resp.item(r, 0).text() for r in range(dlg.resp.rowCount())]
    assert [k for k in kinds if k] == [tr("near_hospital"), tr("near_fire_station"), tr("near_police")]
    assert all(dlg.resp.item(r, 1).text() and dlg.resp.item(r, 2).text() == "—" for r in range(len(kinds)))


def test_the_cordon_list_names_the_ring_on_the_map(window, facility, qtbot):  # noqa: F811
    """Found in the simulation: "No cordon" stood above a map with a cordon drawn on it."""
    dlg = ResponseDialog(window, facility)
    qtbot.addWidget(dlg)
    for metres in CORDONS.values():
        dlg.cordon.setCurrentIndex(dlg.cordon.findData(metres))
        assert window.cordon.currentData() == metres and window.map._cordons
    window.cordon.setCurrentIndex(0)
    assert not window.map._cordons


def test_the_plan_is_drawn_beside_the_legend(lang, window, qtbot):  # noqa: F811
    fac = window.db.save(Facility("Fictional clinic", 32.1195, 20.0735, sources=[Source("Cs-137", 5)]))
    window.refresh(select_id=fac.id)
    dlg = ResponseDialog(window, fac)
    qtbot.addWidget(dlg)
    view = window.map
    assert len(dlg.points) == 3
    legend = view._legend_rect()
    for p in dlg.points:
        spot = view.viewportTransform().map(project(p.lat, p.lon))
        assert not legend.contains(spot) and view.viewport().rect().contains(spot.toPoint())


def test_the_cordon_list_shows_its_distance(window, qtbot):  # noqa: F811
    """Above the map the end of "Suspected RDD (dirty bomb) — 400 m" was cut: the distance itself."""
    box = window.cordon
    window.resize(1500, 860)
    window.show()
    qtbot.waitExposed(window)
    for i in range(box.count()):
        box.setCurrentIndex(i)
        option = QStyleOptionComboBox()
        box.initStyleOption(option)
        room = box.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                          QStyle.SubControl.SC_ComboBoxEditField, box).width()
        assert box.fontMetrics().horizontalAdvance(box.currentText()) <= room
        assert box.currentText() in box.toolTip()
