"""Light / dark appearance (v0.4 modern look: Fluent-style light, "operations centre" dark).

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
SCALES = (100, 115, 130)  # text size, % of the normal 10 pt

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
    # interface surfaces (style sheet)
    "bg": "#f3f5f8", "surface": "#ffffff", "surface2": "#f7f9fb", "line": "#e1e6ec", "text": "#1b2430",
    "text2": "#5b6773", "primary": "#0f6cbd", "primary_hover": "#115ea3", "on_primary": "#ffffff",
    "sel": "#e8f1fb", "danger": "#c4314b", "on_danger": "#ffffff", "rail": "#ffffff",
}
DARK = {
    "sea": "#0a1520", "land": "#16212e", "border": "#3d5168",
    "city": "#eceff2", "town": "#a9b0b8", "city_dot": "#d4d8dd", "town_dot": "#8b929a",
    "grid": (120, 170, 220, 70), "tag_bg": (30, 34, 40, 215), "tag_fg": (170, 200, 235),
    "cross": (235, 235, 235, 110), "badge_bg": (36, 40, 47, 240), "badge_fg": (235, 237, 240),
    "badge_border": (110, 116, 126),
    "legend_bg": (36, 40, 47, 230), "legend_border": "#59606b", "legend_fg": "#e6e8eb", "scale": "#e6e8eb",
    "marker_pen": "#101214", "marker_sel": "#ffffff",
    "chart_bg": "#111c2a", "chart_grid": (255, 255, 255, 40), "chart_axis": "#c8cdd3", "chart_point_pen": "#101214",
    "panel_bg": "#16233a", "panel_border": "#243650", "muted": "#8fa1b5", "accent": "#5cc8ec",
    "error": "#ff7b7b", "note_bg": "#16233a", "note_border": "#243650",
    "bg": "#0b1420", "surface": "#111c2a", "surface2": "#16233a", "line": "#22344c", "text": "#e6edf5",
    "text2": "#8fa1b5", "primary": "#22b8e0", "primary_hover": "#4cc9ec", "on_primary": "#04121c",
    "sel": "#16334a", "danger": "#e5484d", "on_danger": "#ffffff", "rail": "#0e1826",
}

_choice = "system"
_mode = "light"
_scale = 100


def set_scale(pct) -> None:
    global _scale
    try:
        pct = int(pct)
    except (TypeError, ValueError):
        pct = 100
    _scale = pct if pct in SCALES else 100


def scale() -> int:
    return _scale


def pt(size: float) -> str:
    """A font size of the style sheet at the chosen text size."""
    return f"{size * _scale / 100:.1f}pt"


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


def palette() -> QPalette:
    """Qt palette from the theme tokens (both modes)."""
    p = QPalette()
    c = color
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "surface"),
                      (QPalette.AlternateBase, "surface2"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Link, "primary"), (QPalette.Highlight, "primary"),
                      (QPalette.HighlightedText, "on_primary"), (QPalette.PlaceholderText, "text2")):
        p.setColor(role, c(key))
    p.setColor(QPalette.BrightText, c("danger"))
    disabled = QColor(c("text2"))
    disabled.setAlpha(150)
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, disabled)
    return p


def style_sheet() -> str:
    """Application style sheet: rounded surfaces, quiet borders, one accent colour.

    Spin boxes, combo boxes and check boxes are deliberately left out: styling them makes Qt drop
    their arrows and ticks; the Fusion style draws them in the theme colours from the palette."""
    v = {k: css(k) for k in ("bg", "surface", "surface2", "line", "text", "text2", "primary", "primary_hover",
                             "on_primary", "sel", "danger", "on_danger", "rail")}
    v.update(pt9=pt(9), pt12=pt(12), pt15=pt(15), pt20=pt(20))
    return """
QMainWindow, QDialog {{ background: {bg}; }}
QToolTip {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 6px; padding: 4px 8px; }}
QPushButton {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 6px;
              padding: 5px 14px; min-height: 18px; }}
QPushButton:hover {{ border-color: {primary}; }}
QPushButton:pressed {{ background: {sel}; }}
QPushButton:default {{ background: {primary}; color: {on_primary}; border-color: {primary}; }}
QPushButton:default:hover {{ background: {primary_hover}; }}
QPushButton:disabled {{ color: {text2}; background: {surface2}; border-color: {line}; }}
QPushButton:flat {{ border: none; background: transparent; }}
QPushButton:flat:hover {{ background: {sel}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 6px; padding: 3px 6px;
    selection-background-color: {primary}; selection-color: {on_primary}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {primary}; }}
QComboBox QAbstractItemView {{ background: {surface}; border: 1px solid {line}; selection-background-color: {sel};
                               selection-color: {text}; }}
