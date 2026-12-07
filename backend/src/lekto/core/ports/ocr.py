from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from lekto.core.domain.exchanges import ModelCall
from lekto.core.domain.reading import PageReading, PageWords
from lekto.core.domain.reasons import Reason


@dataclass(frozen=True, kw_only=True)
class VisionModel:
    """The vision language model an OCR engine can read pages with (`LEKTO_VISION_*`)."""

    model: str
    endpoint: str  # where the page images go (host and port, no credentials)


class VisionPages(StrEnum):
    """Which pages of a document the vision language model reads in `Ocr.make_archive`."""

    NONE = "none"  # none: Tesseract reads
    # The pages OCR reads, in Tesseract's place: an image, the pages of a PDF without text of
    # their own, a layer read again; a page with text of its own keeps it.
    RECOGNISED = "recognised"
    EVERY = "every"  # every page from its image, text of its own or not (a person asked)


@dataclass(frozen=True, kw_only=True)
class VisionReading:
    """The pages were read by the vision language model: what was sent and received, one or
    more calls per page in page order (`prompt` is the version of the request)."""

    model: str
    endpoint: str
    prompt: str
    calls: tuple[ModelCall, ...]


@dataclass(frozen=True, kw_only=True)
class OcrResult:
    pages: int
    engine: str  # name and version of the engine, for the processing log
    pdfa: bool  # False if the archive could not be made PDF/A; it is a plain PDF then
    # Why the archive is not what was asked for, for the processing log: the reason it is not
    # PDF/A, or that a digital signature of the original was not carried over.
    notes: tuple[Reason, ...] = ()
    # How well each page the engine recognised was read; pages with text of their own are
    # not recognised and have none.
    readings: tuple[PageReading, ...] = ()
    # The words of each recognised page, with confidence, box and line size; none for pages
    # with text of their own. Those of a page the vision language model read are sure, except
    # those it could not read; their boxes share the box of their line by their length.
    words: tuple[PageWords, ...] = ()
    # The text the PDF had was replaced by a reading of its own: the layer another OCR had put
    # over the scan (invisible text), or text that cannot be read.
    read_again: bool = False
    # Pages were read by the vision language model (`make_archive` with `vision`); None if it
    # read none.
    vision: VisionReading | None = None
    # The colours were converted to RGB to make the archive PDF/A (a colour space PDF/A cannot
    # hold); `notes` say so too.
    rgb: bool = False


class Ocr(Protocol):
    """Produces a searchable archive PDF with a text layer. First adapter: OCRmyPDF.

    Recognition runs outside the event loop (adapters use processes) and is limited in time.
    """

    @property
    def vision(self) -> VisionModel | None:
        """The vision language model pages can be read with; None if none is configured."""
        ...

    async def make_archive(
        self,
        source: Path,
        target: Path,
        *,
        media_type: str,
        vision: VisionPages = VisionPages.NONE,
    ) -> OcrResult:
        """Write the archive PDF of `source` (a PDF or an image of `media_type`) to `target`:
        PDF/A with a text layer. Pages that already contain text are not recognised again,
        unless it is the invisible layer another OCR put over a scan, or text that cannot be
        read (a font without a character map): that one is replaced by a reading of its own
        (`read_again`). Images become a PDF.

        With `vision`, the vision language model reads pages from their image in Tesseract's
        place: the pages OCR reads (`RECOGNISED`), or every page, text of its own or not
        (`EVERY`, a person asked for it). The text layer of such a page is the model's lines at
        the places it gives, its `words` are sure except those the model could not read, and
        `vision` in the result holds what was sent. ValueError if no vision model is
        configured; LanguageModelError if the model cannot read a page (unreachable, an error,
        no usable answer), which may be temporary.

        A digitally signed original is processed anyway; the archive does not carry the
        signature (the original is never changed) and `notes` say so. If PDF/A is not possible
        for the file, a plain PDF is written and `pdfa` is False, `notes` naming the reason.
        `readings` tell how well each recognised page was read, `words` what was read on it.

        UnprocessableDocumentError if the file cannot be processed (damaged, encrypted);
        repeating would not help. TimeoutError if recognition takes too long. Other errors may
        be temporary. On error, `target` is not created.
        """
        ...
