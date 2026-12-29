"""The map shows what the list shows, and a disabled button says why."""
import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QStyleOptionViewItem, QToolButton
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.gui.i18n import counted, tr


@pytest.fixture
def three(window):  # noqa: F811
    db = window.db
    big = db.save(Facility("Fictional big", 32.5, 13.5, city="Alpha", sources=[Source("Co-60", 1000)]))
    small = db.save(Facility("Fictional small", 32.1, 20.1, city="Beta", sources=[Source("Cs-137", 0.0001)]))
    empty = db.save(Facility("Fictional empty", 27.0, 14.4, city="Beta"))
    window.refresh()
    window.tabs.setCurrentWidget(window.map)
    return big, small, empty


def on_map(window):  # noqa: F811
    return {fid for fid, m in window.map._markers.items() if m.isVisible()}


def in_list(window):  # noqa: F811
    from PySide6.QtCore import Qt
    return {window.table.item(r, 0).data(Qt.UserRole) for r in range(window.table.rowCount())
            if not window.table.isRowHidden(r)}


def test_the_map_shows_what_the_list_shows(window, three):  # noqa: F811
    big, small, empty = three
    window.table.clearSelection()
    window.select_facility(None)
    assert on_map(window) == in_list(window) == {big.id, small.id, empty.id} and window.filter_strip.isHidden()
    window.set_quick_filter("unranked")
    assert on_map(window) == in_list(window) == {empty.id}
    assert not window.filter_strip.isHidden() and counted(3, "facility") in window.filter_label.text()
    window.refresh()  # the filter stays, and so does what the map leaves out
    assert on_map(window) == {empty.id}
    window.set_quick_filter("all")
    window.filter.setText("beta")
    assert on_map(window) == in_list(window) == {small.id, empty.id}
    window.filter.setText("nowhere")
    assert not on_map(window) and window.filter_label.text() == tr("filter_none")
    window.tabs.setCurrentWidget(window.dashboard)
    assert window.filter_strip.isHidden()
    window.tabs.setCurrentWidget(window.map)
    window.filter_strip.findChild(QPushButton).click()
    assert len(on_map(window)) == 3 and window.filter_strip.isHidden() and not window.filter.text()


def test_the_selected_facility_stays_on_the_map(window, three):  # noqa: F811
    big, small, empty = three
    window.set_quick_filter("unranked")
    window.select_facility(big.id)  # from the search box, for example
    assert on_map(window) == {big.id, empty.id}
    window.select_facility(empty.id)
    assert on_map(window) == {empty.id}


def test_the_rings_of_the_plan_come_with_their_facilities(window, three):  # noqa: F811
    big, small, empty = three
    window.set_quick_filter("unranked")
    window.mark_due([big.id, small.id])
    assert {big.id, small.id} <= on_map(window) and window.filter_strip.isHidden()
    assert not window.due_strip.isHidden() and counted(2, "facility") in window.due_label.text()


def silent(root):
    """The disabled buttons on screen that do not say why."""
    return [b.text() for kind in (QPushButton, QToolButton) for b in root.findChildren(kind)
            if b.isVisible() and not b.isEnabled() and (b.toolTip() in ("", b.text().strip()))]


@pytest.mark.parametrize("role, read_only", [("admin", False), ("viewer", False), ("admin", True)])
def test_a_disabled_button_says_why(window, three, qtbot, role, read_only):  # noqa: F811
    from radriskmap.gui.facility_details import FacilityDetailsDialog
    from radriskmap.gui.feedback_dialogs import FeedbackRegister
    from radriskmap.gui.history_dialogs import HistoryDialog, InspectionDialog
    from radriskmap.gui.overlay_dialog import OverlayDialog
    from radriskmap.gui.whatif_dialog import WhatIfDialog
    window.session.user.role, window.session.read_only = role, read_only
    window._apply_permissions()
    window.select_facility(None)
    assert not silent(window)
    if role == "viewer":
        assert window.top_bar.emergency.toolTip() == tr("why_edit") != window.why_not("export")
    if read_only:
        assert window.top_bar.emergency.toolTip() == tr("why_read_only")
    big = three[0]
    window.select_facility(big.id)
    assert not silent(window)
    for show in (window.show_actions, window.show_plan, window.show_incidents, window.show_review, window.show_report):
        show()
        assert not silent(window), show.__name__
    for make in (lambda: HistoryDialog(window, None), lambda: HistoryDialog(window, three[2].id),
                 lambda: InspectionDialog(window, big.id), lambda: OverlayDialog(window),
                 lambda: WhatIfDialog(window, big.id), lambda: FeedbackRegister(window),
                 lambda: FacilityDetailsDialog(window, big.id)):
        dlg = make()
        qtbot.addWidget(dlg)
        dlg.show()
        assert not silent(dlg), type(dlg).__name__
        dlg.hide()


