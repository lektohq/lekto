"""Glyphs a PDF sets without usable letters: found by three signals, read from the image of
their word, kept only where they fit, else shown as �. Tesseract is a stand-in here
(`tests/integration/adapters/pdfium/test_glyphs_ocr.py` reads with the real one)."""

import os
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import pikepdf
import pytest
from PIL import Image

from lekto.adapters.outbound.pdfium import glyphs
from lekto.adapters.outbound.pdfium.glyphs import Pixels, Tesseract, reading
from lekto.adapters.outbound.pdfium.layout import Page, glyph_reasons, read_pages
from lekto.adapters.outbound.pdfium.locator import locate
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode, because
from tests.builders import SAMPLES
from tests.samples.make_samples import remapped

CASES = {
    "missing": ("ligatures-libreoffice.pdf", b"<FF> <00740074>"),  # tt has no entry
    "private": ("ligatures-libreoffice.pdf", b"<04> <DBC0DD9F>"),  # as Word writes `ti`
    "space": ("ligatures-libreoffice.pdf", b"<04> <0020>"),
    "missing in Chromium's": ("ligatures-chromium.pdf", b"<FFFF> <00740074>"),
    "private in Chromium's": ("ligatures-chromium.pdf", b"<010C> <DBC0DD9F>"),
}
WHOLE = "Rabatt und Bitte"
"""The first line of the samples: `tt` set as one glyph in both words."""


@dataclass
class Reader:
    """Says `said` word by word; `page`: the words of a page with their boxes."""

    said: list[str | None] = field(default_factory=list)
    page: list[tuple[str, Pixels]] | None = None
    asked: list[str] = field(default_factory=list)
    spent: bool = False

    def line(self, image: Image.Image) -> str | None:
        raise AssertionError("the parser and the locator read words")

    def word(self, image: Image.Image) -> str | None:
        self.asked.append("word")
        return self.said.pop(0) if self.said else None

    def words(self, image: Image.Image) -> list[tuple[str, Pixels]] | None:
        self.asked.append("page")
        return self.page


def case(tmp_path: Path, name: str) -> Path:
    sample, entry = CASES[name]
    return remapped(sample, tmp_path / "case.pdf", entry)


def first(path: Path, reader: Reader | None) -> Page:
    (page,) = read_pages(path, reader)
    return page


@pytest.mark.parametrize("name", CASES)
def test_a_gap_that_fits_takes_the_letters_tesseract_reads(tmp_path: Path, name: str) -> None:
    reader = Reader(["Rabatt", "Bitte"])
    page = first(case(tmp_path, name), reader)
    assert page.text.splitlines()[0] == WHOLE
    assert (page.repaired, page.unrepaired) == (4, 0)
    assert reader.asked == ["word", "word"]


@pytest.mark.parametrize(
    "said",
    [
        ["Rabbit", "Bitter"],  # the letters around the gap differ
        ["Rabat", "Bite"],  # one letter in a glyph as wide as two
        ["Rabat «", "Bit | e"],  # a mark that is no letter
        ["Rabatttttttt", "Bitttttttte"],  # more letters than the glyph is wide
        [None, None],  # Tesseract failed
    ],
)
def test_what_does_not_fit_stands_as_one_replacement(
    tmp_path: Path, said: list[str | None]
) -> None:
    page = first(case(tmp_path, "space"), Reader(said))
    assert page.text.splitlines()[0] == "Raba� und Bi�e"
    assert (page.repaired, page.unrepaired) == (0, 2)


@pytest.mark.parametrize("name", CASES)
def test_without_a_reader_every_gap_stands_open(tmp_path: Path, name: str) -> None:
    """One `�` for each glyph, also for the two halves of a surrogate pair PDFium gives for a
    code point beyond the first plane."""
    page = first(case(tmp_path, name), None)
    assert page.text.splitlines()[0] == "Raba� und Bi�e"
    assert (page.repaired, page.unrepaired) == (0, 2)


def test_punctuation_at_the_ends_of_a_word_does_not_count(tmp_path: Path) -> None:
    page = first(case(tmp_path, "private"), Reader(["„Rabatt", "Bitte.“"]))
    assert page.text.splitlines()[0] == WHOLE


def test_a_symbol_in_a_gap_at_the_end_of_a_word_is_kept(tmp_path: Path) -> None:
    page = first(case(tmp_path, "private"), Reader(["Raba%", "Bitte"]))
    assert page.text.splitlines()[0] == "Raba% und Bitte"


def test_the_form_of_a_hyphen_does_not_count(tmp_path: Path) -> None:
    """Word writes a non-breaking hyphen, Tesseract reads a plain one; the PDF's stays."""
    path = case(tmp_path, "private")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        letters = document.pages[0].Resources.Font.F1.ToUnicode
        letters.write(letters.read_bytes().replace(b"<0A> <0069>", b"<0A> <2011>"))
        document.save(path)
    page = first(path, Reader(["Rabatt", "B-tte"]))
    assert page.text.splitlines()[0] == "Rabatt und B\u2011tte"


