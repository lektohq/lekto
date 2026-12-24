"""Identifiers: normalised, found in a text after their labels, learned at contacts.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from dataclasses import replace

import pytest

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.identifiers import (
    CONTACT_KINDS,
    NAMING_KINDS,
    PERSON_KINDS,
    TYPES,
    Candidate,
    Confirmed,
    Identifier,
    IdentifierKind,
    IdentifierSource,
    KeyIndex,
    catalog,
    ibans_written,
    identifiers_from,
    identifiers_in,
    matches,
    mine_identifiers,
    normalise_identifier,
    seen_by,
)
from lekto.core.domain.identifiers.registry import LEARNED_KINDS
from lekto.core.domain.ids import ContactId, SpaceId, TagId, UserId, new_id
from tests import builders
from tests.person_numbers import social_security_number

IBAN = IdentifierKind.IBAN
CUSTOMER = IdentifierKind.CUSTOMER_NUMBER
PERSONNEL = IdentifierKind.PERSONNEL_NUMBER
DOMAIN = IdentifierKind.EMAIL_DOMAIN
METER = IdentifierKind.METER_NUMBER
TAX = IdentifierKind.TAX_ID
SOCIAL = IdentifierKind.SOCIAL_SECURITY_NUMBER
HEALTH = IdentifierKind.HEALTH_INSURANCE_NUMBER
ADDRESS = IdentifierKind.EMAIL_ADDRESS
OWN_IBAN = "DE02120300000000202051"
THEIR_IBAN = "DE89370400440532013000"

LETTER = """\
# Stadtwerke Musterstadt GmbH
USt-IdNr.: DE123456789 Steuernummer 12/345/67890
Kundennummer: 4711-0815 · Vertragsnummer 123 456 789
IBAN DE89 3704 0044 0532 0130 00 BIC COBADEFFXXX
privat 12345678, August 2026
Fragen? service@stadtwerke-musterstadt.de oder www.stadtwerke-musterstadt.de
Ihre Adresse: max.nord@gmail.com
| Kd.-Nr. | K-77881 |
"""


@pytest.mark.parametrize(
    ("kind", "raw", "value"),
    [
        (IBAN, "de89 3704 0044 0532 0130 00", THEIR_IBAN),
        (IBAN, "NO93 8601 1117 947", "NO9386011117947"),  # the shortest
        (IBAN, "MT84 MALT 0110 0001 2345 MTLC AST0 01S", "MT84MALT011000012345MTLCAST001S"),
        (CUSTOMER, "K-778.81/2", "K778812"),
        (PERSONNEL, "00012345", "12345"),  # one number with or without leading zeros
        (PERSONNEL, "12-345", "12345"),
        (PERSONNEL, "0815", "815"),
        (PERSONNEL, "A-4711", "A4711"),
        (DOMAIN, "Service@Stadtwerke.example", "stadtwerke.example"),
        (DOMAIN, "https://www.stadtwerke.example/kontakt", "stadtwerke.example"),
        (DOMAIN, "yahoo.stadtwerke.example", "yahoo.stadtwerke.example"),  # no free mail
        (DOMAIN, "gmx-shop.example", "gmx-shop.example"),
    ],
)
def test_identifiers_are_normalised(kind: IdentifierKind, raw: str, value: str) -> None:
    assert normalise_identifier(kind, raw) == value


@pytest.mark.parametrize(
    ("kind", "raw"),
    [
        (IBAN, "DE89 3704 0044 0532 0130 01"),  # check sum
        # The check sum fits, but the length or the country does not.
        (IBAN, "DE54 3704 0044 0532 0130 001"),
        (IBAN, "RF18 5390 0754 7034"),  # a creditor reference (ISO 11649)
        (IBAN, "NR03 1234 5678 9012"),
        (CUSTOMER, "Musterkunde"),  # no digit
        (CUSTOMER, "12"),
        (PERSONNEL, "12"),
        (PERSONNEL, "000"),
        (PERSONNEL, "Muster"),
        (DOMAIN, "keine domain"),
        # free mail: anyone can have an address there
        (DOMAIN, "gmail.com"),
        (DOMAIN, "https://www.gmx.com/mail"),
        (DOMAIN, "yahoo.co.uk"),
        (DOMAIN, "outlook.com.br"),
        (DOMAIN, "orange.fr"),
    ],
)
def test_what_is_no_identifier(kind: IdentifierKind, raw: str) -> None:
    with pytest.raises(ValidationError):
        normalise_identifier(kind, raw)


def test_identifiers_in_a_letter() -> None:
    assert identifiers_in(LETTER) == {
        (IBAN, THEIR_IBAN),
        (CUSTOMER, "47110815"),
        # A kind of its own: the contract number. VAT ID and tax number are no facts.
        (IdentifierKind.CONTRACT_NUMBER, "123456789"),
        (CUSTOMER, "K77881"),
        (DOMAIN, "stadtwerke-musterstadt.de"),
        (IdentifierKind.EMAIL_ADDRESS, "service@stadtwerke-musterstadt.de"),
        (IdentifierKind.EMAIL_ADDRESS, "max.nord@gmail.com"),
    }


@pytest.mark.parametrize(
    "text",
    [
        "IBAN DE89 3704 0044 0532 0130 00",
        "IBAN: DE 89 3704 0044 0532 0130 00\nBank Musterstadt",  # the country apart
        "DE89370400440532013000",
    ],
)
def test_an_iban_however_it_is_grouped(text: str) -> None:
    assert identifiers_in(text) == {(IBAN, THEIR_IBAN)}


@pytest.mark.parametrize("text", ["de 12 Seiten 2026 bis 2030", "DE 89 3704 0044 0532 0130 01"])
def test_no_iban_without_its_check_sum(text: str) -> None:
    assert IBAN not in {kind for kind, _ in identifiers_in(text)}


@pytest.mark.parametrize(
    "text",
    [
        "Verwendungszweck RF18 5390 0754 7034",  # a creditor reference
        "Vertrags-NR03 1234 5678 9012",
        "Konto DE54 3704 0044 0532 0130 001",  # one place too many
    ],
)
def test_no_iban_without_its_country_and_length(text: str) -> None:
    assert IBAN not in {kind for kind, _ in identifiers_in(text)}


@pytest.mark.parametrize(
    "text",
    [
        "IBAN DEO2 1203 0000 0000 2020 51",  # in the check digits
        "IBAN DE02 12O3 OOOO OOOO 2O2O 51",  # in the account
        "DEO212O3OOOOOOOO2O2O51",
    ],
)
def test_a_zero_read_as_o_is_a_zero_in_an_iban_where_the_check_sum_then_fits(text: str) -> None:
    assert identifiers_in(text) == {(IBAN, "DE02120300000000202051")}


def test_an_o_makes_no_iban_whose_check_sum_still_fails_nor_one_typed() -> None:
    assert IBAN not in {kind for kind, _ in identifiers_in("IBAN DEO2 1203 0000 0000 2020 52")}
    with pytest.raises(ValidationError):
        normalise_identifier(IBAN, "DEO2 1203 0000 0000 2020 51")


def test_an_iban_ends_where_its_country_says() -> None:
    assert identifiers_in("IBAN DE89 3704 0044 0532 0130 00 1234 Sparkasse") == {(IBAN, THEIR_IBAN)}


def test_what_is_written_as_an_iban_tells_its_place_and_whether_its_check_sum_fits() -> None:
    """The one whose check sum fails stands there too, without a value: the check of a vision
    language model's reading looks for it (`vision_check`)."""
    text = "iban de89 3704 0044 0532 0130 01 1234 bank, de02 12o3 0000 0000 2020 51, de123456789"
    assert list(ibans_written(text)) == [((5, 32), None), ((44, 71), OWN_IBAN.lower())]
    assert text[5:32] == "de89 3704 0044 0532 0130 01"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        (" Personalnummer     : 00012345        Druckdatum    : 15.07.2026", "12345"),
        ("Arbeitnehmerin: Erika Musterfrau · Personalnummer 4711 · Steuerklasse 1", "4711"),
        ("Pers.-Nr. 0815", "815"),
        ("PersNr: 123", "123"),
        ("Personal-Nr. 12-345", "12345"),
        ("Mitarbeiter-Nr. A-4711", "A4711"),
        ("Employee ID: 99881", "99881"),
    ],
)
def test_a_personnel_number_after_its_label(text: str, value: str) -> None:
    assert identifiers_in(text) == {(PERSONNEL, value)}


