"""What the text layer of a PDF tells before OCR.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import gc
from pathlib import Path

import pypdfium2
import pypdfium2.raw
import pytest
from PIL import Image

from lekto.adapters.outbound.pdfium import has_unreadable_text
from lekto.adapters.outbound.pdfium.glyphs import Pixels
from lekto.adapters.outbound.pdfium.layout import read_pages
from lekto.adapters.outbound.pdfium.library import LOCK, unreadable_share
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


def test_codes_that_look_like_letters_count_when_pdfium_cannot_vouch_for_them(
    tmp_path: Path,
) -> None:
    """A font without a character map whose codes come out as `ABC...`, as some fonts give
    them: PDFium marks that it found no letters for them."""
    path = tmp_path / "printable.pdf"
    path.write_bytes(unmapped_pdf(LINES, first=65))
    with LOCK:
        document = pypdfium2.PdfDocument(path)
        try:
            text = document[0].get_textpage().get_text_range()
        finally:
            document.close()
    assert text.startswith("ABCDEF") and unreadable_share(text) == 0.0
    assert has_unreadable_text(path)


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
    spent = False

    def line(self, image: Image.Image) -> str | None:
        return None

    def word(self, image: Image.Image) -> str | None:
        return None

    def words(self, image: Image.Image) -> list[tuple[str, Pixels]] | None:
        return None
