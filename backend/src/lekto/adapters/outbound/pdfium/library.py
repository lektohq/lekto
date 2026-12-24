"""Every use of the PDFium library in this process goes through `LOCK`, for any document. What
reads the pages of a PDF runs in a child (`child`); in the worker itself it only counts pages.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`."""

import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pypdfium2
import pypdfium2.raw as pdfium_c

from lekto.adapters.outbound.pdfium.child import DEFAULT_TIMEOUT, run_child
from lekto.adapters.outbound.pdfium.glyphs import Reader, Tesseract, reading
from lekto.adapters.outbound.pdfium.legible import illegible
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode, because

LOCK = threading.Lock()
MODULE = "lekto.adapters.outbound.pdfium"
"""The module a child runs (`__main__`)."""


def open_pdf(path: Path) -> pypdfium2.PdfDocument:
    """The PDF at `path`; call it, and close the document, under `LOCK`.
    UnprocessableDocumentError if it cannot be read."""
    try:
        return pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        raise UnprocessableDocumentError(
            because(ReasonCode.PDF_UNREADABLE_DETAIL, detail=str(error))
        ) from None


@contextmanager
def opened(path: Path) -> Iterator[pypdfium2.PdfDocument]:
    """The PDF at `path`, open for the `with` block, which runs under `LOCK`."""
    with LOCK:
        document = open_pdf(path)
        try:
            yield document
        finally:
            document.close()


@contextmanager
def reading_page(number: int) -> Iterator[None]:
    """For a block that reads page `number` (from 1): UnprocessableDocumentError, naming the
    page, for what PDFium raises there."""
    try:
        yield
    except pypdfium2.PdfiumError as error:
        raise UnprocessableDocumentError(
            because(ReasonCode.PDF_UNREADABLE_DETAIL, detail=f"page {number}: {error}")
        ) from None


def count_pages(path: Path) -> int:
    """Pages of a PDF (blocking; run it in a thread)."""
    with opened(path) as document:
        return len(document)


def has_unreadable_text(path: Path, reader: Reader | None = None) -> bool:
    """Whether a page of the PDF has text that cannot be read (`legible.illegible`), `reader`
    judging fonts without a character map by a line of them (blocking). False for a PDF, or a
    page of it, that cannot be read."""
    judged: dict[str, bool] = {}
    try:
        with opened(path) as document:
            return any(illegible(page, page.get_textpage(), reader, judged) for page in document)
    except UnprocessableDocumentError, pypdfium2.PdfiumError:
        return False


def has_hidden_text(path: Path) -> bool:
    """Whether a page of the PDF has invisible text, the layer an OCR puts over a scan
    (blocking). False for a PDF, or a page of it, that cannot be read."""
    try:
        with opened(path) as document:
            return any(_hides_text(page) for page in document)
    except UnprocessableDocumentError, pypdfium2.PdfiumError:
        return False


def _hides_text(page: pypdfium2.PdfPage) -> bool:
    textpage = page.get_textpage()
    for index in range(textpage.count_chars()):
        found = pdfium_c.FPDFText_GetTextObject(textpage, index)
        mode = pdfium_c.FPDFTextObj_GetTextRenderMode(found) if found else None
        if mode == pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE:
            return True
    return False


@dataclass(frozen=True)
class TextLayer:
    """What the text layer of a PDF needs from the OCR: `unreadable`, a page's text cannot be
    read (`has_unreadable_text`); `hidden`, it has invisible text (`has_hidden_text`), only
    looked for when its text can be read."""

    unreadable: bool
    hidden: bool


def text_layer_task(args: Sequence[str], input: JsonValue) -> JsonValue:
    """The child's task `text-layer PDF`, on its standard input what `glyphs.reading` gives."""
    (pdf,) = args
    unreadable = has_unreadable_text(Path(pdf), Tesseract.of(input))
    return {"unreadable": unreadable, "hidden": not unreadable and has_hidden_text(Path(pdf))}


async def text_layer(
    path: Path,
    *,
    timeout: timedelta = DEFAULT_TIMEOUT,
    memory: int | None = None,
    languages: Sequence[str] = ("eng",),
) -> TextLayer:
    """The text layer of the PDF at `path`, read in a child (`child.run_child`); Tesseract reads
    in `languages`."""
    answer = await run_child(
        MODULE,
        "text-layer",
        [str(path)],
        timeout=timeout,
        memory=memory,
        input=reading(languages, timeout),
    )
    if not isinstance(answer, dict):
        raise RuntimeError("text-layer gave no usable answer")
    return TextLayer(
        unreadable=answer.get("unreadable") is True, hidden=answer.get("hidden") is True
    )
