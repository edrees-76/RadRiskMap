"""Light / dark appearance (v0.5 look: ink-navy rail, quiet surfaces, strong colours only for risk).

``set_choice("light" | "dark" | "system")`` picks the theme ("system" follows the Windows app
mode); ``apply(app)`` sets the Qt palette, and the custom-painted widgets (map, Farmer chart)
read their colours with :func:`color` / :func:`css`.  PDF reports always use the light theme
(:func:`forced`).
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QGuiApplication, QPalette

CHOICES = ("system", "light", "dark")
SCALES = (100, 115, 130)  # text size, % of the normal 10 pt
ASSETS = Path(__file__).with_name("assets")
HEADING_FILE = "Cairo-ExtraBold.ttf"  # bundled, SIL Open Font License
_heading = ""

LIGHT = {
    "sea": "#dbe6ec", "land": "#f8f6f0", "border": "#a9a498",
    "city": "#222222", "town": "#555555", "city_dot": "#444444", "town_dot": "#777777",
    "grid": (40, 90, 120, 50), "tag_bg": (255, 255, 255, 200), "tag_fg": (30, 70, 110),
    "cross": (20, 20, 20, 110), "badge_bg": (255, 255, 255, 235), "badge_fg": (20, 20, 20),
    "badge_border": (120, 120, 120),
    "legend_bg": (255, 255, 255, 225), "legend_border": "#999999", "legend_fg": "#222222", "scale": "#222222",
    "marker_pen": "#333333", "marker_sel": "#000000",
    "chart_bg": "#ffffff", "chart_grid": (0, 0, 0, 40), "chart_axis": "#444444", "chart_point_pen": "#000000",
    "panel_bg": "#ffffff", "panel_border": "#d8dfe4", "muted": "#566673", "accent": "#0b4a70",
    "error": "#b3261e", "note_bg": "#f6f8f9", "note_border": "#d8dfe4",
    # interface surfaces (style sheet)
    "bg": "#edf1f3", "surface": "#ffffff", "surface2": "#f6f8f9", "line": "#d8dfe4", "text": "#14222d",
    "text2": "#566673", "primary": "#0b4a70", "primary_hover": "#0e5c8a", "on_primary": "#ffffff",
    "sel": "#e3edf3", "danger": "#b3261e", "danger_hover": "#961f18", "on_danger": "#ffffff",
    # navigation rail (dark in both modes)
    "rail": "#0b2a3f", "rail_sel": "#1a425c", "rail_text": "#b4c8d5", "rail_on": "#ffffff", "rail_off": "#4a6678",
    # risk levels as text, and the empty steps of the risk gauge
    "lv_very_high": "#a61e1e", "lv_high": "#8f4700", "lv_medium": "#6b5600", "lv_low": "#1f6b36",
    "gauge_off": "#d0d9df",
    # status labels: background, text
    "tone_danger_bg": "#fbe4e2", "tone_danger": "#a61e1e", "tone_warn_bg": "#fdf0d9", "tone_warn": "#7d4300",
    "tone_info_bg": "#e0ecf4", "tone_info": "#0b4a70", "tone_ok_bg": "#e0f1e5", "tone_ok": "#1f6b36",
    "tone_neutral_bg": "#eceff1", "tone_neutral": "#4b5a66",
}
DARK = {
    "sea": "#0d161d", "land": "#1a2933", "border": "#3d5361",
    "city": "#eceff2", "town": "#a9b0b8", "city_dot": "#d4d8dd", "town_dot": "#8b929a",
    "grid": (140, 180, 205, 45), "tag_bg": (30, 34, 40, 215), "tag_fg": (170, 200, 235),
    "cross": (235, 235, 235, 110), "badge_bg": (36, 40, 47, 240), "badge_fg": (235, 237, 240),
    "badge_border": (110, 116, 126),
    "legend_bg": (36, 40, 47, 230), "legend_border": "#59606b", "legend_fg": "#e6e8eb", "scale": "#e6e8eb",
    "marker_pen": "#101214", "marker_sel": "#ffffff",
    "chart_bg": "#14212b", "chart_grid": (255, 255, 255, 40), "chart_axis": "#c8cdd3", "chart_point_pen": "#101214",
    "panel_bg": "#14212b", "panel_border": "#273946", "muted": "#93a7b5", "accent": "#7cc0e4",
    "error": "#ff8a80", "note_bg": "#192934", "note_border": "#273946",
    "bg": "#0d161d", "surface": "#14212b", "surface2": "#192934", "line": "#273946", "text": "#e4edf3",
    "text2": "#93a7b5", "primary": "#7cc0e4", "primary_hover": "#9bd0ec", "on_primary": "#06202f",
    "sel": "#1b3646", "danger": "#c93a34", "danger_hover": "#b02f2a", "on_danger": "#ffffff",
    "rail": "#081219", "rail_sel": "#17303f", "rail_text": "#93a9b8", "rail_on": "#ffffff", "rail_off": "#3c5260",
    "lv_very_high": "#ff9b94", "lv_high": "#ffb871", "lv_medium": "#f2dc66", "lv_low": "#7fd696",
    "gauge_off": "#3a5060",
    "tone_danger_bg": "#4a2022", "tone_danger": "#ffb0aa", "tone_warn_bg": "#46320f", "tone_warn": "#ffca80",
    "tone_info_bg": "#1b3a4d", "tone_info": "#9bd0ec", "tone_ok_bg": "#173a25", "tone_ok": "#8fdca4",
    "tone_neutral_bg": "#263844", "tone_neutral": "#b3c3ce",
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


def heading_font() -> str:
    """Family of the headings and big figures: the bundled Cairo, or Segoe UI if it cannot be loaded.

    Windows names the family "Cairo ExtraBold", other font back ends "Cairo" with that weight."""
    global _heading
    if not _heading:
        names = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(ASSETS / HEADING_FILE)))
        _heading = max(names, key=len, default="Segoe UI")
    return _heading


def style_sheet() -> str:
    """Application style sheet: rounded surfaces, quiet borders, one accent colour.

    Styled combo, spin and check boxes lose Qt's own arrows and ticks, so theirs come from the
    assets folder."""
    v = {k: css(k) for k in ("sea", "bg", "surface", "surface2", "line", "text", "text2", "primary", "primary_hover",
                             "on_primary", "sel", "danger", "danger_hover", "on_danger", "rail", "rail_sel",
                             "rail_text", "rail_on", "rail_off", "tone_danger", "tone_danger_bg")}
    v.update(group_top=round(38 * _scale / 100), pt9=pt(9), pt11=pt(11), pt12=pt(12), pt15=pt(15), pt20=pt(20), heading=heading_font(),
             assets=ASSETS.as_posix(), mode="dark" if is_dark() else "light")
    return """
