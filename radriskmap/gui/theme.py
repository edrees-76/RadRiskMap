"""Light / dark appearance.

``set_choice("light" | "dark" | "system")`` picks the theme ("system" follows the Windows app
mode); ``apply(app)`` sets the Qt palette, and the custom-painted widgets (map, Farmer chart)
read their colours with :func:`color` / :func:`css`.  PDF reports always use the light theme
(:func:`forced`).
"""
from __future__ import annotations

from contextlib import contextmanager

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

CHOICES = ("system", "light", "dark")

LIGHT = {
    "sea": "#d6e9f5", "land": "#f6f1e4", "border": "#9a9384",
    "city": "#222222", "town": "#555555", "city_dot": "#444444", "town_dot": "#777777",
    "grid": (40, 90, 140, 80), "tag_bg": (255, 255, 255, 200), "tag_fg": (30, 70, 110),
    "cross": (20, 20, 20, 110), "badge_bg": (255, 255, 255, 235), "badge_fg": (20, 20, 20),
    "badge_border": (120, 120, 120),
    "legend_bg": (255, 255, 255, 225), "legend_border": "#999999", "legend_fg": "#222222", "scale": "#222222",
    "marker_pen": "#333333", "marker_sel": "#000000",
    "chart_bg": "#ffffff", "chart_grid": (0, 0, 0, 40), "chart_axis": "#444444", "chart_point_pen": "#000000",
    "panel_bg": "#fafafa", "panel_border": "#dddddd", "muted": "#5b6773", "accent": "#0B3D63",
    "error": "#c92a2a", "note_bg": "#f3f6fa", "note_border": "#d5dbe1",
}
DARK = {
    "sea": "#14212c", "land": "#2b2925", "border": "#6f695e",
    "city": "#eceff2", "town": "#a9b0b8", "city_dot": "#d4d8dd", "town_dot": "#8b929a",
    "grid": (120, 170, 220, 70), "tag_bg": (30, 34, 40, 215), "tag_fg": (170, 200, 235),
    "cross": (235, 235, 235, 110), "badge_bg": (36, 40, 47, 240), "badge_fg": (235, 237, 240),
    "badge_border": (110, 116, 126),
    "legend_bg": (36, 40, 47, 230), "legend_border": "#59606b", "legend_fg": "#e6e8eb", "scale": "#e6e8eb",
    "marker_pen": "#101214", "marker_sel": "#ffffff",
    "chart_bg": "#1f2329", "chart_grid": (255, 255, 255, 40), "chart_axis": "#c8cdd3", "chart_point_pen": "#101214",
    "panel_bg": "#262a31", "panel_border": "#3b414b", "muted": "#9aa4ae", "accent": "#8cbcf0",
    "error": "#ff7b7b", "note_bg": "#262a31", "note_border": "#3b414b",
}

_choice = "system"
_mode = "light"


def system_is_dark() -> bool:
    app = QGuiApplication.instance()
    if app is None:
        return False
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return False


def set_choice(choice: str) -> None:
    global _choice, _mode
    _choice = choice if choice in CHOICES else "system"
    _mode = ("dark" if system_is_dark() else "light") if _choice == "system" else _choice


def choice() -> str:
    return _choice


def is_dark() -> bool:
    return _mode == "dark"


def _value(key: str):
    return (DARK if _mode == "dark" else LIGHT)[key]


def color(key: str) -> QColor:
    v = _value(key)
    return QColor(*v) if isinstance(v, tuple) else QColor(v)


def css(key: str) -> str:
    v = _value(key)
    if isinstance(v, tuple):
        return f"rgba({v[0]},{v[1]},{v[2]},{v[3] if len(v) > 3 else 255})"
    return v


def band(c: QColor) -> QColor:
    """Risk-band fill of the Farmer chart: pale in light mode, deep in dark mode."""
    return QColor(c).darker(185) if is_dark() else QColor(c).lighter(135)


@contextmanager
def forced(mode: str):
    """Temporarily render in ``mode`` (the PDF report is always light)."""
    global _mode
    old = _mode
    _mode = mode
    try:
        yield
    finally:
        _mode = old


def apply(app) -> None:
    """Fusion style with a dark palette, or the platform's own light look."""
    if is_dark():
        app.setStyle("Fusion")
        p = QPalette()
        base, alt, text, window = QColor("#1e2227"), QColor("#262a31"), QColor("#e6e8eb"), QColor("#2a2e35")
        for role, c in ((QPalette.Window, window), (QPalette.WindowText, text), (QPalette.Base, base),
                        (QPalette.AlternateBase, alt), (QPalette.ToolTipBase, QColor("#30353d")),
                        (QPalette.ToolTipText, text), (QPalette.Text, text), (QPalette.Button, window),
                        (QPalette.ButtonText, text), (QPalette.BrightText, QColor("#ff6b6b")),
                        (QPalette.Link, QColor("#8cbcf0")), (QPalette.Highlight, QColor("#2f6db3")),
                        (QPalette.HighlightedText, QColor("#ffffff")), (QPalette.PlaceholderText, QColor("#8b929a"))):
            p.setColor(role, c)
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(QPalette.Disabled, role, QColor("#6c737c"))
        app.setPalette(p)
    else:
        app.setStyle("windowsvista" if "windowsvista" in _styles() else "Fusion")
        app.setPalette(app.style().standardPalette())


def _styles() -> list[str]:
    from PySide6.QtWidgets import QStyleFactory
    return [s.lower() for s in QStyleFactory.keys()]
