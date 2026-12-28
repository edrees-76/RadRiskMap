"""Dates and numbers typed by hand are stored as typed, or refused with a message."""
import pytest
from PySide6.QtCore import QDate, QDateTime, QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QMessageBox, QVBoxLayout, QWidget

from radriskmap.gui import widgets
from radriskmap.gui.widgets import DateField, DoubleSpinBox, inputs_ok, plain_decimal, read_moment

DATES = ("2026-03-08", "2026-11-08", "2026-05-20", "2015-03-08", "2019-10-04", "2024-07-31", "2027-02-15")
STYLES = {"dashes": lambda d: d, "slashes": lambda d: d.replace("-", "/"), "digits": lambda d: d.replace("-", ""),
          "short": lambda d: "/".join(str(int(p)) for p in d.split("-")),
          "day first": lambda d: "/".join(reversed(d.split("-"))),
          "arabic digits": lambda d: d.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))}
WAYS = ("tab", "click", "double click", "select all", "backspace", "paste")


@pytest.fixture(params=(Qt.RightToLeft, Qt.LeftToRight), ids=("arabic", "english"))
def direction(request, qapp):
    qapp.setLayoutDirection(request.param)
    yield
    qapp.setLayoutDirection(Qt.LeftToRight)


def form(qtbot, field):
    w = QWidget()
    qtbot.addWidget(w)
    lay = QVBoxLayout(w)
    first, last = QLineEdit(), QLineEdit()
    for x in (first, field, last):
        lay.addWidget(x)
    w.resize(300, 150)
    w.show()
    first.setFocus()
    QTest.qWait(1)
    return w, first


def enter(first, field, way, text):
    left = QPoint(12, field.height() // 2)
    if way in ("tab", "paste"):
        QTest.keyClick(first, Qt.Key_Tab)
    else:
        QTest.mouseClick(field, Qt.LeftButton, Qt.NoModifier, left)
    if way == "double click":
        QTest.mouseDClick(field, Qt.LeftButton, Qt.NoModifier, left)
    elif way == "select all":
        QTest.keyClick(field, Qt.Key_A, Qt.ControlModifier)
    elif way == "backspace":
        QTest.keyClick(field, Qt.Key_End)
        for _ in range(16):
            QTest.keyClick(field, Qt.Key_Backspace)
    if way == "paste":
        QGuiApplication.clipboard().setText(text)
        QTest.keyClick(field, Qt.Key_V, Qt.ControlModifier)
    else:
        field.insert(text) if not text.isascii() else QTest.keyClicks(field, text)
        field.textEdited.emit(field.text())
    QTest.keyClick(field, Qt.Key_Tab)


@pytest.mark.parametrize("way", WAYS)
def test_a_typed_date_is_the_stored_date(qtbot, direction, way):
    for style, write in STYLES.items():
        for want in DATES:
            field = DateField(QDate(2026, 12, 27))
            _, first = form(qtbot, field)
            enter(first, field, way, write(want))
            assert (field.date().toString("yyyy-MM-dd"), field.text()) == (want, want), (style, way)


@pytest.mark.parametrize("way", WAYS)
def test_a_typed_date_and_time_is_stored_whole(qtbot, direction, way):
    for text in ("2026-11-08 14:30", "2026/11/08 14:30", "202611081430", "2026-11-08T14:30:00"):
        field = DateField(QDateTime.fromString("2026-12-27 07:05", "yyyy-MM-dd HH:mm"), time=True)
        _, first = form(qtbot, field)
        enter(first, field, way, text)
        assert field.dateTime().toString("yyyy-MM-dd HH:mm") == field.text() == "2026-11-08 14:30"


@pytest.mark.parametrize("text", ("", "2026-13-05", "2026-02-30", "26-1-5", "2026-11", "next week", "05012026", "2026-11-0812"))
def test_a_date_that_cannot_be_read_stays_on_screen_and_blocks_saving(qtbot, monkeypatch, text):
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    field = DateField(QDate(2026, 12, 27))
    field.setAccessibleName("Due")
    w, first = form(qtbot, field)
    assert inputs_ok(w)
    enter(first, field, "tab", text or " ")
    assert field.text().strip() == text and field.property("wrong") and field.toolTip()
    assert not inputs_ok(w) and told and told[0].startswith("Due: ")
    field.setEnabled(False)  # a viewer cannot correct it: nothing to complain about
    assert inputs_ok(w)
    field.setEnabled(True)
    field.setDate(QDate(2026, 1, 2))
    assert inputs_ok(w) and not field.property("wrong") and not field.toolTip()


def test_date_and_time_needs_the_time_and_respects_the_latest_moment(qtbot):
    field = DateField(QDateTime(QDate(2026, 12, 27), widgets.QTime(7, 5)), time=True)
    qtbot.addWidget(field)
    field.setMaximumDateTime(QDateTime(QDate(2026, 12, 27), widgets.QTime(7, 10)))
    assert field.problem() == ""
    field.setText("2026-12-01")
    assert "14:30" in field.problem()
    field.setText("2026-12-27 07:11")
    assert field.problem()


def test_arrows_change_the_part_under_the_cursor_and_the_calendar_picks_a_day(qtbot):
    field = DateField(QDate(2026, 12, 31))
    _, first = form(qtbot, field)
    seen = []
    field.dateChanged.connect(seen.append)
    QTest.keyClick(first, Qt.Key_Tab)
    QTest.keyClick(field, Qt.Key_Down)
    assert field.text() == "2025-12-31" and field.selectedText() == "2025"
    field.setCursorPosition(6)
    QTest.keyClick(field, Qt.Key_Down)
    assert field.text() == "2025-11-30" and field.selectedText() == "11"
    field.open_calendar()
    field.calendar.clicked.emit(QDate(2024, 2, 29))
    assert field.text() == "2024-02-29" and seen[-1] == QDate(2024, 2, 29)


def test_marks_copied_from_arabic_documents_do_not_matter():
    assert read_moment("\u200f2026\u2011\u200e11-08\u200f")[0] == QDate(2026, 11, 8)
    assert read_moment("8 / 11 / 2026")[0] == QDate(2026, 11, 8)
    assert read_moment("1850-01-01") is None


@pytest.mark.parametrize(("typed", "value"), (("3,5", 3.5), ("1,85", 1.85), ("32,35", 32.35), ("32.35", 32.35),
                                              ("0,00012", 0.00012), ("١٫٥", 1.5), ("12", 12)))
def test_a_comma_is_a_decimal_mark(qtbot, typed, value):
    box = DoubleSpinBox()
    box.setDecimals(6)
    box.setRange(0, 1e7)
    box.setValue(20)
    w, first = form(qtbot, box)
    QTest.keyClick(first, Qt.Key_Tab)
    if typed.isascii():
        QTest.keyClicks(box, typed)
    else:
        box.lineEdit().insert(typed)
    QTest.keyClick(box, Qt.Key_Tab)
    assert box.value() == pytest.approx(value) and "," not in box.text()
    assert plain_decimal("1,5") == "1.5"
