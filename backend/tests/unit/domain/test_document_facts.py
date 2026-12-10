"""Facts as values of a document: found in the text and the codes, with role and origin.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from dataclasses import replace

import pytest

from lekto.core.domain.document_facts import (
    ROLES,
    DocumentFact,
    FactCriterion,
    FactOrigin,
    FactRole,
    FactState,
    ReadFact,
    checked_read,
    fact_tokens,
    found_facts,
    merged,
    quote_reason,
    read_identifiers,
    role_of,
    with_read,
)
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.evidence import normalise
from lekto.core.domain.identifiers import (
    CONTACT_KINDS,
    IdentifierKind,
    identifiers_in,
    places_in,
    referred_in,
)
from lekto.core.domain.reasons import Reason, ReasonCode

IBAN = (IdentifierKind.IBAN, "DE02120300000000202051")
CUSTOMER = (IdentifierKind.CUSTOMER_NUMBER, "12345678")
TEXT = "Kundennummer: 12345678\nBitte überweisen Sie auf DE02 1203 0000 0000 2020 51."


def test_every_kind_has_a_role() -> None:
    assert set(ROLES) == set(IdentifierKind)
    assert ROLES[IdentifierKind.TAX_ID] is FactRole.PERSON
    assert ROLES[IdentifierKind.CUSTOMER_NUMBER] is FactRole.CONTACT


def test_facts_are_found_as_the_text_reads_with_where_they_come_from() -> None:
    assert identifiers_in(TEXT) == {IBAN, CUSTOMER}
    coded = (IdentifierKind.IBAN, "DE89370400440532013000")
    customer, iban, code = found_facts(TEXT, {IBAN, CUSTOMER}, {IBAN, coded})

    assert (customer.key, customer.role, customer.origins) == (
        CUSTOMER,
        FactRole.CONTACT,
        frozenset({FactOrigin.PATTERN}),
    )
    assert (customer.written, customer.position) == ("12345678", TEXT.index("12345678"))
    assert iban.origins == {FactOrigin.PATTERN, FactOrigin.CODE}
    assert iban.written == "DE02 1203 0000 0000 2020 51"
    # Only in a code: no place in the text, last.
    assert (code.key, code.origins, code.written, code.position) == (
        coded,
        frozenset({FactOrigin.CODE}),
        None,
        None,
    )
    assert all(fact.state is FactState.FOUND for fact in (customer, iban, code))


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("IBAN DE02 1203  0000 0000 2020 51", "DE02 1203  0000 0000 2020 51"),
        ("IBAN DE02 1203 0000\n    0000 2020 51", "DE02 1203 0000\n    0000 2020 51"),
        ("IBAN DE02 1203 0000 0000 20\u00ad20 51", "DE02 1203 0000 0000 20\u00ad20 51"),
    ],
)
def test_a_fact_stands_where_the_text_writes_it_with_its_separators(
    text: str, written: str
) -> None:
    """Two spaces, a line break with its indent, a soft hyphen: as an OCR text writes it."""
    (fact,) = found_facts(text, identifiers_in(text), (), places_in(text))
    assert (fact.position, fact.written) == (text.index("DE02"), written)


def test_a_fact_stands_where_its_reader_took_it() -> None:
    """After its label, not at a postcode of the same digits before it."""
    text = "12345 Berlin\nPersonalnummer: 00012345"
    (fact,) = found_facts(text, identifiers_in(text), (), places_in(text))
    assert (fact.position, fact.written) == (text.index("00012345"), "00012345")


def test_a_person_s_decision_outlasts_what_is_found_again() -> None:
    customer, iban = found_facts(TEXT, {IBAN, CUSTOMER})
    rejected = replace(customer, state=FactState.REJECTED)
    corrected = replace(iban, value="DE89370400440532013000", state=FactState.CORRECTED)
    other = replace(customer, kind=IdentifierKind.CONTRACT_NUMBER, value="4711", position=None)

    after = merged([rejected, corrected, iban], [customer, iban, other])

    # The person's two stay, the IBAN found again (another value) comes in again.
    assert after == [rejected, iban, corrected, other]
    assert merged([customer], [iban]) == [iban]  # what was found before goes


@pytest.mark.parametrize(
    "change",
    [{"value": ""}, {"origins": frozenset()}, {"position": -1}],
)
def test_a_fact_is_checked(change: dict[str, object]) -> None:
    fields: dict[str, object] = {
        "kind": IdentifierKind.IBAN,
        "value": "DE02120300000000202051",
        "role": FactRole.CONTACT,
        "origins": frozenset({FactOrigin.PATTERN}),
        "position": 0,
    }
    with pytest.raises(ValidationError):
        DocumentFact(**(fields | change))  # type: ignore[arg-type]


def test_what_is_written_is_kept_short() -> None:
    fact = DocumentFact(
        kind=IdentifierKind.EMAIL_DOMAIN,
        value="example.org",
        role=FactRole.CONTACT,
        origins=frozenset({FactOrigin.PATTERN}),
        written="x" * 500,
    )
    assert fact.written == "x" * 200


# --- facts the language model reads ------------------------------------------------------------

REMINDER = "Mahnung\nIhre Rechnung Nr. 4711 vom 04.06.2026 ist noch offen.\nKundennummer 12345678"
ASKED = frozenset(IdentifierKind) - {IdentifierKind.EMAIL_DOMAIN, IdentifierKind.TAX_ID}
ROLES_ASKED = frozenset(FactRole) - {FactRole.PERSON}


def check(
    text: str, given: ReadFact, personal: frozenset[tuple[IdentifierKind, str]] = frozenset()
) -> DocumentFact | Reason:
    return checked_read(text, given, kinds=ASKED, roles=ROLES_ASKED, personal=personal)


def read(kind: str, value: str, role: str, evidence: str | None = None) -> ReadFact:
    return ReadFact(kind=kind, value=value, role=role, evidence=evidence)


def test_a_fact_the_model_read_is_checked_as_a_field_s_value() -> None:
    fact = check(REMINDER, read("invoice_number", "4711", "refers", "Rechnung Nr. 4711"))
    assert isinstance(fact, DocumentFact)
    assert (fact.key, fact.role, fact.origins) == (
        (IdentifierKind.INVOICE_NUMBER, "4711"),
        FactRole.REFERS,
        frozenset({FactOrigin.MODEL}),
    )
    assert (fact.written, fact.position) == ("4711", REMINDER.index("4711"))


@pytest.mark.parametrize(
    ("given", "code"),
    [
        (read("shoe_size", "42", "own", "42"), ReasonCode.FACT_KIND_UNKNOWN),
        (read("invoice_number", "4711", "boss", "Nr. 4711"), ReasonCode.FACT_KIND_UNKNOWN),
        # What it was not asked for: a person's kind, its role, a kind the patterns read surely.
        (read("tax_id", "86095742001", "person", "86095742001"), ReasonCode.FACT_NOT_ASKED),
        (read("invoice_number", "4711", "person", "Nr. 4711"), ReasonCode.FACT_NOT_ASKED),
        (read("email_domain", "example.org", "contact", "example.org"), ReasonCode.FACT_NOT_ASKED),
        (read("contract_number", "ABC", "contact", "x"), ReasonCode.NOT_OF_KIND),
        (read("invoice_number", "4712", "refers", "Nr. 4712"), ReasonCode.FACT_NOT_IN_TEXT),
        (read("invoice_number", "4711", "refers"), ReasonCode.QUOTE_MISSING),
        (read("invoice_number", "4711", "refers", "Rechnung 4711"), ReasonCode.QUOTE_NOT_IN_TEXT),
        (
            read("invoice_number", "4711", "refers", "ist noch offen"),
            ReasonCode.QUOTE_WITHOUT_VALUE,
        ),
    ],
)
def test_what_the_model_read_wrong_is_refused(given: ReadFact, code: ReasonCode) -> None:
    refused = check(REMINDER, given)
    assert isinstance(refused, Reason)
    assert refused.code is code


def test_the_model_decides_the_role_of_what_the_patterns_found() -> None:
    """An invoice that names its own number "Ihre Rechnung Nr.": the patterns take it for a
    reference, the model for its own; a number only the model read comes in."""
    text = "Ihre Rechnung Nr. 4711\nVertrag 55-66-77"
    found = found_facts(text, identifiers_in(text), (), places_in(text), referred_in(text))
    assert [fact.role for fact in found] == [FactRole.REFERS]
    own = check(text, read("invoice_number", "4711", "own", "Ihre Rechnung Nr. 4711"))
    contract = check(text, read("contract_number", "55-66-77", "target", "Vertrag 55-66-77"))
    assert isinstance(own, DocumentFact) and isinstance(contract, DocumentFact)
    invoice, other = with_read(found, [own, contract])
    assert (invoice.role, invoice.origins) == (
        FactRole.OWN,
        frozenset({FactOrigin.PATTERN, FactOrigin.MODEL}),
    )
    assert (other.key, other.origins) == (
        (IdentifierKind.CONTRACT_NUMBER, "556677"),
        frozenset({FactOrigin.MODEL}),
    )


def test_the_identifiers_read_are_those_of_a_contact_s_kinds_the_patterns_missed() -> None:
    """`read_identifiers`: what the language model read, or a person added, of a kind a contact
    carries; not a meter number or an IBAN (no contact's kinds), none a person
    rejected, none the patterns or a code found."""

    def fact(
        kind: IdentifierKind, value: str, origin: FactOrigin, state: FactState = FactState.FOUND
    ) -> DocumentFact:
        return DocumentFact(
            kind=kind, value=value, role=role_of(kind), origins=frozenset({origin}), state=state
        )

    customer = fact(IdentifierKind.CUSTOMER_NUMBER, "12345", FactOrigin.MODEL)
    added = fact(IdentifierKind.CONTRACT_NUMBER, "V12345", FactOrigin.PERSON, FactState.ADDED)
    others = [
        fact(IdentifierKind.METER_NUMBER, "12345", FactOrigin.MODEL),
        fact(*IBAN, FactOrigin.MODEL),
        fact(IdentifierKind.PERSONNEL_NUMBER, "12345", FactOrigin.MODEL, FactState.REJECTED),
        fact(IdentifierKind.CUSTOMER_NUMBER, "54321", FactOrigin.PATTERN),
    ]
    assert {IdentifierKind.METER_NUMBER, IdentifierKind.IBAN}.isdisjoint(CONTACT_KINDS)
    assert read_identifiers([customer, *others, added]) == {
        customer.key: customer,
        added.key: added,
    }


def test_a_person_s_number_never_comes_in_under_another_kind() -> None:
    """The tax ID the patterns found, or a user's number, given as a customer number."""
    text = "Steuer-ID 86 095 742 001\nKundennummer 86095742001\nMitglied 123FK456789"
    tax = (IdentifierKind.TAX_ID, "86095742001")
    child = (IdentifierKind.CHILD_BENEFIT_NUMBER, "123FK456789")
    refused = check(
        text,
        read("customer_number", "86095742001", "contact", "Kundennummer 86095742001"),
        frozenset({tax}),
    )
    assert isinstance(refused, Reason) and refused.code is ReasonCode.FACT_OF_A_PERSON
    member = check(
        text,
        read("contract_number", "123FK456789", "target", "Mitglied 123FK456789"),
        frozenset({child}),
    )
    assert isinstance(member, Reason) and member.code is ReasonCode.FACT_OF_A_PERSON


def test_the_day_of_a_letter_needs_its_letter() -> None:
    text = "Musterstadt, 20.06.2026\nIhr Schreiben vom 18.06.2026"
    dated = check(text, read("letter_date", "2026-06-20", "refers", "Musterstadt, 20.06.2026"))
    assert isinstance(dated, Reason) and dated.code is ReasonCode.QUOTE_WITHOUT_VALUE
    letter = check(
        text, read("letter_date", "2026-06-18", "refers", "Ihr Schreiben vom 18.06.2026")
    )
    assert isinstance(letter, DocumentFact)
    week = check(text, read("letter_date", "2026-W25-4", "refers", "Ihr Schreiben vom 18.06.2026"))
    assert isinstance(week, Reason)


def test_a_criterion_finds_a_fact_by_its_parts() -> None:
    fact = DocumentFact(
        kind=IdentifierKind.INVOICE_NUMBER,
        value="R20260815",
        role=FactRole.OWN,
        origins=frozenset({FactOrigin.PATTERN}),
    )
    tokens = fact_tokens([fact])
    kind = IdentifierKind.INVOICE_NUMBER
    for criterion in (
        FactCriterion.written(kind, "R-2026-0815", FactRole.OWN),
        FactCriterion.written(kind, "r 2026 0815", None),
        FactCriterion(kind, role=FactRole.OWN),
        FactCriterion(kind),
        FactCriterion(role=FactRole.OWN),
    ):
        assert criterion.token in tokens
    assert FactCriterion(role=FactRole.REFERS).token not in tokens
    assert fact_tokens([replace(fact, state=FactState.REJECTED)]) == frozenset()
    for wrong in ({}, {"value": "4711"}):
        with pytest.raises(ValidationError):
            FactCriterion(**wrong)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        FactCriterion.written(IdentifierKind.IBAN, "DE00", None)


@pytest.mark.parametrize(
    ("evidence", "reason"),
    [
        (None, ReasonCode.QUOTE_MISSING),
        ("  ", ReasonCode.QUOTE_MISSING),
        ("Kundennummer 99999", ReasonCode.QUOTE_NOT_IN_TEXT),
        ("Bitte überweisen Sie auf", ReasonCode.QUOTE_WITHOUT_VALUE),
        ("auf DE02 1203 0000 0000 2020 51", None),
    ],
)
def test_a_quote_shows_the_value_in_the_text(
    evidence: str | None, reason: ReasonCode | None
) -> None:
    """What the facts and the holders a reader gives are checked by alike."""
    found = quote_reason(normalise(TEXT), evidence, *IBAN)
    assert (found.code if found else None) is reason
