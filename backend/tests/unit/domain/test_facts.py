"""The facts of a text and of the codes on its pages, with where they stand in the text."""

from lekto.core.domain.codes import Code
from lekto.core.domain.facts import (
    FoundIdentifier,
    NamedContact,
    Span,
    facts_in,
    identifier_spans,
    name_spans,
    on_pages,
)
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.labels import grid_layout, layout_words
from lekto.core.domain.locations import Box, Location
from lekto.core.domain.master_data import Contact
from lekto.core.domain.text_places import TextPlaces
from tests.builders import NOW

TEXT = """\
Stadtwerke   Müllheim-Süd GmbH
Kundennummer 1234-5678
service@stadtwerke-muellheim.example
IBAN DE89 3704 0044 0532 0130 00
Lastschrift von DE02120300000000202051
"""
GIRO = Code(
    page=1,
    format="QR Code",
    text="BCD\n002\n1\nSCT\n\nKasse Süd\nDE75512108001245126199\nEUR10.00\n\n\nBeitrag",
    box=Box(0.7, 0.8, 0.1, 0.1),
)


def spanned(text: str, spans: tuple[Span, ...]) -> list[str]:
    return [text[span.start : span.end] for span in spans]


def test_a_name_is_found_however_it_is_spaced_and_spelt() -> None:
    assert spanned(TEXT, name_spans(TEXT, "Stadtwerke Muellheim-Sued GmbH")) == [
        "Stadtwerke   Müllheim-Süd"
    ]
    assert name_spans(TEXT, "Stadtwerke Nord") == ()
    assert name_spans(TEXT, "GmbH") == ()  # nothing but a legal form


def test_an_identifier_is_found_as_it_is_written() -> None:
    iban = identifier_spans(TEXT, IdentifierKind.IBAN, "DE89370400440532013000")
    assert spanned(TEXT, iban) == ["DE89 3704 0044 0532 0130 00"]
    customer = identifier_spans(TEXT, IdentifierKind.CUSTOMER_NUMBER, "12345678")
    assert spanned(TEXT, customer) == ["1234-5678"]
    domain = identifier_spans(TEXT, IdentifierKind.EMAIL_DOMAIN, "stadtwerke-muellheim.example")
    assert spanned(TEXT, domain) == ["stadtwerke-muellheim.example"]
    # Not inside a longer value.
    assert identifier_spans("X12345678", IdentifierKind.CUSTOMER_NUMBER, "12345678") == ()
    apart = "IBAN: DE 89 3704 0044 0532 0130 00"
    assert spanned(
        apart, identifier_spans(apart, IdentifierKind.IBAN, "DE89370400440532013000")
    ) == ["DE 89 3704 0044 0532 0130 00"]
    # A personnel number is kept without its leading zeros and found with them.
    printout = "Personalnummer : 00012345   Seite 1"
    personnel = identifier_spans(printout, IdentifierKind.PERSONNEL_NUMBER, "12345")
    assert spanned(printout, personnel) == ["00012345"]
    assert identifier_spans("112345", IdentifierKind.PERSONNEL_NUMBER, "12345") == ()


def test_facts_of_text_and_codes_with_their_places() -> None:
    customer = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "1234-5678")
    rejected = Identifier.parse(IdentifierKind.EMAIL_DOMAIN, "stadtwerke-muellheim.example")
    utility = Contact.create(name="Stadtwerke Müllheim-Süd", now=NOW, identifiers=[customer])
    bank = Contact.create(name="Bank", now=NOW)
    bank.set_identifiers([], rejected=[rejected])
    club = Contact.create(name="Kasse Süd", now=NOW)
    facts = facts_in(TEXT, [utility, bank, club], [GIRO], places=True)
    assert facts.named == (
        NamedContact(
            contact_id=utility.id,
            name="Stadtwerke Müllheim-Süd",
            alias=False,
            in_text=True,
            in_code=False,
            spans=(Span(0, 25),),
        ),
        NamedContact(
            contact_id=club.id, name="Kasse Süd", alias=False, in_text=False, in_code=True
        ),
    )
    by_value = {item.value: item for item in facts.identifiers}
    assert by_value["12345678"] == FoundIdentifier(
        kind=IdentifierKind.CUSTOMER_NUMBER,
        value="12345678",
        contact_id=utility.id,
        in_text=True,
        in_code=False,
        spans=(Span(TEXT.index("1234-5678"), TEXT.index("1234-5678") + 9),),
    )
    # IBANs, the GiroCode's too, are no contact's identifiers since #215; the rejected domain
    # is neither shown nor evidence.
    assert not any(item.kind is IdentifierKind.IBAN for item in facts.identifiers)
    assert "stadtwerke-muellheim.example" not in by_value
    # Those of contacts first.
    assert facts.identifiers[0].contact_id == utility.id
    # Without places, no spans.
    assert all(item.spans == () for item in facts_in(TEXT, [utility], [GIRO]).identifiers)


def test_on_the_pages_each_span_has_its_places() -> None:
    utility = Contact.create(name="Stadtwerke Müllheim-Süd", now=NOW)
    pages = layout_words(grid_layout(TEXT))
    assert pages is not None
    facts = on_pages(facts_in(TEXT, [utility], places=True), TextPlaces(TEXT, pages))
    ((named,),) = [item.spans for item in facts.named]
    # `Stadtwerke   Müllheim-Süd`: words that far apart stay apart.
    assert named.locations == (
        Location(1, (Box(0.0, 0.0025, 0.125, 0.0117), Box(0.1625, 0.0025, 0.15, 0.0117))),
    )
    by_value = {item.value: item for item in facts.identifiers}
    ((customer,),) = [by_value["12345678"].spans]
    assert [location.page for location in customer.locations] == [1]
    # No words with boxes: no places.
    assert on_pages(facts, TextPlaces(TEXT, {})).named[0].spans[0].locations == ()


def test_an_identifier_read_elsewhere_counts_as_one_found() -> None:
    """One the kept facts hold that no pattern finds (the model read it, a person added it): a
    contact's is evidence for it, one of no contact is unknown; it is not in the text's
    patterns, and where its kind writes it, it stands."""
    torn = "K" + " " * 32 + "K-77881\nIhr Zeichen 0815\n"
    utility = Contact.create(
        name="Muster Werke",
        now=NOW,
        identifiers=[Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K-77881")],
    )
    read = [(IdentifierKind.CUSTOMER_NUMBER, "K77881"), (IdentifierKind.CUSTOMER_NUMBER, "0815")]
    assert facts_in(torn, [utility]).identifiers == ()
    found = {
        item.value: item for item in facts_in(torn, [utility], read=read, places=True).identifiers
    }
    assert found["K77881"].contact_id == utility.id
    assert found["0815"].contact_id is None
    assert not found["K77881"].in_text and not found["K77881"].in_code
    assert spanned(torn, found["K77881"].spans) == ["K-77881"]
