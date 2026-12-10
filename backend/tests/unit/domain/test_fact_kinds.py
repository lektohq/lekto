"""The kinds of facts: found after their labels (or anywhere, where their form tells),
normalised, with their roles; a reference "Ihre Rechnung Nr." refers to another's document.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

import re
from pathlib import Path

import pytest

from lekto.core.domain.document_facts import (
    NUMBER_KINDS,
    ROLES,
    FactRole,
    found_facts,
)
from lekto.core.domain.identifiers import (
    LEARN_FROM,
    PERSON_ONLY_KINDS,
    TYPES,
    Capability,
    Confirmed,
    Identifier,
    IdentifierKind,
    IdentifierSource,
    identifiers_in,
    kinds_with,
    matches,
    mine_identifiers,
    places_in,
    referred_in,
    related_keys,
    type_of,
)
from lekto.core.domain.ids import ContactId, new_id
from lekto.core.services.classification.prompts import FACT_KINDS

K = IdentifierKind


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("Vertragsnummer: 123-456-789", K.CONTRACT_NUMBER, "123456789"),
        ("Contract No. AB-1234", K.CONTRACT_NUMBER, "AB1234"),
        ("Versicherungsscheinnummer KV 1234567", K.CONTRACT_NUMBER, "KV1234567"),
        ("Policennummer: 9988776", K.CONTRACT_NUMBER, "9988776"),
        ("Mitgliedsnummer 004711", K.CONTRACT_NUMBER, "004711"),
        ("Zählernummer: 1ESY1234567", K.METER_NUMBER, "1ESY1234567"),
        (
            "Zählpunkt DE0001234567890000000000000000001",
            K.METER_NUMBER,
            "DE0001234567890000000000000000001",
        ),
        ("Darlehensnummer 6001234567", K.CONTRACT_NUMBER, "6001234567"),
        ("Kfz-Kennzeichen: M-AB 1234", K.LICENSE_PLATE, "MAB1234"),
        ("Kfz-Kennzeichen M AB 1234", K.LICENSE_PLATE, "MAB1234"),
        ("Fahrzeugkennzeichen HH-X 12E", K.LICENSE_PLATE, "HHX12E"),
        ("Rechnungsnummer: R-2026-0815", K.INVOICE_NUMBER, "R20260815"),
        ("Invoice No. 2026/104", K.INVOICE_NUMBER, "2026104"),
        ("Gutschriftsnummer G-1001", K.INVOICE_NUMBER, "G1001"),
        ("Bestellnummer 4500012345", K.ORDER_NUMBER, "4500012345"),
        ("Auftragsnummer: A 77881", K.ORDER_NUMBER, "A77881"),
        ("Aktenzeichen: 4 C 123/26 bitte angeben", K.FILE_REFERENCE, "4C12326"),
        ("Unser Zeichen AB-12/3", K.FILE_REFERENCE, "AB123"),
        ("Schadennummer 2026-55-1", K.FILE_REFERENCE, "2026551"),
        ("Ticket-Nr. #T-7781", K.FILE_REFERENCE, "T7781"),
        ("Vorgangsnummer 12345", K.FILE_REFERENCE, "12345"),
        ("Kindergeldnummer 123FK456789", K.CHILD_BENEFIT_NUMBER, "123FK456789"),
        ("Kindergeldnummer: 123 FK 456789", K.CHILD_BENEFIT_NUMBER, "123FK456789"),
        ("Bezug: Ihr Schreiben vom 18.06.2026", K.LETTER_DATE, "2026-06-18"),
        ("vielen Dank für Ihre E-Mail vom 3. März 2026", K.LETTER_DATE, "2026-03-03"),
        ("your letter of 18 June 2026", K.LETTER_DATE, "2026-06-18"),
        # A label at the end of a compound word.
        ("Bausparvertragsnummer 12345678", K.CONTRACT_NUMBER, "12345678"),
        ("Hausratversicherungsnummer 123456", K.CONTRACT_NUMBER, "123456"),
        ("Kfz-Versicherungsnummer KV-998877", K.CONTRACT_NUMBER, "KV998877"),
        ("Vereinsmitgliedsnummer 4711", K.CONTRACT_NUMBER, "4711"),
        ("Stromzählernummer 1ESY1234567", K.METER_NUMBER, "1ESY1234567"),
        # A reference ends before a joining word or a date; parts joined by a dash between spaces.
        ("Az. 4 C 123/26 vom 12.10.2026", K.FILE_REFERENCE, "4C12326"),
        ("Gz.: II 3 - 1234/26", K.FILE_REFERENCE, "II3123426"),
    ],
)
def test_each_kind_is_found_and_normalised(text: str, kind: IdentifierKind, value: str) -> None:
    assert (kind, value) in identifiers_in(text)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Rentenversicherungsnummer: 12 010145 M 122", K.CONTRACT_NUMBER),
        ("Krankenversicherungsnummer A123456789", K.CONTRACT_NUMBER),
        ("Kundennummer 4711", K.CONTRACT_NUMBER),  # the customer number keeps its kind
        ("Aktenzeichen: bitte angeben", K.FILE_REFERENCE),
        # No century to read a two-digit year in; no letter of the addressee's.
        ("Ihr Schreiben vom 18.06.26", K.LETTER_DATE),
        ("Unser Schreiben vom 18.06.2026", K.LETTER_DATE),
        # A label is a whole word.
        ("Invoice November 2026", K.INVOICE_NUMBER),
        ("Membership November 2026", K.CONTRACT_NUMBER),
        ("Case notes 12", K.FILE_REFERENCE),
        ("Azubi 2026", K.FILE_REFERENCE),
        # A person's insurance number, also hyphenated or with its check digit misread.
        ("Sozial-Versicherungsnummer 12 345678 A 124", K.CONTRACT_NUMBER),
        ("Sozialversicherungsnummer 12345678A124", K.CONTRACT_NUMBER),
        # No plate: no letters, an authority's reference.
        ("Polizeiliches Kennzeichen 12345", K.LICENSE_PLATE),
        ("Unser Kennzeichen 123/45", K.LICENSE_PLATE),
        # A DIN 5008 line of references runs labels and values together: none is taken.
        ("unser zeichen datum ab-123 xy-45 01.10.2026", K.FILE_REFERENCE),
    ],
)
def test_what_is_no_fact_of_a_kind(text: str, kind: IdentifierKind) -> None:
    assert kind not in {found for found, _ in identifiers_in(text)}


def test_every_kind_has_a_role_and_the_numbers_of_documents_are_no_identifiers() -> None:
    assert ROLES[K.INVOICE_NUMBER] is FactRole.OWN
    assert ROLES[K.FILE_REFERENCE] is FactRole.THREAD
    assert ROLES[K.LETTER_DATE] is FactRole.REFERS
    assert ROLES[K.CONTRACT_NUMBER] is FactRole.TARGET
    assert ROLES[K.CUSTOMER_NUMBER] is FactRole.CONTACT
    assert ROLES[K.CHILD_BENEFIT_NUMBER] is FactRole.PERSON
    assert {
        K.INVOICE_NUMBER,
        K.ORDER_NUMBER,
        K.FILE_REFERENCE,
        K.LETTER_DATE,
        # No contact's identifiers: listed among the document's numbers.
        K.IBAN,
        K.METER_NUMBER,
        K.LICENSE_PLATE,
    } == NUMBER_KINDS


def test_a_number_after_ihre_refers_to_another_s_document() -> None:
    """A reminder: "Ihre Rechnung Nr. 4711" is the invoice's number, this one refers to it;
    the reminder's own number is its own."""
    text = "Mahnung Nr. M-77\nRechnungsnummer: M-77\nIhre Rechnung Nr. 4711 vom 04.06. ist offen."
    assert referred_in(text) == {(K.INVOICE_NUMBER, "4711")}
    facts = {
        fact.value: fact.role
        for fact in found_facts(text, identifiers_in(text), (), places_in(text), referred_in(text))
    }
    assert facts == {"M77": FactRole.OWN, "4711": FactRole.REFERS}
    # Written alone as well, it is the document's own.
    both = "Rechnungsnummer 4711\nIhre Rechnung Nr. 4711"
    assert referred_in(both) == set()


