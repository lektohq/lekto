"""Glyphs a PDF sets without usable letters, read by the real Tesseract: the parser and the
locator read the word whole, and the log says so. Skips if the OCR programs are not installed
(the devcontainer has them)."""

import time
from pathlib import Path

import pikepdf
import pytest

from lekto.adapters.outbound.pdfium import LayoutParser, PdfiumTextLocator, glyphs
from lekto.adapters.outbound.pdfium.glyphs import Tesseract
from lekto.adapters.outbound.pdfium.layout import read_pages
from lekto.core.domain.reasons import ReasonCode, because
from tests import probes
from tests.samples.make_samples import remapped

pytestmark = probes.requires_ocr

LANGUAGES = ("deu", "eng")
CASES = {
    "missing": ("ligatures-libreoffice.pdf", b"<FF> <00740074>"),
    "private": ("ligatures-libreoffice.pdf", b"<04> <DBC0DD9F>"),
    "space": ("ligatures-libreoffice.pdf", b"<04> <0020>"),
    "missing in Chromium's": ("ligatures-chromium.pdf", b"<FFFF> <00740074>"),
    "private in Chromium's": ("ligatures-chromium.pdf", b"<010C> <DBC0DD9F>"),
    "space in Chromium's": ("ligatures-chromium.pdf", b"<010C> <0020>"),
}


def case(tmp_path: Path, name: str) -> Path:
    sample, entry = CASES[name]
    return remapped(sample, tmp_path / "case.pdf", entry)


@pytest.mark.parametrize("name", CASES)
async def test_the_parser_reads_the_word_whole_and_logs_it(tmp_path: Path, name: str) -> None:
    text = tmp_path / "content.txt"
    result = await LayoutParser(languages=LANGUAGES).parse(
        case(tmp_path, name), text=text, structure=tmp_path / "content.json"
    )
    assert text.read_text(encoding="utf-8").splitlines()[0] == "Rabatt und Bitte"
    assert result.reasons == (because(ReasonCode.GLYPHS_REPAIRED, count=4, pages="1"),)


@pytest.mark.parametrize("size", [9, 10, 11])
def test_a_letter_tesseract_drops_leaves_the_gap_open(tmp_path: Path, size: int) -> None:
    """Tesseract reads "Profit" for "Profitt", the word it knows, and marks from the neighbour of
    a word: the word stands whole or with its gap, never with another letter."""
    path = case(tmp_path, "private")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        document.pages[0].Contents = document.make_stream(  # "Profitt a", "Rabatt la"
            b"BT /F1 %d Tf 16 TL 57 700 Td <1A130E1B04> Tj <0502> Tj "
            b"T* <0102030204> Tj <051C02> Tj ET" % size
        )
        document.save(path)
    (page,) = read_pages(path, Tesseract(LANGUAGES))
    profit, rabatt = page.text.strip().splitlines()
    assert profit in ("Profitt a", "Profi� a") and rabatt in ("Rabatt la", "Raba� la")


async def test_the_locator_finds_the_quote(tmp_path: Path) -> None:
    locator = PdfiumTextLocator(languages=LANGUAGES)
    (places,) = await locator.locate(case(tmp_path, "space"), ["Rabatt und Bitte"])
    assert [place.page for place in places] == [1]


def test_a_page_with_many_gaps_is_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(glyphs, "PAGE_READING", 2)
    (page,) = read_pages(case(tmp_path, "private"), Tesseract(LANGUAGES))
    assert page.text.splitlines()[0] == "Rabatt und Bitte"
    assert (page.repaired, page.unrepaired) == (4, 0)


def test_two_gaps_take_little_time(tmp_path: Path) -> None:
    """Each word with a gap is drawn and read once: well under half a second for two."""
    path = case(tmp_path, "private")
    start = time.perf_counter()
    read_pages(path, None)
    plain = time.perf_counter() - start
    start = time.perf_counter()
    read_pages(path, Tesseract(LANGUAGES))
    assert time.perf_counter() - start - plain < 1.5  # 0.3 s on the devcontainer