QMainWindow, QDialog {{ background: {bg}; }}
QToolTip {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 6px; padding: 4px 8px; }}
QLabel#MapHint {{ background: {primary}; color: {on_primary}; border-radius: 8px; padding: 8px 16px; font-weight: 600; }}
QPushButton {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 6px;
              padding: 5px 14px; min-height: 18px; }}
QPushButton:hover {{ border-color: {text2}; background: {surface2}; }}
QPushButton:pressed {{ background: {sel}; }}
QPushButton:focus {{ border-color: {primary}; }}
/* only a button box has a main button: elsewhere "default" just means "has the focus" */
QDialogButtonBox QPushButton:default {{ background: {primary}; color: {on_primary}; border-color: {primary}; font-weight: 600; }}
QDialogButtonBox QPushButton:default:hover {{ background: {primary_hover}; }}
QDialogButtonBox QPushButton:default:focus {{ border-color: {text}; }}
QDialogButtonBox QPushButton:default:disabled {{ background: {surface2}; color: {text2}; border-color: {line}; }}
QPushButton:disabled {{ color: {text2}; background: {surface2}; border-color: {line}; }}
QPushButton:flat {{ border: none; background: transparent; }}
QPushButton:flat:hover {{ background: {sel}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 7px; padding: 5px 8px;
    selection-background-color: {primary}; selection-color: {on_primary}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {primary}; }}
QComboBox, QAbstractSpinBox {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 7px;
    padding: 4px 8px; min-height: 18px; selection-background-color: {primary}; selection-color: {on_primary}; }}
