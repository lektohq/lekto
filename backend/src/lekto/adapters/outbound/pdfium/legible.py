"""Whether the text of a page can be read, or only its image.

It cannot when `UNREADABLE_SHARE` of its characters (whitespace aside) are none: control
characters, private use, unassigned code points, the replacement character, a space with ink. A
letter from a font without a character map (`/ToUnicode`) is doubtful: PDFium gives the glyph's
code, which may be the letter it shows (some PDF programs keep the codes) or any other. If such
letters would decide, a line of each font is read from its image: the font's letters count as none
if the line reads differently there. A font Tesseract cannot judge (no line of `_FEWEST` letters
in the PDF or in the image, an error, its time is up) keeps its letters.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import unicodedata
from collections import Counter
from collections.abc import Set
from difflib import SequenceMatcher

import pypdfium2

from lekto.adapters.outbound.pdfium.chars import (
    REPLACEMENT,
    Char,
    Geometry,
    doubtful,
    font_name,
    letters,
    page_chars,
    reading_turn,
    unmapped,
    visible,
)
from lekto.adapters.outbound.pdfium.fixed_pitch import page_lines
from lekto.adapters.outbound.pdfium.glyphs import Reader, around, drawn

UNREADABLE_SHARE = 0.3
_UNMAPPED = frozenset({"Cc", "Co", "Cn", "Cs"})
_FEWEST = 4  # letters and digits a line needs to be compared
_ALIKE = 0.6  # of the letters and digits of a line stand in what Tesseract reads, in order


def unreadable_share(text: str) -> float:
    """The share of the characters of `text` (whitespace aside) that map to nothing; 0 without
    any."""
    characters = [char for char in text if not char.isspace()]
    if not characters:
        return 0.0
    return sum(_nothing(char) for char in characters) / len(characters)


def _nothing(char: str) -> bool:
    return char == REPLACEMENT or unicodedata.category(char) in _UNMAPPED


def illegible(
    page: pypdfium2.PdfPage,
    textpage: pypdfium2.PdfTextPage,
    reader: Reader | None,
    judged: dict[str, bool],
) -> bool:
    """Whether the text of `page` cannot be read. `judged`: whether the codes of a font are its
    letters, by the font's name, kept from page to page; `reader` judges the others (None: they
    are)."""
    total = nothing = 0
    doubts: Counter[str] = Counter()  # letters without an entry in their font's map, by font
    for index, _, text in letters(textpage):
        if text.isspace():
            if not doubtful(textpage, index, text):
                continue
            nothing += 1
        elif _nothing(text):
            nothing += 1
        elif unmapped(textpage, index) and visible(textpage, index):
            doubts[font_name(textpage, index)] += 1
        total += 1
    least = UNREADABLE_SHARE * total
    if nothing >= least or nothing + doubts.total() < least:
        return total > 0 and nothing >= least
    if reader is not None and (fonts := doubts.keys() - judged.keys()):
        _judge(page, textpage, reader, fonts, judged)
    return nothing + sum(n for font, n in doubts.items() if not judged.get(font, True)) >= least


def _judge(
    page: pypdfium2.PdfPage,
    textpage: pypdfium2.PdfTextPage,
    reader: Reader,
    fonts: Set[str],
    judged: dict[str, bool],
) -> None:
    """Compare the line with the most letters in each of `fonts` with its image."""
    geometry = Geometry.of(page)
    geometry = geometry.turned(reading_turn(textpage, geometry))
    samples: dict[str, tuple[int, list[Char]]] = {}  # letters in the font, the line's part
    for line in page_lines(page_chars(textpage, geometry)[0]):
        places: dict[str, list[int]] = {}
        for place, char in enumerate(line.chars):
            if char.font[0] in fonts and char.text.isalnum():
                places.setdefault(char.font[0], []).append(place)
        for font, at in places.items():
            if len(at) > samples.get(font, (_FEWEST - 1, []))[0]:
                samples[font] = len(at), line.chars[at[0] : at[-1] + 1]
    for font, (_, chars) in samples.items():
        image = None if reader.spent else drawn(page, geometry, around(chars))
        if image is not None:
            read = _plain(reader.line(image) or "")
            text = _plain("".join(char.text for char in chars))
            judged[font] = len(read) < _FEWEST or _alike(text, read)


def _plain(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())


def _alike(text: str, read: str) -> bool:
    return SequenceMatcher(None, text, read, autojunk=False).ratio() >= _ALIKE