def test_a_word_outside_the_visible_page_is_not_read(tmp_path: Path) -> None:
    """The text keeps it, as it keeps a word there without a gap."""
    path = case(tmp_path, "private")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        document.pages[0].CropBox = pikepdf.Array([400, 0, 595, 842])
        document.save(path)
    reader = Reader(["Rabatt", "Bitte"])
    page = first(path, reader)
    assert reader.asked == [] and page.text.splitlines()[0].strip() == "Raba� und Bi�e"


def test_a_reader_whose_time_is_up_is_not_asked(tmp_path: Path) -> None:
    reader = Reader(["Rabatt", "Bitte"], spent=True)
    page = first(case(tmp_path, "private"), reader)
    assert reader.asked == [] and page.unrepaired == 2


def test_the_words_of_a_page_with_many_gaps_come_from_one_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each word takes what Tesseract read on its box (here: the box of the word in the
    structure, in pixels at 300 dpi)."""
    path = case(tmp_path, "private")
    plain = first(path, None)
    boxes = {
        word["text"]: word["box"]
        for line in plain.lines
        for word in line["words"]
        if "�" in word["text"]
    }
    scale = glyphs.DPI / 72
    found = [
        (
            text,
            (
                round(x1 * plain.width * scale),
                round(y1 * plain.height * scale),
                round(x2 * plain.width * scale),
                round(y2 * plain.height * scale),
            ),
        )
        for text, (x1, y1, x2, y2) in (("Rabatt", boxes["Raba�"]), ("Bitte", boxes["Bi�e"]))
    ]
    monkeypatch.setattr(glyphs, "PAGE_READING", 2)
    reader = Reader(page=found)
    page = first(path, reader)
    assert page.text.splitlines()[0] == WHOLE
    assert reader.asked == ["page"]


def test_invisible_text_is_not_read(tmp_path: Path) -> None:
    """The text an OCR lays over a scan is drawn invisibly (render mode 3)."""
    path = case(tmp_path, "private")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        contents = document.pages[0].Contents
        contents.write(contents.read_bytes().replace(b"BT", b"BT 3 Tr"))
        document.save(path)
    reader = Reader(["Rabatt", "Bitte"])
    page = first(path, reader)
    assert reader.asked == [] and (page.repaired, page.unrepaired) == (0, 0)


def test_a_word_without_a_sure_letter_stays_as_pdfium_reads_it() -> None:
    """unmapped.pdf: a Type3 font without a character map, every glyph unsure."""
    reader = Reader(["Rechnung"])
    page = first(SAMPLES / "unmapped.pdf", reader)
    assert reader.asked == [] and (page.repaired, page.unrepaired) == (0, 0)
    assert page.text == first(SAMPLES / "unmapped.pdf", None).text


def test_the_log_counts_the_letters_read_and_the_gaps_left_with_their_pages() -> None:
    pages = [
        Page(1, 595, 842, 0, "", [], repaired=4),
        Page(2, 595, 842, 0, "", []),
        Page(3, 595, 842, 0, "", [], repaired=2, unrepaired=1),
    ]
    assert glyph_reasons(pages) == (
        because(ReasonCode.GLYPHS_REPAIRED, count=6, pages="1, 3"),
        because(ReasonCode.GLYPHS_UNREPAIRED, count=1, pages="3"),
    )
    assert glyph_reasons(pages[1:2]) == ()


def test_the_quote_is_found_in_the_words_read(tmp_path: Path) -> None:
    path = case(tmp_path, "space")
    (places,) = locate(path, [WHOLE], Reader(["Rabatt", "Bitte"]))
    assert [place.page for place in places] == [1]
    (missed,) = locate(path, [WHOLE], None)
    assert missed == ()


def test_only_a_quote_found_nowhere_has_its_words_read(tmp_path: Path) -> None:
    """A second page with the same gaps: it is not read for a quote found without them, nor for
    one whose words are no word with a gap."""
    path = case(tmp_path, "space")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        document.pages.append(document.pages[0])
        document.save(path)
    reader = Reader(["Rabatt", "Bitte"])
    found, missed = locate(path, ["Muster", "Mahnung und Frist"], reader)
    assert [place.page for place in found] == [1, 2] and missed == ()
    assert reader.asked == []
    (places,) = locate(path, [WHOLE], reader)
    assert [place.page for place in places] == [1]  # found there: the next page is not read
    assert reader.asked == ["word", "word"]


def test_tesseract_missing_reads_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert "tesseract" not in os.listdir(tmp_path)
    image = Image.new("L", (40, 20), 255)
    reader = Tesseract(("eng",))
    assert (reader.word(image), reader.line(image), reader.words(image)) == (None, None, None)


def test_tesseract_takes_a_share_of_the_childs_time(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(glyphs, "monotonic", lambda: clock[0])
    reader = Tesseract.of(reading(["deu", "eng"], timedelta(minutes=10)))
    assert reader.languages == ("deu", "eng") and not reader.spent
    clock[0] += 450
    assert reader.spent
    assert reader.word(Image.new("L", (40, 20), 255)) is None


@pytest.mark.parametrize("input", [None, {"languages": ["deu"]}, {"seconds": 1.0}])
def test_a_child_needs_languages_and_seconds(input: JsonValue) -> None:
    with pytest.raises(ValueError, match="languages and seconds"):
        Tesseract.of(input)
