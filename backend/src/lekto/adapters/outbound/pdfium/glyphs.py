"""Glyphs a PDF sets without usable letters (`chars.doubtful`), read from the image of their word.

A gap is a run of such glyphs inside a word; the word is the run of character boxes around it
without a gap between them (`WORD_GAP`). The word is drawn at 300 dpi, without its neighbours,
and read by Tesseract as one word (`Tesseract.word`); on a page with `PAGE_READING` such words or
more, Tesseract reads the page once (`Tesseract.words`) and each word takes what lies on its box.
What is not on the visible page, or an image of more than `_MAX_PIXELS`, is not drawn.

What Tesseract reads fills the gaps only if it fits the word: the letters before, between and
after the gaps stand in it as the PDF gives them (case and the form of hyphens and quotation
marks aside; punctuation at the ends of the word does not count), and each gap is as wide as the
letters read for it are (`_Widths`). A gap that does not fit, or that Tesseract cannot read (an
error, its time is up), stands as one `REPLACEMENT`. A word without a sure letter or digit (an
icon, a word in a font without any character map) keeps what PDFium gives; whether a page is read
from its image instead is the OCR's rule (`library.has_unreadable_text`).

Tesseract has `READING_SHARE` of the child's time for a PDF, so that a long one is parsed with
gaps rather than not at all.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import functools
import io
import logging
import math
import os
import re
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from time import monotonic
from typing import Protocol

import pypdfium2
from PIL import Image, ImageFont

from lekto.adapters.outbound.pdfium.chars import REPLACEMENT, WORD_GAP, Char, Geometry
from lekto.adapters.outbound.pdfium.fixed_pitch import fixed_pitch_fonts, page_lines
from lekto.core.domain.json_value import JsonValue

log = logging.getLogger(__name__)

DPI = 300
PAGE_READING = 12
"""From this many words with a gap on a page, Tesseract reads the page once."""
TIMEOUT = 60.0  # seconds Tesseract may take for a word, a line or a page
READING_SHARE = 0.75
"""The share of a child's time Tesseract may take up."""
_SCALE = DPI / 72
_MAX_PIXELS = 40_000_000  # an image larger is not drawn (A4 at 300 dpi: 8.7 million)
_MARGIN = 0.1  # of the word's height, around it in its image: less than `WORD_GAP`
# The width of a gap over that of the letters read for it: where the page shows the width of each
# of them, and where one comes from `_stock`.
_AS_SEEN = (0.8, 1.15)
_AS_STOCK = (0.7, 1.45)

type Pixels = tuple[int, int, int, int]  # left, top, right, bottom in the image


class Reader(Protocol):
    """Reads printed text from an image (Tesseract)."""

    @property
    def spent(self) -> bool:
        """Whether its time is up: it reads nothing more."""
        ...

    def word(self, image: Image.Image) -> str | None:
        """The one word in `image`; None if it cannot be read."""
        ...

    def line(self, image: Image.Image) -> str | None:
        """The one line of text in `image`; None if it cannot be read."""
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
    widths = _Widths(chars)
    repaired = unrepaired = 0
    for word, read in zip(gapped, reads, strict=True):
        gaps = _gaps(word)
        letters: Sequence[str | None] = _fit(word, read, widths) or [None] * len(gaps)
        for gap, text in zip(gaps, letters, strict=True):
            if text is None:
                unrepaired += 1
            else:
                repaired += len(text)
            out.extend(_set(gap, text or REPLACEMENT))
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


def _set(gap: Sequence[Char], text: str) -> list[Char]:
    """`text` in place of the glyphs of a gap: a letter for each where they are as many, else one
    character over all of them."""
    if len(text) == len(gap):
        return [
            replace(char, text=letter, unsure=False) for char, letter in zip(gap, text, strict=True)
        ]
    return [
        replace(
            gap[0],
            text=text,
            left=min(char.left for char in gap),
            bottom=min(char.bottom for char in gap),
            right=max(char.right for char in gap),
            top=max(char.top for char in gap),
            unsure=False,
        )
    ]


def _fit(word: Sequence[Char], read: str | None, widths: _Widths) -> list[str] | None:
    """The letters of each gap of `word` from `read`, if it fits the word; else None. Punctuation
    at an end of `read` is Tesseract's or the word's own; only where the gap stands at that end
    and is not filled otherwise is it the gap's (`25%`)."""
    if not read:
        return None
    bare = _TRAILING.sub("", _LEADING.sub("", read))
    whole = read if word[0].unsure else _LEADING.sub("", read)
    whole = whole if word[-1].unsure else _TRAILING.sub("", whole)
    for text in dict.fromkeys((bare, whole)):
        letters = _between(word, text)
        if letters is not None and all(
            widths.hold(word, gap, found) for gap, found in zip(_gaps(word), letters, strict=True)
        ):
            return letters
    return None


