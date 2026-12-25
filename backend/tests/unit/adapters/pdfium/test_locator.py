"""The PDFium text locator passes the contract, measures on the page as shown and joins words
across a hyphen at a line end."""

from pathlib import Path

import pikepdf
import pytest

from lekto.adapters.outbound.pdfium import PdfiumTextLocator
from lekto.core.domain.locations import Box
from tests.builders import SAMPLES
from tests.contracts.processing import TextLocatorContract
from tests.samples.make_samples import LINES, pdf, text_lines, text_pdf
from tests.unit.adapters.pdfium.test_layout import RUNS


@pytest.fixture
def text_locator() -> PdfiumTextLocator:
    return PdfiumTextLocator()


class TestPdfiumTextLocator(TextLocatorContract):
    pass


def near(box: Box, x: float, y: float, width: float, height: float) -> bool:
    return all(
        abs(a - b) < 0.01
        for a, b in zip((box.x, box.y, box.width, box.height), (x, y, width, height), strict=True)
    )


# "123,45" in text.pdf: PDFium's box (151.8, 684.5) to (221.8, 704.9) on a 595 x 842 page.
LEFT, BOTTOM, RIGHT, TOP = 151.8, 684.5, 221.8, 704.9
X, Y = LEFT / 595, (842 - TOP) / 842
WIDTH, HEIGHT = (RIGHT - LEFT) / 595, (TOP - BOTTOM) / 842


async def test_the_box_is_a_fraction_of_the_page() -> None:
    (places,) = await PdfiumTextLocator().locate(SAMPLES / "text.pdf", ["123,45"])
    assert near(places[0].boxes[0], X, Y, WIDTH, HEIGHT)


@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (90, (1 - Y - HEIGHT, X, HEIGHT, WIDTH)),
        (180, (1 - X - WIDTH, 1 - Y - HEIGHT, WIDTH, HEIGHT)),
        (270, (Y, 1 - X - WIDTH, HEIGHT, WIDTH)),
    ],
)
async def test_boxes_follow_the_rotation_of_the_page(
    tmp_path: Path, rotation: int, expected: tuple[float, float, float, float]
) -> None:
    pdf = tmp_path / "rotated.pdf"
    pdf.write_bytes(text_pdf(LINES, page=f"/Rotate {rotation}"))
    (places,) = await PdfiumTextLocator().locate(pdf, ["123,45"])
    assert near(places[0].boxes[0], *expected)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("run", RUNS)
async def test_a_quote_over_two_lines_has_a_box_for_each_whichever_way_they_run(
    tmp_path: Path, rotation: int, run: str
) -> None:
    """Read upright: the first line's, below it the second's, neither with the other's."""
    matrix, turn = RUNS[run]
    path = tmp_path / "turned.pdf"
    path.write_bytes(
        pdf(
            f"BT /F1 10 Tf {matrix} 200 300 Tm (Rechnung Nummer 4711) Tj"
            " 0 -20 Td (Betrag 123,45 EUR) Tj ET",
            page=f"/Rotate {rotation}",
        )
    )
    both = "Rechnung Nummer 4711 Betrag 123,45 EUR"
    for (place,) in await PdfiumTextLocator().locate(path, ["4711 Betrag", both]):
        first, second = sorted(
            (box.turned(turn - rotation) for box in place.boxes), key=lambda box: box.y
        )
        assert first.y + first.height < second.y
        assert first.width > first.height and second.width > second.height
        assert second.x < first.x + 0.001


async def test_a_hyphen_at_a_line_end_joins_the_word(tmp_path: Path) -> None:
    pdf = tmp_path / "hyphen.pdf"
    pdf.write_bytes(text_pdf(["Strom-", "rechnung fuer Maerz"]))
    (places,) = await PdfiumTextLocator().locate(pdf, ["Stromrechnung"])
    (place,) = places
    assert len(place.boxes) == 2


async def test_a_word_found_often_is_reported_a_few_times(tmp_path: Path) -> None:
    pdf = tmp_path / "many.pdf"
    pdf.write_bytes(text_pdf(["EUR EUR EUR", "EUR EUR EUR"]))
    (places,) = await PdfiumTextLocator().locate(pdf, ["EUR"])
    assert len(places) == 5


async def test_a_line_across_blocks_of_the_text_layer_is_found(tmp_path: Path) -> None:
    """An OCR'd scan holds Tesseract's blocks one after the other: the left column, then the
    right. A quote of one line across both (as the parsed text reads it) is found there."""
    left = text_lines("F1", 12, 16, 72, 760, ["Entgeltbescheinigung", "fuer Juni 2022"])
    right = text_lines("F1", 12, 16, 400, 760, ["24.06.2022", "Seite 12"])
    path = tmp_path / "blocks.pdf"
    path.write_bytes(pdf(f"{left} {right}"))
    (places,) = await PdfiumTextLocator().locate(path, ["Entgeltbescheinigung 24.06.2022"])
    (place,) = places
    assert place.page == 1 and len(place.boxes) == 2  # the two words far apart: two boxes
    left_box, right_box = sorted(place.boxes, key=lambda box: box.x)
    assert left_box.x < 0.2 < 0.6 < right_box.x
    assert abs(left_box.y - right_box.y) < 0.01


async def test_a_glyph_of_a_letter_and_a_mark_keeps_its_letter(tmp_path: Path) -> None:
    """A glyph may stand for `e` and a combining accent: in the lines as well, a quote that
    writes other punctuation is matched on the letters."""
    path = tmp_path / "accent.pdf"
    with pikepdf.open(SAMPLES / "ligatures-libreoffice.pdf") as document:
        letters = document.pages[0].Resources.Font.F1.ToUnicode
        letters.write(letters.read_bytes().replace(b"<04> <00740074>", b"<04> <00650301>"))
        # Two columns, one after the other: "Rabatt," and "und", then "Bitte" and "und".
        document.pages[0].Contents = document.make_stream(
            b"BT /F1 12 Tf 16 TL 60 700 Td <0102030204> Tj <0F> Tj T* <060708> Tj ET "
            b"BT /F1 12 Tf 16 TL 400 700 Td <090A040B> Tj T* <060708> Tj ET"
        )
        document.save(path)
    (places,) = await PdfiumTextLocator().locate(path, ["Rabae\u0301 - Bie\u0301e"])
    assert [place.page for place in places] == [1]


async def test_a_quote_that_is_one_run_is_not_looked_for_in_the_lines(tmp_path: Path) -> None:
    path = tmp_path / "lines.pdf"
    path.write_bytes(text_pdf(["Rechnung 4711", "Rechnung 4711"]))
    (places,) = await PdfiumTextLocator().locate(path, ["Rechnung 4711"])
    assert len(places) == 2


async def test_a_page_without_text_has_no_places() -> None:
    assert await PdfiumTextLocator().locate(SAMPLES / "scan.pdf", ["Rechnung"]) == [()]
