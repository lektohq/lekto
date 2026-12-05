"""The technical pipeline nodes after receive: OCR, page images and parsing.

Each node downloads its input into a temporary directory, runs the port (which does the heavy
work outside the event loop) and uploads the derivatives. Derivatives are keyed by document, so
reprocessing replaces them.
"""

import asyncio
import json
import logging
import re
import shutil
import tempfile
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from lekto.core.domain import media_types
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import LanguageModelError, UnprocessableDocumentError
from lekto.core.domain.exchanges import tokens_of
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reading import OcrOutput, PageReading, VisionRead, reading_to_json
from lekto.core.domain.reasons import Reason, ReasonCode, because, text_of
from lekto.core.domain.vision_check import checked
from lekto.core.ports.mail_renderer import MailRenderer
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.ocr import Ocr, OcrResult, VisionPages, VisionReading
from lekto.core.ports.pages import PAGE_MEDIA_TYPE, PREVIEW_FILE, PageRenderer
from lekto.core.ports.parser import DocumentParser
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.exchanges import keep_calls
from lekto.core.services.objects import (
    archive_key,
    codes_key,
    original_key,
    page_key,
    preview_key,
    reading_key,
    structure_key,
    text_key,
)

log = logging.getLogger(__name__)

# Markdown without any letter or digit has no text; comments are placeholders (`<!-- image -->`).
_WORD = re.compile(r"\w")


