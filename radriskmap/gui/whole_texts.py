"""Tables of texts in which nothing is cut: a text that is too long for its column goes on in a second line.

Every column is as wide as its texts.  When they do not all fit, the widest columns share what the narrow
ones leave, and a row becomes as high as its texts then need."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QHeaderView

from .pages import PlainTable, scaled

MOST_WRAPPED = 300  # with more rows to wrap, every row keeps one line (the tip has the text)


def widest(wanted: Sequence[int], room: int) -> int:
    """The greatest width of a column with which all of them fit into ``room``: the narrow ones keep the
    width that they want, the others share what is left."""
    left = room
    for i, width in enumerate(sorted(wanted)):
        share = left // (len(wanted) - i)
        if width > share:
            return share
        left -= width
    return max(wanted, default=0)


class WholeTexts(QObject):
    """Keeps the columns and the rows of a table right for its texts, also when the window changes.

    ``stretch``: the column that takes the spare width; ``first``: the first column that holds texts (a
    column of check boxes before it keeps its width)."""

    def __init__(self, table: PlainTable, stretch: int, first: int = 0) -> None:
        super().__init__(table)
        self.table, self.stretch, self.first = table, stretch, first
        self._needs: list[list[int]] = []  # the width of every text
        self._several: set[int] = set()  # rows with a text of several lines
        self._room = -1  # the width for which the table is right
        header = table.horizontalHeader()
        for c in range(first, table.columnCount()):
            if c != stretch:
                header.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
        self._later = QTimer(self)  # once after the columns got their width
        self._later.setSingleShot(True)
        self._later.timeout.connect(self.fit)
        header.sectionResized.connect(lambda *_: self._later.start(0))

    def _text(self, row: int, column: int) -> str:
        item = self.table.item(row, column)
        return item.text() if item else ""

    def measure(self) -> None:
        """To be called when the table has new texts."""
        width = self.table.fontMetrics().horizontalAdvance
        columns = range(self.first, self.table.columnCount())
        self._needs, self._several = [], set()
        for r in range(self.table.rowCount()):
            texts = [self._text(r, c) for c in columns]
            self._needs.append([max(map(width, x.split("\n"))) for x in texts])
            if any("\n" in x for x in texts):
                self._several.add(r)
        self._room = -1
        self.fit()

    def fit(self) -> None:
        table, header = self.table, self.table.horizontalHeader()
        room = table.viewport().width() - sum(header.sectionSize(c) for c in range(self.first))
        if room == self._room:
            return
        self._room = room
        beside = scaled(24)  # between a text and the edges of its cell
        columns = range(self.first, table.columnCount())
        wanted = [
            max([header.sectionSizeHint(c), *(needs[i] + beside for needs in self._needs)])
            for i, c in enumerate(columns)
        ]
        most = max(scaled(60), widest(wanted, room))
        for c, width in zip(columns, wanted, strict=True):
            if c != self.stretch:
                header.resizeSection(c, min(width, most))
        self._fit_rows([header.sectionSize(c) - beside for c in columns])

    def _fit_rows(self, rooms: Sequence[int]) -> None:
        """Rows with a text that is too long are as high as it needs."""
        table = self.table
        long = [
            r
            for r, needs in enumerate(self._needs)
            if r in self._several or any(n > room for n, room in zip(needs, rooms, strict=True))
        ]
        wrap = len(long) <= MOST_WRAPPED
        table.setWordWrap(wrap and bool(long))
        measure, usual = table.fontMetrics(), scaled(40)
        high = {}
        for r in long if wrap else ():
            lines = [
                measure.boundingRect(
                    QRect(0, 0, max(1, room), 10_000), Qt.TextFlag.TextWordWrap, self._text(r, c)
                ).height()
                for c, room in enumerate(rooms, start=self.first)
            ]
            high[r] = max(usual, max(lines) + scaled(14))
        for r in range(len(self._needs)):
            height = high.get(r, usual)
            if table.rowHeight(r) != height:
                table.setRowHeight(r, height)
