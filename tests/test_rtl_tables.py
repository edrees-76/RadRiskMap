import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument

from radriskmap.gui import i18n
from radriskmap.gui.i18n import ltr_dates, rtl_html, rtl_tables


def test_cells_reversed_once_with_nested_tables():
    html = ("<p>x</p><table border='1'><tr><th>A</th><th>B</th></tr>"
            "<tr><td>1</td><td><table><tr><td>x</td><td>y</td></tr></table></td><td align='right'>3</td></tr></table>")
    assert rtl_tables(html) == (
        "<p>x</p><table border='1'><tr><th>B</th><th>A</th></tr>"
        "<tr><td align='right'>3</td><td><table><tr><td>y</td><td>x</td></tr></table></td><td>1</td></tr></table>")


def test_rtl_html_only_in_arabic():
    html = "<table><tr><td>a</td><td>b</td></tr></table>"
    old = i18n.language()
    try:
        i18n.set_language("en")
        assert rtl_html(html) == f"<div dir='ltr'>{html}</div>"
        i18n.set_language("ar")
        assert rtl_html(html) == "<div dir='rtl'><table><tr><td>b</td><td>a</td></tr></table></div>"
    finally:
        i18n.set_language(old)


@pytest.mark.parametrize("lang, line", [("en", "مستشفى صرمان — 442 km by road"),
                                        ("ar", "Sorman hospital — 442 كم بالطريق")])
def test_a_line_reads_in_the_direction_of_the_language(qapp, lang, line):
    """A name in the other script at its start turned the whole line around."""
    old = i18n.language()
    try:
        i18n.set_language(lang)
        doc = QTextDocument()
        doc.setHtml(rtl_html(f"<p>{line}</p>"))
    finally:
        i18n.set_language(old)
    [block] = [b for b in (doc.findBlockByNumber(n) for n in range(doc.blockCount())) if b.text()]
    assert block.textDirection() == (Qt.RightToLeft if lang == "ar" else Qt.LeftToRight)


def test_dates_isolated_in_arabic_sentences_only():
    old = i18n.language()
    try:
        i18n.set_language("ar")
        assert ltr_dates("في 2026-12-17 الساعة 2026-11-11 10:53") == (
            "في ⁦2026-12-17⁩ الساعة ⁦2026-11-11 10:53⁩")
        once = ltr_dates("2026-01-02")
        assert ltr_dates(once) == once  # not isolated twice
        i18n.set_language("en")
        assert ltr_dates("on 2026-12-17") == "on 2026-12-17"
    finally:
        i18n.set_language(old)