QComboBox:hover, QAbstractSpinBox:hover {{ border-color: {text2}; }}
QComboBox:focus, QComboBox:on, QAbstractSpinBox:focus {{ border-color: {primary}; }}
QComboBox:disabled, QAbstractSpinBox:disabled, QLineEdit:disabled {{ color: {text2}; background: {surface2}; }}
QComboBox::drop-down, QDateEdit::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow, QDateEdit::down-arrow, QDateTimeEdit::down-arrow {{
    image: url("{assets}/chevron_down.png"); width: 12px; height: 12px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; background: transparent; width: 20px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {sel}; border-radius: 4px; }}
/* no arrows: Qt loses the text of a styled box whose buttons are turned off */
QAbstractSpinBox[plain="true"]::up-button, QAbstractSpinBox[plain="true"]::down-button {{ width: 0; }}
QAbstractSpinBox[plain="true"]::up-arrow, QAbstractSpinBox[plain="true"]::down-arrow {{ image: none; }}
QAbstractSpinBox::up-arrow {{ image: url("{assets}/chevron_up.png"); width: 10px; height: 10px; }}
QAbstractSpinBox::down-arrow {{ image: url("{assets}/chevron_down.png"); width: 10px; height: 10px; }}
QTableView QComboBox, QTableView QAbstractSpinBox, QTableView QLineEdit {{ border-radius: 3px; padding: 1px 6px; }}
QCheckBox, QRadioButton {{ padding: 2px 0; }}  /* room for the tails of Arabic letters */
QCheckBox::indicator, QGroupBox::indicator, QAbstractItemView::indicator {{ width: 14px; height: 14px;
    border: 1px solid {text2}; border-radius: 4px; background: {surface}; }}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ border-color: {primary}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {primary}; border-color: {primary}; image: url("{assets}/check_{mode}.png"); }}
QCheckBox::indicator:disabled {{ border-color: {line}; background: {surface2}; }}
QCheckBox::indicator:checked:disabled {{ background: {text2}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {text2}; border-radius: 8px;
    background: {surface}; }}
QRadioButton::indicator:hover {{ border-color: {primary}; }}
QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {primary}; }}
QRadioButton::indicator:disabled {{ border-color: {line}; }}
QComboBox QAbstractItemView {{ background: {surface}; border: 1px solid {line}; selection-background-color: {sel};
                               selection-color: {text}; }}
QTableView, QTreeView, QListView {{ background: {surface}; alternate-background-color: {surface2}; color: {text};
    border: 1px solid {line}; border-radius: 8px; gridline-color: {line};
    selection-background-color: {sel}; selection-color: {text}; }}
/* the row that has the focus is tinted: no box around one of its cells */
QTableView {{ outline: 0; }}
QHeaderView::section {{ background: {surface2}; color: {text2}; border: none; border-bottom: 1px solid {line};
                        padding: 6px 8px; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {line}; border-radius: 8px; background: {surface}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {text2}; padding: 7px 16px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {primary}; border-bottom: 2px solid {primary}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {text}; }}
QGroupBox {{ background: {surface}; border: 1px solid {line}; border-radius: 10px; margin: 0;
            padding: {group_top}px 6px 6px 6px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: border; subcontrol-position: top left; padding: 10px 15px 0 15px; color: {text}; }}
QMenuBar {{ background: {surface}; color: {text}; border-bottom: 1px solid {line}; }}
QMenuBar::item:selected {{ background: {sel}; border-radius: 4px; }}
QMenu {{ background: {surface}; color: {text}; border: 1px solid {line}; border-radius: 8px; padding: 4px;
         menu-scrollable: 1; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {sel}; color: {text}; }}
QMenu::item:disabled {{ color: {text2}; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 4px 8px; }}
QStatusBar {{ background: {surface}; color: {text2}; border-top: 1px solid {line}; }}
QStatusBar QLabel {{ color: {text2}; }}
#Page {{ background: {bg}; }}
#Pages::pane {{ border: none; border-radius: 0; top: 0; }}
#MiniMap {{ background: {sea}; border: 1px solid {line}; border-radius: 10px; }}
#MiniMap:hover, #MiniMap:focus {{ border-color: {primary}; }}
#qt_toolbar_ext_button {{ image: url("{assets}/chevron_down.png"); background: {surface2}; border: 1px solid {line};
                          border-radius: 6px; padding: 2px; }}
