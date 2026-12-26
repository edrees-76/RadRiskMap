"""The four-step risk gauge, the status labels and the bundled heading font."""

import base64
import re

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QStyleOptionViewItem, QTableWidget, QTableWidgetItem

from radriskmap.core.risk import LEVEL_COLORS, LEVELS
from radriskmap.gui import i18n, risk_gauge, theme, widgets


@pytest.fixture
def language():
    before = i18n.language()
    yield i18n.set_language
    i18n.set_language(before)


def _filled(markup: str, lv: str) -> list[bool]:
    """Which of the four steps, left to right, have the level colour in the drawn picture."""
    img = QImage.fromData(base64.b64decode(re.search(r"base64,([^']+)'", markup).group(1)))
    ratio = img.width() / risk_gauge.GAUGE_W
    y = img.height() // 2
    pitch = risk_gauge.STEP_W + risk_gauge.STEP_GAP
    want = QColor(LEVEL_COLORS[lv]).rgb()
    return [
        img.pixelColor(int((n * pitch + risk_gauge.STEP_W / 2) * ratio), y).rgb() == want
        for n in range(4)
    ]


@pytest.mark.parametrize("lv", LEVELS)
def test_gauge_fills_from_the_reading_side_and_names_the_level(language, lv):
    n = LEVELS.index(lv) + 1
    language("en")
    markup = risk_gauge.gauge_html(lv)
    assert i18n.level(lv) in markup
    assert _filled(markup, lv) == [True] * n + [False] * (4 - n)
    language("ar")
    markup = risk_gauge.gauge_html(lv)
    assert i18n.level(lv) in markup
    assert _filled(markup, lv) == [False] * (4 - n) + [True] * n


def test_marked_cells_keep_their_text_and_get_room_for_the_label(qtbot):
    table = QTableWidget(1, 3)
    qtbot.addWidget(table)
    risk_gauge.install(table)
    for col in range(3):
        table.setItem(0, col, QTableWidgetItem("Very High"))
    risk_gauge.set_level(table.item(0, 1), "very_high")
    risk_gauge.set_tone(table.item(0, 2), "danger")
    assert [table.item(0, c).text() for c in range(3)] == ["Very High"] * 3
    option = QStyleOptionViewItem()
    option.font = table.font()
    plain, level, tone = (
        table.itemDelegate().sizeHint(option, table.model().index(0, c)) for c in range(3)
    )
    assert isinstance(plain, QSize)
    assert level.width() >= plain.width() + risk_gauge.GAUGE_W and tone.width() > plain.width()
    with pytest.raises(ValueError):
        risk_gauge.set_tone(table.item(0, 0), "purple")


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_level_and_status_texts_are_readable(mode):
    def luminance(c: QColor) -> float:
        parts = [
            v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            for v in (c.redF(), c.greenF(), c.blueF())
        ]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    def contrast(a: str, b: str) -> float:
        x, y = sorted((luminance(theme.color(a)), luminance(theme.color(b))), reverse=True)
        return (x + 0.05) / (y + 0.05)

    with theme.forced(mode):
        pairs = [(f"lv_{lv}", bg) for lv in LEVELS for bg in ("surface", "sel")]
        pairs += [(f"tone_{t}", f"tone_{t}_bg") for t in risk_gauge.TONES]
        pairs += [
            ("rail_text", "rail"),
            ("rail_on", "rail_sel"),
            ("on_primary", "primary"),
            ("on_danger", "danger"),
            ("text2", "surface"),
            ("text2", "bg"),
        ]
        low = {p: round(contrast(*p), 2) for p in pairs if contrast(*p) < 4.5}
    assert not low


def test_number_fields_keep_their_text_off_the_frame(qtbot):
    for cls in (widgets.SpinBox, widgets.DoubleSpinBox):
        box = cls()
        qtbot.addWidget(box)
        box.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        assert box.lineEdit().textMargins().left() >= 6


def test_heading_font_and_control_pictures_are_shipped(qtbot):
    assert theme.heading_font().startswith("Cairo")
    names = re.findall(r'url\("([^"]+)"\)', theme.style_sheet())
    assert names and all(theme.Path(n).is_file() for n in names)
    assert (theme.Path(__file__).parents[1] / "installer/license_texts/Cairo_OFL-1.1.txt").is_file()
    assert Qt.ItemDataRole.UserRole < risk_gauge.LEVEL_ROLE