def _between(word: Sequence[Char], read: str) -> list[str] | None:
    """What `read` has in the place of each gap of `word`, if the rest is the word's."""
    parts: list[str | None] = []  # None: a gap
    for char in word:
        if char.unsure:
            if not parts or parts[-1] is not None:
                parts.append(None)
        elif parts and parts[-1] is not None:
            parts[-1] += char.text
        else:
            parts.append(char.text)
    if parts[0] is not None:
        parts[0] = _LEADING.sub("", parts[0])
    if parts[-1] is not None:
        parts[-1] = _TRAILING.sub("", parts[-1])
    pattern = "".join(
        r"(\S+?)" if part is None else re.escape(part.translate(_FORMS)) for part in parts
    )
    found = re.fullmatch(pattern, read.translate(_FORMS), re.IGNORECASE)
    if found is None:
        return None
    return [read[slice(*found.span(number))] for number in range(1, found.re.groups + 1)]


_LEADING = re.compile(r"^[\W_]+")  # punctuation at the start of a word
_TRAILING = re.compile(r"[\W_]+$")
# Tesseract prints one form of a hyphen or quotation mark, the PDF may have another.
_FORMS = str.maketrans(
    dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212\u00ad", "-")
    | dict.fromkeys("\u2018\u2019\u201a\u201b\u02bc\u00b4`", "'")
    | dict.fromkeys("\u201c\u201d\u201e\u201f\u00ab\u00bb", '"')
)


class _Widths:
    """How wide letters are in the fonts of a page: as its sure glyphs show, one the page does
    not have as in Pillow's own font, each scaled by the sure letters of the word. In a
    fixed-pitch font a glyph holds a letter for each column, or a few more."""

    def __init__(self, chars: Sequence[Char]) -> None:
        self._fixed = fixed_pitch_fonts(chars)
        self._seen: dict[str, dict[str, float]] = defaultdict(dict)
        for char in chars:
            if len(char.text) == 1 and not char.unsure:
                self._seen[char.font[0]].setdefault(
                    char.text, (char.right - char.left) / char.height
                )

    def hold(self, word: Sequence[Char], gap: Sequence[Char], text: str) -> bool:
        """Whether `gap` is about as wide as `text` would be in `word`."""
        width = max(char.right for char in gap) - min(char.left for char in gap)
        if (advance := self._fixed.get(gap[0].font)) is not None:
            columns = max(round(width / advance), 1)
            return columns <= len(text) <= columns + 2
        name = gap[0].font[0]
        seen = self._seen[name]
        sure = [char for char in word if not char.unsure]
        own = [char for char in sure if char.font[0] == name and char.text in seen]
        stock = _scale(sure, [_stock(char.text) for char in sure])
        scale = _scale(own, [seen[char.text] for char in own])
        as_seen = [seen[letter] * scale for letter in text if letter in seen]
        as_stock = [_stock(letter) * stock for letter in text if letter not in seen or not scale]
        if not scale:
            as_seen = []
        low, high = _AS_STOCK if as_stock else _AS_SEEN
        total = sum(as_seen) + sum(as_stock)
        return low * total <= width <= high * total


def _scale(chars: Sequence[Char], widths: Sequence[float]) -> float:
    """How much wider `chars` are than `widths`; 0 without any."""
    total = sum(widths)
    return sum(char.right - char.left for char in chars) / total if total else 0.0


@functools.cache
def _stock(text: str) -> float:
    """The width of `text` in Pillow's own font (a sans serif)."""
    return float(_stock_font().getlength(text))


@functools.cache
def _stock_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(100)


def _reads(
    words: list[list[Char]], page: pypdfium2.PdfPage, geometry: Geometry, reader: Reader | None
) -> list[str | None]:
    """What `reader` reads on each word's box."""
    if reader is None:
        return [None] * len(words)
    if len(words) >= PAGE_READING and not reader.spent:
        image = drawn(page, geometry)
        if image is not None:
            found = reader.words(image) or []
            return [_on(word, found, geometry.size[1]) for word in words]
    reads: list[str | None] = []
    for word in words:
        image = None if reader.spent else drawn(page, geometry, around(word))
        reads.append(None if image is None else reader.word(image))
    return reads


