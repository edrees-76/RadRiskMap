"""Modern window shell (v0.4, restyled in v0.5): navigation rail, top bar and the quick search (Ctrl+F).

The shell only re-arranges what already exists: every button triggers one of the window's
existing actions, so permissions, read-only mode and shortcuts keep working exactly as before.
The classic menu bar is hidden; all its menus stay reachable from the "All menus" button and
every action is added to the window so its keyboard shortcut still works."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from ..core.model import is_ranked
from . import theme
from .i18n import is_rtl, level, tr
from .rais_badge import RaisBadge
from .widgets import allow

ASSETS = Path(__file__).with_name("assets")
ICON_FONT = "Segoe MDL2 Assets"
GLYPH = {"home": "\ue80f", "map": "\ue826", "farmer": "\ue9d2", "actions": "\ue8fd", "plan": "\ue787",
         "emergency": "\ue7ba", "review": "\ue9f9", "report": "\ue8a5", "admin": "\ue7ef", "help": "\ue9ce",
         "search": "\ue721", "menu": "\ue712", "rail": "\ue700", "sun": "\ue706", "moon": "\ue708",
         "user": "\ue77b", "add": "\ue710", "pin": "\ue707", "edit": "\ue70f", "delete": "\ue74d",
         "zoom": "\ue71e", "fit": "\ue9a6", "layers": "\ue81e", "panel": "\ue90d", "export": "\uede1",
         "rais": "\ue8ab"}
RAIL_COLOURS = ("rail_text", "rail_on", "rail_on", "rail_off")


def plain(text: str) -> str:
    """Menu text without the mnemonic ampersand and the trailing ellipsis."""
    return text.replace("&", "").rstrip(".").rstrip("…").strip()


def icon(name: str, color: str | None = None, size: int = 22, colours: tuple[str, str, str, str] | None = None) -> QIcon:
    """Icon drawn from the Windows icon font; empty when the font is missing.

    ``colours``: theme colours of the normal, hovered, checked and disabled icon."""
    if ICON_FONT not in QFontDatabase.families():
        return QIcon()
    result = QIcon()
    keys = colours or (color or "text2", color or "text", color or "primary", "line")
    for mode, key in zip((QIcon.Normal, QIcon.Active, QIcon.Selected, QIcon.Disabled), keys, strict=True):
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        f = QFont(ICON_FONT)
        f.setPixelSize(int(size * 0.8))
        p.setFont(f)
        p.setPen(QColor(theme.css(key)) if not key.startswith("#") else QColor(key))
        p.drawText(0, 0, size, size, Qt.AlignCenter, GLYPH[name])
        p.end()
        result.addPixmap(pm, mode, QIcon.Off)
        if mode == QIcon.Selected:
            result.addPixmap(pm, QIcon.Normal, QIcon.On)
    return result


def menu_actions(menus: Iterable[QMenu]) -> list[QAction]:
    """Every command action of ``menus`` and their sub-menus (no separators, no sub-menu entries)."""
    out: list[QAction] = []
    for m in menus:
        # sub-menus are found as children: QAction.menu() hands Python a wrapper that may delete the menu
        subs = {s.menuAction(): s for s in sub_menus(m)}
        for a in m.actions():
            if a in subs:
                out += menu_actions([subs[a]])
            elif not a.isSeparator() and a.text():
                out.append(a)
    return out


def sub_menus(parent) -> list[QMenu]:
    """Menus directly owned by ``parent`` (a menu bar or a menu), in creation order."""
    return parent.findChildren(QMenu, options=Qt.FindDirectChildrenOnly)


class RailButton(QToolButton):
    """Rail button with a marker bar for the open page and a count beside (never over) its icon."""

    count = 0
    urgent = False

    def _height(self, spare: int) -> int:
        with_name = self.toolButtonStyle() == Qt.ToolButtonTextUnderIcon
        return self.iconSize().height() + (self.fontMetrics().height() if with_name else 0) + spare

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().sizeHint().width(), max(self._height(16), 58 if self._height(0) > 24 else 44))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """On a low screen the buttons move closer together before the window stops shrinking."""
        return QSize(super().minimumSizeHint().width(), self._height(6))

    def paintEvent(self, ev) -> None:  # noqa: N802
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        rtl = self.layoutDirection() == Qt.RightToLeft
        if self.isChecked():
            p.setBrush(theme.color("rail_on"))
            p.drawRoundedRect(QRectF(self.width() - 4 if rtl else 0, self.height() * 0.22, 4, self.height() * 0.56), 2, 2)
        if self.count > 0:
            text = str(self.count) if self.count < 100 else "99+"
            f = QFont("Segoe UI")
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            w = max(17, p.fontMetrics().horizontalAdvance(text) + 9)
            # the icon is centred: the count starts just past its edge
            x = self.width() / 2 - 11 - w if rtl else self.width() / 2 + 11
            box = QRectF(min(max(x, 1), self.width() - w - 1), 3, w, 17)
            p.setBrush(theme.color("danger" if self.urgent else "rail_on"))
            p.drawRoundedRect(box, 8.5, 8.5)
            p.setPen(theme.color("on_danger" if self.urgent else "rail") if self.urgent or not theme.is_dark()
                     else QColor("#0b2a3f"))
            p.drawText(box, Qt.AlignCenter, text)
        p.end()


class NavRail(QWidget):
    """Vertical navigation: page buttons (exclusive) on top, command buttons, then admin / help."""

    WIDTH, COMPACT_WIDTH = 104, 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(self.WIDTH)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(6, 8, 6, 10)
        self.lay.setSpacing(2)
        self.pages = QButtonGroup(self)
        self.pages.setExclusive(True)
        self.buttons: dict[str, RailButton] = {}
        self._bottom_started = False
        self.compact = False
        # the system's logo on top (smaller when the rail is folded)
        self.logo = QLabel()
        self.logo.setObjectName("RailLogo")
        self.logo.setAlignment(Qt.AlignCenter)
        self.logo.setToolTip(tr("app_name") + " — " + tr("app_subtitle"))
        self._logo = QPixmap(str(ASSETS / "icon.png"))
        self._show_logo(56)
        self.lay.addWidget(self.logo)
        self.lay.addSpacing(4)
        # fold / unfold: icons only (narrow) or icons with their names
        self.toggle = QToolButton()
        self.toggle.setObjectName("RailToggle")
        self.toggle.setIcon(icon("rail", colours=RAIL_COLOURS))
        self.toggle.setIconSize(QSize(20, 20))
        self.toggle.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.toggle.setMinimumHeight(36)
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.setToolTip(tr("rail_toggle_tip"))
        self.toggle.setAccessibleName(tr("rail_toggle_tip"))
        self.toggle.clicked.connect(lambda: self.set_compact(not self.compact))
        self.lay.addWidget(self.toggle)
        self.lay.addSpacing(6)

    def set_compact(self, compact: bool) -> None:
        """Narrow rail with icons only (the names stay as tooltips), or the full rail."""
        self.compact = compact
        self.setFixedWidth(self.COMPACT_WIDTH if compact else self.WIDTH)
        for b in self.buttons.values():
            b.setToolButtonStyle(Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextUnderIcon)
            b.updateGeometry()
        self._show_logo(36 if compact else 56)
        self.compactChanged(compact)

    def _show_logo(self, size: int) -> None:
        if self._logo.isNull():
            self.logo.setText("RRM")
            return
        ratio = self.devicePixelRatioF() or 1.0
        pm = self._logo.scaled(int(size * ratio), int(size * ratio), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(ratio)
        self.logo.setPixmap(pm)

    def compactChanged(self, compact: bool) -> None:  # replaced by the window to remember the choice
        pass

    def _button(self, key: str, text: str, tip: str = "") -> RailButton:
        b = RailButton()
        b.setProperty("badge", 0)
        b.setText(text)
        b.setIcon(icon(key, colours=RAIL_COLOURS))
        b.setIconSize(QSize(22, 22))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        b.setToolTip(tip or text)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(text)
        self.buttons[key] = b
        self.lay.addWidget(b)
        return b

    def add_page(self, key: str, text: str, tip: str, show: Callable[[], None]) -> QToolButton:
        b = self._button(key, text, tip)
        b.setCheckable(True)
        self.pages.addButton(b)
        b.clicked.connect(show)
        return b

    def add_action(self, key: str, text: str, action: QAction) -> QToolButton:
        """Page button that runs the action opening the page, so it follows the action's permission."""
        b = self._button(key, text, plain(action.text()) + (f"  ({action.shortcut().toString()})"
                                                            if not action.shortcut().isEmpty() else ""))
        b.setCheckable(True)
        self.pages.addButton(b)
        b.clicked.connect(action.trigger)
        b.setEnabled(action.isEnabled())
        action.enabledChanged.connect(b.setEnabled)
        return b

    def add_menu(self, key: str, text: str, menu: QMenu) -> QToolButton:
        if not self._bottom_started:
            self.lay.addStretch(1)
            self._bottom_started = True
        b = self._button(key, text)
        b.setMenu(menu)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator{image:none;width:0;}")
        return b

    def set_badge(self, key: str, n: int) -> None:
        """Count beside a button's icon (0 removes it), red for open incidents only; the count is
        also in the tooltip and the accessible name."""
        b = self.buttons.get(key)
        if b is None or b.count == n:
            return
        b.count = n
        b.setProperty("badge", n)
        b.urgent = key == "emergency"
        b.update()
        base = b.property("base_tip") or b.toolTip()
        b.setProperty("base_tip", base)
        b.setToolTip(f"{base} — {n}" if n else base)
        b.setAccessibleName(f"{b.text()} ({n})" if n else b.text())

    def check(self, key: str) -> None:
        b = self.buttons.get(key)
        if b is not None:
            b.setChecked(True)


