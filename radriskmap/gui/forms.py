"""Building blocks shared by the forms: a heading, fields with their label above, and the message bar.

Login, passwords, facility, inspection and incident forms use them, so every form reads alike."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .i18n import is_rtl, tr
from .pages import PlainTable, muted_label, plain_table, scaled

MARGIN = 20


def field_label(text: str, content: QWidget | None = None) -> QLabel:
    """The label of an input, also as its name for screen readers."""
    label = QLabel(text.strip().rstrip(":"))
    label.setObjectName("FieldLabel")
    if content is not None:
        label.setBuddy(content)
        if text and not content.accessibleName():
            content.setAccessibleName(label.text())
    return label


class Field(QWidget):
    """One input with its label above it (and, when given, a short explanation below)."""

    def __init__(self, label: str, content: QWidget | QLayout, hint: str = ""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.label = field_label(label, content if isinstance(content, QWidget) else None)
        lay.addWidget(self.label)
        if isinstance(content, QWidget):
            lay.addWidget(content)
        else:
            lay.addLayout(content)
        if hint:
            lay.addWidget(muted_label(hint))
        lay.addStretch()


def close_button(dialog: QDialog) -> QPushButton:
    """Leaves a window that has nothing to save."""
    button = QPushButton(tr("btn_close"))
    button.setAutoDefault(False)
    button.clicked.connect(dialog.accept)
    return button


def field_grid(rows: Sequence[Sequence[tuple[QWidget, int]]], columns: int) -> QGridLayout:
    """Rows of (field, columns it takes); all columns are equally wide."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(14)
    grid.setVerticalSpacing(12)
    for r, row in enumerate(rows):
        c = 0
        for widget, span in row:
            grid.addWidget(widget, r, c, 1, span)
            c += span
    for c in range(columns):
        grid.setColumnStretch(c, 1)
        grid.setColumnMinimumWidth(c, 1)
    return grid


def title_label(text: str) -> QLabel:
    """The heading of a form."""
    label = QLabel(text)
    label.setObjectName("FormTitle")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def form_card() -> tuple[QFrame, QVBoxLayout]:
    """A surface for one part of a form."""
    card = QFrame()
    card.setObjectName("FormCard")
    card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(12)
    return card, lay


class FormScroll(QScrollArea):
    """The body of a long form: it scrolls when the screen is low or the text is large."""

    def __init__(self, content: QWidget):
        super().__init__()
        self.setObjectName("FormScroll")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(content)


def entry_table(titles: Sequence[str], stretch: int) -> PlainTable:
    """A table whose cells are inputs (combo boxes, dates, ...): their frames show only in use."""
    table = plain_table(titles, stretch)
    table.setObjectName("EntryTable")
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    # by whole rows, the row being filled in would jump up when an empty one is added below it
    table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    return table


def fit_columns(table: PlainTable, texts: dict[int, Sequence[str]], arrow: Sequence[int]) -> None:
    """Widths that show the header and each of ``texts`` whole; ``arrow``: columns with a drop-down.
    The column that takes the spare width keeps at least this much: then the table scrolls sideways."""
    fm = table.fontMetrics()
    header = table.horizontalHeader()
    for c, words in texts.items():
        head = table.horizontalHeaderItem(c)
        widest = max(fm.horizontalAdvance(w) for w in (*words, head.text() if head else ""))
        width = widest + scaled(58 if c in arrow else 26)
        if header.sectionResizeMode(c) == QHeaderView.ResizeMode.Stretch:
            table.least = (c, width)
        else:
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(c, width)


def plain_number(spin: QAbstractSpinBox) -> None:
    """A number to type, without arrows, starting where the text of the form starts."""
    spin.setProperty("plain", True)
    side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
    spin.setAlignment(side | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute)


class ErrorLabel(QLabel):
    """What is wrong with the form; takes no room while there is nothing to say."""

    def __init__(self):
        super().__init__()
        self.setObjectName("FormError")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.hide()

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self.setVisible(bool(text))


class WideButtonBox(QDialogButtonBox):
    """The main button takes all the width that the other buttons leave."""

    main: QPushButton | None = None

    def set_main(self, button: QPushButton, text: str) -> None:
        self.main = button
        button.setText(text)
        button.setIcon(QIcon())
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setMinimumHeight(scaled(36))

    def _widen(self) -> None:
        lay = self.layout()
        for i in range(lay.count()):
            lay.setStretch(i, 1 if lay.itemAt(i).widget() is self.main else 0)

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._widen()

    def changeEvent(self, ev) -> None:  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.StyleChange and self.layout():
            self._widen()


def brand_head(detail: str = "") -> QFrame:
    """The program's logo and name on its navy band, for the windows shown before the main one."""
    head = QFrame()
    head.setObjectName("BrandHead")
    head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    row = QHBoxLayout(head)
    row.setContentsMargins(24, 18, 24, 18)
    row.setSpacing(14)
    logo = QLabel()
    size, ratio = scaled(60), head.devicePixelRatioF()
    pm = QPixmap(str(theme.ASSETS / "icon.png"))
    if not pm.isNull():
        pm = pm.scaled(
            round(size * ratio),
            round(size * ratio),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pm.setDevicePixelRatio(ratio)
        logo.setPixmap(pm)
        row.addWidget(logo)
    names = QVBoxLayout()
    names.setSpacing(0)
    name, subtitle = QLabel(tr("app_name")), QLabel(tr("app_subtitle"))
    name.setObjectName("BrandName")
    subtitle.setObjectName("BrandText")
    subtitle.setWordWrap(True)
    names.addStretch()
    # Qt puts a Latin name on the left whatever the window's direction: keep it beside the logo
    side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
    name.setAlignment(side | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute)
    names.addWidget(name)
    names.addWidget(subtitle)
    if detail:
        line = QLabel(detail)
        line.setObjectName("BrandText")
        line.setTextFormat(Qt.TextFormat.PlainText)
        names.addWidget(line)
    names.addStretch()
    row.addLayout(names, 1)
    return head


def form_layout(parent: QWidget, title: str = "", intro: str = "") -> QVBoxLayout:
    """Margins and spacing of a form window, with its heading and introduction."""
    lay = QVBoxLayout(parent)
    lay.setContentsMargins(MARGIN, 16, MARGIN, 16)
    lay.setSpacing(12)
    if title:
        lay.addWidget(title_label(title))
    if intro:
        text = muted_label(intro)
        text.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(text)
    return lay
