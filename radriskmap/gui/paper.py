"""Paper: every document of the program, printed or saved as PDF in the same way.

``QTextDocument.print_`` cuts a table row between two pages, writes the column headings once and
knows nothing of the official-use marking.  Here a page ends only where a row, a line or a picture
ends, a heading stays with what follows it, the column headings are repeated, and every page
carries the marking and its number."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from html import escape
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPalette,
    QPdfWriter,
    QTextBlock,
    QTextDocument,
    QTextFormat,
    QTextTable,
)
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QWidget

from .. import __version__
from ..files import replacing
from . import theme
from .i18n import is_rtl, language, rtl_html, shown_path, speaking, tr
from .progress import Step
from .reasons import reason

FONT = "Segoe UI"
MARK, INK, HEADING, PALE = "#c92a2a", "#222222", "#0B3D63", "#666666"
CSS = f"""
body {{ font-family: '{FONT}', 'Tahoma', sans-serif; font-size: 9pt; color: {INK}; }}
h1 {{ font-size: 16pt; color: {HEADING}; margin: 0; }}
h2 {{ font-size: 13pt; color: {HEADING}; margin-top: 14px; margin-bottom: 6px; }}
h3 {{ font-size: 10.5pt; margin-top: 10px; margin-bottom: 4px; }}
h4 {{ font-size: 9.5pt; margin-top: 8px; margin-bottom: 3px; }}
table.grid {{ border-collapse: collapse; margin-top: 4px; margin-bottom: 4px; }}
table.grid th {{ background: {HEADING}; color: white; border: 1px solid {HEADING}; font-weight: 600; }}
table.grid td {{ border: 1px solid #bbbbbb; }}
table.fine th, table.fine td {{ font-size: 7.5pt; }}
table.fine th.whole {{ white-space: nowrap; }}
.mark {{ color: {MARK}; font-weight: 600; }}
.small {{ color: {PALE}; font-size: 8pt; }}
"""
GRID = "<table class='grid' width='100%' cellspacing='0' cellpadding='3'>"
FINE = "<table class='grid fine' width='100%' cellspacing='0' cellpadding='2'>"  # many columns
Documents = QTextDocument | Sequence[QTextDocument]


# ------------------------------------------------------------------ making a document
def head(window, person: bool = True) -> str:
    """The first line of a document: who printed it (unless no ``person`` is to be named), when and
    from which database."""
    user = window.session.user
    when = f"{datetime.now():%Y-%m-%d %H:%M}"
    by = tr("print_by", name=escape(user.display or user.username), when=when) if person else tr("print_on", when=when)
    return f"<p class='small'>{by} · {escape(window.db.path.name)} · RadRiskMap {__version__}</p><hr>"


def grid(headings: Sequence[str], rows: Sequence[str], fine: bool = False, widths: Sequence[float] = ()) -> str:
    """A table whose headings are written again on every page; ``rows`` are ready ``<tr>``, ``widths``
    the columns in percent (all or none: Qt squeezes a single one)."""
    sizes = [f"width='{w:.2f}%'" for w in widths] or ["class='whole'"] * len(headings)
    top = "".join(f"<th {size}>{h}</th>" for size, h in zip(sizes, headings, strict=True))
    return f"{FINE if fine else GRID}<thead><tr>{top}</tr></thead>{''.join(rows)}</table>"


def document(html: str, ready: str = "", images: Mapping[str, QImage] | None = None) -> QTextDocument:
    """``html`` on white paper, in the light colours whatever the theme, right to left in Arabic.
    ``ready`` follows it as it is: it went through ``rtl_html`` before."""
    doc = QTextDocument()
    doc.setDefaultStyleSheet(CSS)
    for name, image in (images or {}).items():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
    with theme.forced("light"):
        doc.setHtml(f"<html><body>{rtl_html(html)}{ready}</body></html>")
    return doc


def picture(widget: QWidget) -> QImage:
    """The widget drawn twice as fine as on a screen: sharp on paper."""
    image = QImage(widget.size() * 2, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(2)
    image.fill(QColor("white"))
    QWidget.render(widget, image)  # not QGraphicsView.render, which leaves out what lies over a map
    return image


# ------------------------------------------------------------------ pages
class Piece(NamedTuple):
    """A strip of a document that is never cut: a table row, a line of text or a picture."""

    doc: int
    top: float
    bottom: float
    head: tuple[float, float] | None = None  # the column headings to repeat above it
    stays: bool = False  # on the same page as the piece after it
    starts: bool = False  # at the top of a page: "page-break-before: always"
    ruled: tuple[bool, bool] = (False, False)  # at its top, its bottom: half of the line lies outside


class Strip(NamedTuple):
    """The part of a document from ``top`` to ``bottom``, drawn ``y`` below the top of the page."""

    doc: int
    top: float
    bottom: float
    y: float
    ruled: tuple[bool, bool] = (False, False)


def _is_title(block: QTextBlock) -> bool:
    """A heading, or a line in bold: it belongs to what follows it."""
    if block.blockFormat().headingLevel() > 0:
        return True
    it = block.begin()
    while not it.atEnd():
        if it.fragment().charFormat().fontWeight() < QFont.Weight.DemiBold:
            return False
        it += 1
    return bool(block.text().strip())


def _lines(n: int, lay: QAbstractTextDocumentLayout, block: QTextBlock) -> list[Piece]:
    """The lines of a paragraph; its first and last lines are not left alone on a page.  An empty
    one is no piece, just space (Qt lays the one after a table over the end of the table)."""
    fmt, text = block.blockFormat(), block.layout()
    if not block.text().strip() and not fmt.hasProperty(QTextFormat.Property.BlockTrailingHorizontalRulerWidth):
        return []
    y = lay.blockBoundingRect(block).top()
    title = _is_title(block)
    first = bool(fmt.pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
    count = text.lineCount()
    out = []
    for i in range(count):
        line = text.lineAt(i)
        top = y + line.y()
        stays = title or (count > 1 and i in (0, count - 2))
        out.append(Piece(n, top, top + line.height(), None, stays, first and i == 0))
    return out


def _rows(n: int, lay: QAbstractTextDocumentLayout, table: QTextTable, height: float) -> list[Piece]:
    """The rows of a table; only one higher than half a page may be cut, between its lines."""
    rows, columns = table.rows(), table.columns()
    lines: list[list[tuple[float, float]]] = []
    for r in range(rows):
        found, c = [], 0
        while c < columns:
            cell = table.cellAt(r, c)
            c += max(1, cell.columnSpan())
            block, last = cell.firstCursorPosition().block(), cell.lastCursorPosition().block()
            while block.isValid() and block.position() <= last.position():
                y = lay.blockBoundingRect(block).top()
                for i in range(block.layout().lineCount()):
                    line = block.layout().lineAt(i)
                    found.append((y + line.y(), y + line.y() + line.height()))
                block = block.next()
        lines.append(sorted(found))
    # the grid lines: half way between two rows, and one padding outside the first and the last
    pad = (table.format().cellPadding() + table.format().border()) * lay.paintDevice().logicalDpiY() / 96
    edges = [lines[0][0][0] - pad]
    for above, below in zip(lines, lines[1:], strict=False):
        edges.append((max(b for _, b in above) + below[0][0]) / 2)
    edges.append(max(b for _, b in lines[-1]) + pad)
    heads = table.format().headerRowCount()
    repeat = (edges[0], edges[heads]) if 0 < heads < rows else None
    out = []
    for r in range(rows):
        top, bottom = edges[r], edges[r + 1]
        group = columns > 1 and table.cellAt(r, 0).columnSpan() == columns  # a name above its rows
        stays = r + 1 < rows and (r < heads or group)
        cut = False
        if bottom - top > height / 2:
            low = top
            for a, b in lines[r]:
                # no line of any cell crosses this height (in some fonts lines overlap by a hair)
                if low > top and a >= low - 0.2 * (b - a):
                    out.append(Piece(n, top, a, repeat, ruled=(not cut, False)))
                    top, cut = a, True
                low = max(low, b)
        out.append(Piece(n, top, bottom, repeat if r >= heads else None, stays, ruled=(not cut, True)))
    return out


def pieces(n: int, doc: QTextDocument, height: float) -> list[Piece]:
    """The document ``n``, already as wide as the page, from top to bottom."""
    lay = doc.documentLayout()
    lay.documentSize()  # laid out to its end
    out: list[Piece] = []

    def walk(frame) -> None:
        it = frame.begin()
        while not it.atEnd():
            inner = it.currentFrame()
            if isinstance(inner, QTextTable):
                out.extend(_rows(n, lay, inner, height))
            elif inner is not None:
                walk(inner)
            else:
                out.extend(_lines(n, lay, it.currentBlock()))
            it += 1

    walk(doc.rootFrame())
    return out


def pages(todo: Sequence[Piece], height: float, gap: float = 0.0) -> list[list[Strip]]:
    """The strips of every page, none lower than ``height``; ``gap`` between two documents."""
    out: list[list[Strip]] = [[]]
    y, last = 0.0, None

    def above(piece: Piece) -> float:
        """The space between a piece and the one before it on the page."""
        if last and last.doc != piece.doc:
            return max(gap, piece.top)
        return max(0.0, piece.top - (last.bottom if last else 0.0))

    i = 0
    while i < len(todo):
        j = i
        while todo[j].stays and j + 1 < len(todo):
            j += 1
        group = todo[i : j + 1]
        if sum(p.bottom - p.top for p in group) > height:
            group = group[:1]  # cannot be kept together
        room = above(group[0])
        for a, b in zip(group, [*group[1:], None], strict=True):
            room += a.bottom - a.top + (max(0.0, b.top - a.bottom) if b and b.doc == a.doc else 0.0)
        if last is not None and (group[0].starts or y + room > height):
            out.append([])
            y, last = 0.0, None
        for piece in group:
            if last is None:
                if piece.head:
                    out[-1].append(Strip(piece.doc, *piece.head, 0.0, (True, True)))
                    y = piece.head[1] - piece.head[0]
                out[-1].append(Strip(piece.doc, piece.top, piece.bottom, y, piece.ruled))
            else:
                y += above(piece)
                end = out[-1][-1]
                if last.doc == piece.doc and piece.top >= last.bottom:  # one strip for both
                    out[-1][-1] = end._replace(bottom=piece.bottom, ruled=(end.ruled[0], piece.ruled[1]))
                else:
                    out[-1].append(Strip(piece.doc, piece.top, piece.bottom, y, piece.ruled))
            y += piece.bottom - piece.top
            last = piece
        i += len(group)
    return out


# ------------------------------------------------------------------ drawing
def draw(device, docs: Documents, heading: str, marking: str = "", step: Step | None = None) -> int:
    """Draw the documents one after the other on ``device`` (printer or PDF), with ``heading`` at the
    foot of every page; the number of pages."""
    docs = [docs] if isinstance(docs, QTextDocument) else list(docs)
    paper = device.pageLayout().paintRectPixels(device.resolution())
    small = QFont(FONT)
    small.setPointSizeF(8)
    bold = QFont(small)
    bold.setWeight(QFont.Weight.DemiBold)
    bar = QFontMetricsF(small, device).height() * 1.8  # above and below the text
    width, height = float(paper.width()), paper.height() - 2 * bar
    todo: list[Piece] = []
    for n, doc in enumerate(docs):
        doc.setLayoutEnabled(False)  # laid out once, when everything about the page is known
        doc.setDocumentMargin(0)
        doc.documentLayout().setPaintDevice(device)
        doc.setTextWidth(width)
        doc.setLayoutEnabled(True)
        todo += pieces(n, doc, height)
        if step:
            step(n + 1, len(docs) * 2)
    sheets = pages(todo, height, 14 * device.resolution() / 96)
    wanted = list(enumerate(sheets, 1))
    if isinstance(device, QPrinter) and device.fromPage():
        wanted = wanted[device.fromPage() - 1 : max(device.toPage(), device.fromPage())]
    painter = QPainter()
    if not wanted or not painter.begin(device):
        raise OSError(tr("details_pdf_failed"))
    try:
        painter.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette.setColor(QPalette.ColorRole.Text, QColor(INK))
        hair = max(1.0, device.resolution() / 96)
        for k, (number, sheet) in enumerate(wanted):
            if k:
                device.newPage()
            for strip in sheet:
                painter.save()
                painter.translate(QPointF(0, bar + strip.y - strip.top))
                top, bottom = strip.top - hair * strip.ruled[0], strip.bottom + hair * strip.ruled[1]
                painter.setClipRect(QRectF(-hair, top, width + 2 * hair, bottom - top))
                context.clip = QRectF(0, strip.top + hair, width, strip.bottom - strip.top - 2 * hair)
                docs[strip.doc].documentLayout().draw(painter, context)
                painter.restore()
            start, end = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight
            if is_rtl():
                start, end = end, start
            foot = QRectF(0, bar + height, width, bar)
            for side, font, color, box, text in (
                (Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, bold, MARK, QRectF(0, 0, width, bar),
                 marking or tr("print_marking")),
                (start | Qt.AlignmentFlag.AlignBottom, small, PALE, foot, heading),
                (end | Qt.AlignmentFlag.AlignBottom, small, PALE, foot, tr("page_of", n=number, m=len(sheets))),
            ):
                painter.setFont(font)
                painter.setPen(QColor(color))
                painter.drawText(box, side | Qt.AlignmentFlag.AlignAbsolute | Qt.TextFlag.TextSingleLine, text)
            if step:
                step(len(wanted) + k + 1, len(wanted) * 2)
    finally:
        painter.end()
    return len(sheets)


# ------------------------------------------------------------------ printing and saving
def _a4(landscape: bool) -> QPageLayout:
    way = QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait
    return QPageLayout(QPageSize(QPageSize.PageSizeId.A4), way, QMarginsF(14, 10, 14, 10), QPageLayout.Unit.Millimeter)


def write_pdf(
    path: Path, docs: Documents, heading: str, landscape: bool = False, marking: str = "", step: Step | None = None
) -> None:
    """The whole file is made first: one that cannot be made leaves the old one as it was."""
    memory = QBuffer()
    memory.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(memory)
    writer.setPageLayout(_a4(landscape))
    writer.setResolution(300)
    writer.setTitle(heading)
    writer.setCreator(f"RadRiskMap {__version__}")
    draw(writer, docs, heading, marking, step)
    memory.close()
    with replacing(path) as part:
        part.write_bytes(memory.data().data())


def preview(
    parent, title: str, heading: str, doc: Documents, landscape: bool = False, marking: str = "", lang: str = ""
) -> str:
    """The preview window with its print button; the printer used, nothing when it was closed.  ``lang``:
    of the document, when it is not the one of the program."""
    def paint(device) -> None:
        with speaking(lang or language()):
            draw(device, doc, heading, marking)

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPageLayout(_a4(landscape))
    window = QPrintPreviewDialog(printer, parent)
    window.setWindowTitle(title)
    window.paintRequested.connect(paint)
    printed = window.exec() == QDialog.DialogCode.Accepted
    return (printer.printerName() or "printer") if printed else ""


def save(
    parent, title: str, heading: str, name: Path, make: Callable[[], Documents], done: Callable[[Path], None],
    landscape: bool = False, path: Path | None = None,
) -> None:
    """Ask where (``name`` is the suggestion), write the PDF and say where it is.

    ``done`` gets the file as soon as it is written (audit log).  Nothing is asked or said when
    the ``path`` is given."""
    asked = path is None
    if path is None:
        chosen, _ = QFileDialog.getSaveFileName(parent, title, str(name), "PDF (*.pdf)")
        if not chosen:
            return
        path = Path(chosen)
    try:
        write_pdf(path, make(), heading, landscape)
    except OSError as e:
        QMessageBox.critical(parent, title, tr("export_failed", err=reason(e)))
        return
    done(path)
    if asked:
        QMessageBox.information(parent, title, tr("file_saved", path=shown_path(path)))