#MultiChoice {{ text-align: left; padding: 5px 8px; font-weight: 400; }}
#MultiChoice[chosen="true"] {{ border-color: {primary}; color: {primary}; font-weight: 600; }}
#MenuButton::menu-indicator {{ image: url("{assets}/chevron_down.png"); width: 12px; height: 12px;
                               subcontrol-origin: padding; subcontrol-position: center right; right: 8px; }}
#MultiChoice:disabled {{ color: {text2}; background: {surface2}; }}
#ChoiceList {{ background: {surface}; border: 1px solid {line}; }}
#ChoiceList QListWidget {{ border: none; }}
#Segments {{ background: {surface}; border: 1px solid {line}; border-radius: 8px; }}
#Segment {{ background: transparent; color: {text2}; border: 1px solid transparent; border-radius: 6px;
            padding: 3px 10px; }}
#Segment:hover {{ background: {surface2}; color: {text}; }}
#Segment:checked {{ background: {sel}; color: {primary}; font-weight: 600; }}
#Segment:focus {{ border-color: {primary}; }}
#Notice {{ background: {sel}; border-bottom: 1px solid {line}; }}
#Paper {{ background: #ffffff; color: #222222; border: none; border-radius: 0; }}
#Sheet {{ border: none; border-radius: 0; padding: 0; }}
#MapBar QToolButton::menu-indicator {{ image: none; width: 0; }}
#SidePanel {{ background: {surface}; }}
#PanelScroll, #PanelScroll > QWidget > QWidget {{ background: {surface}; }}
#FacilityList {{ border: none; border-top: 1px solid {line}; border-radius: 0; }}
#Plain, #EntryTable {{ border: none; border-radius: 0; }}
#EntryTable::item {{ border-bottom: 1px solid {line}; padding: 0 2px; }}
#EntryTable QComboBox, #EntryTable QAbstractSpinBox, #EntryTable QLineEdit, #EntryTable QPlainTextEdit {{
    background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 1px 4px; margin: 4px 1px; }}
#EntryTable QPlainTextEdit {{ padding: 1px 0; }}
#EntryTable QComboBox QLineEdit, #EntryTable QAbstractSpinBox QLineEdit {{ border: none; margin: 0; padding: 0; }}
#EntryTable QComboBox:hover, #EntryTable QAbstractSpinBox:hover, #EntryTable QLineEdit:hover,
#EntryTable QPlainTextEdit:hover {{ border-color: {line}; background: {surface}; }}
#EntryTable QComboBox:focus, #EntryTable QAbstractSpinBox:focus, #EntryTable QLineEdit:focus,
#EntryTable QPlainTextEdit:focus {{ border-color: {primary}; background: {surface}; }}
#EntryTable QComboBox QLineEdit:focus, #EntryTable QAbstractSpinBox QLineEdit:focus {{ border: none; }}
QLineEdit[wrong="true"], #EntryTable QLineEdit[wrong="true"],
QAbstractSpinBox[wrong="true"], #EntryTable QAbstractSpinBox[wrong="true"] {{ border: 1px solid {danger}; }}
#FormTabs::pane {{ border: none; border-top: 1px solid {line}; border-radius: 0; background: transparent; top: -1px; }}
#FormScroll, #FormScroll > QWidget > QWidget {{ background: transparent; }}
#Plain QHeaderView, #EntryTable QHeaderView {{ background: {surface}; border: none; }}
#Plain::item {{ border-bottom: 1px solid {line}; padding: 0 8px; }}
#Plain QHeaderView::section, #EntryTable QHeaderView::section {{ background: {surface}; font-weight: 400; }}
#StatRow {{ border: 1px solid transparent; border-radius: 6px; }}
#StatRow:hover {{ background: {surface2}; }}
#StatRow:focus {{ border-color: {primary}; }}
QSplitter::handle {{ background: {line}; }}
#MapBar {{ background: {surface}; border-bottom: 1px solid {line}; padding: 5px 8px; }}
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
#NavRail {{ background: {rail}; }}
#NavRail QToolButton {{ background: transparent; color: {rail_text}; border: none; border-radius: 8px;
                        padding: 2px; font-size: {pt9}; }}