def test_only_a_document_s_own_number_refers_after_ihre() -> None:
    """The addressee's contract, file reference or child benefit number keeps its role."""
    text = (
        "Ihre Vertragsnummer: 1234567\nIhr Aktenzeichen 4 C 123/26\n"
        "Ihre Kindergeldnummer 123FK456789"
    )
    roles = {
        fact.kind: fact.role
        for fact in found_facts(text, identifiers_in(text), (), places_in(text), referred_in(text))
    }
    assert roles == {
        K.CONTRACT_NUMBER: FactRole.TARGET,
        K.FILE_REFERENCE: FactRole.THREAD,
        K.CHILD_BENEFIT_NUMBER: FactRole.PERSON,
    }


@pytest.mark.parametrize("kind", [K.CONTRACT_NUMBER])
def test_a_contact_s_customer_number_still_matches_what_it_was(kind: IdentifierKind) -> None:
    """A contact's customer number is still its identifier where a contract number of that
    value stands."""
    customer = Identifier.parse(K.CUSTOMER_NUMBER, "123-456-789")
    assert matches(customer, (kind, "123456789"))
    assert not matches(customer, (kind, "123456788"))
    assert not matches(customer, (K.INVOICE_NUMBER, "123456789"))
    assert not matches(Identifier.parse(kind, "123456789"), (K.CUSTOMER_NUMBER, "123456789"))