def test_another_theme_or_language_keeps_what_was_chosen(window, three, qtbot):  # noqa: F811
    """The main window is made again: same filters, facility, cordon, part of the map and open report."""
    from radriskmap.gui import app
    from radriskmap.gui.incident_dialogs import ReportIncidentDialog
    big, small, empty = three
    window.filter.setText("beta")
    window.level_filter.setCurrentIndex(window.level_filter.findData("unranked"))
    window.cordon.setCurrentIndex(2)
    window.select_facility(small.id)
    window.map.center_on(small)
    window.map.zoom_by(3)
    window.map._settle()
    window.report_incident()
    report = window.findChild(ReportIncidentDialog)
    report.kind.buttons()[1].setChecked(True)
    report.where_note.setText("Fictional road")
    report.circumstances.setPlainText("Fictional text")
    report.lat.lineEdit().setText("32.2")
    scale, centre = window.map.transform().m11(), window.map.mapToScene(window.map.viewport().rect().center())
    new = app.MainWindow(window.session, window.settings)
    new._closing_for = "rebuild"
    qtbot.addWidget(new)
    new.setGeometry(window.geometry())
    new.restore_pages(window)
    new.show()
    try:
        assert new.filter.text() == "beta" and new.level_filter.currentData() == "unranked"
        assert new.selected_id() == small.id and new.cordon.currentIndex() == 2
        assert on_map(new) == {small.id, empty.id}
        qtbot.waitUntil(lambda: new.findChild(ReportIncidentDialog).isVisible(), timeout=2000)
        moved = new.findChild(ReportIncidentDialog)
        assert moved.where_note.text() == "Fictional road" and moved.circumstances.toPlainText() == "Fictional text"
        assert moved.kind.checkedId() == report.kind.checkedId() and moved.src().id == report.src().id
        assert moved.lat.value() == 32.2
        there = new.map.mapToScene(new.map.viewport().rect().center())
        assert new.map.transform().m11() == pytest.approx(scale) and (there - centre).manhattanLength() * scale < 6
        moved.close()
    finally:
        report.close()
        new.idle.stop()


def seen(view, fid):
    """The facility is on the visible part of the map and not under the legend."""
    at = view.mapFromScene(view._markers[fid].pos())
    return view.viewport().rect().contains(at) and not view._legend_rect().contains(at.toPointF())


def test_the_plan_is_shown_where_its_facilities_are(window, three):  # noqa: F811
    big, small, empty = three
    near = window.db.save(Facility("Fictional neighbour", 32.15, 20.2, city="Beta"))
    far = window.db.save(Facility("Fictional far", 22.3, 24.6))
    window.refresh()
    view = window.map
    view.fit_country()
    whole = view.transform().m11()
    view.fit_facilities([small.id])
    assert view.transform().m11() > 20 * whole and seen(view, small.id)
    view.fit_facilities([big.id, small.id, empty.id])
    assert all(seen(view, f.id) for f in three)
    view.fit_facilities([big.id, far.id])  # spread over the country
    assert view.transform().m11() == pytest.approx(whole)
    # from another page: the map gets its size, beside list and details, only when it is shown
    window.tabs.setCurrentWidget(window.dashboard)
    QTest.qWait(50)
    window.tabs.setCurrentWidget(window.map)
    view.fit_facilities([small.id, near.id])
    QTest.qWait(200)
    assert seen(view, small.id) and seen(view, near.id)
    window.tabs.setCurrentWidget(window.dashboard)
    QTest.qWait(50)
    window.tabs.setCurrentWidget(window.map)
    window.select_facility(near.id)
    QTest.qWait(200)
    off = view.mapFromScene(view._markers[near.id].pos()) - view.viewport().rect().center()
    assert abs(off.x()) < 3 and abs(off.y()) < 3


def test_the_plan_stays_in_view_when_the_map_is_drawn_before_it_has_its_size(window, three):  # noqa: F811
    """On a slow computer the first drawing can come before the list and the details take their place."""
    small = three[1]
    near = window.db.save(Facility("Fictional neighbour", 32.15, 20.2, city="Beta"))
    window.refresh()
    view = window.map
    window.tabs.setCurrentWidget(window.dashboard)
    QTest.qWait(50)
    window.tabs.setCurrentWidget(window.map)
    view.fit_facilities([small.id, near.id])
    view.repaint()
    wide = view.width()
    view.resize(wide // 2, view.height())
    assert seen(view, small.id) and seen(view, near.id)
    view.repaint()
    view.resize(wide, view.height())
    assert seen(view, small.id) and seen(view, near.id)
    # one facility: its scale is kept, and it stays in the middle
    view.zoom_to(small)
    view.repaint()
    scale = view.transform().m11()
    view.resize(wide // 2, view.height())
    off = view.mapFromScene(view._markers[small.id].pos()) - view.viewport().rect().center()
    assert view.transform().m11() == scale and abs(off.x()) < 3 and abs(off.y()) < 3
    # a view that the user has moved is left alone
    view._zoom_step(2.0, view.viewport().rect().center().toPointF())
    place, scale = view._view_key()[1:], view.transform().m11()
    view.resize(wide, view.height())
    assert view.transform().m11() == scale and view._view_key()[1:] == place


def test_the_reasons_follow_the_four_steps(window, three):  # noqa: F811
    from radriskmap.gui.help_dialogs import breakdown_html, t
    html = breakdown_html(three[0], window.cfg)
    places = [html.index(t(k)) for k in ("m_s1", "m_s2", "m_s3", "m_s4")]
    assert places == sorted(places)


class Recorder(QPainter):
    """A painter that remembers the texts it was given."""

    def __init__(self, device):
        super().__init__(device)
        self.texts = []

    def drawText(self, *args):  # noqa: N802
        self.texts.append(args[-1])
        super().drawText(*args)


def test_the_dots_of_a_cut_name_stand_at_its_end(window, three):  # noqa: F811
    """An Arabic name that was cut in the English list had its "…" in front of it."""
    window.table.item(0, 0).setText("مركز العلاج بالأشعة " * 6)
    image = QImage(260, 60, QImage.Format.Format_ARGB32)
    option = QStyleOptionViewItem()
    option.initFrom(window.table)
    option.rect, option.widget = QRect(0, 0, 260, 60), window.table
    painter = Recorder(image)
    window.table.itemDelegate().paint(painter, option, window.table.model().index(0, 0))
    painter.end()
    [cut] = [text for text in painter.texts if "…" in text]
    assert cut.startswith("\u2068") and cut.endswith("\u2069")  # a direction of its own
