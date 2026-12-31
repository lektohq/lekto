"""The label check on a parsed PDF: the words of the layout parser's structure and the places
the locator finds a quote at lie on the same page as shown, so a value is found by its quote's
place and measured against its label, the way the page reads."""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest

from lekto.adapters.outbound.pdfium import PdfiumTextLocator
from lekto.adapters.outbound.pdfium.layout import LayoutParser
from lekto.core.domain.evidence import DocumentText
from lekto.core.domain.labels import LabelOutcome, LaidWord, check_label, layout_words
from lekto.core.domain.locations import Location
from tests.samples.make_samples import printout_pdf

PAYSLIP = [
    "Bezuege                                Betrag",
    "Grundgehalt                      3.980,00 EUR",
    "Zulage                             580,00 EUR",
    "Gesamtbrutto                     3.980,00 EUR",
    "",
    "Monatsbeitrag",
    "89,90 EUR",
]


pytestmark = pytest.mark.parametrize(
    "page", ["", "/Rotate 90", "/Rotate 180", "/Rotate 270"], ids=["upright", "90", "180", "270"]
)
"""Shown upright, or its text running down the page, upside down or up it."""


@dataclass(frozen=True)
class Parsed:
    """A PDF read once: the words of its pages and where each quote asked for stands."""

    pages: dict[int, tuple[LaidWord, ...]]
    places: dict[str, tuple[Location, ...]]

    def outcome(self, label: str, quote: str, amount: str) -> LabelOutcome:
        def shows(text: DocumentText) -> bool:
            return text.has_amount(Decimal(amount))

        return check_label(label, self.pages, self.places[quote], shows).outcome


async def parsed(tmp_path: Path, page: str, *quotes: str) -> Parsed:
    """The payslip parsed, and `quotes` located on it."""
    pdf = tmp_path / "payslip.pdf"
    pdf.write_bytes(printout_pdf("Entgeltabrechnung", PAYSLIP, page=page))
    text, structure = tmp_path / "content.txt", tmp_path / "content.json"
    await LayoutParser().parse(pdf, text=text, structure=structure)
    pages = layout_words(json.loads(structure.read_text(encoding="utf-8")))
    assert pages is not None
    places = dict(zip(quotes, await PdfiumTextLocator().locate(pdf, quotes), strict=True))
    assert all(places.values()), places
    return Parsed(pages, places)


async def test_the_quote_s_place_tells_which_of_two_equal_values_is_meant(
    tmp_path: Path, page: str
) -> None:
    gross, base = "Gesamtbrutto 3.980,00 EUR", "Grundgehalt 3.980,00 EUR"
    payslip = await parsed(tmp_path, page, gross, base)
    assert payslip.outcome("Gesamtbrutto", gross, "3980.00") is LabelOutcome.BESIDE
    assert payslip.outcome("Gesamtbrutto", base, "3980.00") is LabelOutcome.APART


async def test_a_value_below_its_label_on_a_printed_page(tmp_path: Path, page: str) -> None:
    beside, apart = LabelOutcome.BESIDE, LabelOutcome.APART
    payslip = await parsed(tmp_path, page, "89,90 EUR", "580,00 EUR")
    assert payslip.outcome("Monatsbeitrag", "89,90 EUR", "89.90") is beside
    assert payslip.outcome("Betrag", "580,00 EUR", "580.00") is beside
    assert payslip.outcome("Bezuege", "580,00 EUR", "580.00") is apart
