from radriskmap.gui import i18n
from radriskmap.gui.i18n import rtl_html, rtl_tables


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
        assert rtl_html(html) == html
        i18n.set_language("ar")
        assert rtl_html(html) == "<div dir='rtl'><table><tr><td>b</td><td>a</td></tr></table></div>"
    finally:
        i18n.set_language(old)