def test_a_number_ends_with_its_column() -> None:
    # A statement's line as the parser sets it: columns apart by two spaces or more.
    line = " 05.06.   Stadtwerke Musterstadt   Abschlag Juni Kd-Nr. 40012345        -86,00"
    assert identifiers_in(line) == {(CUSTOMER, "40012345")}
    # The label in one column, its value in the next; a value's words in running text.
    assert identifiers_in("Kundennummer        40012345\nZähler") == {(CUSTOMER, "40012345")}
    assert identifiers_in("Kundennummer: DE 4711 0815") == {(CUSTOMER, "DE47110815")}


def test_a_number_ends_with_its_line() -> None:
    # The next line begins with digits: a statement's next booking, a form's next numbered line.
    statement = "Lastschrift FernNetz\nVertragsnr. 40012345-01\n17.03.25 17.03.25 Kartenzahlung"
    assert identifiers_in(statement) == {(IdentifierKind.CONTRACT_NUMBER, "4001234501")}
    certificate = "Kundennummer 21/150/04711\n3. Bruttoarbeitslohn 62.180,00"
    assert identifiers_in(certificate) == {(CUSTOMER, "2115004711")}
    printout = "RECHNUNGSNR.  : R-2024-0277\n12347 MUSTERSTADT"
    assert identifiers_in(printout) == {(IdentifierKind.INVOICE_NUMBER, "R20240277")}
    # The label at the end of one line, its value on the next.
    assert identifiers_in("Kundennummer:\n40012345") == {(CUSTOMER, "40012345")}
    # An IBAN broken in running text stays whole: its first line alone is none.
    assert identifiers_in("auf unser Konto DE89 3704 0044\n0532 0130 00.") == {(IBAN, THEIR_IBAN)}


