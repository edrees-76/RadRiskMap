"""A progress bar with a Cancel button, for work that keeps the window busy for more than a moment."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QProgressDialog

from .i18n import tr
from .pages import scaled

Step = Callable[[int, int], None]  # done, of
APPEARS_AFTER = 500  # ms: shorter work shows no bar
TICKS = 1000


class Cancelled(Exception):
    """The user pressed Cancel.  Whoever writes a file writes it whole, at the end, so nothing is
    left half done."""


def part(step: Step | None, start: float, end: float) -> Step | None:
    """``step`` for one part of the work: from ``start`` to ``end`` of the whole, which is 1."""
    if step is None:
        return None
    return lambda done, of: step(round(TICKS * (start + (end - start) * done / max(of, 1))), TICKS)


@contextmanager
def progress(window, title: str, text: str) -> Iterator[Step]:
    """Give the work inside a ``step(done, of)``; it raises :class:`Cancelled` after Cancel."""
    bar = QProgressDialog(text, tr("btn_cancel"), 0, TICKS, window)
    bar.setWindowTitle(title)
    bar.setWindowModality(Qt.WindowModality.WindowModal)
    bar.setMinimumWidth(scaled(420))
    bar.setMinimumDuration(APPEARS_AFTER)
    bar.setAutoClose(False)
    bar.setAutoReset(False)
    idle = getattr(window, "idle", None)

    def step(done: int, of: int) -> None:
        if idle is not None and idle.timer.isActive():
            idle.timer.start()  # the program is working: not the time to lock it
        bar.setValue(round(TICKS * done / max(of, 1)))  # also lets the bar and its button answer
        if bar.wasCanceled():
            raise Cancelled

    try:
        yield step
    finally:
        bar.close()
        bar.deleteLater()
