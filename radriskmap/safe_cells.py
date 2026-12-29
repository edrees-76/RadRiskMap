"""Spreadsheet formula injection guard for everything the program exports.

A text such as ``=HYPERLINK("http://...")`` or ``@SUM(...)`` in a facility name (for example from an
imported external register) would run as a formula when the exported file is opened in Excel.

- xlsx: the cell keeps the exact text but is stored as text, never as a formula, so a re-import
  gives back the same value;
- CSV: a text starting with = + - @ (or a tab / carriage return), after any spaces, gets a leading apostrophe, the
  usual guard (OWASP "CSV injection"), since a CSV file cannot mark a field as text.
"""

from __future__ import annotations

from typing import Any

TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def risky(v: object) -> bool:
    """Spaces in front do not count: some spreadsheet programs drop them and run the rest."""
    return isinstance(v, str) and (v.startswith(TRIGGERS) or v.lstrip().startswith(TRIGGERS))


def csv_value(v: Any) -> Any:
    return "'" + v if risky(v) else v


def csv_row(row: Any) -> Any:
    """A CSV row (list or dict) with every risky text neutralised."""
    if isinstance(row, dict):
        return {k: csv_value(v) for k, v in row.items()}
    return [csv_value(v) for v in row]


def xlsx_as_text(ws: Any, min_row: int = 1) -> None:
    """Store every risky text cell of an openpyxl sheet as text (openpyxl makes "=..." a formula)."""
    for row in ws.iter_rows(min_row=min_row):
        for c in row:
            if risky(c.value):
                c.data_type = "s"
