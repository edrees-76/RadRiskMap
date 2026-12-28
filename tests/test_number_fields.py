"""A number outside the range of its field: said aloud, not replaced without a word."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from radriskmap.gui import widgets
from radriskmap.gui.i18n import counted, set_language
from radriskmap.gui.widgets import DoubleSpinBox, SpinBox, inputs_ok


@pytest.fixture
def form(qtbot, monkeypatch):
    said = []
    monkeypatch.setattr(widgets.QMessageBox, "warning", lambda parent, title, text: said.append(text))
    w = QWidget()
    lay = QVBoxLayout(w)
    w.lat, w.months, w.other = DoubleSpinBox(), SpinBox(), SpinBox()
    w.lat.setDecimals(5)
    w.lat.setRange(19, 34)
    w.lat.setValue(32.5)
    w.lat.setAccessibleName("Latitude")
    w.months.setRange(1, 60)
    w.months.setValue(24)
    w.months.setSuffix(" months")
    for b in (w.lat, w.months, w.other):
        lay.addWidget(b)
    qtbot.addWidget(w)
    w.show()
    w.said = said
    return w


def write(qtbot, box, text):
    box.setFocus()
    box.selectAll()
    qtbot.keyClicks(box, text)


def click(qtbot, box, part):
    edit = box.lineEdit()
    qtbot.mouseClick(edit, Qt.LeftButton, pos=QPoint(round(edit.width() * part), edit.height() // 2))


@pytest.mark.parametrize("part", [0.03, 0.3, 0.97])
@pytest.mark.parametrize("side", [Qt.AlignLeft, Qt.AlignRight])
@pytest.mark.parametrize("way", [Qt.MouseFocusReason, Qt.TabFocusReason])
def test_what_is_typed_after_a_click_replaces_the_number(form, qtbot, part, side, way):
    """3,7 typed at the start of 1.0000 became 371, and in the middle of it nothing."""
    form.lat.setRange(0, 1e7)
    form.lat.setAlignment(side)
    form.other.setFocus()
    if way == Qt.TabFocusReason:
        form.lat.setFocus(way)
    click(qtbot, form.lat, part)
    qtbot.keyClicks(form.lat, "3,7")
    assert form.lat.value() == 3.7
    click(qtbot, form.months, part)
    qtbot.keyClicks(form.months, "36")
    assert form.months.value() == 36
    assert inputs_ok(form)


def test_the_next_click_places_the_cursor(form, qtbot):
    form.other.setFocus()
    click(qtbot, form.lat, 0.03)
    assert form.lat.lineEdit().selectedText() == "32.50000"
    click(qtbot, form.lat, 0.03)
    assert not form.lat.lineEdit().hasSelectedText()


def test_a_click_while_typing_places_the_cursor(form, qtbot):
    form.other.setFocus()
    form.lat.setFocus(Qt.TabFocusReason)
    qtbot.keyClicks(form.lat, "2.5")
    click(qtbot, form.lat, 0.03)
    assert not form.lat.lineEdit().hasSelectedText()
    qtbot.keyClicks(form.lat, "2")
    assert form.lat.value() == 22.5


@pytest.mark.parametrize("part", [0.03, 0.97])
@pytest.mark.parametrize("side", [Qt.AlignLeft, Qt.AlignRight])
def test_an_empty_field_takes_the_number_in_its_order(form, qtbot, part, side):
    """The blank of the empty field moved the cursor back: 32,35 became 2.353."""
    form.lat.setRange(0, 180)
    form.lat.setSpecialValueText(" ")
    form.lat.setAlignment(side)
    form.lat.setValue(0)
    form.other.setFocus()
    for _ in range(2):  # the second click takes the selection away
        click(qtbot, form.lat, part)
    qtbot.keyClicks(form.lat, "32,35")
    assert form.lat.value() == 32.35


def test_a_number_out_of_range_is_said_once(form, qtbot):
    write(qtbot, form.lat, "45.25")
    assert form.lat.cleanText() == "45.25"  # typed to its end, Qt refuses the second digit
    form.other.setFocus()
    assert form.lat.value() == 32.5
    assert not inputs_ok(form)
    assert "Latitude" in form.said[0] and "45.25" in form.said[0] and "19" in form.said[0] and "32.5" in form.said[0]
    assert inputs_ok(form) and len(form.said) == 1  # the number that is back was seen


def test_whole_numbers_and_their_unit(form, qtbot):
    write(qtbot, form.months, "240")
    form.other.setFocus()
    assert not inputs_ok(form) and "240" in form.said[0] and "60" in form.said[0]
    write(qtbot, form.months, "36")
    form.other.setFocus()
    assert form.months.value() == 36 and inputs_ok(form) and len(form.said) == 1


def test_another_number_makes_up_for_it(form, qtbot):
    write(qtbot, form.lat, "5")
    form.other.setFocus()
    form.lat.setValue(31.2)  # the place was picked on the map
    assert inputs_ok(form) and not form.said
    write(qtbot, form.lat, "5")
    write(qtbot, form.lat, "30,75")
    form.other.setFocus()
    assert form.lat.value() == 30.75 and inputs_ok(form) and not form.said


def test_what_is_no_number_is_still_not_taken(form, qtbot):
    write(qtbot, form.lat, "2x1.123456")
    assert form.lat.cleanText() == "21.12345"
    qtbot.keyClick(form.lat, Qt.Key_Return)
    assert form.lat.value() == 21.12345 and inputs_ok(form)


@pytest.mark.parametrize("n, ar, en", [(1, "دقيقة", "1 min"), (2, "دقيقتين", "2 min"), (3, "3 دقائق", "3 min"),
                                       (11, "11 دقيقة", "11 min"), (45, "45 دقيقة", "45 min")])
def test_since_when(n, ar, en):
    from datetime import datetime, timedelta

    from radriskmap.gui.incident_dialogs import ago
    now = datetime(2026, 11, 10, 12)
    before = (now - timedelta(minutes=n)).isoformat(timespec="minutes")
    try:
        set_language("en")
        assert ago(before, now) == en
        set_language("ar")
        assert ago(before, now) == ar
        assert ago("2026-11-10T10:00", now) == "ساعتين" and ago("2026-11-07T12:00", now) == "3 أيام"
        assert counted(2, "open_incident") == "حادثتان مفتوحتان" and counted(3, "open_incident") == "3 حوادث مفتوحة"
    finally:
        set_language("en")


@pytest.fixture
def activity(form):
    form.lat.setRange(0, 1e7)
    form.lat.setDecimals(4)
    form.lat.setValue(20)
    form.lat.setAccessibleName("Activity")
    return form.lat


@pytest.mark.parametrize("text", ["1,250", "12,345", "100,000", "1,250,000", "1,250.5", "1.250,5", "1.250.000"])
def test_a_number_with_two_meanings_is_refused_like_in_an_excel_file(form, qtbot, activity, text):
    """1,250 is 1250 to some people and 1.25 to others: a thousand times more activity, or less."""
    write(qtbot, activity, text)
    assert activity.cleanText() == text  # typed to its end, as it was written
    form.other.setFocus()
    assert activity.value() == 20  # not 1.25, the digits on the way to 1,250
    assert activity.property("wrong") and "1250" in activity.toolTip()
    assert not inputs_ok(form)
    assert "Activity" in form.said[0] and text in form.said[0] and "1.25" in form.said[0] and "20" in form.said[0]
    write(qtbot, activity, "1250")
    form.other.setFocus()
    assert activity.value() == 1250 and not activity.property("wrong") and not activity.toolTip()
    assert inputs_ok(form) and len(form.said) == 1


@pytest.mark.parametrize("text, value", [("1,25", 1.25), ("1,2345", 1.2345), ("0,250", 0.25), ("1.250", 1.25),
                                         ("2500", 2500), ("3,5", 3.5)])
def test_a_comma_with_one_meaning_is_taken(form, qtbot, activity, text, value):
    write(qtbot, activity, text)
    form.other.setFocus()
    assert activity.value() == value and "," not in activity.text() and inputs_ok(form)


@pytest.mark.parametrize("text, value", [("32,350", 32.35), ("30,125", 30.125)])
def test_thousands_make_no_sense_in_a_latitude(form, qtbot, text, value):
    write(qtbot, form.lat, text)
    form.other.setFocus()
    assert form.lat.value() == value and inputs_ok(form)


def test_the_number_from_before_the_typing_comes_back(form, qtbot):
    form.months.setValue(36)
    write(qtbot, form.months, "240")
    form.other.setFocus()
    assert form.months.value() == 36  # not 24, the digits on the way to 240
    assert not inputs_ok(form) and "36" in form.said[0]


def test_an_emptied_field_shows_its_number_again(form, qtbot):
    write(qtbot, form.months, "3")
    qtbot.keyClick(form.months, Qt.Key_Backspace)
    form.other.setFocus()
    assert form.months.value() == 24 and inputs_ok(form)


def test_the_reason_can_be_read_after_the_field_is_left(form, qtbot, activity):
    """Qt takes a hint away as soon as the focus moves."""
    from PySide6.QtWidgets import QToolTip
    form.activateWindow()
    write(qtbot, activity, "1,250")
    qtbot.keyClick(activity, Qt.Key_Tab)
    qtbot.waitUntil(QToolTip.isVisible, timeout=2000)
    assert "1,250" in QToolTip.text()
    QToolTip.hideText()
