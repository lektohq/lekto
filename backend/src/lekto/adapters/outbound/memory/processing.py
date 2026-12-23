"""Stand-ins for OCR, parser, page renderer, text locator, code reader and page composer: fast,
deterministic, no external programs.

They follow the contracts without real recognition: the archive is a minimal PDF that names the
source (a scan or an image counts as read well, a PDF with fonts as not read), the text is a
short one, the page images tiny WebP headers, and the locator finds texts in pages it is given
instead of reading the PDF. A file that is neither a PDF ending with `%%EOF` nor a supported
image counts as damaged.
"""

import asyncio
import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path

from lekto.core.domain import media_types
from lekto.core.domain.codes import Code
from lekto.core.domain.editing import PagePick
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.exchanges import ModelCall
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.locations import Box, Location
from lekto.core.domain.reading import PageReading, PageWords, ReadWord
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.ports.codes import CodeReader, CodeReading
from lekto.core.ports.composer import PageComposer, PageSource
from lekto.core.ports.llm import PageImage, model_image_size
from lekto.core.ports.locator import TextLocator
from lekto.core.ports.mail_renderer import MailRenderer, RenderedMail
from lekto.core.ports.metadata import FileMetadata, MetadataEntry, MetadataReader, MetadataSource
from lekto.core.ports.ocr import Ocr, OcrResult, VisionModel, VisionPages, VisionReading
from lekto.core.ports.pages import PREVIEW_FILE, PageRenderer, RenderedPages
from lekto.core.ports.parser import DocumentParser, ParseResult

FAKE_PDF = b"%PDF-1.7\n% lekto fake archive\n%%EOF\n"
FAKE_WEBP = b"RIFF\x0c\x00\x00\x00WEBPVP8 "


FAKE_READING = PageReading(page=1, words=20, unsure=0)


FAKE_VISION = VisionModel(model="fake-vlm", endpoint="vlm.example:443")

FAKE_VISION_WORDS = (
    PageWords(
        1,
        tuple(
            ReadWord(f"Wort{index}", 100, Box(0.1, 0.1 + index * 0.03, 0.2, 0.02), 0.02)
            for index in range(20)
        ),
    ),
)
"""What the fake model reads of a page: twenty words, all sure."""


class FakeOcr(Ocr):
    """`readings`: what it says it read of a scan or an image, instead of `FAKE_READING`, and
    `words` the words it read there (none unless given). `vision`: the vision model it reads
    with when asked to; it reads the page as `vision_words` say then (`FAKE_VISION_WORDS`
    unless given), with one call per page (`vision_calls` counts the documents it read so), or
    fails with `vision_error` if set. A PDF with fonts has text of its own: the model reads it
    only when asked to read every page."""

    def __init__(
        self,
        readings: Sequence[PageReading] | None = None,
        vision: VisionModel | None = None,
        words: Sequence[PageWords] = (),
        vision_words: Sequence[PageWords] = FAKE_VISION_WORDS,
    ) -> None:
        self.calls: list[Path] = []
        self.vision_calls: list[Path] = []
        self.readings = (FAKE_READING,) if readings is None else tuple(readings)
        self.words = tuple(words)
        self.vision_words = tuple(vision_words)
        self.vision_error: Exception | None = None
        self._vision = vision

    @property
    def vision(self) -> VisionModel | None:
        return self._vision

    async def make_archive(
        self,
        source: Path,
        target: Path,
        *,
        media_type: str,
        vision: VisionPages = VisionPages.NONE,
    ) -> OcrResult:
        if vision is not VisionPages.NONE and self._vision is None:
            raise ValueError("no vision language model is configured")
        self.calls.append(source)
        data = await asyncio.to_thread(source.read_bytes)
        _check(data)
        has_text = media_type == media_types.PDF and b"/Font" in data
        if vision is VisionPages.EVERY or (vision is VisionPages.RECOGNISED and not has_text):
            assert self._vision is not None
            self.vision_calls.append(source)
            if self.vision_error is not None:
                raise self.vision_error
            await asyncio.to_thread(target.write_bytes, FAKE_PDF)
            call = ModelCall(
                system="Transcribe the page.",
                user="Page 1.\n[image: page 1]",
                answer='{"lines": []}',
                model=self._vision.model,
                usage={"prompt_tokens": 1500, "completion_tokens": 100},
            )
            return OcrResult(
                pages=1,
                engine=f"fake-ocr 1, vision language model {self._vision.model}",
                pdfa=True,
                readings=tuple(PageReading.of(page.page, page.words) for page in self.vision_words),
                words=self.vision_words,
                vision=VisionReading(
                    model=self._vision.model,
                    endpoint=self._vision.endpoint,
                    prompt="read-fake",
                    calls=(call,),
                ),
            )
        await asyncio.to_thread(target.write_bytes, FAKE_PDF)
        if has_text:
            return OcrResult(pages=1, engine="fake-ocr 1", pdfa=True)
        return OcrResult(
            pages=1, engine="fake-ocr 1", pdfa=True, readings=self.readings, words=self.words
        )


