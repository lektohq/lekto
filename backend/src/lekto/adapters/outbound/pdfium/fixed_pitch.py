"""Text set in a fixed-pitch font, as it is set: lines of characters in columns.

A run of at least `MIN_LINES` lines whose characters are all set with one advance in fixed-pitch
fonts becomes a block: each character goes to its column (counted in characters from the left
edge of the block), and a wider gap between two lines becomes one blank line.

Whether a font is fixed-pitch is measured: all its characters on the page have the same advance
(PDFium's loose character box), over at least `_LETTERS` different letters. With fewer letters,
the FixedPitch flag of its font descriptor decides, as long as the advances agree. A ligature
takes one column or several: all its letters are kept, and so is a space after it. The text layer
OCR puts on a scan is set in a proportional font: a scan has no blocks. The characters are those
of `chars`, on the page as shown and turned the way most of its text runs.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import itertools
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from lekto.adapters.outbound.pdfium.chars import (
    REPLACEMENT,
    Char,
    Font,
    Line,
    lines_of,
    same,
)

MIN_LINES = 3
"""Lines a block needs at least."""

_LETTERS = 5  # different letters of a font for its advances to say whether it is fixed-pitch
_LINE_GAP = 3.0  # in line heights: a gap that wide between two lines ends the block
_BLANK_LINE = 1.5  # in line distances of the block: a gap that wide is a blank line


@dataclass(frozen=True)
class FixedPitchBlock:
    """Lines set in a fixed-pitch font on one page. The box is in points, from the bottom left
    corner of the visible page (its crop box); `line` is the usual distance from one line to the
    next."""

    left: float
    bottom: float
    right: float
    top: float
    line: float
    text: str


def page_lines(chars: list[Char]) -> list[Line]:
    """The lines of the upright characters of a page, each with its advance if it is set in
    fixed-pitch fonts (`fixed_pitch_fonts`): for its text and its blocks alike."""
    return lines_of(chars, fixed_pitch_fonts(chars))


def blocks_of(lines: list[Line]) -> list[FixedPitchBlock]:
    """The blocks of fixed-pitch text among the lines of a page (`page_lines`)."""
    blocks: list[FixedPitchBlock] = []
    run: list[Line] = []
    for line in [*lines, None]:
        if line is not None and run and _continues(run[-1], line):
            run.append(line)
            continue
        if len(run) >= MIN_LINES:
            blocks.append(_block(run))
        run = [line] if line is not None and line.advance is not None else []
    return blocks


def fixed_pitch_fonts(chars: Sequence[Char]) -> dict[Font, float]:
    """The fixed-pitch fonts of a page and their advance."""
    letters: dict[Font, dict[str, float]] = defaultdict(dict)
    others: dict[Font, list[float]] = defaultdict(list)  # a glyph of any number of letters
    flagged: dict[Font, bool] = {}
    for char in chars:
        width = char.right - char.left
        if len(char.text) == 1 and char.text != REPLACEMENT and not char.unsure:
            letters[char.font].setdefault(char.text, width)
        else:
            others[char.font].append(width)
        flagged[char.font] = flagged.get(char.font, False) or char.flagged
    fixed = {}
    for font, widths in letters.items():
        if not same(min(widths.values()), max(widths.values())):
            continue
        advance = statistics.median(widths.values())
        if not all(same(width, _span(width, advance) * advance) for width in others[font]):
            continue  # a ligature as wide as no number of columns
        if flagged[font] or sum(text.isalpha() for text in widths) >= _LETTERS:
            fixed[font] = advance
    return fixed


def _span(width: float, advance: float) -> int:
    """The columns a glyph of `width` takes."""
    return max(round(width / advance), 1)


def _continues(last: Line, line: Line) -> bool:
    return (
        last.advance is not None
        and line.advance is not None
        and same(last.advance, line.advance)
        and last.middle - line.middle <= _LINE_GAP * max(last.height, line.height)
    )


def _block(lines: list[Line]) -> FixedPitchBlock:
    chars = [char for line in lines for char in line.chars]
    origin = min(char.left for char in chars)
    pitch = _pitch(lines)
    distances = [above.middle - below.middle for above, below in itertools.pairwise(lines)]
    usual = statistics.median(distances)
    text: list[str] = []
    for index, line in enumerate(lines):
        if index and distances[index - 1] > _BLANK_LINE * usual:
            text.append("")
        text.append(_columns(line, origin, pitch))
    return FixedPitchBlock(
        left=origin,
        bottom=min(char.bottom for char in chars),
        right=max(char.right for char in chars),
        top=max(char.top for char in chars),
        line=usual,
        text="\n".join(text),
    )


def _pitch(lines: list[Line]) -> float:
    """The distance from one column to the next: that of neighbouring characters (it includes
    any character spacing), else the advance."""
    steps = [
        right.left - left.left
        for line in lines
        if line.advance is not None
        for left, right in itertools.pairwise(line.chars)
        if 0 < right.left - left.left < 1.5 * line.advance
    ]
    if steps:
        return statistics.median(steps)
    return statistics.median(line.advance for line in lines if line.advance is not None)


def _columns(line: Line, origin: float, pitch: float) -> str:
    text = ""
    end = 0  # the column after the last glyph
    struck: dict[int, set[str]] = defaultdict(set)
    for char in line.chars:
        column = round((char.left - origin) / pitch)
        if char.text in struck[column]:
            continue  # struck twice for bold
        struck[column].add(char.text)
        if column > end:  # a space at least, also where a ligature has more letters than columns
            text += " " * max(column - len(text), 1)
        text += char.text
        end = max(end, column + _span(char.right - char.left, pitch))
    return text
