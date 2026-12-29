"""The fields that limit a report to a part of the register: any number of values from a list."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.model import ALL_SOURCE_STATUS, FACILITY_TYPES, MISSING_STATUS, is_ranked
from ..core.risk import LEVELS
from ..core.selection import CONDITIONS, UNRANKED, Selection
from . import theme
from .forms import Field, field_grid
from .i18n import language
from .pages import scaled
from .report_choice import t as name_of
from .report_choice import value_text

SEARCH_FROM = 9  # values: a shorter list needs no search

_T = {
    "en": {"all": "All", "many": "{n} chosen", "search": "Search...", "clear": "Clear the choice"},
    "ar": {"all": "الكل", "many": "اختير {n}", "search": "بحث...", "clear": "مسح الاختيار"},
}


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"])[key]
    return text.format(**kw) if kw else text


class _List(QListWidget):
    """A click anywhere on a row, or the space bar, ticks it."""

    def __init__(self):
        super().__init__()
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.itemClicked.connect(self.toggle)

    @staticmethod
    def toggle(item: QListWidgetItem) -> None:
        on = item.checkState() == Qt.CheckState.Checked
        item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if ev.key() == Qt.Key.Key_Space and self.currentItem() is not None:
            self.toggle(self.currentItem())
        else:
            super().keyPressEvent(ev)


class MultiChoice(QPushButton):
    """A button that says what is chosen and opens the list of values."""

    changed = Signal()

    def __init__(self, name: str):
        super().__init__(t("all"))
        self.setObjectName("MultiChoice")
        self.setMinimumWidth(1)
        self._name = name
        self._options: list[tuple[object, str]] = []
        self._chosen: set = set()
        self.popup: QFrame | None = None
        self.clicked.connect(self.open)
        self._show()

    def set_options(self, options: Iterable[tuple[object, str]]) -> None:
        """The values of the register as it is now; one that is gone is no longer chosen."""
        self._options = list(options)
        self._chosen &= {value for value, _ in self._options}
        self._show()

    def values(self) -> frozenset:
        return frozenset(self._chosen)

    def set_values(self, values: Iterable) -> None:
        self._chosen = set(values) & {value for value, _ in self._options}
        self._show()

    def _show(self) -> None:
        texts = [text for value, text in self._options if value in self._chosen]
        self._text = t("all") if not texts else texts[0] if len(texts) == 1 else t("many", n=len(texts))
        self.setProperty("chosen", bool(texts))  # drawn in the colour of the program
        self.style().unpolish(self)
        self.style().polish(self)
        self.setAccessibleName(f"{self._name}: {self._text}")
        self.setToolTip("\n".join(texts[:20] + ["…"] * (len(texts) > 20)))
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, self.width() - scaled(26)))

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._elide()

    def paintEvent(self, ev) -> None:  # noqa: N802
        """With the arrow of a combo box: the button opens a list too."""
        super().paintEvent(ev)
        size = scaled(12)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        x = scaled(8) if rtl else self.width() - size - scaled(8)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(QRect(x, (self.height() - size) // 2, size, size), QPixmap(str(theme.ASSETS / "chevron_down@2x.png")))

    def open(self) -> None:
        self.popup = popup = QFrame(self, Qt.WindowType.Popup)
        popup.setObjectName("ChoiceList")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        lay = QVBoxLayout(popup)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        search = QLineEdit()
        search.setPlaceholderText(t("search"))
        search.setAccessibleName(t("search"))
        lay.addWidget(search)
        search.setVisible(len(self._options) >= SEARCH_FROM)
        self.list = box = _List()
        box.setAccessibleName(self._name)
        for value, text in sorted(self._options, key=lambda o: o[0] not in self._chosen):  # the chosen ones first
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, value)
            item.setToolTip(text)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setCheckState(Qt.CheckState.Checked if value in self._chosen else Qt.CheckState.Unchecked)
            box.addItem(item)
        lay.addWidget(box)
        clear = QPushButton(t("clear"))
        lay.addWidget(clear)
        box.itemChanged.connect(self._ticked)
        clear.clicked.connect(self._clear)
        search.textChanged.connect(self._search)
        rows = min(max(len(self._options), 3), 10)
        box.setFixedHeight(rows * box.sizeHintForRow(0) + 2 * box.frameWidth() if box.count() else scaled(60))
        popup.setFixedWidth(max(self.width(), scaled(260)))
        popup.adjustSize()
        self._place(popup)
        popup.show()
        (search if search.isVisible() else box).setFocus()

    def _place(self, popup: QWidget) -> None:
        """Below the button, or above it where the screen ends."""
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        spot = self.mapToGlobal(QPoint(self.width() - popup.width() if rtl else 0, self.height() + 2))
        area = self.screen().availableGeometry()
        if spot.y() + popup.height() > area.bottom():
            spot.setY(max(area.top(), self.mapToGlobal(QPoint(0, 0)).y() - popup.height() - 2))
        spot.setX(max(area.left(), min(spot.x(), area.right() - popup.width())))
        popup.move(spot)

    def _ticked(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        (self._chosen.add if item.checkState() == Qt.CheckState.Checked else self._chosen.discard)(value)
        self._show()
        self.changed.emit()

    def _clear(self) -> None:
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.CheckState.Unchecked)

    def _search(self, text: str) -> None:
        wanted = text.strip().casefold()
        for i in range(self.list.count()):
            self.list.item(i).setHidden(wanted not in self.list.item(i).text().casefold())

    def changeEvent(self, ev) -> None:  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.FontChange:
            self._elide()


class PartFields(QWidget):
    """All conditions of a part of the register, two in a row."""

    changed = Signal()

    def __init__(self):
        super().__init__()
        self.fields = {name: MultiChoice(name_of(name)) for name in CONDITIONS}
        cells = [(Field(name_of(name), box), 1) for name, box in self.fields.items()]
        self.setLayout(field_grid([cells[i : i + 2] for i in range(0, len(cells), 2)], 2))
        self.layout().setContentsMargins(0, 0, 0, 0)
        for box in self.fields.values():
            box.changed.connect(self.changed)

    def fill(self, items: Sequence, hidden: frozenset[str] = frozenset()) -> None:
        """Offer what the register holds.  What the report does not mention cannot be a condition
        either: the line about the part would give it away."""
        facilities = [f for f, _ in items]
        sources = [s for f in facilities for s in f.sources]
        states = [s for s in ALL_SOURCE_STATUS if "incidents" not in hidden or s not in MISSING_STATUS]
        found = {
            "cities": sorted({f.city for f in facilities}),
            "types": [k for k in FACILITY_TYPES if any(f.type == k for f in facilities)],
            "operators": sorted({f.operator for f in facilities}),
            "levels": [*reversed(LEVELS), *([UNRANKED] if not all(map(is_ranked, facilities)) else [])],
            "categories": [1, 2, 3, 4, 5],
            "nuclides": sorted({s.nuclide for s in sources}),
            "statuses": [k for k in states if any(s.status == k for s in sources)],
        }
        if "risk" in hidden:
            found["levels"] = []
        for name, values in found.items():
            self.fields[name].set_options((v, value_text(name, v)) for v in values)
        self.fields["levels"].setEnabled("risk" not in hidden)
        self.fields["facilities"].set_options(sorted(((f.id, f.name) for f in facilities), key=lambda x: x[1]))

    def selection(self) -> Selection:
        return Selection(**{name: box.values() for name, box in self.fields.items()})

    def set_selection(self, selection: Selection) -> None:
        for name, box in self.fields.items():
            box.set_values(getattr(selection, name))
