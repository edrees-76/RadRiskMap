"""Small shared widgets: a password field with a show/hide eye, and a resizable dialog base."""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal

from PySide6.QtCore import (QDate, QDateTime, QEvent, QLocale, QObject, QPoint, QPointF, QRect, QRectF, QSize,
                            Qt, QTime, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap,
                           QValidator)
from PySide6.QtWidgets import (QAbstractSpinBox, QCalendarWidget, QComboBox, QDialog, QDoubleSpinBox, QFrame,
                               QHeaderView, QLineEdit, QMessageBox, QSpinBox, QTableWidget, QToolTip, QVBoxLayout,
                               QWidget)

from .. import typed
from ..typed import latin_number, plain_decimal, unclear_number
from . import theme
from .i18n import language, tr

_T = {
    "en": {"pick": "Choose from the calendar",
           "bad": "The program cannot read the date “{text}”. Write it like this: {form}",
           "empty": "Write the date like this: {form}",
           "no_time": "Write the time too, like this: {form}",
           "late": "This date is after the present time.",
           "range": "“{text}” cannot be used here: write a number from {low} to {high}.",
           "unclear": "“{text}” can be read in two ways, because a comma may separate thousands or decimals. Write "
                      "thousands without a comma (1250) and decimals with a point (1.25).",
           "kept": "The field shows {value} again: check it, then save.",
           "save": "Save", "drop": "Don't Save", "back": "Go Back"},
    "ar": {"pick": "اختر من التقويم",
           "bad": "لم يفهم البرنامج التاريخ «{text}». اكتبه هكذا: {form}",
           "empty": "اكتب التاريخ هكذا: {form}",
           "no_time": "اكتب الوقت أيضاً، هكذا: {form}",
           "late": "هذا التاريخ بعد الوقت الحالي.",
           "range": "لا يمكن استخدام «{text}» هنا: اكتب رقماً من {low} إلى {high}.",
           "unclear": "«{text}» يحتمل معنيين، لأن الفاصلة قد تكون للآلاف أو للكسر. اكتب الآلاف دون فاصلة "
                      "(1250)، والكسر بنقطة (1.25).",
           "kept": "عادت الخانة إلى {value}، فراجعها ثم احفظ.",
           "save": "حفظ", "drop": "عدم الحفظ", "back": "رجوع"},
}


def _t(key: str, **kw) -> str:
    # a date keeps its own direction inside an Arabic sentence
    return _T.get(language(), _T["en"])[key].format(**{k: f"\u2066{v}\u2069" for k, v in kw.items()})


def allow(button, why_not: str = "", tip: str = "") -> None:
    """Enable a button, or disable it with the reason in its hover text."""
    button.setEnabled(not why_not)
    button.setToolTip(why_not or tip)


@contextmanager
def bulk_fill(table: QTableWidget) -> Iterator[None]:
    """Fill a large table quickly.

    A column set to fit its contents is measured again over every row each time a cell changes,
    so filling hundreds of rows grows with the square of the row count and freezes the window
    (606 facilities: minutes). While filling, the columns keep their width; they are fitted once
    at the end, and each column gets back its own resize mode."""
    hdr = table.horizontalHeader()
    modes = [hdr.sectionResizeMode(c) for c in range(hdr.count())]
    stretch = hdr.stretchLastSection()
    table.setUpdatesEnabled(False)
    for c in range(hdr.count()):
        hdr.setSectionResizeMode(c, QHeaderView.Interactive)
    try:
        yield
    finally:
        for c, m in enumerate(modes[: hdr.count()]):
            hdr.setSectionResizeMode(c, m)
        hdr.setStretchLastSection(stretch)
        table.setUpdatesEnabled(True)


def read_moment(text: str) -> tuple[QDate, QTime | None] | None:
    """:func:`radriskmap.typed.read_moment` in Qt's types."""
    got = typed.read_moment(text)
    if got is None:
        return None
    day, clock = got
    return QDate(day.year, day.month, day.day), None if clock is None else QTime(clock.hour, clock.minute)


