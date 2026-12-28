"""Pages of the main window that used to be separate windows (actions, plan, incidents, review, report).

A page has a row of filters and commands on top and cards below: a wide one with the table and a
narrow one with what is known about the selected row and the commands on it.  The main window makes
a page when it is first opened, keeps it, and refreshes it when it is shown again."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import risk_gauge, theme

GAP = 16


def scaled(px: int) -> int:
    """A width or height that follows the text size."""
    return round(px * theme.scale() / 100)


def section() -> tuple[QFrame, QVBoxLayout]:
    """A card and its layout."""
    card = QFrame()
    card.setObjectName("Card")
    card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(10)
    return card, lay


def heading_label(text: str) -> QLabel:
    h = QLabel(text)
    h.setObjectName("Heading")
    return h


def muted_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("CardTitle")
    label.setWordWrap(True)
    return label


class PlainTable(QTableWidget):
    """Asks for its smallest height and takes what is left; Qt asks for 192 pixels for any table,
    which makes long forms scroll for nothing."""

    least: tuple[int, int] | None = None  # (column, width) kept by the column that takes the spare width

    def sizeHint(self) -> QSize:  # noqa: N802
        size = super().sizeHint()
        return QSize(size.width(), self.minimumHeight() or size.height())

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        if self.least is None:
            return
        column, width = self.least
        header = self.horizontalHeader()
        if self.viewport().width() - header.length() + header.sectionSize(column) >= width:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        else:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(column, width)


def plain_table(titles: Sequence[str], stretch: int) -> PlainTable:
    """Read-only table without grid lines; column ``stretch`` takes the spare width."""
    table = PlainTable(0, len(titles))
    table.setObjectName("Plain")
    table.setHorizontalHeaderLabels(list(titles))
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setShowGrid(False)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)
    header.setHighlightSections(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setResizeContentsPrecision(100)  # rows measured for the width; Qt takes 1000, which is slow
    header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    rows = table.verticalHeader()
    rows.hide()
    rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    rows.setDefaultSectionSize(scaled(40))
    risk_gauge.install(table)
    return table


def strong(item: QTableWidgetItem, table: QTableWidget) -> None:
    """The cell that names the row."""
    font = QFont(table.font())
    font.setWeight(QFont.Weight.DemiBold)
    item.setFont(font)


class Segments(QFrame):
    """A few exclusive choices side by side, each with its count; used like a combo box."""

    currentIndexChanged = Signal(int)

    def __init__(self, name: str = ""):
        super().__init__()
        self.setObjectName("Segments")
        self.setAccessibleName(name)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(2, 2, 2, 2)
        self._lay.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._items: list[tuple[str, str, object]] = []  # short text, full text, data
        self._current = -1
        self._group.idClicked.connect(self.setCurrentIndex)

    def add(self, short: str, full: str, data) -> None:
        b = QPushButton(short)
        b.setObjectName("Segment")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(full)
        b.setAccessibleName(full)
        self._group.addButton(b, len(self._items))
        self._lay.addWidget(b)
        self._items.append((short, full, data))
        if self._current < 0:
            self._current = 0
            b.setChecked(True)

    def count(self) -> int:
        return len(self._items)

    def itemData(self, i: int):
        return self._items[i][2]

    def set_count(self, i: int, n: int) -> None:
        short, full, _ = self._items[i]
        self._group.button(i).setText(f"{short} ({n})")
        self._group.button(i).setAccessibleName(f"{full} ({n})")

    def setCurrentIndex(self, i: int) -> None:
        if i == self._current or not 0 <= i < len(self._items):
            return
        self._current = i
        self._group.button(i).setChecked(True)
        self.currentIndexChanged.emit(i)

    def currentIndex(self) -> int:
        return self._current

    def currentData(self):
        return self._items[self._current][2]

    def currentText(self) -> str:
        """The full text (also printed as the title of the list)."""
        return self._items[self._current][1]


class SidePanel(QFrame):
    """Card about the selected row: rich text that scrolls, and its commands below."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(scaled(270))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 12)
        lay.setSpacing(8)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.text.setContentsMargins(12, 4, 12, 4)
        scroll = QScrollArea()
        scroll.setObjectName("PanelScroll")
        scroll.setWidget(self.text)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(scroll, 1)
        self.commands = QVBoxLayout()
        self.commands.setContentsMargins(12, 0, 12, 0)
        self.commands.setSpacing(6)
        lay.addLayout(self.commands)

    def add_commands(self, *buttons: QPushButton) -> None:
        """One row of buttons of equal width."""
        row = QHBoxLayout()
        row.setSpacing(6)
        for b in buttons:
            row.addWidget(b, 1)
        self.commands.addLayout(row)


class Page(QWidget):
    """Base of the pages: ``head`` (filters, commands) above ``body`` (cards)."""

    def __init__(self, window):
        super().__init__()
        self.win = window
        self._fresh = True  # just filled by its own constructor
        self.table: QTableWidget | None = None
        # columns left out of a narrow table (the side card has them)
        self.optional: tuple[int, ...] = ()
        # columns that take at most this share of the table; the stretched column gets the rest
        self.shares: dict[int, float] = {}
        self._widths: dict[int, int] = {}
        self.setObjectName("Page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(GAP, GAP - 4, GAP, GAP)
        lay.setSpacing(12)
        self.head = QHBoxLayout()
        self.head.setSpacing(8)
        lay.addLayout(self.head)
        self.body = QHBoxLayout()
        self.body.setSpacing(GAP)
        lay.addLayout(self.body, 1)

    def add_table(self, table: QTableWidget, empty: str) -> None:
        """The wide card: the table (or ``empty`` when it has no rows) and the count below it."""
        card, lay = section()
        lay.setContentsMargins(12, 8, 12, 10)
        self.table = table
        lay.addWidget(table, 1)
        self.empty = muted_label(empty)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        lay.addWidget(self.empty, 1)
        self.count = muted_label()
        lay.addWidget(self.count)
        self.table_layout = lay
        self.body.addWidget(card, 3)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if self.table is not None and self.optional:
            narrow = self.width() < scaled(1130)
            for c in self.optional:
                self.table.setColumnHidden(c, narrow)
        self._share_width()

    def fit_columns(self) -> None:
        """Call after filling the table, for the columns in ``self.shares``."""
        header = self.table.horizontalHeader()
        for c in self.shares:
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
            self._widths[c] = max(self.table.sizeHintForColumn(c), header.sectionSizeHint(c))
        self._share_width()

    def _share_width(self) -> None:
        for c, wanted in self._widths.items():
            most = max(scaled(90), round(self.table.viewport().width() * self.shares[c]))
            self.table.setColumnWidth(c, min(wanted, most))

    def show_empty(self) -> None:
        """Call after filling the table."""
        none = self.table.rowCount() == 0
        self.table.setHidden(none)
        self.empty.setHidden(not none)

    def opened(self) -> None:
        """The page is on screen: show the register as it is now."""
        if self._fresh:
            self._fresh = False
        else:
            self.refresh()

    def refresh(self) -> None:
        """The register or the permissions changed."""

    def may_leave(self) -> bool:
        """False keeps the session open (unsaved text the user wants to keep)."""
        return True

    def draft(self) -> dict | None:
        """Unsaved text, carried over when the window is rebuilt (theme, language, text size)."""
        return None

    def set_draft(self, draft: dict) -> None:
        pass
