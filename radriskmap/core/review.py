"""Quarters for the quarterly OODA review (Observe, Orient, Decide, Act)."""

from __future__ import annotations

from datetime import date, timedelta


def quarter_of(d: date) -> tuple[int, int]:
    return d.year, (d.month - 1) // 3 + 1


def quarter_bounds(year: int, quarter: int) -> tuple[date, date]:
    """First and last day of the quarter."""
    if quarter not in (1, 2, 3, 4):
        raise ValueError("quarter must be 1..4")
    start = date(year, 3 * quarter - 2, 1)
    nxt = date(year + 1, 1, 1) if quarter == 4 else date(year, 3 * quarter + 1, 1)
    return start, nxt - timedelta(days=1)


def previous_quarter(year: int, quarter: int) -> tuple[int, int]:
    return (year - 1, 4) if quarter == 1 else (year, quarter - 1)


def next_quarter(year: int, quarter: int) -> tuple[int, int]:
    return (year + 1, 1) if quarter == 4 else (year, quarter + 1)


def default_quarter(today: date) -> tuple[int, int]:
    """The quarter to review: the one just ended, unless today is in its last month."""
    year, q = quarter_of(today)
    if today.month % 3 == 0:  # the committee meets near the end of the quarter
        return year, q
    return previous_quarter(year, q)