class _FirstClick(QObject):
    """The first click into a field selects what is in it, as the Tab key does, so that what is typed replaces
    it; the next click places the cursor.  3.7 typed into the middle of 1.0000 was refused without a word, and
    at its start it became 371."""

    def __init__(self, field: QWidget, edit: QLineEdit) -> None:
        super().__init__(field)
        self._edit, self._first = edit, True
        self._select = field.selectAll if isinstance(field, QAbstractSpinBox) else edit.selectAll
        for w in {field, edit}:
            w.installEventFilter(self)
        edit.textEdited.connect(self._typed)

    def _typed(self, *_) -> None:
        self._first = False

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.FocusIn:
            # after a look at another window the typing goes on where it was
            self._first |= ev.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason)
        elif ev.type() == QEvent.MouseButtonRelease and obj is self._edit and ev.button() == Qt.LeftButton:
            if self._first and not self._edit.hasSelectedText():  # else a part was chosen by dragging
                self._select()
            self._first = False
        return False


def searchable(box: QComboBox) -> None:
    """A list to choose from or to type in."""
    box.setEditable(True)
    _FirstClick(box, box.lineEdit())


class _Marked:
    """A field that shows what is wrong with it: a red frame, the reason in its hover text and, when the
    field is left, the reason below it for some seconds."""

    _own_tip = ""

    def _mark(self, why: str) -> None:
        if not self.property("wrong"):
            self._own_tip = self.toolTip()
        self.setToolTip(why or self._own_tip)
        if bool(self.property("wrong")) != bool(why):
            self.setProperty("wrong", bool(why))
            self.style().unpolish(self)
            self.style().polish(self)

    def _tell(self, why: str) -> None:
        self._mark(why)
        # a moment later: Qt takes a hint away when the focus moves and when the mouse button goes up
        QTimer.singleShot(250, self, self._show_reason)

    def _show_reason(self) -> None:
        if self.property("wrong") and self.isVisible() and self.isActiveWindow():
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.toolTip(), self, QRect(), 8000)


