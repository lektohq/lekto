"""OCR with OCRmyPDF (Tesseract, Ghostscript), run as a child process per document.

`--skip-text` leaves pages that already have text alone; `--output-type pdfa` makes the archive
PDF/A. The output is written next to the target and renamed when complete. A PDF with invisible
text carries the layer of another OCR (a scanner's, an older archive's) that may be poor and
says nothing of how well it read: it gets `--redo-ocr` instead, which replaces that layer and
keeps visible text. OCRmyPDF does not deskew then (`--deskew` is not allowed with it). A PDF
whose text cannot be read (a font without a character map: its codes come out as control
characters) gets `--force-ocr`: `--skip-text` would take such a page as read and `--redo-ocr`
keeps visible text, so every page is recognised from its image and the archive holds the pages
as images (`UNREADABLE_NOTE`).

Three things make OCRmyPDF refuse or downgrade a file, and each gets a further run:

- A digitally signed PDF (exit code 2, "digital signature"): the second run passes
  `--invalidate-digital-signatures`. The original is never changed; only the archive lacks the
  signature, and `OcrResult.notes` say so.
- A colour space PDF/A cannot hold (exit code 1, `ColorConversionNeededError`, or exit code 10
  with a colour space as the issue): the next run has Ghostscript convert the colours to RGB
  (`COLOUR_OPTIONS`), which makes such files PDF/A; `notes` say so (`COLOUR_NOTE`). Only if
  that fails too does the archive become a plain PDF, as below (Tobi, 22.10.2026).
- A file whose PDF/A conversion fails outright (exit code 1): the next run writes a plain PDF
  (`--output-type pdf`); `pdfa` is False and `notes` name the reason. Exit code 10 means
  OCRmyPDF itself fell back to a plain PDF (Ghostscript refused a construct of the file); the
  reason is read from its output.

Images are prepared before OCRmyPDF sees them (`prepare_image`):

- The page size follows from the resolution. Photos often state none, or 72 dpi, which gives
  pages of several feet; tiny or huge pages are hard to read and the layout analysis of the
  parser takes their text for a picture. An image whose stated resolution gives a page outside
  `imaging.PLAUSIBLE_PAGE` is scaled to the long edge of A4 (`imaging.image_dpi`). The
  resolution is always passed on, since OCRmyPDF refuses images that state 96 dpi or less.
- OCRmyPDF refuses transparency and some colour modes: transparent images are put on white,
  CMYK and high bit depths are converted. All pages of a multi-page TIFF are kept, written one
  at a time.

OCRmyPDF's exit codes tell permanent problems (damaged or encrypted input) from others.

With `vision`, the vision language model reads pages instead of Tesseract, with the plugin
(`PLUGIN`) as OCR engine: the pages OCR would read (`VisionPages.RECOGNISED`, the same options
as above: with `--skip-text` OCRmyPDF hands it only the pages without text of their own), or
every page (`VisionPages.EVERY`, a person asked for it): `--force-ocr --deskew`, so that every
page is read from its image, text of its own or not, and the archive holds the pages as images
under the model's text. The plugin runs in OCRmyPDF's process; its configuration goes there in
the environment, and it leaves a record of each page in a folder of our own: its lines with
their boxes, and what was sent. A further run on the document (above) takes the pages from
those records, so the model is asked once per page. Such a run has a time limit of its own
(`vision_timeout`). A page the model cannot read fails the run (exit code 15) with the reason
the plugin leaves in that folder.

How well a page was read comes from Tesseract's hOCR, which OCRmyPDF keeps in its work folder
with `--keep-temporary-files` (`hocr.read_hocr`): the words with their confidence, box and line
size, and the counts of all, content and unsure words; of a page the model read, from its
record. The work folder is one of our own (`TMPDIR`), removed afterwards.
"""

import asyncio
import importlib.metadata
import io
import logging
import re
import shutil
import sys
import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from time import monotonic

from PIL import Image, ImageSequence, TiffImagePlugin