QTableView, QTreeView, QListView {{ background: {surface}; alternate-background-color: {surface2}; color: {text};
    border: 1px solid {line}; border-radius: 8px; gridline-color: {line};
    selection-background-color: {sel}; selection-color: {text}; }}
QHeaderView::section {{ background: {surface2}; color: {text2}; border: none; border-bottom: 1px solid {line};
                        padding: 6px 8px; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {line}; border-radius: 8px; background: {surface}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {text2}; padding: 7px 16px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {primary}; border-bottom: 2px solid {primary}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {text}; }}
QGroupBox {{ background: {surface}; border: 1px solid {line}; border-radius: 8px; margin-top: 16px;
            padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; padding: 0 6px; color: {text};
                   font-weight: 600; }}
QMenuBar {{ background: {surface}; color: {text}; border-bottom: 1px solid {line}; }}
QMenuBar::item:selected {{ background: {sel}; border-radius: 4px; }}
QMenu {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {sel}; color: {text}; }}
QMenu::item:disabled {{ color: {text2}; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 4px 8px; }}
QStatusBar {{ background: {surface}; color: {text2}; border-top: 1px solid {line}; }}
QStatusBar QLabel {{ color: {text2}; }}
QToolBar {{ background: {bg}; border: none; spacing: 4px; padding: 0 8px; }}
QToolBar QToolButton {{ background: transparent; color: {text}; border: 1px solid transparent; border-radius: 6px;
                       padding: 3px 10px; }}
QToolBar QToolButton:hover {{ background: {sel}; }}
QToolBar QToolButton:disabled {{ color: {text2}; }}
QSplitter::handle {{ background: {bg}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: {line}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {text2}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLabel {{ color: {text}; background: transparent; }}
/* modern shell */
#NavRail {{ background: {rail}; border-left: 1px solid {line}; border-right: 1px solid {line}; }}
#NavRail QToolButton {{ background: transparent; color: {text2}; border: none; border-radius: 8px;
                        padding: 6px 2px; font-size: {pt9}; }}
#NavRail QToolButton:hover {{ background: {sel}; color: {text}; }}
#NavRail QToolButton:checked {{ background: {sel}; color: {primary}; font-weight: 600; }}
#NavRail QToolButton:disabled {{ color: {line}; }}
#RailBrand {{ color: {primary}; font-weight: 700; }}
#TopBar {{ background: {surface}; border-bottom: 1px solid {line}; }}
#AppTitle {{ font-size: {pt15}; font-weight: 700; color: {text}; }}
#AppSubtitle {{ color: {text2}; }}
#SearchButton {{ background: {bg}; color: {text2}; border: 1px solid {line}; border-radius: 16px;
                 padding: 6px 16px; text-align: left; }}
#SearchButton:hover {{ border-color: {primary}; }}
#EmergencyButton {{ background: {danger}; color: {on_danger}; border: none; border-radius: 16px;
                    padding: 6px 16px; font-weight: 600; }}
#EmergencyButton:hover {{ background: {danger}; border: 2px solid {text}; }}
#EmergencyButton:disabled {{ background: {surface2}; color: {text2}; }}
#TopIcon, #UserChip {{ background: transparent; color: {text}; border: 1px solid transparent; border-radius: 16px;
                       padding: 3px 10px; }}
#TopIcon:hover, #UserChip:hover {{ background: {sel}; }}
#UserChip::menu-indicator {{ image: none; width: 0; }}
#Card {{ background: {surface}; border: 1px solid {line}; border-radius: 10px; }}
#Card:hover {{ border-color: {primary}; }}
#Chip {{ background: {surface}; color: {text2}; border: 1px solid {line}; border-radius: 12px; padding: 2px 10px;
         min-height: 16px; font-size: {pt9}; }}
#Chip:hover {{ border-color: {primary}; color: {text}; }}
#Chip:checked {{ background: {sel}; color: {primary}; border-color: {primary}; font-weight: 600; }}
#CardValue {{ font-size: {pt20}; font-weight: 700; }}
#CardTitle {{ color: {text2}; }}
#Palette {{ background: {surface}; border: 1px solid {line}; border-radius: 12px; }}
#Palette QLineEdit {{ border: none; border-bottom: 1px solid {line}; border-radius: 0; padding: 10px 12px;
                      font-size: {pt12}; }}
#Palette QListWidget {{ border: none; }}
""".format(**v)


def apply(app) -> None:
    """Fusion style coloured by the theme tokens, with the shared style sheet (both modes)."""
    from PySide6.QtGui import QFont
    app.setStyle("Fusion")
    font = QFont("Segoe UI")
    font.setPointSizeF(10 * _scale / 100)
    app.setFont(font)
    app.setPalette(palette())
    app.setStyleSheet(style_sheet())