class DateField(_Marked, QLineEdit):
    """A date (with ``time``: and a time) typed or pasted in any usual form, or picked from a calendar.

    Qt's own date box edits the year, month and day separately: a typed "-" after the year skipped
    the month, so 2026-11-08 could be stored as another date without a word.  Here the text is read
    as a whole; what cannot be read stays on screen, framed in red, with a message."""

    dateChanged = Signal(QDate)

    def __init__(self, value: QDate | QDateTime | None = None, time: bool = False, parent=None,
                 optional: bool = False):
        super().__init__(parent)
        now = QDateTime.currentDateTime()
        self._time = time
        self._optional = optional  # may stay empty: date() is then not valid
        self._date, self._clock = now.date(), QTime(now.time().hour(), now.time().minute())
        self._latest: QDateTime | None = None
        _FirstClick(self, self)
        self.setLayoutDirection(Qt.LeftToRight)  # a date reads from the left in Arabic too
        self.pick = QAction(QIcon(str(theme.ASSETS / "chevron_down.png")), _t("pick"), self)
        self.pick.triggered.connect(self.open_calendar)
        self.addAction(self.pick, QLineEdit.TrailingPosition)
        self.textEdited.connect(self._typed)
        self.editingFinished.connect(self._settle)
        if isinstance(value, QDateTime):
            self.setDateTime(value)
        elif value is not None or not optional:
            self._set(value if value is not None else self._date, self._clock)

    # ---- value
    def _read(self) -> tuple[QDate, QTime] | None:
        got = read_moment(self.text())
        if got is None or (self._time and got[1] is None):
            return None
        return got[0], got[1] if self._time else self._clock

    def _now(self) -> tuple[QDate, QTime]:
        if self._optional and not self.text().strip():
            return QDate(), self._clock
        return self._read() or (self._date, self._clock)

    def date(self) -> QDate:
        return self._now()[0]

    def dateTime(self) -> QDateTime:  # noqa: N802
        return QDateTime(*self._now())

    def setDate(self, day: QDate) -> None:  # noqa: N802
        self._set(day, self._clock)

    def setDateTime(self, moment: QDateTime) -> None:  # noqa: N802
        self._set(moment.date(), QTime(moment.time().hour(), moment.time().minute()))

    def setMaximumDateTime(self, moment: QDateTime) -> None:  # noqa: N802
        self._latest = moment

    def setReadOnly(self, on: bool) -> None:  # noqa: N802
        super().setReadOnly(on)
        self.pick.setVisible(not on)  # there is nothing to choose

    def _set(self, day: QDate, clock: QTime) -> None:
        if not day.isValid():
            return
        changed = (day, clock) != (self._date, self._clock)
        self._date, self._clock = day, clock
        self.setText(day.toString("yyyy-MM-dd") + (clock.toString(" HH:mm") if self._time else ""))
        self._mark("")
        if changed:
            self.dateChanged.emit(day)

    # ---- what is wrong with the text
    def problem(self) -> str:
        """Why the text cannot be used, or an empty string."""
        form = "2026-11-08 14:30" if self._time else "2026-11-08"
        got = read_moment(self.text())
        if got is None:
            text = self.text().strip()
            if not text and self._optional:
                return ""
            return _t("bad", text=text, form=form) if text else _t("empty", form=form)
        if self._time and got[1] is None:
            return _t("no_time", form=form)
        if self._latest is not None and QDateTime(got[0], got[1] or QTime(0, 0)) > self._latest:
            return _t("late")
        return ""

    def _typed(self, *_) -> None:
        self._mark("")
        got = self._read()
        if got is not None and got != (self._date, self._clock):
            self._date, self._clock = got
            self.dateChanged.emit(self._date)

    def _settle(self) -> None:
        """The user leaves the field: show the date as understood, or say that it was not."""
        why = self.problem()
        if why:
            self._tell(why)
        else:
            self._set(*self._now())

    # ---- mouse, keys and calendar
    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        self.selectAll()

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        key = ev.key()
        if self.isReadOnly():
            super().keyPressEvent(ev)
        elif key == Qt.Key_F4 or (key == Qt.Key_Down and ev.modifiers() & Qt.AltModifier):
            self.open_calendar()
        elif key in (Qt.Key_Up, Qt.Key_Down) and not self.problem():
            self._step(1 if key == Qt.Key_Up else -1)
        else:
            super().keyPressEvent(ev)

    def _step(self, by: int) -> None:
        """Up and Down change the part under the cursor."""
        at = self.selectionStart() if self.hasSelectedText() else self.cursorPosition()
        day, clock = self._now()
        starts = (0, 5, 8, 11, 14)
        part = max(i for i, x in enumerate(starts) if at >= x)
        if part < 3:
            day = (day.addYears, day.addMonths, day.addDays)[part](by)
        else:
            clock = clock.addSecs(by * (3600 if part == 3 else 60))
        self._set(day, clock)
        self.setSelection(starts[part], 4 if part == 0 else 2)

    def open_calendar(self) -> None:
        box = QFrame(self, Qt.Popup)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.setLayoutDirection(QGuiApplication.layoutDirection())
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 4, 4, 4)
        self.calendar = QCalendarWidget()
        arabic = language() == "ar"
        self.calendar.setLocale(QLocale(QLocale.Arabic, QLocale.Libya) if arabic else QLocale(QLocale.English))
        self.calendar.setFirstDayOfWeek(Qt.Saturday if arabic else Qt.Monday)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        if self._latest is not None:
            self.calendar.setMaximumDate(self._latest.date())
        self.calendar.setSelectedDate(self.date())
        lay.addWidget(self.calendar)

        def chosen(day: QDate) -> None:
            self.setDate(day)
            box.close()
            self.setFocus()

        self.calendar.clicked.connect(chosen)
        self.calendar.activated.connect(chosen)
        box.adjustSize()
        at = self.mapToGlobal(QPoint(0, self.height()))
        room = self.screen().availableGeometry()
        box.move(max(room.left(), min(at.x(), room.right() - box.width())),
                 max(room.top(), min(at.y(), room.bottom() - box.height())))
        box.show()


def inputs_ok(form: QWidget) -> bool:
    """Before saving: every date and number typed in ``form`` can be used; otherwise say which cannot."""
    for field in form.findChildren(QWidget):
        why = field.problem() if isinstance(field, (DateField, _Ranged)) and field.isEnabled() else ""
        if why:
            name = field.accessibleName()
            title = QWidget.window(form).windowTitle()  # some dialogs keep the main window as .window
            QMessageBox.warning(form, title, f"{name}: {why}" if name else why)
            field.setFocus()
            field.selectAll()
            return False
    return True