from lekto.adapters.outbound.http_client import endpoint_of
from lekto.adapters.outbound.imaging import (
    DOCUMENT_FORMATS,
    check_pixels,
    flatten_on_white,
    image_dpi,
    image_unreadable,
    in_plain_mode,
)
from lekto.adapters.outbound.ocrmypdf.hocr import read_hocr
from lekto.adapters.outbound.ocrmypdf.vision import (
    PROMPT,
    PageRecord,
    VisionSettings,
    environment,
    read_error,
    read_records,
)
from lekto.adapters.outbound.pdfium import PDF_TIMEOUT, count_pages, text_layer
from lekto.adapters.outbound.system import Completed, run_process
from lekto.core.domain import media_types
from lekto.core.domain.errors import LanguageModelError, UnprocessableDocumentError
from lekto.core.domain.reading import PageReading, PageWords
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.ports.ocr import Ocr, OcrResult, VisionModel, VisionPages, VisionReading

log = logging.getLogger(__name__)

# ocrmypdf.ExitCode
_BAD_ARGS = 1  # also raised for files that need other options, e.g. a colour conversion
_INPUT_FILE = 2
_ALREADY_DONE_OCR = 6
_ENCRYPTED_PDF = 8
_PDFA_CONVERSION_FAILED = 10
_UNPROCESSABLE = {
    _INPUT_FILE: ReasonCode.FILE_DAMAGED,
    _ALREADY_DONE_OCR: ReasonCode.FILE_NOT_PROCESSABLE,
    _ENCRYPTED_PDF: ReasonCode.PDF_ENCRYPTED,
}
_SIGNATURE_HINT = "digital signature"
UNREADABLE_NOTE = because(ReasonCode.TEXT_UNREADABLE)
SIGNATURE_NOTE = because(ReasonCode.SIGNATURE_DROPPED)
COLOUR_NOTE = because(ReasonCode.COLOURS_CONVERTED)
# Ghostscript converts what PDF/A cannot hold; OCRmyPDF's own PDF/A writer converts nothing.
COLOUR_OPTIONS = ("--pdfa-backend", "ghostscript", "--color-conversion-strategy", "RGB")
_COLOUR_ERROR = "ColorConversionNeededError"
_COLOUR_ISSUE = re.compile(r"colou?r ?space", re.I)
# Known reasons a first run fails with exit code 1, in words for the processing log.
_KNOWN_ERRORS = {
    "ColorConversionNeededError": "the colour space of the file cannot be represented in PDF/A",
}
_ERROR_LINE = re.compile(r"^(\w+Error): ?(.*)$")
_GHOSTSCRIPT_LINE = re.compile(r"^GPL Ghostscript [\d.]+: (.*)$")
# What `--keep-temporary-files` prints where it kept them, in the middle of the output (before
# an error), with a line about containers when it runs in one.
_KEPT = re.compile(
    r"^Temporary working files retained at:\n[^\n]*\n(?:OCRmyPDF is running in a [^\n]*\n)?",
    re.M,
)
_PDFA_ISSUE = re.compile(r"conversion to PDF/A did not succeed \(issue: (.+?)\)")
_VISION_ERROR = re.compile(r"^\S*VisionError: (.+)$", re.M)
PLUGIN = "lekto.adapters.outbound.ocrmypdf.plugin"
"""The plugin OCRmyPDF loads to read pages with the vision language model."""
_NOTE_MAX = 300
# Characters of OCRmyPDF's output kept: with `-v1` a document of a few pages writes tens of
# thousands, and Ghostscript names why PDF/A failed far before the end (a font with CID 0 some
# 6,600 characters before it); the reasons and the colour check read it.
OUTPUT_KEPT = 256_000


