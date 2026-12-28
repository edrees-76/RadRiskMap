"""The decisions of the committee: a row each, with who carries it out and by when.

They are kept as text, a line per decision with its person and its date after tabs.  The plain lines
of older reviews are read the same way, and an older version of the program still shows them all."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..typed import read_moment
from . import paper
from .forms import entry_table, field_label, fit_columns
from .i18n import language
from .pages import scaled
from .widgets import DateField, align_text

_T = {
    "en": {
        "title": "Decisions", "what": "Decision", "who": "Responsible", "due": "Due",
        "write": "Write a decision", "remove": "Remove",
        "pick": "Click in the decision to remove first.", "ask": "Remove this decision?\n\n{text}",
    },
    "ar": {
        "title": "القرارات", "what": "القرار", "who": "المسؤول", "due": "الموعد",
        "write": "اكتب قراراً", "remove": "إزالة",
        "pick": "انقر أولاً في القرار الذي تريد إزالته.", "ask": "هل تزيل هذا القرار؟\n\n{text}",
    },
}
COLUMNS = ("what", "who", "due")
Decision = tuple[str, str, str]


def t(key: str, **kw) -> str:
    v = _T.get(language(), _T["en"])[key]
    return v.format(**kw) if kw else v


def read(text: str) -> list[Decision]:
    out: list[Decision] = []
    for line in text.splitlines():
        what, who, due, *more = [*(part.strip() for part in line.split("\t")), "", ""]
        if any(more):  # tabs of another kind: nothing of the text may be lost
            what, who, due = " ".join(line.split()), "", ""
        if what or who or due:
            out.append((what, who, due))
    return out


def write(rows: Iterable[Decision]) -> str:
    lines = ("\t".join(" ".join(part.split()) for part in row).rstrip("\t") for row in rows)
    return "\n".join(line for line in lines if line)


def html(text: str) -> str:
    """The decisions as a table; as they were written when none has a person or a date."""
    rows = read(text)
    if not any(who or due for _, who, due in rows):
        return f"<p>{escape(text.strip()).replace(chr(10), '<br>') or '—'}</p>"
    cells = ["<tr>" + "".join(f"<td>{escape(part) or '—'}</td>" for part in row) + "</tr>" for row in rows]
    return paper.grid([t(c) for c in COLUMNS], cells, widths=(60, 24, 16))


class _Line(QPlainTextEdit):
    """A text as high as it needs, so that all of it is seen; Enter does not begin a new line but goes on."""

    entered = Signal()
    pasted = Signal(list)  # the lines after the first one
    widened = Signal()

    def __init__(self, text: str, hint: str = ""):
        super().__init__()
        align_text(self)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setPlaceholderText(hint)
        self.setPlainText(text)

    def needed(self) -> int:
        """The height of the text with the frame of the field."""
        lines = max(1, round(self.document().size().height()))  # Qt counts lines here, not pixels
        return lines * self.fontMetrics().lineSpacing() + 2 * round(self.document().documentMargin()) + 12

    def resizeEvent(self, ev: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(ev)
        if ev.size().width() != ev.oldSize().width():
            self.widened.emit()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit()
        else:
            super().keyPressEvent(ev)

    def insertFromMimeData(self, source: QMimeData) -> None:  # noqa: N802
        lines = [" ".join(line.split()) for line in source.text().splitlines() if line.strip()]
        if lines:
            self.insertPlainText(lines[0])
        if lines[1:]:
            self.pasted.emit(lines[1:])


class DecisionList(QWidget):
    """The list to fill in; an empty row at its end waits for the next decision."""

    textChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._loading, self._locked = False, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.remove = QPushButton(t("remove"))
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self.remove_row)
        self.table = entry_table([t(c) for c in COLUMNS], stretch=0)
        self.table.setMinimumHeight(scaled(112))
        fit_columns(self.table, {2: ["2026-12-30"]}, (2,))
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, scaled(124))
        top = QHBoxLayout()
        top.addWidget(field_label(t("title"), self.table), 1)
        top.addWidget(self.remove)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        self.setPlainText("")

    # ---- the rows
    def _fields(self, r: int) -> tuple[_Line, _Line, DateField]:
        return tuple(self.table.cellWidget(r, c) for c in range(3))  # type: ignore[return-value]

    def _row(self, r: int) -> Decision:
        what, who, due = self._fields(r)
        day = read_moment(due.text())
        when = day[0].isoformat() if day else due.text().strip()
        return what.toPlainText().strip(), who.toPlainText().strip(), when

    def _insert(self, r: int, row: Decision = ("", "", "")) -> None:
        what, who, due = _Line(row[0], t("write")), _Line(row[1]), DateField(optional=True)
        due.setText(row[2])
        self.table.insertRow(r)
        for c, field in enumerate((what, who, due)):
            field.setAccessibleName(t(COLUMNS[c]))
            field.setReadOnly(self._locked)
            field.textChanged.connect(self._changed)
            self.table.setCellWidget(r, c, field)
        for field in (what, who):
            field.document().documentLayout().documentSizeChanged.connect(lambda _: self._fit(what))
            field.widened.connect(lambda: self._fit(what))
        what.entered.connect(lambda: self._go_on(what))
        what.pasted.connect(lambda lines: self._add(what, lines))
        who.entered.connect(due.setFocus)
        who.pasted.connect(lambda lines: who.insertPlainText(" ".join(["", *lines])))
        self._fit(what)

    def _place(self, what: _Line) -> int:
        return next((r for r in range(self.table.rowCount()) if self.table.cellWidget(r, 0) is what), -1)

    def _fit(self, what: _Line) -> None:
        r = self._place(what)
        if r >= 0 and self.table.cellWidget(r, 1):
            self.table.setRowHeight(r, max(scaled(38), *(field.needed() for field in self._fields(r)[:2])))

    def _go_on(self, what: _Line) -> None:
        r = min(self._place(what) + 1, self.table.rowCount() - 1)
        self.table.cellWidget(r, 0).setFocus()

    def _add(self, what: _Line, lines: list[str]) -> None:
        at = self._place(what)
        for i, line in enumerate(lines, 1):
            self._insert(at + i, (line, "", ""))
        fields = [f for r in range(self.table.rowCount()) for f in self._fields(r)]
        for a, b in zip(fields, fields[1:], strict=False):
            QWidget.setTabOrder(a, b)
        self._changed()

    def _changed(self) -> None:
        if self._loading:
            return
        if any(self._row(self.table.rowCount() - 1)):
            self._insert(self.table.rowCount())
        self.textChanged.emit()

    def remove_row(self) -> None:
        """Remove the decision that was clicked last, after a question that shows it."""
        r = self.table.currentRow()
        row = self._row(r) if r >= 0 else ("", "", "")
        if not any(row):
            QMessageBox.information(self, t("remove"), t("pick"))
            return
        text = " · ".join(part for part in row if part)
        if QMessageBox.question(self, t("remove"), t("ask", text=text), QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes:
            self._drop(r)
            self._changed()

    def _drop(self, r: int) -> None:
        self._fields(r)[2].clear()  # the field lives a little longer: its text must not stop the saving
        self.table.removeRow(r)

    # ---- the whole text, like the other fields of the record
    def toPlainText(self) -> str:  # noqa: N802
        return write(self._row(r) for r in range(self.table.rowCount()))

    def setPlainText(self, text: str) -> None:  # noqa: N802
        self._loading = True
        while self.table.rowCount():
            self._drop(self.table.rowCount() - 1)
        for row in [*read(text), ("", "", "")]:
            self._insert(self.table.rowCount(), row)
        self._loading = False
        self.setReadOnly(self._locked)
        self.textChanged.emit()

    def clear(self) -> None:
        self.setPlainText("")

    def setReadOnly(self, on: bool) -> None:  # noqa: N802
        self._locked = on
        for r in range(self.table.rowCount()):
            for field in self._fields(r):
                field.setReadOnly(on)
        self.table.setRowHidden(self.table.rowCount() - 1, on and self.table.rowCount() > 1)
        self.remove.setVisible(not on)
