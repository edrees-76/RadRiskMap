"""The map answers zoom, drag and hover at once, and ends on the same picture as a fresh drawing."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainterPath, QWheelEvent
from PySide6.QtWidgets import QApplication

from radriskmap.core.model import Facility
from radriskmap.core.risk import FacilityRisk
from radriskmap.geo.roads import network
from radriskmap.gui import map_view as mv
from radriskmap.gui import road_layer

TRIPOLI = mv.project(32.85, 13.2)


@pytest.fixture
def view(qtbot):
    v = mv.RiskMapView()
    qtbot.addWidget(v)
    v.resize(700, 500)
    fac = Facility(name="A", city="T", lat=32.85, lon=13.2)
    fac.id = 7
    v.set_facilities([(fac, FacilityRisk(1.0, 2, 3, 3, "high"))])
    v.show()
    v.fit_country()
    v.viewport().repaint()
    return v


def go_to(v, scale):
    v.resetTransform()
    v.scale(scale, scale)
    v.centerOn(TRIPOLI)
    v._view_changed()
    v.viewport().repaint()


def wheel(v, delta, x=0, at=None):
    pos = QPointF(at or v.viewport().rect().center())
    QApplication.sendEvent(v.viewport(), QWheelEvent(
        pos, QPointF(v.viewport().mapToGlobal(pos.toPoint())), QPoint(), QPoint(x, delta),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))


def mouse(v, kind, pos, button, buttons):
    QApplication.sendEvent(v.viewport(), QMouseEvent(
        kind, QPointF(pos), QPointF(v.viewport().mapToGlobal(pos)), button, buttons, Qt.NoModifier))


def test_wheel_stretches_the_picture_then_draws_once(view, qtbot, monkeypatch):
    drawn = []
    render = view._render_scene
    monkeypatch.setattr(view, "_render_scene", lambda: (drawn.append(1), render()))
    go_to(view, 0.003)
    qtbot.wait(20)
    drawn.clear()
    wheel(view, 120)
    view.viewport().repaint()
    assert view._moving and not drawn  # the old picture is on screen, nothing was drawn again
    qtbot.waitUntil(lambda: not view._moving, timeout=2000)
    qtbot.wait(50)
    assert drawn == [1]
    assert view._cache_key == view._view_position()


def test_picture_after_zooming_equals_a_fresh_drawing(view, qtbot):
    go_to(view, 0.003)
    for _ in range(3):
        wheel(view, 120)
        view.viewport().repaint()
    qtbot.waitUntil(lambda: not view._moving, timeout=2000)
    view.viewport().repaint()
    after = view._cache.toImage()
    view._cache = None
    view.viewport().repaint()
    assert view._cache.toImage() == after


def test_drag_follows_the_mouse_and_refreshes_grid_after(view, qtbot):
    go_to(view, 0.003)
    start = view.viewport().rect().center() + QPoint(120, 60)
    before = view.mapToScene(start)
    mouse(view, QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton)
    mouse(view, QEvent.MouseMove, start + QPoint(-80, 40), Qt.NoButton, Qt.LeftButton)
    assert view._moving
    moved = view.mapToScene(start + QPoint(-80, 40))
    assert abs(moved.x() - before.x()) * 0.003 < 1.5 and abs(moved.y() - before.y()) * 0.003 < 1.5
    mouse(view, QEvent.MouseButtonRelease, start + QPoint(-80, 40), Qt.LeftButton, Qt.NoButton)
    qtbot.waitUntil(lambda: not view._moving, timeout=2000)
    lat_top, _ = mv.unproject(view.mapToScene(QPoint(0, 0)))
    assert max(view._grid_lats) <= lat_top < max(view._grid_lats) + view._grid_step


def test_a_change_while_moving_is_drawn_after_the_pause(view, qtbot):
    go_to(view, 0.003)
    wheel(view, 120)
    view.set_facilities([])
    qtbot.waitUntil(lambda: not view._moving, timeout=2000)
    view.viewport().repaint()
    c = view.mapFromScene(TRIPOLI)
    dpr = view.viewport().devicePixelRatioF()
    colour = view._cache.toImage().pixelColor(round(c.x() * dpr), round(c.y() * dpr))
    assert colour != QColor(mv.LEVEL_COLORS["high"])


def test_wheel_small_steps_sideways_and_limits(view):
    go_to(view, 0.003)
    wheel(view, 0, x=120)  # sideways scrolling is not a zoom
    assert view.transform().m11() == pytest.approx(0.003)
    for _ in range(8):  # a touch pad: eight small steps make one notch
        wheel(view, 15)
    assert view.transform().m11() == pytest.approx(0.003 * mv.ZOOM_STEP)
    for _ in range(80):
        wheel(view, 120)
    assert view.transform().m11() == pytest.approx(mv.SCALE_RANGE[1])


def test_zoom_buttons_and_keys_keep_the_centre(view, qtbot):
    go_to(view, 0.003)
    qtbot.mouseClick(view.zoom_in_button, Qt.LeftButton)
    assert view.transform().m11() == pytest.approx(0.003 * mv.ZOOM_STEP)
    c = view.mapFromScene(TRIPOLI) - view.viewport().rect().center()
    assert c.manhattanLength() <= 4
    qtbot.mouseClick(view.zoom_out_button, Qt.LeftButton)
    qtbot.keyClick(view, Qt.Key_Plus)
    qtbot.keyClick(view, Qt.Key_Minus)
    assert view.transform().m11() == pytest.approx(0.003)


@pytest.mark.parametrize("direction", [Qt.LeftToRight, Qt.RightToLeft])
def test_wheel_keeps_the_place_under_the_mouse(view, direction):
    view.setLayoutDirection(direction)
    go_to(view, 0.003)
    at = QPoint(160, 390)
    place = view.mapToScene(at)
    for delta in (120, 120, 120, -120, 120):
        wheel(view, delta, at=at)
    assert (view.mapFromScene(place) - at).manhattanLength() <= 4


@pytest.mark.parametrize("scale", [0.0006, 0.002, 0.008, 0.02, 0.1])
def test_roads_are_drawn_at_every_zoom(view, scale):
    go_to(view, scale)
    with_roads = view._cache.toImage()
    view.set_layer("roads", False)
    view._cache = None
    view.viewport().repaint()
    without = view._cache.toImage()
    different = sum(with_roads.pixel(x, y) != without.pixel(x, y)
                    for x in range(0, without.width(), 3) for y in range(0, without.height(), 3))
    assert different > 100


def test_hover_finds_the_facility_but_never_searches_the_roads(view, monkeypatch):
    go_to(view, 0.01)
    searched = []
    item_at = view.itemAt
    monkeypatch.setattr(view, "itemAt", lambda p: (searched.append(p), item_at(p))[1])
    c = view.mapFromScene(TRIPOLI)
    mouse(view, QEvent.MouseMove, c + QPoint(150, 90), Qt.NoButton, Qt.NoButton)
    view.viewport().repaint()
    assert not searched and view._hover_fid is None
    mouse(view, QEvent.MouseMove, c + QPoint(8, 5), Qt.NoButton, Qt.NoButton)
    assert view._hover_fid == 7 and view.viewport().cursor().shape() == Qt.PointingHandCursor
    assert all(it.shape().isEmpty() for it in view._road_tiles(2))


# ---------------------------------------------------------------- roads
def test_path_from_arrays_is_the_same_as_drawing_it():
    path = road_layer.to_path(np.array([True, False, False, True, False]),
                              np.array([0.0, 5, 9, 20, 30]), np.array([0.0, -2, 7.5, 1, 1]))
    expected = QPainterPath(QPointF(0, 0))
    expected.lineTo(5, -2)
    expected.lineTo(9, 7.5)
    expected.moveTo(20, 1)
    expected.lineTo(30, 1)
    assert path == expected


def test_every_level_keeps_the_whole_network():
    net = network()
    x, y = net.lon.astype(float) * mv.M_PER_DEG * mv.COS0, -net.lat.astype(float) * mv.M_PER_DEG
    full = np.hypot(np.diff(x), np.diff(y))
    inside = np.ones(len(x) - 1, bool)
    inside[np.asarray(net.edge_start)[1:] - 1] = False  # not a stretch of road: from one road to the next
    total = full[inside].sum()
    finest = road_layer.tiles(x, y, net.edge_start, net.edge_class, road_layer.DETAILS[-1])
    assert sum(p.length() for _, p in finest) == pytest.approx(total, rel=1e-3)
    for detail in road_layer.DETAILS[:-1]:
        built = road_layer.tiles(x, y, net.edge_start, net.edge_class, detail)
        for _, path in built[:: max(1, len(built) // 40)]:  # no line without a second point
            moves = [path.elementAt(i).isMoveTo() for i in range(path.elementCount())]
            assert moves[0] and not moves[-1] and not any(a and b for a, b in zip(moves, moves[1:]))
        assert {c for c, _ in built} == set(range(len(net.classes)))
        # the snapping stays below half a pixel where the level is used
        assert detail.snap_m * detail.max_scale <= 0.5 + 1e-9
        assert sum(p.length() for _, p in built) == pytest.approx(total, rel=0.12)