class OcrmypdfEngine(Ocr):
    def __init__(
        self,
        *,
        languages: Sequence[str],
        timeout: timedelta,
        jobs: int = 1,
        vision: VisionSettings | None = None,
        vision_timeout: timedelta,
        memory: int | None = None,
        pdf_timeout: timedelta = PDF_TIMEOUT,
    ) -> None:
        """`languages`: Tesseract language codes, e.g. `deu`, `eng`. `jobs`: CPU cores for
        the pages of one document. `vision`: the model that reads pages when asked to, all
        pages of a document within `vision_timeout` (a setting, like `timeout`). `memory`: the
        address space OCRmyPDF and each program it starts may take (`run_process`), and the
        child that reads a PDF's text layer before (`pdfium.text_layer`) within
        `pdf_timeout`."""
        if not languages:
            raise ValueError("at least one OCR language is needed")
        self._languages = "+".join(languages)
        self._memory = memory
        self._pdf_timeout = pdf_timeout
        self._timeout = timeout
        self._jobs = jobs
        self._vision = vision
        self._vision_timeout = vision_timeout
        self._engine: str | None = None

    @property
    def vision(self) -> VisionModel | None:
        if self._vision is None:
            return None
        return VisionModel(model=self._vision.model, endpoint=endpoint_of(self._vision.base_url))

    async def make_archive(
        self,
        source: Path,
        target: Path,
        *,
        media_type: str,
        vision: VisionPages = VisionPages.NONE,
    ) -> OcrResult:
        model = vision is not VisionPages.NONE
        if model and self._vision is None:
            raise ValueError("no vision language model is configured")
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp.pdf")
        prepared = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp.tiff")
        work = target.with_name(f".{target.name}.{uuid.uuid4().hex}.work")
        records = target.with_name(f".{target.name}.{uuid.uuid4().hex}.vision")
        try:
            extra: list[str] = []
            env: dict[str, str] = {}
            timeout = self._timeout
            unreadable = hidden = False
            if media_type != media_types.PDF:
                source, dpi = await asyncio.to_thread(prepare_image, source, prepared)
                extra = ["--image-dpi", str(dpi)]
            elif vision is not VisionPages.EVERY:
                layer = await text_layer(source, timeout=self._pdf_timeout, memory=self._memory)
                unreadable, hidden = layer.unreadable, layer.hidden
            if vision is VisionPages.EVERY or unreadable:
                mode = ["--force-ocr", "--deskew"]
            elif hidden:
                mode = ["--redo-ocr"]
            else:
                # With the model too: OCRmyPDF hands it the pages without text alone.
                mode = ["--skip-text", "--deskew"]
            if model:
                assert self._vision is not None
                await asyncio.to_thread(records.mkdir)
                mode = [*mode, "--plugin", PLUGIN]
                env = await asyncio.to_thread(environment, self._vision, records)
                timeout = self._vision_timeout
            pdfa, rgb, notes = await self._convert(
                source,
                temporary,
                [*mode, *extra],
                work,
                env=env,
                timeout=timeout,
                records=records if model else None,
            )
            if unreadable:
                notes = [UNREADABLE_NOTE, *notes]
            pages = await asyncio.to_thread(count_pages, temporary)
            read: list[PageRecord] = []
            if model:
                read = await asyncio.to_thread(read_records, records)
                words = tuple(PageWords(record.page, record.words) for record in read)
                readings = tuple(PageReading.of(page.page, page.words) for page in words)
            else:
                readings, words = await asyncio.to_thread(read_hocr, work)
            # Before the archive takes its place: on error, `target` is not created (AD-K05).
            engine = await self._engine_name(vision=model)
            await asyncio.to_thread(temporary.replace, target)
        finally:
            for path in (temporary, prepared):
                await asyncio.to_thread(path.unlink, missing_ok=True)
            for folder in (work, records):
                await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        if not pdfa:
            log.warning("archive is not PDF/A", extra={"source": str(source), "notes": notes})
        reading = None
        if read:
            assert self._vision is not None
            reading = VisionReading(
                model=self._vision.model,
                endpoint=endpoint_of(self._vision.base_url),
                prompt=PROMPT,
                calls=tuple(call for record in read for call in record.calls),
            )
        return OcrResult(
            pages=pages,
            engine=engine,
            pdfa=pdfa,
            notes=tuple(notes),
            readings=readings,
            words=words,
            read_again=unreadable or hidden,
            vision=reading,
            rgb=rgb,
        )

    async def _convert(
        self,
        source: Path,
        output: Path,
        extra: Sequence[str],
        work: Path,
        *,
        env: dict[str, str],
        timeout: timedelta,
        records: Path | None,
    ) -> tuple[bool, bool, list[Reason]]:
        """Run OCRmyPDF, with a second run where it helps (see the module). Returns whether the
        output is PDF/A, whether its colours were converted to RGB for it, and the notes for the
        processing log; `work` keeps the files of the last run, `records` those of the vision
        plugin."""
        notes: list[Reason] = []
        invalidate = False
        # `timeout` holds for all runs together, as the job's lease and the setting reckon
        # with it: each run gets what the runs before it left (AD-05).
        spent = timedelta(0)

        async def run(*, pdfa: bool, invalidate: bool, colours: bool = False) -> Completed:
            nonlocal spent
            left = timeout - spent
            if left <= timedelta(0):
                raise TimeoutError(f"OCR took longer than {timeout} in all its runs")
            started = monotonic()
            try:
                return await self._run(
                    source,
                    output,
                    [*extra, *COLOUR_OPTIONS] if colours else extra,
                    work,
                    pdfa=pdfa,
                    invalidate=invalidate,
                    env=env,
                    timeout=left,
                )
            finally:
                spent += timedelta(seconds=monotonic() - started)

        completed = await run(pdfa=True, invalidate=False)
        if completed.returncode == _INPUT_FILE and _SIGNATURE_HINT in completed.stderr:
            invalidate = True
            notes.append(SIGNATURE_NOTE)
            completed = await run(pdfa=True, invalidate=True)
        pdfa = True
        if (reason := _colour_problem(completed)) is not None:
            converted = await run(pdfa=True, invalidate=invalidate, colours=True)
            if converted.returncode == 0:
                notes.append(COLOUR_NOTE)
                return True, True, notes
            # Converting did not help either: a plain PDF, for the first run's reason.
            notes.append(_not_pdfa(reason))
            pdfa = False
            completed = await run(pdfa=False, invalidate=invalidate)
        elif completed.returncode == _BAD_ARGS:
            notes.append(_not_pdfa(_error_reason(completed.stderr)))
            pdfa = False
            completed = await run(pdfa=False, invalidate=invalidate)
        code = completed.returncode
        if code in _UNPROCESSABLE:
            problem = because(_UNPROCESSABLE[code]).to_json()
            raise UnprocessableDocumentError(
                because(ReasonCode.OCR_FAILED, problem=problem, detail=_last_line(completed.stderr))
            )
        if code not in (0, _PDFA_CONVERSION_FAILED):
            # A page the model could not read: the plugin leaves the reason in `records`; its
            # exception in the output only counts without it, as the output's end may hold
            # other things.
            failure = None if records is None else await asyncio.to_thread(read_error, records)
            if failure is None and (found := _VISION_ERROR.findall(completed.stderr)):
                failure = found[-1].strip()
            if failure is not None:
                raise LanguageModelError(failure)
            raise RuntimeError(
                f"ocrmypdf failed with exit code {code}: {_last_line(completed.stderr)}"
            )
        if code == _PDFA_CONVERSION_FAILED:
            pdfa = False
            notes.append(_not_pdfa(pdfa_reasons(completed.stderr)))
        return pdfa, False, notes

    async def _run(
        self,
        source: Path,
        output: Path,
        extra: Sequence[str],
        work: Path,
        *,
        pdfa: bool,
        invalidate: bool,
        env: dict[str, str],
        timeout: timedelta,
    ) -> Completed:
        """One run of OCRmyPDF, its work folder kept in an empty `work` (for the hOCR); `env`
        adds to the environment."""
        await asyncio.to_thread(_empty_folder, work)
        args = [
            sys.executable,
            "-m",
            "ocrmypdf",
            "-v1",  # Ghostscript's messages name the reason when PDF/A fails
            "--keep-temporary-files",  # the hOCR tells how well each page was read
            "--output-type",
            "pdfa" if pdfa else "pdf",
            "--rotate-pages",
            "--language",
            self._languages,
            "--jobs",
            str(self._jobs),
            *extra,
        ]
        if invalidate:
            args.append("--invalidate-digital-signatures")
        completed = await run_process(
            [*args, str(source), str(output)],
            timeout=timeout,
            env={**env, "TMPDIR": str(work)},
            tail=OUTPUT_KEPT,
            memory=self._memory,
        )
        # Where it kept the files is no reason for anything.
        return replace(completed, stderr=_KEPT.sub("", completed.stderr))

    async def _engine_name(self, *, vision: bool = False) -> str:
        if self._engine is None:
            tesseract = await run_process(["tesseract", "--version"], timeout=timedelta(seconds=30))
            first = (tesseract.stdout or tesseract.stderr).strip().splitlines()
            self._engine = (
                f"ocrmypdf {importlib.metadata.version('ocrmypdf')}, "
                f"{first[0] if first else 'tesseract (unknown version)'}"
            )
        if vision:
            assert self._vision is not None
            return f"{self._engine}, vision language model {self._vision.model} ({PROMPT})"
        return self._engine