class OcrNode:
    """Archive PDF with text layer. A damaged or encrypted file fails at once
    (UnprocessableDocumentError, see PipelineService); an archive that is not PDF/A is
    uncertain, with the engine's reason. An archive that is PDF/A but differs from what was
    asked (a signature not carried over) is OK with the engine's note as reason. How well each
    recognised page was read goes into the log (`readings`), and whether another OCR's text
    layer was replaced (`read_again`); the judge and the fields node read the readings there.
    The words read, with their confidence and box, are kept beside the archive (`reading_key`,
    gone when no page was recognised), for the same nodes.

    Tesseract reads first. The vision language model then reads in its place (`_why`, Tobi,
    04.12.2026, `.knowledge/decisions/2026-12-04-vlm-read-and-page-images.md`):

    - every page, text of its own or not, in a run a person asked for it
      (`Processing.vision`); without a model configured the node fails, and so it does when
      the model cannot read (the run may be repeated). It needs none of Tesseract's reading,
      so it reads where Tesseract's run failed too;
    - the pages Tesseract read, as `read` (`LEKTO_VLM_READ`) says, in a run that may
      (`Processing.vision_by_setting`): `primary` whenever Tesseract read a page, `fallback`
      where it recognised no text in the whole document (`_no_text`) or read a page poorly
      (`poor_reading`, `LEKTO_POOR_READING_THRESHOLD`). A digital PDF, whose pages all have
      text of their own, is not read. Should the run with the model fail, whatever fails in
      it, Tesseract's reading stays and the log says why: the run goes on.

    Where the model read, the numbers Tesseract read confidently otherwise count as unsure,
    and so does an IBAN whose check sum fails, whatever Tesseract read (`vision_check`); the
    numbers Tesseract read that the model left out are counted, which changes nothing but the
    log. The log names the model, its prompt and its tokens (`vision`), why it read, and how
    Tesseract had read those pages (`tesseract`); what was sent is kept beside the document
    (`exchanges_key`).

    A mail is set, not read: `mail` makes its archive from the mail's own text (no OCR, no
    vision), and its words are none."""

    def __init__(
        self,
        store: ObjectStore,
        ocr: Ocr,
        mail: MailRenderer | None = None,
        *,
        read: VisionRead = VisionRead.REQUEST,
        poor_reading: float | None = None,
    ) -> None:
        if read is VisionRead.FALLBACK and poor_reading is None:
            raise ValueError("the model as a fallback needs the poor reading threshold")
        self._store = store
        self._ocr = ocr
        self._mail = mail
        self._read = read
        self._poor_reading = poor_reading

    async def run(self, document: Document) -> NodeResult:
        if document.media_type == media_types.EML:
            return await self._set_mail(document)
        asked = document.processing.vision
        input: JsonObject = {"original": original_key(document.sha256)}
        if asked:
            input["vision"] = True
            if self._ocr.vision is None:
                return NodeResult(
                    outcome=Outcome.FAILED,
                    reasons=(because(ReasonCode.VISION_NOT_CONFIGURED),),
                    model_version=None,
                    input=input,
                    output={},
                )
        async with work_directory() as work:
            original, archive = work / ORIGINAL_FILE, work / ARCHIVE_FILE
            await self._store.download(original_key(document.sha256), original)
            first = await self._tesseract(document, original, archive)
            why = self._why(document, first)
            result, chosen, failed = first, archive, None
            if why is not None:
                read = work / VISION_ARCHIVE_FILE
                try:
                    result = await self._ocr.make_archive(
                        original,
                        read,
                        media_type=document.media_type,
                        vision=VisionPages.EVERY if asked else VisionPages.RECOGNISED,
                    )
                    chosen = read
                except Exception as error:
                    if asked:
                        raise
                    # Nobody asked for the model here, and Tesseract's archive is made.
                    failed = because(ReasonCode.VISION_FAILED, detail=_failure(error))
                    log.warning(
                        "the run with the vision language model failed; Tesseract's reading stays",
                        extra={"document_id": str(document.id)},
                        exc_info=not isinstance(error, LanguageModelError | TimeoutError),
                    )
            assert result is not None  # Tesseract's reading, or the model's a person asked for
            await self._store.upload(archive_key(document.id), chosen, content_type=media_types.PDF)
        return await self._finish(document, input, first, result, why, failed)

    async def _tesseract(
        self, document: Document, original: Path, archive: Path
    ) -> OcrResult | None:
        """Tesseract's reading, which comes first. None where its run failed and a person asked
        for the model: the model reads every page then and needs none of it, so the run goes
        on, as it did before the model read by itself. A file that cannot be read fails either
        way."""
        try:
            return await self._ocr.make_archive(original, archive, media_type=document.media_type)
        except UnprocessableDocumentError:
            raise
        except Exception:
            if not document.processing.vision:
                raise
            log.warning(
                "Tesseract's run failed; the vision language model reads without it",
                extra={"document_id": str(document.id)},
                exc_info=True,
            )
            return None

    def _why(self, document: Document, first: OcrResult | None) -> ReasonCode | None:
        """Why the model reads after Tesseract (`first`); None if it does not."""
        processing = document.processing
        if processing.vision:
            return ReasonCode.VISION_READ
        may = self._read.unasked(
            model=self._ocr.vision is not None, run=processing.vision_by_setting
        )
        if first is None or not may:
            return None
        if not first.readings:
            return None  # every page has text of its own
        if self._read is VisionRead.PRIMARY:
            return ReasonCode.VISION_READ_PRIMARY
        if _no_text(first):
            return ReasonCode.VISION_READ_NO_TEXT
        if _poor_pages(first, self._poor_reading):
            return ReasonCode.VISION_READ_POOR
        return None

    async def _finish(
        self,
        document: Document,
        input: JsonObject,
        first: OcrResult | None,
        result: OcrResult,
        why: ReasonCode | None,
        failed: Reason | None,
    ) -> NodeResult:
        """Keep the words of the archive and make the node's result. `first`: Tesseract's
        reading before the model's, if its run made one (`_tesseract`)."""
        kept = await asyncio.to_thread(_kept, result, first)
        readings, disputed = kept.readings, kept.disputed
        # The codes were read from the archive before: the facts read the new one again.
        await self._store.delete(codes_key(document.id))
        # The words belong to the new archive. Should writing them fail, the run fails and
        # its log entry is not written: the latest one that made a text stays the one before,
        # whose words were not replaced, so entry and words still go together.
        if kept.words is not None:
            await self._store.put(
                reading_key(document.id), kept.words, content_type=media_types.JSON
            )
        else:
            await self._store.delete(reading_key(document.id))
        output = OcrOutput(
            archive=archive_key(document.id),
            pages=result.pages,
            pdfa=result.pdfa,
            note=text_of(result.notes),
            readings=readings,
            read_again=result.read_again,
            rgb=result.rgb,
        )
        notes = result.notes
        if not result.pdfa:
            notes = (because(ReasonCode.ARCHIVE_NOT_PDFA), *notes)
        if failed is not None:
            notes = (failed, *notes)
        if result.vision is not None:
            assert why is not None
            read = {page.page for page in readings}
            before = () if first is None else first.readings
            output = replace(
                output,
                vision=_vision_output(result.vision, why, disputed, sum(kept.omitted.values())),
                tokens=tuple(tokens_of(call.usage for call in result.vision.calls)),
                tesseract=tuple(page for page in before if page.page in read),
            )
            reasons = [read_by(result.vision, why, first, readings, self._poor_reading)]
            if disputed:
                reasons.append(because(ReasonCode.VISION_DISPUTED, numbers=disputed))
            if kept.omitted:
                reasons.append(
                    because(
                        ReasonCode.VISION_OMITTED,
                        numbers=sum(kept.omitted.values()),
                        pages=_pages(kept.omitted),
                    )
                )
            notes = (*reasons, *notes)
            await keep_calls(self._store, document, Node.OCR, list(result.vision.calls))
        return NodeResult(
            outcome=Outcome.OK if result.pdfa else Outcome.UNCERTAIN,
            reasons=notes,
            model_version=result.engine,
            input=input,
            output=output.to_json(),
        )

    async def _set_mail(self, document: Document) -> NodeResult:
        async with work_directory() as work:
            original, archive = work / ORIGINAL_FILE, work / ARCHIVE_FILE
            await self._store.download(original_key(document.sha256), original)
            rendered = await _mail_renderer(self._mail).render(original, archive)
            await self._store.upload(
                archive_key(document.id), archive, content_type=media_types.PDF
            )
        await self._store.delete(codes_key(document.id))
        await self._store.delete(reading_key(document.id))
        output = OcrOutput(
            archive=archive_key(document.id), pages=rendered.pages, pdfa=rendered.pdfa
        )
        return NodeResult(
            outcome=Outcome.OK if rendered.pdfa else Outcome.UNCERTAIN,
            reasons=() if rendered.pdfa else (because(ReasonCode.ARCHIVE_NOT_PDFA),),
            model_version=rendered.renderer,
            input={"original": original_key(document.sha256)},
            output=output.to_json(),
        )