FAKE_GIRO_CODE = Code(
    page=1,
    format="QR Code",
    text="BCD\n002\n1\nSCT\nMUSTDEM1XXX\nLekto Test GmbH\nDE89370400440532013000\nEUR123.45\n\n\n"
    "Rechnung 4711",
    box=Box(0.74, 0.78, 0.12, 0.085),
)


class FakeMailRenderer(MailRenderer):
    """Sets any mail as the fake archive of one page."""

    def __init__(self) -> None:
        self.calls: list[Path] = []

    async def render(self, mail: Path, target: Path) -> RenderedMail:
        self.calls.append(mail)
        data = await asyncio.to_thread(mail.read_bytes)
        if media_types.detect(data[: media_types.SNIFF_SIZE]) != media_types.EML:
            raise UnprocessableDocumentError(because(ReasonCode.FILE_DAMAGED))
        await asyncio.to_thread(target.write_bytes, FAKE_PDF)
        return RenderedMail(pages=1, renderer="fake-mail 1", pdfa=True)


class FakeCodeReader(CodeReader):
    """Finds `codes` on every PDF it can read (none unless given)."""

    def __init__(self, codes: Sequence[Code] = ()) -> None:
        self.codes = tuple(codes)
        self.calls: list[Path] = []

    async def read_codes(self, source: Path, *, every_page: bool = False) -> CodeReading:
        self.calls.append(source)
        _check(await asyncio.to_thread(source.read_bytes))
        return CodeReading(codes=self.codes, reader="fake-codes 1", pages=1)


class FakeMetadataReader(MetadataReader):
    """The metadata of any file it can read: a PDF of one page from the fake producer, an
    image of its kind, one pixel square."""

    async def read_metadata(self, source: Path) -> FileMetadata:
        data = await asyncio.to_thread(source.read_bytes)
        _check(data)
        kind = media_types.detect(data[: media_types.SNIFF_SIZE])
        if kind == media_types.PDF:
            producer = MetadataEntry(MetadataSource.INFO, "Producer", "fake-metadata 1")
            return FileMetadata(format="PDF", pdf_version="1.7", pages=1, entries=(producer,))
        if kind == media_types.EML:
            return FileMetadata(format="E-Mail")
        name = {media_types.JPEG: "JPEG", media_types.PNG: "PNG", media_types.TIFF: "TIFF"}
        return FileMetadata(format=name.get(kind or "", "image"), pages=1, width=1, height=1)


class FakeParser(DocumentParser):
    """Writes `text`, and `structure` as its structure (one without words if none is given);
    says `reasons` of the reading."""

    def __init__(
        self,
        text: str = "Fake text",
        structure: JsonObject | None = None,
        reasons: tuple[Reason, ...] = (),
    ) -> None:
        self.text = text
        self.structure = {"text": text} if structure is None else structure
        self.reasons = reasons
        self.calls: list[Path] = []

    async def parse(self, source: Path, *, text: Path, structure: Path) -> ParseResult:
        self.calls.append(source)
        _check(await asyncio.to_thread(source.read_bytes))
        await asyncio.to_thread(text.write_text, self.text, encoding="utf-8")
        await asyncio.to_thread(structure.write_text, json.dumps(self.structure), encoding="utf-8")
        return ParseResult(pages=1, parser="fake-parser 1", reasons=self.reasons)


FAKE_JPEG = b"\xff\xd8\xff fake jpeg"
FAKE_PAGE_SIZE = (1200, 1697)
"""The size `FakePageRenderer` takes a page image for: an A4 page as PDFium renders it."""


class FakePageRenderer(PageRenderer):
    """`pages` images per document. A page image goes to a model as `FAKE_JPEG` with the page
    number after it, at the size an A4 page (`FAKE_PAGE_SIZE`) scales to."""

    def __init__(self, pages: int = 1) -> None:
        self.pages = pages
        self.calls: list[Path] = []

    async def render_pages(self, source: Path, *, media_type: str, target: Path) -> RenderedPages:
        self.calls.append(source)
        _check(await asyncio.to_thread(source.read_bytes))
        for number in range(1, self.pages + 1):
            await asyncio.to_thread((target / f"{number}.webp").write_bytes, FAKE_WEBP)
        await asyncio.to_thread((target / PREVIEW_FILE).write_bytes, FAKE_WEBP)
        return RenderedPages(pages=self.pages, renderer="fake-pages 1")

    async def model_image(self, image: bytes, *, page: int) -> PageImage:
        if not image.startswith(FAKE_WEBP):
            raise UnprocessableDocumentError(because(ReasonCode.IMAGE_UNREADABLE))
        width, height = model_image_size(*FAKE_PAGE_SIZE)
        return PageImage(
            page=page,
            data=FAKE_JPEG + str(page).encode(),
            media_type=media_types.JPEG,
            width=width,
            height=height,
        )