#NavRail QToolButton:hover {{ background: {rail_sel}; color: {rail_on}; }}
#NavRail QToolButton:focus {{ border: 1px solid {rail_text}; }}
#NavRail QToolButton:checked {{ background: {rail_sel}; color: {rail_on}; font-weight: 600; }}
#NavRail QToolButton:disabled {{ color: {rail_off}; }}
#TopBar {{ background: {surface}; border-bottom: 1px solid {line}; }}
#AppTitle {{ font-family: "{heading}"; font-weight: 800; font-size: {pt15}; color: {text}; }}
#Heading {{ font-family: "{heading}"; font-weight: 800; font-size: {pt11}; color: {text}; }}
#AppSubtitle {{ color: {text2}; }}
#SearchButton {{ background: {surface2}; color: {text2}; border: 1px solid {line}; border-radius: 8px;
                 padding: 6px 16px; text-align: left; }}
#SearchButton:hover {{ border-color: {text2}; }}
#EmergencyButton {{ background: {danger}; color: {on_danger}; border: none; border-radius: 8px;
                    padding: 7px 16px; font-weight: 600; }}
#EmergencyButton:hover {{ background: {danger_hover}; }}
#EmergencyButton:focus {{ border: 2px solid {text}; padding: 5px 14px; }}
#EmergencyButton:disabled {{ background: {surface2}; color: {text2}; }}
#TopIcon, #UserChip {{ background: transparent; color: {text}; border: 1px solid transparent; border-radius: 8px;
                       padding: 5px 10px; }}
#TopIcon:hover, #UserChip:hover {{ background: {sel}; }}
#UserChip::menu-indicator {{ image: none; width: 0; }}
QScrollArea {{ border: none; }}
#Card {{ background: {surface}; border: 1px solid {line}; border-radius: 10px; }}
#PrimaryCommand {{ background: {primary}; color: {on_primary}; font-weight: 600; }}
#PrimaryCommand:hover {{ background: {primary_hover}; }}
#PrimaryCommand:disabled {{ background: {surface2}; color: {text2}; }}
#Card:hover {{ border-color: {primary}; }}
#Chip {{ background: {surface}; color: {text2}; border: 1px solid {line}; border-radius: 7px; padding: 3px 9px;
         min-height: 18px; font-size: {pt9}; }}
#Chip:hover {{ border-color: {text2}; color: {text}; }}
#Chip:checked {{ background: {sel}; color: {primary}; border-color: {primary}; font-weight: 600; }}
#CardValue {{ font-family: "{heading}"; font-weight: 800; font-size: {pt20}; }}
#CardTitle, #FieldLabel {{ color: {text2}; }}
#FormCard {{ background: {surface}; border: 1px solid {line}; border-radius: 10px; }}
#FormTitle {{ font-family: "{heading}"; font-weight: 800; font-size: {pt15}; color: {text}; }}
#FormError {{ background: {tone_danger_bg}; color: {tone_danger}; border-radius: 6px; padding: 7px 10px; }}
#DangerCommand {{ background: {danger}; color: {on_danger}; border-color: {danger}; font-weight: 600; }}
#DangerCommand:hover {{ background: {danger_hover}; }}
#DangerCommand:focus {{ border-color: {text}; }}
#DangerCommand:disabled {{ background: {surface2}; color: {text2}; border-color: {line}; }}
#LinkButton {{ background: transparent; color: {primary}; border: 1px solid transparent; padding: 2px 4px; }}
#LinkButton:hover {{ text-decoration: underline; }}
#LinkButton:focus {{ border-color: {primary}; }}
#BrandHead {{ background: {rail}; }}
#BrandName {{ font-family: "{heading}"; font-weight: 800; font-size: {pt20}; color: {rail_on}; }}
#BrandText {{ color: {rail_text}; }}
#LoginPage {{ background: {surface}; }}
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
    app.setFont(font)  # again: the first style sheet brings back the small Windows fonts of tables, menus and tips
