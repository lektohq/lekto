"""Quotes on the pages of a PDF, from its text layer with PDFium.

Each page's text is matched character by character, first with case and spacing evened out
(a line break counts as a space, a hyphen at the end of a line joins the word), then, for a
quote still not found, on its letters and digits alone. PDFium gives the boxes of the matched
characters, one per line the way most of the page's text runs (`chars.reading_turn`); they are
turned into fractions of the page as shown, its rotation applied.

A quote found neither way is looked for once more in the page's lines as they stand, as the
parse node reads them (`layout`). A quote found on no page is looked for in the lines with the
glyphs without usable letters read from the image of their word (`glyphs`), on the pages with
such a word it may hold.

The PDF is read in a child (`child`); a page PDFium cannot read has no places.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import functools
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pypdfium2

from lekto.adapters.outbound.pdfium.chars import (
    REPLACEMENT,
    WORD_GAP,
    Char,
    Geometry,
    page_chars,
    page_fractions,
    reading_turn,
)
from lekto.adapters.outbound.pdfium.child import DEFAULT_TIMEOUT, run_child
from lekto.adapters.outbound.pdfium.fixed_pitch import page_lines
from lekto.adapters.outbound.pdfium.glyphs import Reader, Tesseract, filled, reading
from lekto.adapters.outbound.pdfium.library import MODULE, opened
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.locations import Box, Location, line_boxes
from lekto.core.ports.locator import TextLocator

log = logging.getLogger(__name__)

MAX_PLACES = 5
"""Places reported per text at most."""

_SHORTEST_LOOSE = 3  # letters and digits a quote needs to be matched on those alone
_HYPHENS = "-\u2010\u2011"  # hyphen-minus, hyphen, non-breaking hyphen
_SOFT_HYPHEN = "\u00ad"
_LINE_BREAKS = "\r\n"
_WORD = re.compile(rf"[\w{REPLACEMENT}]+")


class PdfiumTextLocator(TextLocator):
    """Reads the PDF in a child with `timeout` and `memory` (`child.run_child`); Tesseract reads
    glyphs without usable letters in `languages` (`glyphs`)."""

    def __init__(
        self,
        *,
        timeout: timedelta = DEFAULT_TIMEOUT,
        memory: int | None = None,
        languages: Sequence[str] = ("eng",),
    ) -> None:
        self._timeout = timeout
        self._memory = memory
        self._languages = list(languages)

    async def locate(self, pdf: Path, texts: Sequence[str]) -> list[tuple[Location, ...]]:
        if not texts:
            return []
        answer = await run_child(
            MODULE,
            "locate",
            [str(pdf)],
            timeout=self._timeout,
            memory=self._memory,
            input={"texts": list(texts), **reading(self._languages, self._timeout)},
        )
        found: list[tuple[Location, ...]] = []
        try:
            if not isinstance(answer, list) or len(answer) != len(texts):
                raise ValidationError("not a list for each text")
            for places in answer:
                if not isinstance(places, list):
                    raise ValidationError("not a list of places")
                found.append(tuple(Location.from_json(place) for place in places))
        except ValidationError:
            raise RuntimeError("locate gave no usable answer") from None
        return found


def locate_task(args: Sequence[str], input: JsonValue) -> JsonValue:
    """The child's task `locate PDF`, on its standard input `{"texts": [...]}` and what
    `glyphs.reading` gives."""
    (pdf,) = args
    texts = input.get("texts") if isinstance(input, dict) else None
    if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
        raise ValueError("locate needs a list of texts")
    found = locate(Path(pdf), [str(text) for text in texts], Tesseract.of(input))
    return [[place.to_json() for place in places] for places in found]


def locate(pdf: Path, texts: list[str], reader: Reader | None = None) -> list[tuple[Location, ...]]:
    """The places of each of `texts` in `pdf`, in this process (blocking); `reader` reads glyphs
    without usable letters (None: they stand as `REPLACEMENT`)."""
    search = _Search(texts, [[] for _ in texts], {})
    with opened(pdf) as document:
        for number in range(1, len(document) + 1):
            _on_page(document, number, search.page)
        if reader is not None:
            for number in list(search.gapped):
                if search.missing(number):
                    _on_page(document, number, functools.partial(search.gaps, reader))
    return [tuple(places) for places in search.found]


type _Look = Callable[[int, pypdfium2.PdfPage, pypdfium2.PdfTextPage], None]


def _on_page(document: pypdfium2.PdfDocument, number: int, look: _Look) -> None:
    """A page PDFium cannot read has no places; the others still count."""
    try:
        page = document[number - 1]
    except pypdfium2.PdfiumError:
        log.warning("page %d of a PDF cannot be read", number)
        return
    try:
        textpage = page.get_textpage()
        try:
            look(number, page, textpage)
        finally:
            textpage.close()
    except pypdfium2.PdfiumError:
        log.warning("page %d of a PDF has no readable text layer", number)
    finally:
        page.close()


@dataclass(frozen=True)
class _Search:
    texts: list[str]
    found: list[list[Location]]  # the places of each text
    gapped: dict[int, list[re.Pattern[str]]]  # by page: its words with a gap, any letters there

    def page(self, number: int, page: pypdfium2.PdfPage, textpage: pypdfium2.PdfTextPage) -> None:
        """Each text on a page, as PDFium gives its characters."""
        chars = _page_text(textpage)
        if not chars.strip():
            return
        strict, loose = _normalize(chars, loose=False), _normalize(chars, loose=True)
        turned: _Turned | None = None
        lined: _Lined | None = None
        for index, text in enumerate(self.texts):
            limit = MAX_PLACES - len(self.found[index])
            if limit <= 0:
                continue
            matches = _matches(strict, loose, text, limit)
            if turned is None:
                turned = _Turned.of(page, textpage)
            for first, last in matches:
                boxes = turned.boxes(textpage, first, last)
                if boxes:
                    self.found[index].append(Location(number, boxes))
            if matches:
                continue
            if lined is None:
                lined = _Lined.of(page, textpage, turned, None)
                if words := lined.gapped():
                    self.gapped[number] = words
            self.found[index].extend(Location(number, boxes) for boxes in lined.places(text, limit))

    def missing(self, number: int) -> list[int]:
        """The texts found nowhere that a word with a gap on page `number` may belong to."""
        return [
            index
            for index, text in enumerate(self.texts)
            if not self.found[index]
            and any(
                pattern.fullmatch(word)
                for word in _WORD.findall(_normalize(text, loose=False).text)
                for pattern in self.gapped[number]
            )
        ]

    def gaps(
        self,
        reader: Reader,
        number: int,
        page: pypdfium2.PdfPage,
        textpage: pypdfium2.PdfTextPage,
    ) -> None:
        """The texts `missing` in the lines of a page, its gaps read by `reader`."""
        lined = _Lined.of(page, textpage, _Turned.of(page, textpage), reader)
        for index in self.missing(number):
            self.found[index].extend(
                Location(number, boxes) for boxes in lined.places(self.texts[index], MAX_PLACES)
            )


def _page_text(textpage: pypdfium2.PdfTextPage) -> str:
    """The page's text with one character per PDFium character index."""
    count = textpage.count_chars()
    if count <= 0:
        return ""
    text = str(textpage.get_text_range(0, count))
    if len(text) == count:
        return text
    # Else character by character, one PDFium cannot name as `\0`.
    return "".join((str(textpage.get_text_range(index, 1)) or "\0")[:1] for index in range(count))