def test_a_customer_number_rejected_still_keeps_the_numbers_it_was_from_being_learned() -> None:
    contact = ContactId(new_id())
    documents = [
        Confirmed(contact=contact, topic=None, found=frozenset({(K.CONTRACT_NUMBER, "12345")}))
        for _ in range(LEARN_FROM)
    ]
    assert mine_identifiers(documents) == {
        contact: [Identifier(K.CONTRACT_NUMBER, "12345", IdentifierSource.LEARNED)]
    }
    assert mine_identifiers(documents, taken=[(K.CUSTOMER_NUMBER, "12345")]) == {}
    assert related_keys((K.CONTRACT_NUMBER, "1")) == {
        (K.CONTRACT_NUMBER, "1"),
        (K.CUSTOMER_NUMBER, "1"),
    }
    assert related_keys((K.IBAN, "1")) == {(K.IBAN, "1")}


# --- the catalog ---------------------------------------------------------------------------------

SRC = Path(__file__).parents[3] / "src" / "lekto"
NAMED = re.compile(r"\bIdentifierKind\.[A-Z][A-Z_]+\b")
NAMING_ALLOWED = {
    # The format of a code: a GiroCode holds an IBAN.
    "core/domain/codes.py",
    # The e-mail of a user's profile is their e-mail address.
    "core/domain/profiles.py",
    # The roles of the facts, until they go.
    "core/domain/document_facts.py",
}


def test_no_code_outside_the_catalog_names_a_kind() -> None:
    """The services ask the catalog for the kinds with a capability (`kinds_with`); only the
    kinds' own modules, the migrations and a few named places spell a kind out."""
    naming = sorted(
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if not path.is_relative_to(SRC / "core/domain/identifiers")
        and "migrations" not in path.parts
        and NAMED.search(path.read_text())
    )
    assert naming == sorted(NAMING_ALLOWED)


def test_the_catalog_answers_by_capability() -> None:
    assert kinds_with(Capability.NAMES_TARGET) == (
        K.CUSTOMER_NUMBER,
        K.PERSONNEL_NUMBER,
        K.CONTRACT_NUMBER,
        K.METER_NUMBER,
        K.LICENSE_PLATE,
    )
    assert set(kinds_with(Capability.LINKS_DOCUMENTS)) == {
        K.INVOICE_NUMBER,
        K.ORDER_NUMBER,
        K.FILE_REFERENCE,
    }
    assert kinds_with(Capability.DATES_DOCUMENT) == (K.LETTER_DATE,)
    assert set(kinds_with(Capability.OF_PERSON)) == PERSON_ONLY_KINDS
    # Every kind the model reads has a description, and only those.
    assert {kind for kind, item in TYPES.items() if item.described} == set(FACT_KINDS)
    assert list(type_of(K.EMAIL_ADDRESS).implied("erika@example.org")) == [
        (K.EMAIL_DOMAIN, "example.org")
    ]