@pytest.mark.parametrize(
    "text",
    [
        "Kundennr.: 40012345 Tel.1: 06221 123456",
        "Kundennr.: 40012345 Tel.1 06221 123456",
        "Kundennr.: 40012345 Fax2: 06221 123457",
    ],
)
def test_a_number_ends_before_the_next_label(text: str) -> None:
    # A label with a digit beside the value is none of its words: an abbreviation, a word
    # before a colon.
    assert identifiers_in(text) == {(CUSTOMER, "40012345")}


def test_a_number_ends_with_its_table_cell() -> None:
    row = "| 18.03. | Lastschrift Musterfunk KdNr 5550-1234 | -44,99 EUR |"
    assert identifiers_in(row) == {(CUSTOMER, "55501234")}


def test_digits_before_a_colon_still_belong_to_the_number() -> None:
    text = "Kundennummer: 012 345 6789 0: USt-IdNr."
    assert identifiers_in(text) == {(CUSTOMER, "01234567890")}


@pytest.mark.parametrize(
    "text",
    [
        # A table's header, the next line its first row: an address, not the value.
        "Personal-Nr. Versicherungs-Nr.\nMusterstraße 12 12345 Musterstadt",
        "Deine Kundennummer Rechnungsdatum R123456789",
        "Kundennummer Seite 1",
        "Zählernummer Stand 1",
    ],
)
def test_a_word_of_the_text_is_no_value(text: str) -> None:
    assert identifiers_in(text) == set()


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        (
            "Vorgangs-Nr.: ABCD 00123456789 Übertrag:",
            IdentifierKind.FILE_REFERENCE,
            "ABCD00123456789",
        ),
        ("Unser Zeichen: SD-H/kr 2611", IdentifierKind.FILE_REFERENCE, "SDHKR2611"),
        ("Kundennummer: K 4711", CUSTOMER, "K4711"),
    ],
)
def test_a_value_may_begin_with_a_short_group_of_letters(
    text: str, kind: IdentifierKind, value: str
) -> None:
    assert identifiers_in(text) == {(kind, value)}


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        (
            "Ihre Schaden-Nummer lautet 12-34-567/890123-X.",
            IdentifierKind.FILE_REFERENCE,
            "1234567890123X",
        ),
        ("Ihre Personalnummer lautet: 4711. Bitte", PERSONNEL, "4711"),
        ("Die Vertragsnummer ist 12345.", IdentifierKind.CONTRACT_NUMBER, "12345"),
        ("Your customer number is 4711.", CUSTOMER, "4711"),
    ],
)
def test_a_value_in_a_sentence_after_its_verb(text: str, kind: IdentifierKind, value: str) -> None:
    assert identifiers_in(text) == {(kind, value)}


