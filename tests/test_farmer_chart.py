"""The Farmer chart: many facilities at one place are one bubble with their number."""
from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig, assess
from radriskmap.gui import i18n
from radriskmap.gui.farmer_chart import CROWD, FarmerChart


@pytest.fixture(params=["en", "ar"])
def lang(request):
    QApplication.instance() or QApplication([])
    old = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(old)


def alike(n: int):
    """Facilities with the same likelihood and consequence, the last with the highest A/D."""
    facilities = [Facility(f"Lab & store {i}", 32.0, 13.0, id=i, sources=[
        Source("Co-60", 1 + i / 100, ref_date=date(2025, 1, 1))]) for i in range(1, n + 1)]
    items = [(f, assess(f)) for f in facilities]
    assert len({(r.likelihood, r.consequence) for _, r in items}) == 1
    return items


def drawn(items, numbers: bool = False) -> FarmerChart:
    chart = FarmerChart(numbers=numbers)
    chart.resize(800, 500)
    chart.set_data(items, RiskConfig())
    chart.grab()
    return chart


def test_a_few_stand_side_by_side_and_many_are_a_bubble(lang):
    few = drawn(alike(CROWD))._spots
    assert [len(s.facilities) for s in few] == [1] * CROWD
    assert len({(round(s.centre.x()), round(s.centre.y())) for s in few}) == CROWD  # none hides another
    [bubble] = drawn(alike(CROWD + 1))._spots
    assert len(bubble.facilities) == CROWD + 1 and bubble.radius > few[0].radius
    [alone] = drawn(alike(1), numbers=True)._spots  # on paper every place has its number
    assert len(alone.facilities) == 1 and alone.radius <= bubble.radius


def test_a_click_on_a_bubble_gives_the_names_with_the_highest_first(lang):
    chart = drawn(alike(9))
    chosen = []
    chart.facilityClicked.connect(chosen.append)
    where = chart._spots[0].centre
    none = Qt.MouseButton.NoButton
    chart.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, where, chart.mapToGlobal(QPointF(where)), none, none,
                                     Qt.KeyboardModifier.NoModifier))
    assert i18n.counted(9, "facility") in chart.toolTip()
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=where.toPoint())
    names = [a.text() for a in chart.menu.actions()]
    assert names == [f"Lab && store {i}" for i in range(9, 0, -1)] and not chosen
    chart.menu.actions()[2].trigger()
    assert chosen == [7]
    chart.menu.close()


def test_a_long_list_of_names_is_one_column(lang, qtbot):
    """Side by side, the columns ran from the left in Arabic too, and over the edge of the screen."""
    from radriskmap.gui import theme
    app = QApplication.instance()
    before = app.styleSheet()
    app.setStyleSheet(theme.style_sheet())
    try:
        chart = drawn(alike(80))
        qtbot.addWidget(chart)
        chart.show()
        QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=chart._spots[0].centre.toPoint())
        menu = chart.menu
        assert len(menu.actions()) == 80 and len({menu.actionGeometry(a).x() for a in menu.actions()}) == 1
        assert menu.height() <= menu.screen().geometry().height()
        menu.close()
    finally:
        app.setStyleSheet(before)


def test_a_click_on_a_single_facility_shows_it_at_once(lang):
    chart = drawn(alike(2))
    chosen = []
    chart.facilityClicked.connect(chosen.append)
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=chart._spots[1].centre.toPoint())
    assert chosen == [chart._spots[1].facilities[0][0].id] and chart.menu is None
    chart.select(chosen[0])
    chart.grab()  # drawn with its name beside it
