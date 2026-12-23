"""What the text layer of a PDF tells before OCR.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import gc
from pathlib import Path

import pikepdf
import pypdfium2
import pypdfium2.raw
import pytest
from PIL import Image

from lekto.adapters.outbound.pdfium import has_hidden_text, has_unreadable_text
from lekto.adapters.outbound.pdfium.glyphs import Pixels
from lekto.adapters.outbound.pdfium.layout import read_pages
from lekto.adapters.outbound.pdfium.legible import unreadable_share
from lekto.adapters.outbound.pdfium.library import LOCK
from lekto.adapters.outbound.pdfium.pages import render
from lekto.adapters.outbound.zxing.reader import read_codes
from lekto.core.domain import media_types
from tests.builders import SAMPLES
from tests.samples.make_samples import LINES, remapped, unmapped_pdf


@pytest.mark.parametrize(
    ("text", "share"),
    [
        ("", 0.0),
        (" \n\t", 0.0),
        ("Rechnung 4711", 0.0),
        ("\x17\x1b5\x1b", 0.75),
        ("ab�", 0.5),
    ],
)
def test_the_share_of_characters_that_map_to_nothing(text: str, share: float) -> None:
    assert unreadable_share(text) == share


def test_a_font_without_a_character_map_makes_the_text_unreadable() -> None:
    assert has_unreadable_text(SAMPLES / "unmapped.pdf")
    for sample in ("text.pdf", "printout.pdf", "scan.pdf", "blank.pdf", "damaged.pdf"):
        assert not has_unreadable_text(SAMPLES / sample), sample


SHIFTED = "Ob`ekrkd Krjjbo 4711"
"""Codes that look like letters, but not those the page shows ("Rechnung Nummer 4711")."""


def _over(tmp_path: Path, codes: str, mode: int = 0) -> Path:
    path = tmp_path / "codes.pdf"
    path.write_bytes(unmapped_pdf(LINES, codes, mode))
    return path


@pytest.mark.parametrize(
    ("codes", "line", "unreadable"),
    [
        (SHIFTED, LINES[0], True),
        (LINES[0], LINES[0], False),
        (LINES[0], "Rechnunq Nurnmer 4711", False),  # Tesseract errs a little
        (SHIFTED, None, False),  # Tesseract failed
        (SHIFTED, "a", False),  # nothing there to compare
    ],
)
def test_codes_that_look_like_letters_are_compared_with_a_line_of_the_page(
    tmp_path: Path, codes: str, line: str | None, unreadable: bool
) -> None:
    """A font without a character map gives its codes. Some fonts keep the letters as codes:
    such text stays; else the page is read from its image."""
    path = _over(tmp_path, codes)
    reader = _Reader(line)
    assert has_unreadable_text(path, reader) is unreadable
    assert reader.asked == 1
    assert not has_unreadable_text(path)  # nobody to judge them


def test_a_font_is_compared_once_for_all_pages(tmp_path: Path) -> None:
    path = _over(tmp_path, LINES[0])
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        document.pages.append(document.pages[0])
        document.save(path)
    reader = _Reader(LINES[0])
    assert not has_unreadable_text(path, reader)
    assert reader.asked == 1


def test_invisible_codes_stay_a_hidden_layer(tmp_path: Path) -> None:
    """The layer an OCR put over a scan: it is replaced, the page is not redrawn."""
    path = _over(tmp_path, SHIFTED, mode=3)
    assert not has_unreadable_text(path, _Reader(LINES[0]))
    assert has_hidden_text(path)


def test_emojis_and_mathematical_letters_are_characters(tmp_path: Path) -> None:
    """PDFium gives a character beyond the first plane as two halves."""
    path = remapped("ligatures-libreoffice.pdf", tmp_path / "emoji.pdf", b"<04> <D83DDE00>")
    with pikepdf.open(path, allow_overwriting_input=True) as document:
        document.pages[0].Contents = document.make_stream(
            b"BT /F1 20 Tf 57 700 Td <01020302040504050405040504> Tj ET"
        )
        document.save(path)
    assert not has_unreadable_text(path)
    (page,) = read_pages(path)
    assert page.text.strip() == "Raba😀 😀 😀 😀 😀" and page.unrepaired == 0


def test_a_few_ligatures_without_letters_leave_the_text_readable(tmp_path: Path) -> None:
    for entry in (b"<04> <DBC0DD9F>", b"<04> <0020>", b"<FF> <00740074>"):
        path = remapped("ligatures-libreoffice.pdf", tmp_path / "case.pdf", entry)
        assert not has_unreadable_text(path), entry


def test_bitmaps_are_released_under_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every use of PDFium goes through `LOCK`, releasing a page's bitmap too, by the page
    renderer, the code reader and the layout text where it reads glyphs from their image."""
    held: list[bool] = []
    destroy = pypdfium2.raw.FPDFBitmap_Destroy

    def recorded(bitmap: object) -> None:
        held.append(LOCK.locked())
        destroy(bitmap)

    monkeypatch.setattr(pypdfium2.raw, "FPDFBitmap_Destroy", recorded)
    render(SAMPLES / "codes.pdf", media_types.PDF, tmp_path, 400, 200)
    read_codes(SAMPLES / "codes.pdf", max_pages=None)
    gapped = remapped("ligatures-libreoffice.pdf", tmp_path / "gapped.pdf", b"<04> <0020>")
    read_pages(gapped, _Reader())  # the image of each word with a gap
    gc.collect()
    assert len(held) >= 2
    assert all(held)


class _Reader:
    """Says `said` to every line, nothing to a word."""

    spent = False

    def __init__(self, said: str | None = None) -> None:
        self.said = said
        self.asked = 0

    def word(self, image: Image.Image) -> str | None:
        return None

    def line(self, image: Image.Image) -> str | None:
        self.asked += 1
        return self.said

    def words(self, image: Image.Image) -> list[tuple[str, Pixels]] | None:
        return None
