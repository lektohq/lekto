"""The kinds of identifiers Lekto knows, one type each (`TYPES`), and what follows from them:
the kinds of contacts, of persons and those that may name a user, and the comparable form of
a value."""

from collections.abc import Mapping

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers.base import (
    MAX_IDENTIFIER_VALUE,
    Capability,
    HolderRule,
    IdentifierKind,
    IdentifierType,
    is_date,
)
from lekto.core.domain.identifiers.child_benefit_number import ChildBenefitNumber
from lekto.core.domain.identifiers.contract_number import ContractNumber
from lekto.core.domain.identifiers.customer_number import CustomerNumber
from lekto.core.domain.identifiers.email_address import EmailAddress
from lekto.core.domain.identifiers.email_domain import EmailDomain
from lekto.core.domain.identifiers.file_reference import FileReference
from lekto.core.domain.identifiers.health_insurance_number import HealthInsuranceNumber
from lekto.core.domain.identifiers.iban import Iban
from lekto.core.domain.identifiers.invoice_number import InvoiceNumber
from lekto.core.domain.identifiers.letter_date import LetterDate
from lekto.core.domain.identifiers.license_plate import LicensePlate
from lekto.core.domain.identifiers.meter_number import MeterNumber
from lekto.core.domain.identifiers.order_number import OrderNumber
from lekto.core.domain.identifiers.personnel_number import PersonnelNumber
from lekto.core.domain.identifiers.social_security_number import SocialSecurityNumber
from lekto.core.domain.identifiers.tax_id import TaxId
from lekto.core.domain.reasons import ReasonCode, because

TYPES: Mapping[IdentifierKind, IdentifierType] = {
    item.kind: item
    for item in (
        Iban(),
        CustomerNumber(),
        PersonnelNumber(),
        EmailDomain(),
        TaxId(),
        SocialSecurityNumber(),
        HealthInsuranceNumber(),
        EmailAddress(),
        ContractNumber(),
        MeterNumber(),
        LicensePlate(),
        InvoiceNumber(),
        OrderNumber(),
        FileReference(),
        LetterDate(),
        ChildBenefitNumber(),
    )
}
"""Every kind's type (a test holds that none is missing)."""


MERGED_KINDS: Mapping[str, IdentifierKind] = {
    "our_reference": IdentifierKind.FILE_REFERENCE,
    "claim_number": IdentifierKind.FILE_REFERENCE,
    "ticket_number": IdentifierKind.FILE_REFERENCE,
    "credit_note_number": IdentifierKind.INVOICE_NUMBER,
}
"""The names of kinds Lekto knew before that are another kind now (revision 0095), each with that
kind: a stored name of one (a language model's answer read again) means the new kind
(`kind_named`)."""


def kind_named(name: str) -> IdentifierKind | None:
    """The kind a stored name means: the kind of that name, or the one a merged kind became
    (`MERGED_KINDS`); None for a name Lekto does not know, a kind it no longer knows too."""
    if name in IdentifierKind:
        return IdentifierKind(name)
    return MERGED_KINDS.get(name)


def kinds_with(capability: Capability) -> tuple[IdentifierKind, ...]:
    """The kinds with `capability`, in the catalog's order."""
    return tuple(kind for kind, item in TYPES.items() if item.has(capability))


CONTACT_KINDS = frozenset(kinds_with(Capability.IDENTIFIES_CONTACT))
"""The kinds a contact's identifiers have (customer, contract, personnel number, e-mail
domain)."""
TARGET_KINDS = frozenset(kinds_with(Capability.NAMES_TARGET))
"""The kinds that name what a document is about: a contract, a meter, a vehicle, an employment,
the customer relationship."""
DATING_KINDS = frozenset(kinds_with(Capability.DATES_DOCUMENT))
"""The kinds that tell the day of another document ("Ihr Schreiben vom")."""
WEBSITE_KINDS = frozenset(kind for kind, item in TYPES.items() if item.website)
"""The kinds whose value is where a contact's website is: a domain."""
HOLDER_KINDS = frozenset(kind for kind, item in TYPES.items() if item.holder is not None)
"""The kinds of facts that have a holder (`holders`); the others have none."""
BOOKED_HOLDER_KINDS = frozenset(
    kind for kind, item in TYPES.items() if item.holder is HolderRule.BOOKINGS
)
"""The kinds with a holder only where they stand in bookings (`holders.booking_holder`):
without one they are the document's contact's."""
MODEL_HOLDER_KINDS = frozenset(kind for kind, item in TYPES.items() if item.holder_from_model)
"""The kinds whose holder the language model is asked for; the others' the rule tells alone."""
LEARNED_KINDS = frozenset(kind for kind, item in TYPES.items() if item.learned)
"""The kinds training learns at a contact (not the e-mail domain: entered by hand only)."""
PERSON_KINDS = frozenset(kind for kind, item in TYPES.items() if item.for_persons)
"""The kinds a person's identifiers have."""
NAMING_KINDS = frozenset(kind for kind, item in TYPES.items() if item.names_user)
"""The kinds of numbers that may name the user they belong to: a contact's customer, contract
or personnel number; read alike, a meter number or a licence plate, which no contact
carries (`reading.identifiers_from`)."""
PERSON_ONLY_KINDS = frozenset(kinds_with(Capability.OF_PERSON))
"""The kinds only a person has (not the IBAN: a contact has one too, though no longer as its
identifier): only admins and that person see such a fact (`document_facts.person_only`)."""


def type_of(kind: IdentifierKind) -> IdentifierType:
    return TYPES[kind]


def normalise_identifier(kind: IdentifierKind, raw: str) -> str:
    """The comparable form of an identifier (`IdentifierType.normalise`): numbers without
    spaces and separators in upper case (an IBAN with a valid check sum, a personnel number
    without leading zeros, a person's number with a valid check digit), a domain or an e-mail
    address in lower case; ValidationError if `raw` is none of its kind, or a date where a
    number is meant (`is_date`: whoever read it, a pattern or the language model), or longer
    than `MAX_IDENTIFIER_VALUE`."""
    if len(raw) > MAX_IDENTIFIER_VALUE:
        raise ValidationError(because(ReasonCode.INPUT_TOO_LONG, max=MAX_IDENTIFIER_VALUE))
    if kind is not IdentifierKind.LETTER_DATE and is_date(raw):
        raise ValidationError(because(ReasonCode.NOT_OF_KIND, kind=kind.value, value=raw))
    return TYPES[kind].normalise(raw)


def catalog() -> dict[str, dict[str, bool | list[str]]]:
    """The kinds and whose they are, for the OpenAPI document (`x-identifier-kinds`), as
    `GET /fact-kinds` names them: `contact` (a contact's value may stand as it), `person`,
    `at_contact` (a contact carries it as an identifier), `names_user`, `person_only` and the
    `capabilities` in their order."""
    return {
        kind.value: {
            "contact": item.for_contacts,
            "person": item.for_persons,
            "at_contact": item.has(Capability.IDENTIFIES_CONTACT),
            "names_user": item.names_user,
            "person_only": item.has(Capability.OF_PERSON),
            "capabilities": [value.value for value in Capability if item.has(value)],
        }
        for kind, item in TYPES.items()
    }