@dataclass(frozen=True)
class _Kept:
    """What is kept of an archive's words: how well each recognised page was read, how many
    of the model's words the check disputed, how many numbers Tesseract read the model left
    out on which page (`omitted`), and the words as their file (`reading_key`), None without
    a word."""

    readings: tuple[PageReading, ...]
    disputed: int
    omitted: Mapping[int, int]
    words: bytes | None


def _kept(result: OcrResult, first: OcrResult | None) -> _Kept:
    """The words of `result` as they are kept, the model's checked against Tesseract's
    (`first`, `vision_check`) and each page counted again. Every word of every page is
    compared, counted and written here: it runs outside the event loop."""
    words, readings, disputed = result.words, result.readings, 0
    omitted: dict[int, int] = {}
    if result.vision is not None:
        pages = checked(result.words, () if first is None else first.words)
        words = tuple(page.words for page in pages)
        disputed = sum(page.disputed for page in pages)
        omitted = {page.words.page: page.omitted for page in pages if page.omitted}
        readings = tuple(PageReading.of(page.page, page.words) for page in words)
    data = json.dumps(reading_to_json(words), ensure_ascii=False).encode("utf-8") if words else None
    return _Kept(readings, disputed, omitted, data)


def _mail_renderer(renderer: MailRenderer | None) -> MailRenderer:
    """The renderer of mails; a set-up without one cannot take them."""
    if renderer is None:
        raise UnprocessableDocumentError(because(ReasonCode.FILE_NOT_PDF_OR_IMAGE))
    return renderer


def read_by(
    vision: VisionReading,
    why: ReasonCode,
    first: OcrResult | None,
    readings: Sequence[PageReading],
    poor_reading: float | None,
) -> Reason:
    """Which model read the pages, and why (`why`, `OcrNode._why`): `first` and `poor_reading`
    tell the pages Tesseract read poorly, `readings` those the model read."""
    model = {"model": vision.model, "endpoint": vision.endpoint}
    if why is ReasonCode.VISION_READ:
        return because(why, **model)
    pages = _pages(page.page for page in readings)
    if why is ReasonCode.VISION_READ_POOR:
        assert first is not None
        return because(why, **model, pages=pages, poor=_pages(_poor_pages(first, poor_reading)))
    return because(why, **model, pages=pages)


def _failure(error: Exception) -> str:
    """What the log says of `error`: its text, or its kind where it has none."""
    if isinstance(error, TimeoutError):
        return str(error) or "timeout"
    return str(error) or type(error).__name__


def _vision_output(
    vision: VisionReading, why: ReasonCode, disputed: int, omitted: int
) -> JsonObject:
    return {
        "model": vision.model,
        "endpoint": vision.endpoint,
        "prompt": vision.prompt,
        "calls": len(vision.calls),
        "why": why.value,
        "disputed": disputed,
        "omitted": omitted,
    }


def _no_text(read: OcrResult) -> bool:
    """Whether Tesseract recognised every page and found no letter or digit on any (the parse
    node would fail the document for it, `NO_TEXT_REASON`); without its words, no word.

    Of the whole document, not of a page (Tobi, 04.12.2026): a single page without a word
    beside pages read well looks to Tesseract as a blank back side does, and a scan of both
    sides would send all its pages to the model for one. Such a page stays without text; a
    person may have the model read the document."""
    if len({page.page for page in read.readings}) < read.pages:
        return False  # a page has text of its own
    texts = [word.text for page in read.words for word in page.words]
    if not texts:
        return all(page.words == 0 for page in read.readings)
    return not any(_WORD.search(text) for text in texts)