def may_save(session, parent: QWidget) -> bool:
    """Whether a change can still reach the file; else says so.  Asked at the moment of saving: another
    computer may have taken over the lock while the form was open."""
    if not session.read_only:
        return True
    QMessageBox.warning(parent, parent.windowTitle(), tr("not_saved_read_only"))
    return False


def ask_unsaved(parent: QWidget, title: str, text: str) -> str:
    """What to do with text that was typed and not saved: "save", "discard" or "back"."""
    box = QMessageBox(QMessageBox.Warning, title, text, parent=parent)
    save = box.addButton(_t("save"), QMessageBox.AcceptRole)
    drop = box.addButton(_t("drop"), QMessageBox.DestructiveRole)
    back = box.addButton(_t("back"), QMessageBox.RejectRole)
    box.setDefaultButton(save)
    box.setEscapeButton(back)
    box.exec()
    return {save: "save", drop: "discard"}.get(box.clickedButton(), "back")


class _Ranged(_Marked):
    """In Qt's own field a number outside the range (latitude 45) cannot be typed to its end, and what
    stands there is replaced by the last good number without a word.  Here it can be typed; one that
    was not taken gives way to the number from before the typing, and :func:`inputs_ok` asks to check
    the field."""

    _refused: str | None = None  # what was typed last and not taken
    _before: float | None = None  # the number that stood there when the typing began

    def _watch(self) -> None:
        self.lineEdit().textEdited.connect(self._typed)
        self.valueChanged.connect(self._forget)
        self.editingFinished.connect(self._ended)
        _FirstClick(self, self.lineEdit())

    def _forget(self, *_) -> None:
        self._refused = None
        self._mark("")

    def _typed(self, *_) -> None:
        if self._before is None:
            self._before = self.value()  # Qt reads the text only after this signal
        self._forget()

    def _ended(self) -> None:
        text, before, self._before = self._refused, self._before, None
        if text is not None and before is not None:
            self.setValue(before)  # 1.25, on the way to 1,250, was not meant either
        if text:
            self._refused = text
            self._tell(self._why(text))

    def _why(self, text: str) -> str:
        low, high = (f"{v:,.10g}" for v in (self.minimum(), self.maximum()))
        return _t("range", text=text, low=low, high=high)

    def _bare(self, text: str) -> str:
        return text.removeprefix(self.prefix()).removesuffix(self.suffix()).strip()

    def validate(self, text: str, pos: int) -> object:
        if not (self.prefix() or self.suffix() or text == self.specialValueText()):
            # Qt takes the blank of an empty field for one before the cursor: 32 became 23
            pos = max(0, pos - (len(text) - len(text.lstrip())))
            text = text.strip()
        found = super().validate(text, pos)
        digits = self.decimals() if isinstance(self, QDoubleSpinBox) else 0
        number = rf"-?\d{{1,12}}(\.\d{{0,{digits}}})?" if digits else r"-?\d{1,9}"
        if found[0] == QValidator.State.Invalid and re.fullmatch(number, self._bare(text)):
            return QValidator.State.Intermediate, text, pos
        return found

    def fixup(self, text: str) -> str:
        self._refused = self._bare(text)
        return text  # not Qt's own help: it takes the comma out of 1,250 and goes on with 1250

    def problem(self) -> str:
        """Why the number typed last was not taken; said once, so that the one put back can be saved."""
        text, self._refused = self._refused, None
        if not text:
            return ""
        value = self.cleanText().strip()
        return self._why(text) + ("\n" + _t("kept", value=value) if value else "")


class SpinBox(_Ranged, QSpinBox):
    """Number field whose text keeps clear of the frame: Qt ignores the style sheet's padding
    in a left-to-right spin box."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lineEdit().setTextMargins(6, 0, 6, 0)
        self._watch()


class DoubleSpinBox(_Ranged, QDoubleSpinBox):
    """Decimal :class:`SpinBox`; a comma is the decimal mark too (3,5 is 3.5, never 35).  Where 1250 can
    be meant as well, 1,250 is refused with a message, as in an Excel file."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLocale(QLocale.c())  # a dot, whatever the regional settings of Windows
        self.lineEdit().setTextMargins(6, 0, 6, 0)
        self._watch()

    def _two_ways(self, text: str) -> bool:
        text = self._bare(text)
        if re.fullmatch(r"-?\d+([.,]\d+)+[.,]\d*", text):  # 1,250.5 on the way or complete
            return True
        return unclear_number(text) and float(text.replace(",", "")) <= self.maximum()

    def _why(self, text: str) -> str:
        return _t("unclear", text=text) if self._two_ways(text) else super()._why(text)

    def validate(self, text: str, pos: int) -> object:
        text = latin_number(text)
        if self._two_ways(text):
            return QValidator.State.Intermediate, text, pos
        state, plain, pos = super().validate(text.replace(",", "."), pos)
        # a comma stays as typed until the field is left: 1,25 may go on to 1,250
        return state, text if len(text) == len(plain) else plain, pos

    def valueFromText(self, text: str) -> float:  # noqa: N802
        return super().valueFromText(plain_decimal(text))


