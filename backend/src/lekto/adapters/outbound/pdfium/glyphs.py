"""Glyphs a PDF sets without usable letters (`chars.unsure`), read from the image of their word.

A gap is a run of unsure glyphs inside a word; the word is the run of character boxes around it
without a gap between them (`WORD_GAP`). The word is drawn at 300 dpi and read by Tesseract as
one word (`Tesseract.word`); on a page with `PAGE_READING` such words or more, Tesseract reads the
page once (`Tesseract.words`) and each word takes what lies on its box. An image of more than
`_MAX_PIXELS` is not drawn.

What Tesseract reads fills the gaps only if it fits the word: the letters before, between and
after the gaps stand in it as the PDF gives them (case aside; punctuation at the ends of the
word does not count), and each gap gets about as many letters as its width holds. A gap that
does not fit, or that Tesseract cannot read (an error, its time limit), stands as one
`REPLACEMENT`. A word without a sure letter or digit (an icon, a word in a font without any
character map) keeps what PDFium gives; whether a page is read from its image instead is the
OCR's rule (`library.has_unreadable_text`).

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import io
import logging
import os
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol

import pypdfium2
from PIL import Image

from lekto.adapters.outbound.pdfium.chars import REPLACEMENT, WORD_GAP, Char, Geometry
from lekto.adapters.outbound.pdfium.fixed_pitch import page_lines

log = logging.getLogger(__name__)

DPI = 300
PAGE_READING = 30
"""From this many words with a gap on a page, Tesseract reads the page once."""
TIMEOUT = 60.0  # seconds Tesseract may take for a word or a page
_SCALE = DPI / 72
_MAX_PIXELS = 40_000_000  # an image larger is not drawn (A4 at 300 dpi: 8.7 million)
_MARGIN = 0.3  # of the word's height, around it in its image
_FEWEST = 0.5  # letters a gap may hold at least, per letter its width holds
_MOST = 2.0  # and at most, plus one

type Pixels = tuple[int, int, int, int]  # left, top, right, bottom in the image


class Reader(Protocol):
    """Reads printed text from an image (Tesseract)."""

    def word(self, image: Image.Image) -> str | None:
        """The one word in `image`; None if it cannot be read."""
        ...

    def words(self, image: Image.Image) -> list[tuple[str, Pixels]] | None:
        """The words of the page in `image` with their boxes; None if it cannot be read."""
        ...


@dataclass(frozen=True)
class Filled:
    chars: list[Char]
    repaired: int  # letters read into gaps
    unrepaired: int  # gaps that stand as `REPLACEMENT`


def filled(
    chars: list[Char], page: pypdfium2.PdfPage, geometry: Geometry, reader: Reader | None
) -> Filled:
    """`chars` of `page` (as `geometry` shows it) with the gaps in their words read by `reader`
    (None: every gap stands as `REPLACEMENT`). Unsure glyphs outside such words stay as they
    are, a space among them is left out."""
    if not any(char.unsure for char in chars):
        return Filled(chars, 0, 0)
    words = [word for line in page_lines(chars) for word in _words(line.chars)]
    gapped: list[list[Char]] = []
    out: list[Char] = []
    for word in words:
        if any(char.unsure for char in word) and _sure(word):
            gapped.append(word)
        else:
            out.extend(settled for char in word if (settled := _settled(char)) is not None)
    reads = _reads(gapped, page, geometry, reader)
    repaired = unrepaired = 0
    for word, read in zip(gapped, reads, strict=True):
        gaps = _gaps(word)
        letters: Sequence[str | None] = _fit(word, read) or [None] * len(gaps)
        for gap, text in zip(gaps, letters, strict=True):
            if text is None:
                unrepaired += 1
            else:
                repaired += len(text)
            out.append(_joined(gap, text or REPLACEMENT))
        out.extend(char for char in word if not char.unsure)
    return Filled(out, repaired, unrepaired)


def _words(line: Sequence[Char]) -> list[list[Char]]:
    """A line's characters (left to right) into words, as the layout text splits them."""
    words: list[list[Char]] = []
    for char in line:
        last = words[-1][-1] if words else None
        if last is None or char.left - last.right > WORD_GAP * max(char.height, last.height):
            words.append([char])
        else:
            words[-1].append(char)
    return words


def _sure(word: Sequence[Char]) -> bool:
    """Whether the word has a letter or digit the PDF gives."""
    return any(not char.unsure and any(c.isalnum() for c in char.text) for char in word)


def _settled(char: Char) -> Char | None:
    """An unsure glyph outside a word with a gap: as PDFium gives it; a space is left out."""
    if not char.unsure:
        return char
    return None if char.text.isspace() else replace(char, unsure=False)


def _gaps(word: Sequence[Char]) -> list[list[Char]]:
    gaps: list[list[Char]] = []
    for index, char in enumerate(word):
        if not char.unsure:
            continue
        if index and word[index - 1].unsure:
            gaps[-1].append(char)
        else:
            gaps.append([char])
    return gaps


def _joined(gap: Sequence[Char], text: str) -> Char:
    """One character for a gap: its letters, its box."""
    first = gap[0]
    return Char(
        text=text,
        font=first.font,
        flagged=first.flagged,
        left=min(char.left for char in gap),
        bottom=min(char.bottom for char in gap),
        right=max(char.right for char in gap),
        top=max(char.top for char in gap),
    )


