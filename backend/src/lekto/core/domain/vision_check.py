"""The vision language model's reading of a page checked against Tesseract's (Tobi, 04.12.2026,
`.knowledge/decisions/2026-12-04-vlm-read-and-page-images.md`, 13).

A vision language model reads fluently wrong: it writes what it expects, a number that fits
the form instead of the one printed, and says nothing of it. Tesseract reads visibly wrong,
with a low confidence. So where the model read a page Tesseract read before, the numbers on it
are compared: a word of the model with a digit in it (an amount, a date, an account, a
customer number) that Tesseract read confidently and otherwise at its place counts as unsure,
as a word the model could not read: a value read from it is only suggested (`value_words`).
An IBAN of the model whose check sum fails is unsure too, whatever Tesseract read.

The words are compared by their letters and digits (`12.345,00` and `12345,00` agree; a
decimal comma read as a point does not count): Tesseract's words on the same line at the
model's word make up what it read there; the model's word agrees if that holds it, or if
Tesseract read the very word elsewhere on the page (the model's box of a word is its share of
its line's box, which may lie a word apart). Where Tesseract read nothing there, was unsure
(`CONFIDENT`) or read no digit, nothing speaks against the model.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lekto.core.domain.identifiers import iban_length, iban_valid
from lekto.core.domain.locations import Box
from lekto.core.domain.reading import PageWords, ReadWord

CONFIDENT = 85
"""Tesseract's confidence from which its reading of a word speaks against the model's; below it
Tesseract is too often wrong itself (unmeasured: the threshold of a page read poorly is not
calibrated either, `.knowledge/open/m18-escalation-calibration.md`)."""

DISPUTED = 0
"""The confidence a word of the model gets that Tesseract or a check sum disputes: as one it
could not read."""

WIDER = 0.5
"""How much of its width the box of the model's word is widened on each side when looking for
Tesseract's words there: it is an estimate (its share of the line by its length)."""

_DIGIT = re.compile(r"\d")
_KEY = re.compile(r"[\W_]+")
_IBAN_START = re.compile(r"[a-z]{2}\d{2}")


@dataclass(frozen=True)
class CheckedPage:
    """The model's words of a page after the check, and how many of them were disputed."""

    words: PageWords
    disputed: int


def checked(vision: Sequence[PageWords], tesseract: Sequence[PageWords]) -> tuple[CheckedPage, ...]:
    """The pages the model read (`vision`) with the words Tesseract (`tesseract`, the same
    pages before) or a check sum disputes made unsure (`DISPUTED`)."""
    before = {page.page: page.words for page in tesseract}
    return tuple(_checked_page(page, before.get(page.page, ())) for page in vision)


def _checked_page(page: PageWords, tesseract: Sequence[ReadWord]) -> CheckedPage:
    disputed = _failed_ibans(page.words)
    known = {_key(word.text) for word in tesseract}
    for index, word in enumerate(page.words):
        if index in disputed or word.unsure or not _DIGIT.search(word.text):
            continue
        if _contradicted(word, tesseract, known):
            disputed.add(index)
    words = tuple(
        replace(word, confidence=DISPUTED) if index in disputed else word
        for index, word in enumerate(page.words)
    )
    return CheckedPage(PageWords(page.page, words), len(disputed))


def _contradicted(word: ReadWord, tesseract: Sequence[ReadWord], known: set[str]) -> bool:
    """Whether Tesseract read `word`'s place confidently and otherwise."""
    key = _key(word.text)
    if not key or key in known or word.box is None:
        return False
    there = [other for other in tesseract if other.box is not None and _at(word.box, other.box)]
    if not there or key in "".join(_key(other.text) for other in there):
        return False
    return all(other.confidence >= CONFIDENT for other in there) and any(
        _DIGIT.search(other.text) for other in there
    )


def _at(word: Box, other: Box) -> bool:
    """Whether `other` stands at `word`: on its line (each one's middle within the other's
    height) and beside it within its widened width."""
    middle, other_middle = word.y + word.height / 2, other.y + other.height / 2
    if not other.y <= middle <= other.y + other.height:
        return False
    if not word.y <= other_middle <= word.y + word.height:
        return False
    margin = word.width * WIDER
    return other.x < word.x + word.width + margin and other.x + other.width > word.x - margin


def _failed_ibans(words: Sequence[ReadWord]) -> set[int]:
    """The words that make up an IBAN whose check sum fails: a country of the IBAN registry
    and its check digits, then groups up to the country's length (each zero read as the
    letter O taken as a zero, as `Iban.find` does)."""
    failed: set[int] = set()
    for start, word in enumerate(words):
        first = _key(word.text)
        if not _IBAN_START.match(first) or (length := iban_length(first[:2])) is None:
            continue
        compact, end = first, start
        while len(compact) < length and end + 1 < len(words):
            following = _key(words[end + 1].text)
            if not following or len(following) > 4:
                break
            compact, end = compact + following, end + 1
        if len(compact) < length:
            continue
        iban = compact[:length].upper()
        if not (iban_valid(iban) or iban_valid(iban[:2] + iban[2:].replace("O", "0"))):
            failed.update(range(start, end + 1))
    return failed


def _key(text: str) -> str:
    """The letters and digits of `text`, in lower case."""
    return _KEY.sub("", text).lower()