class ActivitySpinBox(DoubleSpinBox):
    """An activity with the digits it has, no less and no more: 0.000037 TBq is not cut to 0, and 220
    is not shown as 220.0000."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDecimals(30)  # kept to the last digit, whatever the unit
        self.setRange(0, 1e15)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        text = f"{Decimal(repr(value)):f}"
        return text.rstrip("0").rstrip(".") if "." in text else text


def align_text(edit) -> None:
    """Start the lines of a plain text field on the reading side: Qt puts Arabic text on the left."""
    option = edit.document().defaultTextOption()
    rtl = QGuiApplication.isRightToLeft()
    option.setTextDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    option.setAlignment((Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute)
    edit.document().setDefaultTextOption(option)


def _eye_icon(crossed: bool) -> QIcon:
    """An eye drawn in code (no image files), in the text colour of the current theme."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    colour = QColor("#c9ced6") if theme.is_dark() else QColor("#4a525c")
    p.setPen(QPen(colour, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    outline = QPainterPath()
    outline.moveTo(6, 32)
    outline.quadTo(32, 6, 58, 32)
    outline.quadTo(32, 58, 6, 32)
    p.drawPath(outline)
    p.setBrush(colour)
    p.drawEllipse(QPointF(32, 32), 8, 8)
    if crossed:
        p.drawLine(QPointF(12, 54), QPointF(52, 10))
    p.end()
    return QIcon(pm)


class PasswordEdit(QLineEdit):
    """Masked line edit with an eye button that shows the typed password.

    The password is hidden again whenever the field is cleared or hidden, so it is
    never left readable on screen (after a failed attempt, when a dialog closes, or
    when the idle lock comes back)."""

    def __init__(self, parent=None, answer: bool = False):
        super().__init__(parent)
        self._tips = ("answer_show", "answer_hide") if answer else ("pw_show", "pw_hide")
        self.setEchoMode(QLineEdit.Password)
        self.reveal = QAction(self)
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self._show)
        self.addAction(self.reveal, QLineEdit.TrailingPosition)
        self._show(False)

    def _show(self, on: bool) -> None:
        self.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        self.reveal.setIcon(_eye_icon(crossed=on))
        tip = tr(self._tips[on])
        self.reveal.setToolTip(tip)
        self.reveal.setText(tip)

    def conceal(self) -> None:
        self.reveal.setChecked(False)

    def clear(self) -> None:  # noqa: D102 - also hides the text again
        self.conceal()
        super().clear()

    def hideEvent(self, ev):  # noqa: N802
        self.conceal()
        super().hideEvent(ev)


def keep_on_screen(window: QWidget) -> None:
    """A window about to open is not larger than the free part of the screen, title bar included."""
    frame = QSize(16, 40)  # borders and title bar
    window.resize(window.size().boundedTo(window.screen().availableSize() - frame))


class ResizableDialog(QDialog):
    """Dialog with a maximize button in its title bar (tables, maps and long forms), never larger
    than the screen: its buttons stay in reach on a small laptop with large text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setSizeGripEnabled(True)

    def setVisible(self, on: bool) -> None:  # noqa: N802
        if on and not self.isVisible() and not self.isMaximized():
            keep_on_screen(self)
        super().setVisible(on)


def cover_rect(image_w: int, image_h: int, target: QRectF) -> QRectF:
    """Part of an image that fills ``target`` without distortion (CSS ``cover``)."""
    scale = max(target.width() / image_w, target.height() / image_h)
    w, h = target.width() / scale, target.height() / scale
    return QRectF((image_w - w) / 2, (image_h - h) / 2, w, h)
