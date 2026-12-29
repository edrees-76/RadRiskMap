"""The period a report is about: a quarter, a year, the last twelve months or two dates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .plan import add_months
from .review import previous_quarter, quarter_bounds, quarter_of

KINDS = ("quarter", "last_quarter", "year", "last_year", "months", "own")


@dataclass(frozen=True)
class Period:
    kind: str  # of KINDS: how it was chosen
    start: date
    end: date  # the last day of it

    def holds(self, day: str) -> bool:
        """Whether a recorded date or time ("2026-05-01", "2026-05-01T10:00:00") lies in it."""
        return self.start.isoformat() <= day[:10] <= self.end.isoformat()


def period(kind: str, today: date, start: date | None = None, end: date | None = None) -> Period:
    """The period of that kind, as far as it is over: nothing is recorded for the days to come."""
    if kind == "quarter":
        start, end = quarter_bounds(*quarter_of(today))
    elif kind == "last_quarter":
        start, end = quarter_bounds(*previous_quarter(*quarter_of(today)))
    elif kind == "year":
        start, end = date(today.year, 1, 1), today
    elif kind == "last_year":
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    elif kind == "months":
        start, end = add_months(today, -12) + timedelta(days=1), today
    elif kind != "own" or start is None or end is None:
        raise ValueError(kind)
    start, end = min(start, end), max(start, end)  # the two dates in any order
    return Period(kind, min(start, today), min(end, today))