@pytest.mark.parametrize(
    ("kind", "raw"),
    [
        (PERSONNEL, "14.03.2019"),
        (PERSONNEL, "Nov 2023"),
        (PERSONNEL, "November 2023"),
        (PERSONNEL, "Sept. 23"),
        (CUSTOMER, "März 2024"),
        (CUSTOMER, "2016-01-25"),
        (IdentifierKind.CONTRACT_NUMBER, "07.05.19"),
    ],
)
def test_a_date_is_never_a_number(kind: IdentifierKind, raw: str) -> None:
    with pytest.raises(ValidationError):
        normalise_identifier(kind, raw)


def test_what_only_looks_like_a_date_is_a_number() -> None:
    contract = IdentifierKind.CONTRACT_NUMBER
    assert normalise_identifier(contract, "12.345.678/9") == "123456789"
    assert normalise_identifier(contract, "12.34.5678") == "12345678"  # no month 34
    # A word that begins like a month is none, nor a number after it a year.
    assert normalise_identifier(CUSTOMER, "MAR1234") == "MAR1234"
    assert normalise_identifier(CUSTOMER, "Mark 2024") == "MARK2024"
    assert identifiers_in("Vertragsnummer: SEPA 1234\nKundennummer: MAIN 4711") == {
        (IdentifierKind.CONTRACT_NUMBER, "SEPA1234"),
        (CUSTOMER, "MAIN4711"),
    }
    assert normalise_identifier(IdentifierKind.LETTER_DATE, "18.06.2026") == "2026-06-18"


@pytest.mark.parametrize(
    "text",
    [
        "Personalnummer: 14.03.2019",
        "Personal-Nr. Nov 2023",
        "Dies ist die Service-PIN für die Kundennummer XXXXXX123 zum Brief",
        "Kundennummer ****4711",
        "Bank name Muster Bank Routing number 123456789 Account number 12345678901234567",
        "Account number 12345678901234567 SWIFT code MUSTUS6S",
        "Versicherungsschein-Nr. 12345 Musterstadt",  # the postcode on the next line
        "Versicherungsnummer DV0124 Musterstadt",
        "Zählernummer 1.8.0 (Bezug) kWh 2.8.0 (Lieferung) kWh",
        "Vertragsnummer 332",
        "Vertragskonto bei Muster",
        # A label that is no whole word.
        "Ihre Kundennummern 2024 bis 2025",
        "Customer notes 2024",
        "Personalnummern 00123 und 00124",
    ],
)
def test_what_a_reader_takes_for_a_number_but_is_none(text: str) -> None:
    assert identifiers_in(text) == set()


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        # A booking adds the invoice after a slash: the customer number ends before it.
        (
            "Musterfunk GmbH Kundennummer 4711000815/RG 12345678 90 vom 19.11.21",
            CUSTOMER,
            "4711000815",
        ),
        ("Your account number: 4711-0815", CUSTOMER, "47110815"),
        (
            "Die Vertragsnummer bei Muster24 lautet 123/456789-X-01\n2. Kabelvertrag",
            IdentifierKind.CONTRACT_NUMBER,
            "123456789X01",
        ),
        ("Die Vertragsnummer bei Muster ist 12345.", IdentifierKind.CONTRACT_NUMBER, "12345"),
        ("Vertragsnummer: AB1234", IdentifierKind.CONTRACT_NUMBER, "AB1234"),
        ("Versicherungsschein-Nr. 123/456789-X-01", IdentifierKind.CONTRACT_NUMBER, "123456789X01"),
        ("Zählernummer: 1ABC0123456789", IdentifierKind.METER_NUMBER, "1ABC0123456789"),
    ],
)
def test_a_number_read_where_a_reader_went_wrong_before(
    text: str, kind: IdentifierKind, value: str
) -> None:
    assert identifiers_in(text) == {(kind, value)}


def test_no_personnel_number_without_label_or_value() -> None:
    assert identifiers_in("Supers Nr 4711, Nummer 12345") == set()
    assert identifiers_in("Personalnummer: siehe oben; Personalnummer 12") == set()