@dataclass(frozen=True)
class _Normalized:
    text: str
    origin: list[int]  # the index of the character each one of `text` comes from


def _normalize(chars: str, *, loose: bool) -> _Normalized:
    out: list[str] = []
    origin: list[int] = []
    index = 0
    while index < len(chars):
        char = chars[index]
        if char == _SOFT_HYPHEN or char == "\0":
            index += 1
            continue
        if char in _HYPHENS and _line_ends_after(chars, index):
            index = _after_line_break(chars, index + 1)
            continue
        if char.isspace():
            if not loose and out and out[-1] != " ":
                out.append(" ")
                origin.append(index)
            index += 1
            continue
        if loose and not char.isalnum():
            index += 1
            continue
        for folded in char.casefold():
            out.append(folded)
            origin.append(index)
        index += 1
    return _Normalized("".join(out), origin)


def _line_ends_after(chars: str, index: int) -> bool:
    return chars[index + 1 :].lstrip(" \t")[:1] in ("\r", "\n")


def _after_line_break(chars: str, index: int) -> int:
    while index < len(chars) and chars[index] in " \t":
        index += 1
    while index < len(chars) and chars[index] in _LINE_BREAKS:
        index += 1
    return index


def _matches(
    strict: _Normalized, loose: _Normalized, text: str, limit: int
) -> list[tuple[int, int]]:
    """Character ranges (first, last) of the page where `text` stands, at most `limit`."""
    for page, is_loose in ((strict, False), (loose, True)):
        needle = _normalize(text, loose=is_loose).text.strip()
        if not needle or (is_loose and len(needle) < _SHORTEST_LOOSE):
            continue
        places: list[tuple[int, int]] = []
        start = page.text.find(needle)
        while start >= 0 and len(places) < limit:
            places.append((page.origin[start], page.origin[start + len(needle) - 1]))
            start = page.text.find(needle, start + len(needle))
        if places:
            return places
    return []