def around(chars: Sequence[Char]) -> tuple[float, float, float, float]:
    """The box of `chars` with a margin, in points of the page as shown."""
    left, bottom = min(char.left for char in chars), min(char.bottom for char in chars)
    right, top = max(char.right for char in chars), max(char.top for char in chars)
    margin = _MARGIN * (top - bottom)
    return left - margin, bottom - margin, right + margin, top + margin


def drawn(
    page: pypdfium2.PdfPage,
    geometry: Geometry,
    box: tuple[float, float, float, float] | None = None,
) -> Image.Image | None:
    """The page as `geometry` shows it, or what lies in `box` of it, at `DPI`; None if that is
    not on the page, is too large or PDFium cannot draw it."""
    width, height = geometry.size
    left, bottom, right, top = box or (0.0, 0.0, width, height)
    left, bottom, right, top = max(left, 0), max(bottom, 0), min(right, width), min(top, height)
    if min(right - left, top - bottom) < 1:
        return None
    if (right - left) * (top - bottom) * _SCALE**2 > _MAX_PIXELS:
        return None
    try:
        bitmap = page.render(
            scale=_SCALE,
            rotation=(geometry.rotation - page.get_rotation()) % 360,
            crop=(left, bottom, width - right, height - top),
            grayscale=True,
        )
    except (pypdfium2.PdfiumError, ValueError) as error:  # ValueError: nothing left to draw
        log.warning("a word with a gap could not be drawn: %s", error)
        return None
    try:
        image: Image.Image = bitmap.to_pil().copy()
        return image
    finally:
        bitmap.close()  # a PDFium call: under the lock, not when collected


def _on(word: Sequence[Char], found: list[tuple[str, Pixels]], height: float) -> str | None:
    """The words Tesseract read whose middle lies on `word`'s box, joined left to right."""
    left, bottom, right, top = around(word)
    on = sorted(
        (box[0], text)
        for text, box in found
        if left * _SCALE <= (box[0] + box[2]) / 2 <= right * _SCALE
        and (height - top) * _SCALE <= (box[1] + box[3]) / 2 <= (height - bottom) * _SCALE
    )
    return "".join(text for _, text in on) or None


def reading(languages: Sequence[str], timeout: timedelta) -> dict[str, JsonValue]:
    """What a child with `timeout` gets on its standard input for `Tesseract.of`."""
    return {"languages": list(languages), "seconds": timeout.total_seconds() * READING_SHARE}


@dataclass(frozen=True)
class Tesseract:
    """The `tesseract` program in `languages` (its codes, such as `deu`), until its time is up
    (`until`, of `time.monotonic`)."""

    languages: tuple[str, ...]
    until: float = math.inf

    @classmethod
    def of(cls, input: JsonValue) -> Tesseract:
        """As the parent says in `reading`. ValueError if it does not."""
        languages = input.get("languages") if isinstance(input, dict) else None
        seconds = input.get("seconds") if isinstance(input, dict) else None
        if not isinstance(languages, list) or not isinstance(seconds, int | float):
            raise ValueError("the task needs languages and seconds")
        return cls(tuple(str(code) for code in languages), monotonic() + seconds)

    @property
    def spent(self) -> bool:
        return monotonic() >= self.until

    def word(self, image: Image.Image) -> str | None:
        return self._text(image, "8")

    def line(self, image: Image.Image) -> str | None:
        return self._text(image, "7")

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

    def _text(self, image: Image.Image, mode: str) -> str | None:
        out = self._run(image, mode, "txt")
        return None if out is None else out.strip() or None

    def _run(self, image: Image.Image, mode: str, output: str) -> str | None:
        left = self.until - monotonic()
        if left <= 0:
            return None
        data = io.BytesIO()
        image.save(data, format="PNG", dpi=(DPI, DPI))
        command = ["tesseract", "-", "-", "--psm", mode, "-l", "+".join(self.languages), output]
        try:
            done = subprocess.run(
                command,
                input=data.getvalue(),
                capture_output=True,
                timeout=min(TIMEOUT, left),
                env=os.environ | {"OMP_THREAD_LIMIT": "1"},
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            log.warning("tesseract could not read an image: %s", error)
            return None
        if done.returncode != 0:
            last = done.stderr.decode("utf-8", "replace").strip().rsplit("\n", 1)[-1]
            log.warning("tesseract ended with %d: %s", done.returncode, last)
            return None
        return done.stdout.decode("utf-8", "replace")