def test_a_key_index_tells_what_a_found_key_is_without_comparing_each() -> None:
    """`KeyIndex.matching` agrees with `matches`: a customer number is found as a contract
    number of its value, a domain as its subdomain, nothing else."""
    domain = Identifier(DOMAIN, "stadtwerke.example")
    customer = Identifier(CUSTOMER, "4711")
    iban = Identifier(IdentifierKind.IBAN, "DE02120300000000202051")
    index = KeyIndex((item, item.value) for item in (domain, customer, iban))
    found = [
        (DOMAIN, "stadtwerke.example"),
        (DOMAIN, "service.stadtwerke.example"),
        (DOMAIN, "neue-stadtwerke.example"),
        (CUSTOMER, "4711"),
        (IdentifierKind.CONTRACT_NUMBER, "4711"),
        (CUSTOMER, "47110"),
        (IdentifierKind.IBAN, "DE02120300000000202051"),
        (IdentifierKind.INVOICE_NUMBER, "DE02120300000000202051"),
    ]
    for key in found:
        expected = [item.value for item in (domain, customer, iban) if matches(item, key)]
        assert index.matching(key) == expected, key
    assert index.matching((DOMAIN, "example")) == []
    # A contract number entered as such is not a customer number.
    contract = KeyIndex([(Identifier(IdentifierKind.CONTRACT_NUMBER, "4711"), "contract")])
    assert contract.matching((CUSTOMER, "4711")) == []
    assert contract.matching((IdentifierKind.CONTRACT_NUMBER, "4711")) == ["contract"]


def test_a_domain_stands_for_its_subdomains() -> None:
    domain = Identifier(DOMAIN, "stadtwerke.example")
    assert matches(domain, (DOMAIN, "service.stadtwerke.example"))
    assert not matches(domain, (DOMAIN, "neue-stadtwerke.example"))
    assert not matches(Identifier(CUSTOMER, "4711"), (CUSTOMER, "47110"))


def test_training_learns_what_only_one_contacts_documents_carry() -> None:
    utility, bank = ContactId(new_id()), ContactId(new_id())
    theirs, shared = (CUSTOMER, "88770011"), (CUSTOMER, "11223344")
    contract = (IdentifierKind.CONTRACT_NUMBER, "4711")
    learned = mine_identifiers(
        [
            Confirmed(utility, None, frozenset({theirs, shared, (IBAN, THEIR_IBAN)})),
            Confirmed(utility, None, frozenset({theirs, shared, (IBAN, THEIR_IBAN), contract})),
            Confirmed(bank, None, frozenset({shared, (METER, "1ESY1234567")})),
            Confirmed(bank, None, frozenset({shared, (METER, "1ESY1234567")})),
        ]
    )
    # The shared number stands at both, the contract number only once; IBANs and meter numbers
    # are no contact's identifiers.
    assert learned == {utility: [Identifier(*theirs, IdentifierSource.LEARNED)]}


def test_a_document_without_contact_or_a_taken_value_keeps_it_from_being_learned() -> None:
    utility = ContactId(new_id())
    found = frozenset({(CUSTOMER, "88770011")})
    theirs, unknown = Confirmed(utility, None, found), Confirmed(None, None, found)
    assert mine_identifiers([theirs, theirs, unknown]) == {}
    assert mine_identifiers([theirs, theirs], taken=found) == {}


def test_a_learned_identifier_points_to_the_topic_all_its_documents_carry() -> None:
    employer = ContactId(new_id())
    work, health = TagId(new_id()), TagId(new_id())
    number, policy, domain = (PERSONNEL, "4711"), (CUSTOMER, "KV-1"), (DOMAIN, "nord.example")
    learned = mine_identifiers(
        [
            Confirmed(employer, work, frozenset({number, domain})),
            Confirmed(employer, work, frozenset({number, domain})),
            Confirmed(employer, health, frozenset({policy, domain})),
            Confirmed(employer, health, frozenset({policy})),
            Confirmed(employer, None, frozenset({policy})),
        ]
    )
    # The domain is entered by hand only.
    assert learned == {
        employer: [
            Identifier(CUSTOMER, "KV-1", IdentifierSource.LEARNED),  # one without a topic
            Identifier(PERSONNEL, "4711", IdentifierSource.LEARNED, work),
        ]
    }