def _empty_folder(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir()


def prepare_image(source: Path, prepared: Path) -> tuple[Path, int]:
    """The image to give OCRmyPDF and its resolution. `source` itself if it can be used as it
    is, otherwise a TIFF written to `prepared`. UnprocessableDocumentError if the image cannot
    be read.

    The pages of a multi-page TIFF are written one at a time: a G4 fax of a few megabytes holds
    pages that Pillow keeps at a byte per pixel, about 8 MB each at A4 and 300 dpi, so holding
    all of them at once took gigabytes."""
    try:
        with Image.open(source, formats=DOCUMENT_FORMATS) as image:
            check_pixels(image)
            dpi = image_dpi(image.size, image.info.get("dpi"))
            if getattr(image, "n_frames", 1) == 1:
                ready = _ocr_ready(image)
                if ready is image:
                    return source, dpi
                ready.save(prepared, "TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
                return prepared, dpi
            with _PageWriter(str(prepared), new=True) as tiff:
                for frame in ImageSequence.Iterator(image):
                    check_pixels(frame)
                    _ocr_ready(frame).save(tiff, "TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
                    tiff.newFrame()
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise image_unreadable(error) from None
    return prepared, dpi


class _PageWriter(TiffImagePlugin.AppendingTiffWriter):
    """Pillow's own way of writing a TIFF page by page (`_save_all`), not in its documentation.
    Given a path, it finishes and closes the file when the `with` block ends. Its `close` leaves
    the writer itself open, so the garbage collector would call it again on the closed file."""

    def close(self) -> None:
        if not self.closed:
            super().close()
            io.BytesIO.close(self)


def pdfa_reasons(stderr: str) -> str:
    """Why OCRmyPDF (exit code 10) wrote a plain PDF, from its verbose output: Ghostscript's
    messages about PDF/A, else the issue OCRmyPDF names, else a generic word."""
    reasons: list[str] = []
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    for number, line in enumerate(lines):
        match = _GHOSTSCRIPT_LINE.match(line)
        if match is None:
            continue
        message = match.group(1)
        # Ghostscript wraps a message over two lines.
        if number + 1 < len(lines) and not _GHOSTSCRIPT_LINE.match(lines[number + 1]):
            follower = lines[number + 1]
            if "PDF/A" in follower and not follower.startswith("Page "):
                message = f"{message} {follower}"
        if "PDF/A" in message and message not in reasons:
            reasons.append(message)
    if not reasons:
        issue = _PDFA_ISSUE.search(stderr)
        reasons.append(issue.group(1) if issue else "Ghostscript could not convert the file")
    return "; ".join(reasons)


def _colour_problem(completed: Completed) -> str | None:
    """Why the run could not make PDF/A if a colour space is the reason (OCRmyPDF refused the
    file, exit code 1, or fell back to a plain PDF, exit code 10); None for anything else."""
    if completed.returncode == _BAD_ARGS and _COLOUR_ERROR in completed.stderr:
        return _error_reason(completed.stderr)
    if completed.returncode == _PDFA_CONVERSION_FAILED:
        reasons = pdfa_reasons(completed.stderr)
        if _COLOUR_ISSUE.search(reasons):
            return reasons
    return None


def _error_reason(stderr: str) -> str:
    """The error OCRmyPDF reported, in words where known, else its first line."""
    for line in stderr.strip().splitlines():
        match = _ERROR_LINE.match(line.strip())
        if match is not None:
            name, rest = match.groups()
            return _KNOWN_ERRORS.get(name, f"{name}: {rest}".strip(": "))
    return _last_line(stderr)


def _not_pdfa(reason: str) -> Reason:
    """Why the archive is not PDF/A, as the tools say it; shortened to `_NOTE_MAX`."""
    detail = reason if len(reason) <= _NOTE_MAX else reason[: _NOTE_MAX - 1] + "…"
    return because(ReasonCode.NOT_PDFA, detail=detail)


def _ocr_ready(image: Image.Image) -> Image.Image:
    """`image` itself if OCRmyPDF takes it, otherwise a converted copy."""
    return in_plain_mode(flatten_on_white(image), palette=True)


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no details"