def _poor_pages(read: OcrResult, threshold: float | None) -> list[int]:
    """The pages Tesseract read poorly."""
    if threshold is None:
        return []
    return [page.page for page in read.readings if page.poor(threshold)]


def _pages(pages: Iterable[int]) -> str:
    """Page numbers as a reason names them: `1, 3`."""
    return ", ".join(str(page) for page in sorted(pages))


class PagesNode:
    """Images of every page of the original, and the preview of the first: what the web UI
    shows (and later, what grounding and vision models look at). Runs beside OCR, so it reads
    the original, not the archive; a mail it sets as OCR does (`mail`) and shows those pages.
    A file that cannot be read fails at once."""

    def __init__(
        self, store: ObjectStore, renderer: PageRenderer, mail: MailRenderer | None = None
    ) -> None:
        self._store = store
        self._renderer = renderer
        self._mail = mail

    async def run(self, document: Document) -> PagesResult:
        async with work_directory() as work:
            original, pages = work / ORIGINAL_FILE, work / "pages"
            pages.mkdir()
            await self._store.download(original_key(document.sha256), original)
            source, media_type = original, document.media_type
            if media_type == media_types.EML:
                source, media_type = work / ARCHIVE_FILE, media_types.PDF
                await self._mail_pdf(document, original, source)
            rendered = await self._renderer.render_pages(
                source, media_type=media_type, target=pages
            )
            for number in range(1, rendered.pages + 1):
                await self._store.upload(
                    page_key(document.id, number),
                    pages / f"{number}.webp",
                    content_type=PAGE_MEDIA_TYPE,
                )
            await self._store.upload(
                preview_key(document.id), pages / PREVIEW_FILE, content_type=PAGE_MEDIA_TYPE
            )
        result = NodeResult(
            outcome=Outcome.OK,
            model_version=rendered.renderer,
            input={"original": original_key(document.sha256)},
            output={
                "pages": rendered.pages,
                "first_page": page_key(document.id, 1),
                "preview": preview_key(document.id),
            },
        )
        return PagesResult(result, rendered.pages)

    async def _mail_pdf(self, document: Document, original: Path, target: Path) -> None:
        """The mail set as a PDF: the archive where OCR set it already (the same mail sets the
        same PDF), else set here."""
        key = archive_key(document.id)
        if await self._store.exists(key):
            await self._store.download(key, target)
        else:
            await _mail_renderer(self._mail).render(original, target)


@dataclass(frozen=True)
class PagesResult:
    """The page images are there: the document's page count is stored with the result."""

    result: NodeResult
    pages: int

    async def apply(self, uow: UnitOfWork, document: Document, now: datetime) -> NodeResult:
        document.set_page_count(self.pages, now)
        return self.result


class ParseNode:
    """The text of the archive PDF as it is set, and its structure. A document without any text
    fails: there is nothing to classify, a person has to look at it."""

    def __init__(self, store: ObjectStore, parser: DocumentParser) -> None:
        self._store = store
        self._parser = parser

    async def run(self, document: Document) -> NodeResult:
        async with work_directory() as work:
            archive, read, structure = work / ARCHIVE_FILE, work / TEXT_FILE, work / STRUCTURE_FILE
            await self._store.download(archive_key(document.id), archive)
            result = await self._parser.parse(archive, text=read, structure=structure)
            text = await asyncio.to_thread(read.read_text, encoding="utf-8")
            await self._store.upload(text_key(document.id), read, content_type=media_types.TEXT)
            await self._store.upload(
                structure_key(document.id), structure, content_type=media_types.JSON
            )
        input: JsonObject = {"archive": archive_key(document.id)}
        output: JsonObject = {
            "text": text_key(document.id),
            "structure": structure_key(document.id),
            "pages": result.pages,
            "characters": len(text),
        }
        if not has_text(text):
            return NodeResult(
                outcome=Outcome.FAILED,
                reasons=(because(ReasonCode.NO_TEXT),),
                model_version=result.parser,
                input=input,
                output=output,
            )
        return NodeResult(
            outcome=Outcome.OK, model_version=result.parser, input=input, output=output
        )


def has_text(text: str) -> bool:
    return _WORD.search(text) is not None


# The files of a node's work directory.
ORIGINAL_FILE = "original"
ARCHIVE_FILE = "archive.pdf"
VISION_ARCHIVE_FILE = "vision.pdf"  # the archive the vision language model read, beside Tesseract's
TEXT_FILE = "content.txt"
STRUCTURE_FILE = "content.json"


@asynccontextmanager
async def work_directory() -> AsyncIterator[Path]:
    """A temporary directory, removed afterwards (also on error or cancellation)."""
    path = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="lekto-"))
    try:
        yield path
    finally:
        await asyncio.shield(asyncio.to_thread(shutil.rmtree, path, ignore_errors=True))
