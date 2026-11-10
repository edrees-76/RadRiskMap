"""Blurred map of Libya behind the maximized login window.

The images are made by ``docs/tools/make_login_background.py`` from the map data
shipped with the program.  They show public geography only: the login window is
on screen before anyone has signed in, so no facility or source may appear in it.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QPixmap

from . import theme

ASSET = Path(__file__).with_name("assets") / "login_map_{mode}.jpg"


@lru_cache(maxsize=2)
def _load(mode: str) -> QPixmap | None:
    path = ASSET.with_name(ASSET.name.format(mode=mode))
    pm = QPixmap(str(path))
    return None if pm.isNull() else pm


def pixmap() -> QPixmap | None:
    """Background for the current theme, or None when the image is missing."""
    return _load("dark" if theme.is_dark() else "light")