def test_a_contact_keeps_entered_learned_and_rejected_identifiers_apart() -> None:
    customer = Identifier(CUSTOMER, "88770011")
    domain = Identifier(DOMAIN, "stadtwerke.example")
    contract = Identifier(IdentifierKind.CONTRACT_NUMBER, "C-0815")
    contact = builders.contact("Stadtwerke", identifiers=[customer])
    contact.set_learned([domain, contract, customer])
    assert [(item.kind, item.source) for item in contact.identifiers] == [
        (CUSTOMER, IdentifierSource.MANUAL),
        (DOMAIN, IdentifierSource.LEARNED),
        (IdentifierKind.CONTRACT_NUMBER, IdentifierSource.LEARNED),
    ]
    # Taking over a learned one, rejecting another.
    contact.set_identifiers([customer, contract], rejected=[domain])
    assert [(item.kind, item.source) for item in contact.identifiers] == [
        (CUSTOMER, IdentifierSource.MANUAL),
        (IdentifierKind.CONTRACT_NUMBER, IdentifierSource.MANUAL),
        (DOMAIN, IdentifierSource.REJECTED),
    ]
    assert [item.kind for item in contact.evidence()] == [CUSTOMER, IdentifierKind.CONTRACT_NUMBER]
    # Training does not bring a rejected one back; entering it by hand does.
    contact.set_learned([domain])
    assert contact.identifiers[-1].source is IdentifierSource.REJECTED
    contact.set_identifiers([domain])
    assert [(item.kind, item.source) for item in contact.identifiers] == [
        (DOMAIN, IdentifierSource.MANUAL)
    ]
    assert contact.drop_identifier(domain.key)
    assert contact.identifiers == []


def test_one_identifier_is_entered_rejected_and_corrected_beside_the_others() -> None:
    customer = Identifier(CUSTOMER, "88770011")
    domain = Identifier(DOMAIN, "stadtwerke.example")
    contact = builders.contact("Stadtwerke", identifiers=[customer])
    contact.set_learned([domain])

    def held() -> dict[str, IdentifierSource]:
        return {item.value: item.source for item in contact.identifiers}

    contact.reject_identifier(domain.key)
    assert held() == {
        customer.value: IdentifierSource.MANUAL,
        domain.value: IdentifierSource.REJECTED,
    }
    contact.enter_identifier(domain)
    assert set(held().values()) == {IdentifierSource.MANUAL}
    with pytest.raises(ConflictError):
        contact.reject_identifier(domain.key)
    contact.correct_identifier(customer.key, (CUSTOMER, "88770012"))
    assert held() == {
        domain.value: IdentifierSource.MANUAL,
        "88770012": IdentifierSource.MANUAL,
        customer.value: IdentifierSource.REJECTED,
    }


def test_a_corrected_number_keeps_whose_it_is() -> None:
    """A learned one stays learned, with its user and spaces; one entered by hand already is not
    learned instead."""
    user, space = UserId(new_id()), SpaceId(new_id())
    learned = Identifier(CUSTOMER, "K1", IdentifierSource.LEARNED, None, user, frozenset({space}))
    entered = Identifier(CUSTOMER, "K3")
    contact = builders.contact("Stadtwerke", identifiers=[entered])
    contact.set_learned([learned])
    contact.correct_identifier(learned.key, (CUSTOMER, "K2"))
    assert contact.evidence() == [entered, replace(learned, value="K2")]
    contact.correct_identifier((CUSTOMER, "K2"), entered.key)
    assert contact.evidence() == [entered]


def test_a_learned_number_belongs_to_whom_all_its_documents_surely_belong() -> None:
    """A customer or personnel number gets the user every document of it is surely
    theirs alone; what is learned notes the spaces of its documents."""
    employer = ContactId(new_id())
    erika, bob = UserId(new_id()), UserId(new_id())
    own, shared = SpaceId(new_id()), SpaceId(new_id())
    number = (PERSONNEL, "12345")

    def learn(*whose: frozenset[UserId]) -> list[Identifier]:
        documents = [
            Confirmed(employer, None, frozenset({number}), space, users)
            for space, users in zip((own, shared), whose, strict=True)
        ]
        return list(mine_identifiers(documents)[employer])

    assert learn(frozenset({erika}), frozenset({erika})) == [
        Identifier(
            PERSONNEL, "12345", IdentifierSource.LEARNED, None, erika, frozenset({own, shared})
        ),
    ]
    # Another user, both, or nobody surely: nobody's.
    for whose in (
        (frozenset({erika}), frozenset({bob})),
        (frozenset({erika}), frozenset({erika, bob})),
        (frozenset({erika}), frozenset()),
    ):
        assert [item.user_id for item in learn(*whose)] == [None]