def _fit(word: Sequence[Char], read: str | None) -> list[str] | None:
    """The letters of each gap of `word` from `read`, if it fits the word; else None."""
    if not read:
        return None
    parts: list[str | list[Char]] = []
    for char in word:
        if char.unsure:
            if parts and isinstance(parts[-1], list):
                parts[-1].append(char)
            else:
                parts.append([char])
        elif parts and isinstance(parts[-1], str):
            parts[-1] += char.text
        else:
            parts.append(char.text)
    if isinstance(parts[0], str):
        parts[0] = _LEADING.sub("", parts[0])
    if isinstance(parts[-1], str):
        parts[-1] = _TRAILING.sub("", parts[-1])
    pattern = "".join("(.+?)" if isinstance(part, list) else re.escape(part) for part in parts)
    found = re.fullmatch(pattern, _TRAILING.sub("", _LEADING.sub("", read)), re.IGNORECASE)
    if found is None:
        return None
    letters = list(found.groups())
    sure = [char for char in word if not char.unsure]
    width = sum(char.right - char.left for char in sure) / max(sum(len(c.text) for c in sure), 1)
    for gap, text in zip(_gaps(word), letters, strict=True):
        room = (max(char.right for char in gap) - min(char.left for char in gap)) / width
        if any(c.isspace() for c in text) or not _FEWEST * room <= len(text) <= _MOST * room + 1:
            return None
    return letters


_LEADING = re.compile(r"^[\W_]+")  # punctuation at the start of a word
_TRAILING = re.compile(r"[\W_]+$")


def _reads(
    words: list[list[Char]], page: pypdfium2.PdfPage, geometry: Geometry, reader: Reader | None
) -> list[str | None]:
    """What `reader` reads on each word's box."""
    if reader is None or not words:
        return [None] * len(words)
    turn = (geometry.rotation - page.get_rotation()) % 360
    width, height = geometry.size
    if len(words) >= PAGE_READING and _drawable(width, height):
        image = _image(page, turn, (0, 0, 0, 0))
        found = None if image is None else reader.words(image)
        if found is None:
            return [None] * len(words)
        return [_on(word, found, height) for word in words]
    reads: list[str | None] = []
    for word in words:
        left, bottom, right, top = _around(word)
        crop = (max(left, 0), max(bottom, 0), max(width - right, 0), max(height - top, 0))
        image = _image(page, turn, crop) if _drawable(right - left, top - bottom) else None
        reads.append(None if image is None else reader.word(image))
    return reads


def _drawable(width: float, height: float) -> bool:
    return width * height * _SCALE**2 <= _MAX_PIXELS


def _around(word: Sequence[Char]) -> tuple[float, float, float, float]:
    """The word's box with a margin, in points of the page as shown."""
    left, bottom = min(char.left for char in word), min(char.bottom for char in word)
    right, top = max(char.right for char in word), max(char.top for char in word)
    margin = _MARGIN * (top - bottom)
    return left - margin, bottom - margin, right + margin, top + margin


def _image(
    page: pypdfium2.PdfPage, turn: int, crop: tuple[float, float, float, float]
) -> Image.Image | None:
    """The page as shown, `turn`ed further and cut by `crop`; None if PDFium cannot draw it."""
    try:
        bitmap = page.render(scale=_SCALE, rotation=turn, crop=crop, grayscale=True)
    except pypdfium2.PdfiumError as error:
        log.warning("a word with a gap could not be drawn: %s", error)
        return None
    try:
        image: Image.Image = bitmap.to_pil().copy()
        return image
    finally:
        bitmap.close()  # a PDFium call: under the lock, not when collected


def _on(word: Sequence[Char], found: list[tuple[str, Pixels]], height: float) -> str | None:
    """The words Tesseract read whose middle lies on `word`'s box, joined left to right."""
    left, bottom, right, top = _around(word)
    on = sorted(
        (box[0], text)
        for text, box in found
        if left * _SCALE <= (box[0] + box[2]) / 2 <= right * _SCALE
        and (height - top) * _SCALE <= (box[1] + box[3]) / 2 <= (height - bottom) * _SCALE
    )
    return "".join(text for _, text in on) or None


@dataclass(frozen=True)
class Tesseract:
    """The `tesseract` program in `languages` (its codes, such as `deu`)."""

    languages: tuple[str, ...]
    timeout: float = TIMEOUT

    def word(self, image: Image.Image) -> str | None:
        out = self._run(image, "8", "txt")
        return None if out is None else out.strip() or None

    def words(self, image: Image.Image) -> list[tuple[str, Pixels]] | None:
        out = self._run(image, "3", "tsv")
        if out is None:
            return None
        found = []
        for row in out.splitlines()[1:]:
            fields = row.split("\t")
            if len(fields) == 12 and fields[0] == "5" and (text := fields[11].strip()):
                x, y, w, h = (int(value) for value in fields[6:10])
                found.append((text, (x, y, x + w, y + h)))
        return found

    def _run(self, image: Image.Image, mode: str, output: str) -> str | None:
        data = io.BytesIO()
        image.save(data, format="PNG", dpi=(DPI, DPI))
        command = ["tesseract", "-", "-", "--psm", mode, "-l", "+".join(self.languages), output]
        try:
            done = subprocess.run(
                command,
                input=data.getvalue(),
                capture_output=True,
                timeout=self.timeout,
                env=os.environ | {"OMP_THREAD_LIMIT": "1"},
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            log.warning("tesseract could not read a word: %s", error)
            return None
        if done.returncode != 0:
            last = done.stderr.decode("utf-8", "replace").strip().rsplit("\n", 1)[-1]
            log.warning("tesseract ended with %d: %s", done.returncode, last)
            return None
        return done.stdout.decode("utf-8", "replace")