FAKE_PAGE = b"% fake page"
"""How a fake PDF marks each of its pages (`fake_pdf`, `FakePageComposer`)."""


def fake_pdf(pages: int, label: str = "") -> bytes:
    """A fake PDF of `pages` pages that `FakePageComposer` counts; `label` makes it unique."""
    lines = [b"%PDF-1.7", f"% {label}".encode(), *([FAKE_PAGE] * pages), b"%%EOF"]
    return b"\n".join(lines) + b"\n"


class FakePageComposer(PageComposer):
    """Counts the pages a fake PDF marks (`FAKE_PAGE`; any other file it can read has one), and
    writes a fake PDF with a page line for every page picked: the source's hash, the page and the
    turn. A random line makes every file new."""

    def __init__(self) -> None:
        self.calls: list[list[list[PagePick]]] = []
        """The pages of the parts of every call."""

    async def count_pages(self, source: PageSource) -> int:
        return _fake_pages(await asyncio.to_thread(source.path.read_bytes))

    async def compose(
        self, sources: Sequence[PageSource], parts: Mapping[Path, Sequence[PagePick]]
    ) -> None:
        self.calls.append([list(pages) for pages in parts.values()])
        for target, pages in parts.items():
            lines = [b"%PDF-1.7", f"% lekto fake composition {uuid.uuid4().hex}".encode()]
            for pick in pages:
                if not 0 <= pick.source < len(sources):
                    raise ValueError(f"there is no source {pick.source}")
                data = await asyncio.to_thread(sources[pick.source].path.read_bytes)
                if pick.page > _fake_pages(data):
                    raise ValueError(f"source {pick.source} has no page {pick.page}")
                name = hashlib.sha256(data).hexdigest()[:12]
                lines.append(FAKE_PAGE + f" {name} {pick.page} {pick.rotate}".encode())
            lines.append(b"%%EOF")
            await asyncio.to_thread(target.write_bytes, b"\n".join(lines) + b"\n")


def _fake_pages(data: bytes) -> int:
    _check(data)
    return max(1, sum(line.startswith(FAKE_PAGE) for line in data.splitlines()))


class FakeTextLocator(TextLocator):
    """Looks for texts in `pages` (one string per page, lines split by line breaks) on their
    letters and digits, case ignored; a box per line, as wide as the matched characters and
    as high as a line. The PDF is only checked to be one."""

    def __init__(self, pages: Sequence[str] = ("Fake text",)) -> None:
        self.pages = list(pages)
        self.calls: list[list[str]] = []

    async def locate(self, pdf: Path, texts: Sequence[str]) -> list[tuple[Location, ...]]:
        if not texts:
            return []
        self.calls.append(list(texts))
        _check(await asyncio.to_thread(pdf.read_bytes))
        return [self._places(text) for text in texts]

    def _places(self, text: str) -> tuple[Location, ...]:
        needle = "".join(char.casefold() for char in text if char.isalnum())
        if not needle:
            return ()
        places = []
        for number, page in enumerate(self.pages, start=1):
            lines = page.splitlines() or [""]
            spots = [
                (row, column, char.casefold())
                for row, line in enumerate(lines)
                for column, char in enumerate(line)
                if char.isalnum()
            ]
            haystack = "".join(char for _, _, char in spots)
            start = haystack.find(needle)
            if start >= 0:
                matched = spots[start : start + len(needle)]
                boxes = []
                for row in sorted({row for row, _, _ in matched}):
                    columns = [column for spot_row, column, _ in matched if spot_row == row]
                    width = max(len(lines[row]), 1)
                    boxes.append(
                        Box.clamped(
                            min(columns) / width,
                            row / len(lines),
                            (max(columns) + 1) / width,
                            (row + 1) / len(lines),
                        )
                    )
                places.append(Location(number, tuple(boxes)))
        return tuple(places)


def _check(data: bytes) -> None:
    kind = media_types.detect(data[: media_types.SNIFF_SIZE])
    if kind is None or (kind == media_types.PDF and not data.rstrip().endswith(b"%%EOF")):
        raise UnprocessableDocumentError(because(ReasonCode.FILE_DAMAGED))