def test_a_meter_number_is_not_learned() -> None:
    """A meter number is no contact's identifier, and training learns none."""
    insurer = ContactId(new_id())
    erika = UserId(new_id())
    own = SpaceId(new_id())
    meter = (METER, "1ESY1234567")
    documents = [Confirmed(insurer, None, frozenset({meter}), own, frozenset({erika}))] * 2
    assert mine_identifiers(documents) == {}


def test_who_sees_a_contacts_identifier() -> None:
    erika, bob = UserId(new_id()), UserId(new_id())
    own, other = SpaceId(new_id()), SpaceId(new_id())
    # The kinds a contact has (`CONTACT_KINDS`).
    public = Identifier(CUSTOMER, "K0815")
    hers = Identifier(CUSTOMER, "K4711", user_id=erika)
    contract = IdentifierKind.CONTRACT_NUMBER
    learned = Identifier(contract, "C-0815", IdentifierSource.LEARNED, learned_in=frozenset({own}))
    learned_hers = Identifier(
        PERSONNEL, "12345", IdentifierSource.LEARNED, None, erika, frozenset({own, other})
    )
    old = Identifier(DOMAIN, "alt.example", IdentifierSource.LEARNED)  # before 0040: no spaces
    rejected = Identifier(DOMAIN, "nord.example", IdentifierSource.REJECTED)
    seen = {
        name: [seen_by(item, user, spaces) for item in (public, hers, learned, learned_hers)]
        for name, user, spaces in (
            ("erika", erika, {own}),
            ("bob in her space", bob, {own}),
            ("bob", bob, {other}),
        )
    }
    assert seen == {
        "erika": [True, True, True, True],
        "bob in her space": [True, False, True, False],
        "bob": [True, False, False, False],
    }
    assert not seen_by(old, erika, {own, other})
    assert not seen_by(rejected, erika, {own})


def test_every_kind_has_its_type_and_says_whose_it_is() -> None:
    assert set(TYPES) == set(IdentifierKind)
    assert all(TYPES[kind].kind is kind for kind in IdentifierKind)
    contracts = {IdentifierKind.CONTRACT_NUMBER, METER, IdentifierKind.LICENSE_PLATE}
    contacts_values = {IBAN, CUSTOMER, PERSONNEL, DOMAIN} | contracts
    assert {kind for kind in IdentifierKind if TYPES[kind].for_contacts} == contacts_values
    # A contact carries only these as its identifiers; training learns all but the domain.
    contract = IdentifierKind.CONTRACT_NUMBER
    assert {CUSTOMER, contract, PERSONNEL, DOMAIN} == CONTACT_KINDS
    assert {CUSTOMER, contract, PERSONNEL} == LEARNED_KINDS
    assert {IBAN, TAX, SOCIAL, HEALTH, ADDRESS, IdentifierKind.CHILD_BENEFIT_NUMBER} == PERSON_KINDS
    assert {CUSTOMER, PERSONNEL} | contracts == NAMING_KINDS
    assert catalog()["customer_number"] == {
        "contact": True,
        "person": False,
        "at_contact": True,
        "names_user": True,
        "person_only": False,
        "capabilities": ["identifies_contact", "names_target"],
    }
    assert catalog()["meter_number"] == {
        "contact": True,
        "person": False,
        "at_contact": False,
        "names_user": True,
        "person_only": False,
        "capabilities": ["names_target"],
    }
    assert catalog()["tax_id"]["person_only"] is True


def test_candidates_of_any_reader_are_checked_and_weighed() -> None:
    """Without their place (a GiroCode's, in time a language model's), candidates are checked
    against their kind; a customer number that stands in a person's number found does not
    count."""
    social = social_security_number()
    found = identifiers_from(
        [
            Candidate(IBAN, "DE89 3704 0044 0532 0130 00"),
            Candidate(IBAN, "DE00 1234"),  # no IBAN: left out
            Candidate(SOCIAL, social),
            Candidate(CUSTOMER, social[:8]),
            Candidate(CUSTOMER, "K-4711"),
        ]
    )
    assert found == {
        (IBAN, THEIR_IBAN),
        (SOCIAL, social),
        (CUSTOMER, "K4711"),
    }
