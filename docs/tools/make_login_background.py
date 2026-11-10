"""Render the blurred map of Libya shown behind the maximized login window.

Run once after the map data changes (the images are committed):

    python docs/tools/make_login_background.py

Run it on Windows with the normal display platform: the "offscreen" platform has no
system fonts, so the Arabic city names would come out as empty boxes.

Only public geography is drawn: the national outline, the graticule, roads and city
names.  No facility, source or OpenStreetMap site layer is shown: the login window
is visible before anyone has signed in.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import (QApplication, QGraphicsBlurEffect, QGraphicsPixmapItem,  # noqa: E402
                               QGraphicsScene)

from radriskmap.gui import i18n, theme  # noqa: E402
from radriskmap.gui.login_background import ASSET  # noqa: E402

W, H = 1920, 1080
BLUR = 6.0


def render(mode: str) -> QImage:
    from radriskmap.gui.map_view import RiskMapView
    with theme.forced(mode):
        view = RiskMapView()
        view.resize(W, H)
        view.show()
        QApplication.processEvents()
        view.set_facilities([])
        view.fit_country()
        QApplication.processEvents()
        sharp = QImage(W, H, QImage.Format_RGB32)
        sharp.fill(theme.color("sea"))
        view._no_foreground = True  # no legend / scale bar / cursor read-out
        p = QPainter(sharp)
        p.setRenderHint(QPainter.Antialiasing)
        view.render(p, QRectF(0, 0, W, H), view.viewport().rect())
        p.end()
        view.close()
    # soften it: the details stay recognisable but do not compete with the login form
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem()
    from PySide6.QtGui import QPixmap
    item.setPixmap(QPixmap.fromImage(sharp))
    blur = QGraphicsBlurEffect()
    blur.setBlurRadius(BLUR)
    blur.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(blur)
    scene.addItem(item)
    out = QImage(W, H, QImage.Format_RGB32)
    out.fill(theme.color("sea") if mode == "light" else Qt.black)
    p = QPainter(out)
    scene.render(p, QRectF(0, 0, W, H), QRectF(0, 0, W, H))
    p.end()
    return out


def main() -> None:
    app = QApplication(sys.argv)
    for lang in ("ar",):  # city names in Arabic: the login window greets Libyan users
        i18n.set_language(lang)
    for mode in ("light", "dark"):
        path = ASSET.with_name(ASSET.name.format(mode=mode))
        render(mode).save(str(path), "JPG", 82)
        print(path, path.stat().st_size // 1024, "KB")
    app.quit()


if __name__ == "__main__":
    main()
