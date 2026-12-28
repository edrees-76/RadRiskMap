"""About dialog, designer credit and start-up splash screen."""
from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QSplashScreen,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from . import theme
from .forms import brand_head, form_card, form_layout
from .i18n import is_rtl, tr
from .pages import muted_label, scaled
from .rais_badge import RaisBadge

ASSETS = Path(__file__).with_name("assets")
DESIGNER_NAME = "Edrees F. Hery"
DESIGNER_YEAR = 2026


def _pixmap(name: str, height: int) -> QPixmap | None:
    pm = QPixmap(str(ASSETS / name))
    return None if pm.isNull() else pm.scaledToHeight(height, Qt.SmoothTransformation)


def logo_pixmap(width: int) -> QPixmap | None:
    pm = QPixmap(str(ASSETS / "logo_full.png"))
    return None if pm.isNull() else pm.scaledToWidth(width, Qt.SmoothTransformation)


def designer_pixmap(height: int) -> QPixmap | None:
    return _pixmap("designer_logo.png", height)


def designer_section(logo_height: int = 110) -> QWidget:
    """"Designed & developed by" block: monogram + name (never transliterated) + year."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 6, 0, 0)
    lay.setSpacing(3)
    cap = QLabel(tr("about_designed_by"))
    cap.setAlignment(Qt.AlignCenter)
    cap.setObjectName("CardTitle")
    lay.addWidget(cap)
    pm = designer_pixmap(logo_height)
    if pm is not None:
        pic = QLabel()
        pic.setPixmap(pm)
        pic.setAlignment(Qt.AlignCenter)
        lay.addWidget(pic)
    name = QLabel(f"<b>{DESIGNER_NAME}</b> &nbsp;·&nbsp; {DESIGNER_YEAR}")
    name.setTextFormat(Qt.RichText)
    name.setAlignment(Qt.AlignCenter)
    name.setLayoutDirection(Qt.LeftToRight)
    lay.addWidget(name)
    return box


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("act_about").replace("&", ""))
        self.resize(scaled(600), scaled(690))
        outer = form_layout(self)
        tabs = QTabWidget()
        tabs.setObjectName("FormTabs")
        outer.addWidget(tabs, 1)

        about = QWidget()
        page = QVBoxLayout(about)
        page.setContentsMargins(0, 12, 0, 0)
        card, lay = form_card()
        page.addWidget(card)
        lay.addWidget(brand_head(tr("about_version", v=__version__)))
        lay.addWidget(designer_section(110))
        body = QLabel(re.sub("(#5b6773|#555|#666|gray)", theme.css("muted"), tr("about_body")))
        body.setWordWrap(True)
        body.setTextFormat(Qt.RichText)
        lay.addWidget(body)
        row = QHBoxLayout()
        row.addWidget(RaisBadge(52, tr("rais_supports"), clickable=False))
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(muted_label(tr("about_rais")))
        lay.addStretch(1)
        tabs.addTab(about, tr("about_tab_about"))

        credits = QTextBrowser()
        credits.setOpenExternalLinks(False)
        html = tr("about_credits")
        credits.setHtml(f"<div dir='rtl'>{html}</div>" if is_rtl() else html)
        tabs.addTab(credits, tr("about_tab_credits").replace("&", "&&"))

        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.button(QDialogButtonBox.Ok).setText(tr("btn_close"))
        bb.accepted.connect(self.accept)
        outer.addWidget(bb)


def splash_enabled() -> bool:
    if os.environ.get("RADRISKMAP_NO_SPLASH") or "PYTEST_CURRENT_TEST" in os.environ:
        return False
    return os.environ.get("QT_QPA_PLATFORM", "") != "offscreen"


def splash_pixmap() -> QPixmap:
    """Product logo + designer monogram + name + version on a white card."""
    w, h = 560, 330
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(QPen(QColor("#c9d3dd"), 1))
    p.drawRect(0, 0, w - 1, h - 1)
    y = 22
    logo = logo_pixmap(380)
    if logo is not None:
        if logo.height() > 150:
            logo = logo.scaledToHeight(150, Qt.SmoothTransformation)
        p.drawPixmap((w - logo.width()) // 2, y, logo)
        y += logo.height() + 6
    f = QFont(QApplication.font())
    f.setPointSizeF(10)
    p.setFont(f)
    p.setPen(QColor("#0B3D63"))
    p.drawText(QRectF(0, y, w, 22), Qt.AlignCenter, "National Radiological Risk Map — Libya")
    y += 34
    p.setPen(QPen(QColor("#e1e6eb"), 1))
    p.drawLine(40, y, w - 40, y)
    y += 12
    small = designer_pixmap(72)
    text_x = 40
    if small is not None:
        p.drawPixmap(40, y, small)
        text_x = 40 + small.width() + 16
    p.setPen(QColor("#5b6773"))
    p.drawText(QRectF(text_x, y + 6, w - text_x - 30, 20), Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute,
               "Designed & developed by")
    fb = QFont(f)
    fb.setPointSizeF(13)
    fb.setBold(True)
    p.setFont(fb)
    p.setPen(QColor("#1f2933"))
    p.drawText(QRectF(text_x, y + 26, w - text_x - 30, 26), Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute,
               DESIGNER_NAME)
    p.setFont(f)
    p.setPen(QColor("#5b6773"))
    p.drawText(QRectF(text_x, y + 52, w - text_x - 30, 20), Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute,
               f"Version {__version__}  ·  {DESIGNER_YEAR}")
    p.end()
    return pm


def make_splash() -> QSplashScreen:
    return QSplashScreen(splash_pixmap(), Qt.WindowStaysOnTopHint)  # hides itself on a click
