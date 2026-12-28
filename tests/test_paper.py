"""Printed documents: marking and number on every page, headings repeated, no row cut in two."""
from __future__ import annotations

import pytest
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from radriskmap.gui import i18n, paper, theme


@pytest.fixture(params=["en", "ar"])
def lang(request):
    QApplication.instance() or QApplication([])
    assert theme.heading_font()  # off screen there is no other font: without it the pages are empty
    old = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(old)


def read(path) -> list[str]:
    """The text of every page, without line breaks and direction marks."""
    pdf = QPdfDocument()
    assert pdf.load(str(path)) == QPdfDocument.Error.None_
    pages = [pdf.getAllText(n).text() for n in range(pdf.pageCount())]
    pdf.close()
    return pages


def test_a_path_in_a_message_stays_in_one_piece(lang):
    """Windows broke the line after "D:" and the rest of the path stood on the next line."""
    from radriskmap.gui.i18n import shown_path, tr
    text = tr("file_saved", path=shown_path(r"D:\Fictional\list.pdf"))
    assert "D:\u2060\\Fictional\\list.pdf" in text and ("\u2068D:" in text) == (lang == "ar")


def rows(n: int, text: str = "line one<br>line two<br>line three") -> list[str]:
    return [f"<tr><td>ROW{i:03}</td><td>{text}<br>END{i:03}</td></tr>" for i in range(n)]


def test_every_page_has_the_marking_its_number_and_the_headings(lang, tmp_path):
    doc = paper.document("<h1>First</h1>" + paper.grid(["COLUMN", "OTHER"], rows(60)) + "<p>LASTWORDS</p>")
    path = tmp_path / "long.pdf"
    paper.write_pdf(path, doc, "FOOTER", marking="SECRETMARK")
    pages = read(path)
    assert len(pages) > 3
    for text in pages:
        assert text.count("SECRETMARK") == 1 and text.count("FOOTER") == 1 and text.count("COLUMN") == 1
    if lang == "en":
        assert [i18n.tr("page_of", n=n, m=len(pages)) in text for n, text in enumerate(pages, 1)] == [True] * len(pages)
    for i in range(60):  # a row is on one page, whole, and only once
        found = [text for text in pages if f"ROW{i:03}" in text]
        assert len(found) == 1 and f"END{i:03}" in found[0]
        assert sum(text.count(f"END{i:03}") for text in pages) == 1
    assert sum("LASTWORDS" in text for text in pages) == 1


def test_a_row_higher_than_a_page_goes_on_overleaf(lang, tmp_path):
    lines = "<br>".join(f"PART{i:03}" for i in range(150))
    path = tmp_path / "high.pdf"
    paper.write_pdf(path, paper.document(paper.grid(["COLUMN", "OTHER"], rows(1, lines))), "FOOTER")
    pages = [text.replace("\r\n", "") for text in read(path)]
    counts = [text.count("PART") for text in pages]
    assert len(counts) > 2 and min(counts) > 0 and max(counts) < 90
    # Qt also writes the line above the cut, outside the visible part of the page
    assert 150 <= sum(counts) < 150 + len(counts)
    assert all(any(f"PART{i:03}" in text for text in pages) for i in range(150))


def test_a_heading_stays_with_what_follows_it(lang, tmp_path):
    def text(lines: int) -> str:
        return "".join(f"<p>PLAIN{i:03}</p>" for i in range(lines)) + "<h2>HEADING</h2><p>FOLLOWS</p>"

    for lines in range(20, 60):  # somewhere here the heading would be the last line of a page
        path = tmp_path / f"{lines}.pdf"
        paper.write_pdf(path, paper.document(text(lines)), "FOOTER")
        assert all(("HEADING" in p) == ("FOLLOWS" in p) for p in read(path))


def test_several_documents_follow_each_other_and_may_start_a_page(lang, tmp_path):
    path = tmp_path / "three.pdf"
    docs = [paper.document("<p>ONE</p>"), paper.document("<p>TWO</p>"),
            paper.document("<h2 style='page-break-before:always'>THREE</h2>")]
    seen = []
    paper.write_pdf(path, docs, "FOOTER", step=lambda done, of: seen.append(done / of))
    pages = read(path)
    assert len(pages) == 2 and "ONE" in pages[0] and "TWO" in pages[0] and "THREE" in pages[1]
    assert seen == sorted(seen) and seen[-1] == 1


def test_a_file_that_cannot_be_written_leaves_the_old_one(lang, tmp_path, monkeypatch):
    path, said, done = tmp_path / "old.pdf", [], []
    path.write_bytes(b"old")
    monkeypatch.setattr(paper.QMessageBox, "critical", lambda *a: said.append(a[2]))
    monkeypatch.setattr(paper.QMessageBox, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(paper.QFileDialog, "getSaveFileName", lambda *a: (str(path), ""))
    monkeypatch.setattr(paper, "draw", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    paper.save(None, "Save", "FOOTER", path, lambda: paper.document("<p>x</p>"), done.append)
    assert path.read_bytes() == b"old" and not done and "disk full" in said[0]
    monkeypatch.undo()
    monkeypatch.setattr(paper.QMessageBox, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(paper.QFileDialog, "getSaveFileName", lambda *a: (str(path), ""))
    paper.save(None, "Save", "FOOTER", path, lambda: paper.document("<p>x</p>"), done.append)
    assert path.read_bytes().startswith(b"%PDF") and done == [path] and i18n.shown_path(path) in said[1]
    paper.save(None, "Save", "FOOTER", path, lambda: paper.document("<p>x</p>"), done.append, path=path)
    assert len(said) == 2 and len(done) == 2  # the place was given: nothing is asked or said
