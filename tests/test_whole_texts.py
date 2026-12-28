"""Tables in which no text is cut: columns share the width, rows become as high as their texts need."""
import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QTableWidgetItem

from radriskmap.gui import whole_texts
from radriskmap.gui.pages import plain_table
from radriskmap.gui.whole_texts import WholeTexts, widest

LONG = "Changed in both registers: choose the right one. "


@pytest.mark.parametrize("wanted, room, most", [
    ([50, 300, 100], 1000, 300),  # all fit
    ([50, 300, 400], 450, 200),  # the narrow one keeps its width, the others share the rest
    ([75, 189, 170, 270, 250, 310], 1000, 188),
    ([500, 500], 300, 150),
    ([], 300, 0),
])
def test_the_widest_columns_share_what_the_narrow_ones_leave(wanted, room, most):
    assert widest(wanted, room) == most
    assert sum(min(w, most) for w in wanted) <= room


def table_of(qtbot, rows, stretch, width=700):
    table = plain_table([f"Column {c}" for c in range(len(rows[0]))], stretch)
    qtbot.addWidget(table)
    whole = WholeTexts(table, stretch)
    table.setRowCount(len(rows))
    for r, texts in enumerate(rows):
        for c, text in enumerate(texts):
            table.setItem(r, c, QTableWidgetItem(text))
    whole.measure()
    table.resize(width, 400)
    table.show()
    qtbot.wait(20)
    return table, whole


def is_whole(table, r, c) -> bool:
    room = QRect(0, 0, table.columnWidth(c) - 24, 10_000)
    text = table.fontMetrics().boundingRect(room, Qt.TextFlag.TextWordWrap, table.item(r, c).text())
    return text.width() <= room.width() and text.height() <= table.rowHeight(r)


def test_long_texts_beside_it_do_not_squeeze_the_last_column(qtbot):
    rows = [("FAC/0001", LONG * 2, LONG * 2, LONG), ("FAC/0002", "short", "short", "short")]
    table, _ = table_of(qtbot, rows, 3)
    assert table.columnWidth(3) >= 180
    assert table.horizontalHeader().length() <= table.viewport().width()  # nothing to scroll to
    assert all(is_whole(table, r, c) for r in range(2) for c in range(4))
    assert table.rowHeight(0) > table.rowHeight(1)


def test_the_rows_follow_the_width_of_the_window(qtbot):
    table, _ = table_of(qtbot, [("FAC/0001", LONG, "a\nb\nc"), ("FAC/0002", LONG, "")], 2, 400)
    narrow = table.rowHeight(1)
    table.resize(1200, 400)
    qtbot.waitUntil(lambda: table.rowHeight(1) < narrow, timeout=1000)
    assert table.rowHeight(0) > table.rowHeight(1)  # three lines stay three lines
    assert all(is_whole(table, r, c) for r in range(2) for c in range(3))


def test_very_many_long_rows_keep_one_line(qtbot, monkeypatch):
    monkeypatch.setattr(whole_texts, "MOST_WRAPPED", 3)
    table, _ = table_of(qtbot, [("1", LONG * 3)] * 4, 1)
    assert not table.wordWrap()
    assert {table.rowHeight(r) for r in range(4)} == {table.verticalHeader().defaultSectionSize()}


def test_new_texts_are_measured_again(qtbot):
    table, whole = table_of(qtbot, [("1", LONG * 4)], 1)
    high = table.rowHeight(0)
    table.setItem(0, 1, QTableWidgetItem("short"))
    whole.measure()
    assert table.rowHeight(0) < high
