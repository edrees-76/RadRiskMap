"""Dates and numbers as people write them, in the forms of the program and in Excel files."""

from __future__ import annotations

import re
from datetime import date, time

_LATIN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
_MARKS = str.maketrans(
    "\u066b\u066c\u060c", ".,,"
)  # Arabic decimal and thousands signs, Arabic comma
# direction marks that come along when text is copied from an Arabic document
_UNSEEN = dict.fromkeys(
    (0x061C, 0x200E, 0x200F, 0xFEFF, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
)
_MOMENT = re.compile(
    r"(?:(\d{4})[-/. ](\d{1,2})[-/. ](\d{1,2})|(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4})|(\d{4})(\d\d)(\d\d))"
    r"(?:[ T]+(\d{1,2}):(\d\d)(?::\d\d(?:\.\d+)?)?|(?(9)[ T]*|[ T]+)(\d\d)(\d\d))?"
)


# "1,500" is 1500 to some people and 1.5 to others (decimal comma): a 1000x difference in activity,
# so it is refused rather than guessed; "0,250" is only a decimal
_UNCLEAR = re.compile(r"[+-]?[1-9]\d{0,2}(,\d{3})+(\.\d*)?")


def latin_number(text: str) -> str:
    """A typed number in the digits 0-9, with its dots and commas as they were written."""
    return text.translate(_LATIN).translate(_UNSEEN).translate(_MARKS)


def plain_decimal(text: str) -> str:
    """A typed number with the dot as its decimal mark: 3,5 and ٣٫٥ are 3.5."""
    return latin_number(text).replace(",", ".")


def unclear_number(text: str) -> bool:
    """Whether the comma of a typed number may separate thousands or decimals: 1,500."""
    return bool(_UNCLEAR.fullmatch(latin_number(text).strip()))


def read_moment(text: str) -> tuple[date, time | None] | None:
    """The date (and time) a person wrote: 2026-11-08, 2026/11/8, 20261108, 8/11/2026, with or
    without 14:30; None when it is not a date.  Day before month, as Libyan documents write it."""
    text = re.sub("[\u2010-\u2015\u2212\u0640\\\\]", "-", text.translate(_LATIN).translate(_UNSEEN))
    text = re.sub(r"\s*([-/.:])\s*", r"\1", re.sub(r"\s+", " ", text)).strip()
    m = _MOMENT.fullmatch(text)
    if m is None:
        return None
    g = m.groups()
    y, mo, d = g[:3] if g[0] else (g[5], g[4], g[3]) if g[3] else g[6:9]
    hours, minutes = g[9] or g[11], g[10] or g[12]
    try:
        day = date(int(y), int(mo), int(d))
        clock = time(int(hours), int(minutes)) if hours else None
    except ValueError:  # 31 February, 25:00
        return None
    return (day, clock) if 1900 <= day.year <= 2100 else None