class TopBar(QWidget):
    """Title, quick search, emergency report, theme switch, all menus and the user's menu."""

    def __init__(self, window, menus: list[QMenu], user_actions: list[QAction | None], report_incident: QAction):
        super().__init__()
        self.setObjectName("TopBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 12, 8)
        lay.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = t = QLabel(tr("app_name"))
        t.setObjectName("AppTitle")
        # "RAIS+" and "RadRiskMap" are Latin text: they would stand at the left in an Arabic window too
        t.setAlignment((Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter | Qt.AlignAbsolute)
        st = QLabel(tr("app_subtitle"))
        st.setObjectName("AppSubtitle")
        titles.addWidget(t)
        titles.addWidget(st)
        lay.addLayout(titles)
        lay.addSpacing(24)
        self.search = QPushButton(tr("search_hint"))
        self.search.setObjectName("SearchButton")
        self.search.setIcon(icon("search", size=16))
        self.search.setMinimumWidth(240)
        self.search.setMaximumWidth(480)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setCursor(Qt.IBeamCursor)
        self.search.clicked.connect(lambda: open_palette(window))
        lay.addWidget(self.search, 1)  # up to its greatest width; then the empty place beside it grows
        lay.addStretch()
        self.rais = RaisBadge(38, tr("rais_supports"))
        self.rais.clicked.connect(lambda: window.show_rais())
        lay.addWidget(self.rais)
        self.emergency = QPushButton(tr("emergency_button"))
        self.emergency.setObjectName("EmergencyButton")
        self.emergency.setIcon(icon("emergency", "on_danger", 16))
        self.emergency.setCursor(Qt.PointingHandCursor)
        self.emergency.clicked.connect(report_incident.trigger)

        def follow() -> None:
            allow(self.emergency, window.why_not("edit"), plain(report_incident.text()))

        report_incident.changed.connect(follow)
        follow()
        lay.addWidget(self.emergency)
        self.theme_button = QToolButton()
        self.theme_button.setObjectName("TopIcon")
        self.theme_button.setIcon(icon("sun" if theme.is_dark() else "moon", "text", 18))
        self.theme_button.setToolTip(tr("theme_toggle_tip"))
        self.theme_button.setCursor(Qt.PointingHandCursor)
        self.theme_button.clicked.connect(
            lambda: window.themeChanged.emit("light" if theme.is_dark() else "dark"))
        lay.addWidget(self.theme_button)
        self.menus_button = QToolButton()
        self.menus_button.setObjectName("TopIcon")
        self.menus_button.setIcon(icon("menu", "text", 18))
        self.menus_button.setToolTip(tr("menus_tip"))
        self.menus_button.setCursor(Qt.PointingHandCursor)
        self.all_menus = QMenu(self)
        for m in menus:
            self.all_menus.addMenu(m)
        self.menus_button.setMenu(self.all_menus)
        self.menus_button.setPopupMode(QToolButton.InstantPopup)
        self.menus_button.setStyleSheet("QToolButton::menu-indicator{image:none;width:0;}")
        lay.addWidget(self.menus_button)
        self.user = QToolButton()
        self.user.setObjectName("UserChip")
        self.user.setIcon(icon("user", "text", 18))
        self.user.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.user.setCursor(Qt.PointingHandCursor)
        self.user_menu = QMenu(self)
        for a in user_actions:
            if a is None:
                self.user_menu.addSeparator()
            else:
                self.user_menu.addAction(a)
        self.user.setMenu(self.user_menu)
        self.user.setPopupMode(QToolButton.InstantPopup)
        lay.addWidget(self.user)

    def set_page(self, name: str) -> None:
        self.title.setText(name or tr("app_name"))
        self._fit_badge()

    def set_user(self, text: str) -> None:
        self.user.setText(text)
        self._fit_badge()

    # ---- the sign of RAIS takes the room that the rest leaves: it never makes the window wider
    def _badge_width(self) -> int:
        return 0 if self.rais.isHidden() else self.rais.minimumWidth()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        size = super().minimumSizeHint()
        return QSize(size.width() - self._badge_width(), size.height())

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._fit_badge()

    def _fit_badge(self) -> None:
        room = self.width() - self.minimumSizeHint().width()
        short, *longer = self.rais.forms()
        # the longer forms only while the text of the search box is not cut for them
        spare = room - max(0, self.search.sizeHint().width() - self.search.minimumWidth())
        width = max((w for w in longer if w <= spare), default=short if short <= room else 0)
        self.rais.setVisible(width > 0)
        if width:
            self.rais.setFixedWidth(width)


class CommandPalette(QDialog):
    """Quick search: type part of a facility name / city or of a command, then Enter."""

    def __init__(self, window):
        super().__init__(window, Qt.FramelessWindowHint | Qt.Dialog)
        self.window_ = window
        self.setObjectName("Palette")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setModal(True)
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("search_hint").split("   ")[0])
        self.edit.textChanged.connect(self._fill)
        self.edit.returnPressed.connect(self.run_current)
        self.edit.installEventFilter(self)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _: self.run_current())
        self.list.itemClicked.connect(lambda _: self.run_current())
        lay.addWidget(self.list, 1)
        self._commands = [a for a in menu_actions(window.classic_menus) if not a.isCheckable()]
        self._fill("")

    def eventFilter(self, obj, ev):  # arrow keys move in the list while typing
        if obj is self.edit and ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            r = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            while 0 <= r < self.list.count() and not (self.list.item(r).flags() & Qt.ItemIsSelectable):
                r += 1 if ev.key() == Qt.Key_Down else -1
            if 0 <= r < self.list.count():
                self.list.setCurrentRow(r)
            return True
        return super().eventFilter(obj, ev)

    def _header(self, text: str) -> None:
        it = QListWidgetItem(text)
        it.setFlags(Qt.NoItemFlags)
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        self.list.addItem(it)

    def _fill(self, text: str) -> None:
        t = text.strip().lower()
        self.list.clear()
        facs = [(f, r) for f, r in self.window_.items
                if not t or t in f.name.lower() or t in (f.city or "").lower()][:12]
        if facs:
            self._header(tr("palette_facilities"))
            for f, r in facs:
                lv = level(r.level) if is_ranked(f) else tr("no_sources")
                it = QListWidgetItem(f"{f.name}  ·  {f.city or '—'}  ·  {lv}")
                it.setData(Qt.UserRole, ("facility", f.id))
                self.list.addItem(it)
        cmds = [a for a in self._commands
                if a.isEnabled() and a.isVisible() and (not t or t in plain(a.text()).lower())]
        if cmds:
            self._header(tr("palette_commands"))
            for a in cmds[:40]:
                sc = a.shortcut().toString(QKeySequence.NativeText)
                it = QListWidgetItem(plain(a.text()) + (f"   ({sc})" if sc else ""))
                it.setData(Qt.UserRole, ("command", a))
                self.list.addItem(it)
        if not facs and not cmds:
            self._header(tr("palette_empty"))
        for r in range(self.list.count()):
            if self.list.item(r).flags() & Qt.ItemIsSelectable:
                self.list.setCurrentRow(r)
                break

    def run_current(self) -> None:
        it = self.list.currentItem()
        data = it.data(Qt.UserRole) if it is not None else None
        if not data:
            return
        self.accept()
        kind, value = data
        w = self.window_
        if kind == "facility":
            w.tabs.setCurrentWidget(w.map)
            w.select_facility(value)
        else:
            QTimer.singleShot(0, value.trigger)  # after the palette has closed


def open_palette(window) -> CommandPalette:
    p = CommandPalette(window)
    geo = window.geometry()
    p.move(geo.x() + (geo.width() - p.width()) // 2, geo.y() + 90)
    p.edit.setFocus()
    p.show()
    return p