@dataclass(frozen=True)
class _Turned:
    """A page turned clockwise by `turn` for most of its text to be upright, in `geometry`: only
    there do the boxes of one line stand beside each other."""

    turn: int
    geometry: Geometry

    @classmethod
    def of(cls, page: pypdfium2.PdfPage, textpage: pypdfium2.PdfTextPage) -> _Turned:
        shown = Geometry.of(page)
        turn = reading_turn(textpage, shown)
        return cls(turn, shown.turned(turn))

    def shown(self, boxes: Sequence[Box]) -> tuple[Box, ...]:
        """One box per line of `boxes`, on the page as shown."""
        return tuple(box.turned(-self.turn) for box in line_boxes(boxes))

    def boxes(self, textpage: pypdfium2.PdfTextPage, first: int, last: int) -> tuple[Box, ...]:
        """The boxes of the characters from `first` to `last`, as PDFium counts them."""
        found = [
            self.geometry.fraction_box(*textpage.get_rect(index))
            for index in range(textpage.count_rects(first, last - first + 1))
        ]
        return self.shown([box for box in found if box and box.width > 0 and box.height > 0])


@dataclass(frozen=True)
class _Lined:
    """The upright characters of a page turned to be read, in its lines, top to bottom and each
    left to right (`page_lines`, as the parse node reads them), spelt evened out (`strict`: a gap
    wider than `WORD_GAP` of the characters' height and the end of a line count as a space) and on
    letters and digits alone (`loose`), each with the character every one of its letters comes
    from."""

    strict: tuple[str, list[Char]]
    loose: tuple[str, list[Char]]
    page: _Turned

    @classmethod
    def of(
        cls,
        page: pypdfium2.PdfPage,
        textpage: pypdfium2.PdfTextPage,
        turned: _Turned,
        reader: Reader | None,
    ) -> _Lined:
        upright, _ = page_chars(textpage, turned.geometry)
        chars = filled(upright, page, turned.geometry, reader).chars
        return cls(_spelt(chars, loose=False), _spelt(chars, loose=True), turned)

    def places(self, text: str, limit: int) -> list[tuple[Box, ...]]:
        """The boxes of each place `text` stands at in the lines, at most `limit`."""
        for (spelt, origin), is_loose in ((self.strict, False), (self.loose, True)):
            needle = _normalize(text, loose=is_loose).text.strip()
            if not needle or (is_loose and len(needle) < _SHORTEST_LOOSE):
                continue
            places: list[tuple[Box, ...]] = []
            start = spelt.find(needle)
            while start >= 0 and len(places) < limit:
                matched = origin[start : start + len(needle)]
                boxes = self.page.shown([box for char in matched if (box := self._box(char))])
                if boxes:
                    places.append(boxes)
                start = spelt.find(needle, start + len(needle))
            if places:
                return places
        return []

    def gapped(self) -> list[re.Pattern[str]]:
        """The words with a gap, each with any letters in its place."""
        return [
            re.compile(r"\w+".join(re.escape(part) for part in re.split(f"{REPLACEMENT}+", word)))
            for word in _WORD.findall(self.strict[0])
            if REPLACEMENT in word
        ]

    def _box(self, char: Char) -> Box | None:
        size = self.page.geometry.size
        if min(size) <= 0:
            return None
        box = Box.clamped(*page_fractions(char.left, char.bottom, char.right, char.top, size))
        return box if box.width > 0 and box.height > 0 else None


def _spelt(chars: list[Char], *, loose: bool) -> tuple[str, list[Char]]:
    out: list[str] = []
    origin: list[Char] = []
    for line in page_lines(chars) if chars else []:
        last: Char | None = None
        for char in line.chars:
            apart = last is not None and char.left - last.right > WORD_GAP * max(
                char.height, last.height
            )
            if not loose and apart and out[-1:] != [" "]:
                out.append(" ")
                origin.append(char)
            last = char
            for letter in char.text:  # more than one for a ligature
                if loose and not letter.isalnum():
                    continue
                for folded in letter.casefold():
                    out.append(folded)
                    origin.append(char)
        if not loose and out and out[-1] != " ":
            out.append(" ")
            origin.append(line.chars[-1])
    return "".join(out), origin
