"""What a kind of identifier is (`IdentifierType`), what a reader takes for one (`Candidate`),
and what the kinds share: separators between the characters of a number, a value after its
label.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-identifiers.md`.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.vocabulary import DATE_MONTH_WORDS

MAX_IDENTIFIER_VALUE = 200
"""Characters an identifier's value has at most, as written: at contacts and persons, as a
fact, a reference, an open identifier, in REST and MCP alike."""


# `.knowledge/architecture/fact-roles.md`
class IdentifierKind(StrEnum):
    """The kinds of identifiers, which are the kinds of facts too (`domain.document_facts`)."""

    IBAN = "iban"
    CUSTOMER_NUMBER = "customer_number"
    PERSONNEL_NUMBER = "personnel_number"  # an employee's number at the employer
    EMAIL_DOMAIN = "email_domain"  # of e-mail addresses and web addresses
    TAX_ID = "tax_id"  # the German tax ID of a person (steuerliche Identifikationsnummer)
    SOCIAL_SECURITY_NUMBER = "social_security_number"  # Renten-/Sozialversicherungsnummer
    HEALTH_INSURANCE_NUMBER = "health_insurance_number"  # Krankenversichertennummer
    EMAIL_ADDRESS = "email_address"  # a whole address, a person's
    CONTRACT_NUMBER = "contract_number"  # also policy, membership, loan numbers
    METER_NUMBER = "meter_number"  # Zählernummer
    LICENSE_PLATE = "license_plate"  # Kfz-Kennzeichen
    INVOICE_NUMBER = "invoice_number"  # also a credit note's
    ORDER_NUMBER = "order_number"  # Bestell-, Auftragsnummer
    # Aktenzeichen, Geschäftszeichen, "Unser Zeichen", claim, ticket and case numbers
    FILE_REFERENCE = "file_reference"
    LETTER_DATE = "letter_date"  # "Ihr Schreiben vom 18.06.2026": the day of that letter
    CHILD_BENEFIT_NUMBER = "child_benefit_number"  # Kindergeldnummer


type Key = tuple[IdentifierKind, str]
"""An identifier's kind and normalised value: what compares."""


# `.knowledge/architecture/fact-kinds-and-relation-sources.md`
class Capability(StrEnum):
    """What a kind does; the services ask the catalog for the kinds with one
    (`registry.kinds_with`), never for a kind by its name."""

    IDENTIFIES_CONTACT = "identifies_contact"  # tells the contact; a contact carries it
    NAMES_TARGET = "names_target"  # names what it is about: contract, meter, vehicle, employment
    LINKS_DOCUMENTS = "links_documents"  # the same value on several documents is one matter
    DATES_DOCUMENT = "dates_document"  # the day of another document
    OF_PERSON = "of_person"  # a person's alone: only admins and that person see it


class HolderRule(StrEnum):
    """How Lekto tells whose a number of a kind is (`holders.holders`)."""

    PLACE = "place"  # where it stands: the sender's line, a booking, a payee
    NAME = "name"  # its name: a domain that fits a contact's name
    BOOKINGS = "bookings"  # only where it stands in bookings; else the document's contact's


@dataclass(frozen=True)
class Candidate:
    """A value a reader takes for an identifier of `kind`, as it read it (`raw`), and where it
    stands in the text it read, if it tells (characters `start` to `end`). Readers are the
    patterns of each kind in a text (`IdentifierType.find`) and a GiroCode's IBAN; a language
    model could be one. Lekto checks each against its kind (`IdentifierType.normalise`) and
    weighs them together (`identifiers_from`)."""

    kind: IdentifierKind
    raw: str
    span: tuple[int, int] | None = None
    refers: bool = False  # after "Ihr", "Ihre", "your": the number of another's document


SEPARATORS = re.compile(r"[\s./-]+")
"""What may stand between the characters of a number as written."""
WRITTEN_SEPARATORS = r"[\s./\u00ad-]*"
"""Between the characters of a number as a text writes it: separators, also several (two
spaces, a line break and its indent of an OCR text) and soft hyphens, or none."""

_MONTHS = rf"(?:{'|'.join(sorted(map(re.escape, DATE_MONTH_WORDS), key=len, reverse=True))})\.?"
"""A month's name or its abbreviation as a whole word (`März`, `Nov.`); `SEPA`, `Main` or `Mark`
are none."""
_DATE = re.compile(
    rf"(?P<day>\d{{1,2}})[./-](?P<month>\d{{1,2}})[./-](?:\d{{4}}|\d{{2}})"
    rf"|\d{{4}}-(?P<iso_month>\d{{2}})-(?P<iso_day>\d{{2}})"
    rf"|{_MONTHS}\s*(?:(?:19|20)\d{{2}}|\d{{2}})"
)


def is_date(raw: str) -> bool:
    """Whether `raw` is a date and nothing else (`14.03.2019`, `2019-03-14`, `Nov 2023`): never
    a number, whatever its label."""
    found = _DATE.fullmatch(raw.strip().lower())
    if found is None:
        return False
    day, month = found["day"] or found["iso_day"], found["month"] or found["iso_month"]
    return day is None or (1 <= int(day) <= 31 and 1 <= int(month) <= 12)


MASKED = re.compile(r"X{3,}|\*")
"""A value with characters hidden (`XXXXXX123`, `****1234`), upper case: no number."""

_FILLER = r"(?:bei|beim|von|vom|für|fuer|der|des|zu|zum|zur|at|with|for)"
"""Words between a label and its verb ("Die Vertragsnummer bei Muster lautet 123"): never the
start of a value."""
_FIRST = (
    rf"(?:(?=[a-z./-]*\d)[a-z0-9][a-z0-9./-]*|(?!{_FILLER}(?![a-z0-9./-]))"
    r"[a-z]{1,4}(?:[./-][a-z]{1,4})*[./-]?(?![a-z0-9./-]))"
)
"""A value's first word: one with a digit, or short groups of letters (a prefix `DE`, `ABCD`,
a reference's initials `SD-H/kr`), not a street or another word of the text (`Musterstraße 12
12345` under "Versicherungs-Nr", `Rechnungsdatum` beside "Kundennummer"), nor a filler word
("bei", "von")."""
_FURTHER = r"(?![a-z]{2,}\.)(?=[a-z./-]*\d)(?!(?=[0-9./-]*[a-z])[a-z0-9./-]+:)[a-z0-9./-]+"
"""A further word of a value: one with a digit that is no label of its own, neither an
abbreviation (`Tel.1`) nor a word with letters before a colon (`Fax2:`); digits before a colon
still count (`012 345 6789 0:` read off a tax number)."""
_WORDS = rf"{_FIRST}(?: {_FURTHER})*"
_VERB = r"(?:lautet|lauten|ist|is)(?![a-z0-9])"
_BEFORE = rf"\.?\s*[:.]?\s*(?:(?:{_FILLER} [^\s:]+ (?={_VERB}))?{_VERB}\s*:?\s*)?"
"""Between a label and its value: a colon or a dot, and the verb of a sentence ("Ihre
Schaden-Nummer lautet 12-34-567/890123-X", "Your customer number is 4711"), also after a
filler and its word ("Die Vertragsnummer bei Muster lautet 123/456789-X-01")."""
# A label, then the value: its first word, and further words that hold a digit (`DE 123 456
# 789`, `123 456`), not the words after it (`DE123456789 Steuernummer`, `4711 Tel.1: 0621`).
VALUE = rf"(?![a-zäöüß]){_BEFORE}({_WORDS})"
"""A value after its label, the label a whole word as in `labelled`: "Kundennummern 2024" or
"Customer notes 2024" read no customer number."""


class IdentifierType:
    """One kind of identifier, all it knows in one place (each kind's module defines one, the
    registry lists them): what it does (`capabilities`), what the language model is told of it
    (`described`; None: the model does not read it), whose it is (`for_contacts`,
    `for_persons`), whether training learns it at a contact (`learned`), whether a contact's may
    name the user it belongs to (`names_user`), how its holder is told (`holder`), its
    comparable form (`normalise`), how it is found in a text (`find`), how a value of it may
    stand in one (`written`), when a found value is it (`matches`) and what a value of it
    implies (`implied`)."""

    kind: ClassVar[IdentifierKind]
    capabilities: ClassVar[frozenset[Capability]] = frozenset()
    described: ClassVar[str | None] = None
    for_contacts: ClassVar[bool] = False  # a contact's value may stand as it (seen by all)
    for_persons: ClassVar[bool] = False  # a person enters it in their profile
    learned: ClassVar[bool] = False  # training learns it at a contact (`IDENTIFIES_CONTACT`)
    names_user: ClassVar[bool] = False
    # One value for all of a contact's targets (a customer number): it relates no two targets
    # and names a series only where no other number of a target does.
    spans_targets: ClassVar[bool] = False
    website: ClassVar[bool] = False  # a value is where a contact's website is (a domain)
    holder: ClassVar[HolderRule | None] = None  # none: a number of no one in particular
    holder_from_model: ClassVar[bool] = False  # the language model is asked whose it is

    def has(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def normalise(self, raw: str) -> str:
        """The comparable form of `raw`; ValidationError, with the kind's reason, if it is none
        of the kind."""
        raise NotImplementedError

    def find(self, text: str) -> Iterator[Candidate]:
        """What `text` (as `evidence.normalise` makes it: lower case, whitespace collapsed)
        shows of the kind, unchecked."""
        return iter(())

    def written(self, value: str) -> str:
        """A pattern of how `value` may stand in a text, regardless of case: its characters with
        separators between them or none (`WRITTEN_SEPARATORS`), not within a longer word or
        number."""
        pattern = WRITTEN_SEPARATORS.join(re.escape(char) for char in value)
        return rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])"

    def matches(self, value: str, found: str) -> bool:
        """Whether a value found (normalised) is the identifier `value`."""
        return found == value

    def implied(self, value: str) -> Iterator[Key]:
        """The identifiers a value of the kind implies (an e-mail address its domain)."""
        return iter(())


def after_label(kind: IdentifierKind, label: re.Pattern[str], text: str) -> Iterator[Candidate]:
    """The values `label` (a pattern whose first group is the value) finds in `text`."""
    for match in label.finditer(text):
        yield Candidate(kind, match.group(1), match.span(1))


YOUR = r"(?P<your>(?:ihr(?:e[mnrs]?)?|your)\s+)?"
"""Before a label: the number belongs to the addressee's document ("Ihre Rechnung Nr.")."""
_JOINING = r"(?:vom|von|und|bis|am|an|zum|zur|datum|date|dated|from|of|and|to|per)"
"""Words that end a reference: what follows them is another value (a date, a second one)."""
_DATE_PART = r"\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})(?![a-z0-9])"
REFERENCE_VALUE = (
    rf"{_BEFORE}(?P<value>(?!{_JOINING}(?![a-z0-9])){_FIRST}"
    rf"(?:(?: [-/])? (?!{_JOINING}(?![a-z0-9]))(?!{_DATE_PART})"
    rf"(?:[a-z]{{1,3}} (?=[a-z./-]*\d))?{_FURTHER})*)"
)
"""A value after its label, as `VALUE`, where a short group of letters may stand between
parts with digits (an Aktenzeichen `4 C 123/26`), and parts may be joined by a dash or a slash
between spaces (`II 3 - 1234/26`); a joining word ("vom", "und", "Datum") or a date ends it."""
NUMBER_VALUE = rf"{_BEFORE}(?P<value>{_WORDS})"
"""`VALUE` with its group named."""
COMPOUND = r"[a-zäöüß]+"
"""Any word a label may end (`labelled`): "Bausparvertragsnummer", "Stromzählernummer"."""


def labelled(labels: str, value: str = NUMBER_VALUE, *, compounds: str = "") -> re.Pattern[str]:
    """A pattern of a value after one of `labels` (alternatives, in lower case), with "Ihr"
    or "your" before them or not; a label is a whole word ("Invoice November" is none), or
    the end of a compound word where `compounds` (a pattern of the words before it the kind
    allows: "Bauspar" before "vertragsnummer") says so."""
    before = (
        rf"(?:(?<![a-zäöüß]){YOUR}|(?<![a-zäöüß])(?:{compounds})-?)"
        if compounds
        else (rf"(?<![a-zäöüß]){YOUR}")
    )
    return re.compile(rf"{before}(?:{labels})(?![a-zäöüß]){value}")


def after_labels(kind: IdentifierKind, label: re.Pattern[str], text: str) -> Iterator[Candidate]:
    """The values a `labelled` pattern finds in `text`; `refers` after "Ihr"."""
    for match in label.finditer(text):
        yield Candidate(kind, match.group("value"), match.span("value"), match["your"] is not None)


class LabelledNumber(IdentifierType):
    """A number found after its label (`labels`), compared without separators in upper case:
    `shortest` to `longest` letters and digits, at least `fewest_digits` of them digits."""

    labels: ClassVar[str]
    compounds: ClassVar[str] = ""  # words a label may end (`labelled`)
    value: ClassVar[str] = NUMBER_VALUE
    # Further labels with a value and compounds of their own (`labels`, `value`, `compounds`):
    # one kind for numbers that are written alike as several (a file reference, a claim number).
    more: ClassVar[tuple[tuple[str, str, str], ...]] = ()
    shortest: ClassVar[int] = 3
    longest: ClassVar[int] = 30
    fewest_digits: ClassVar[int] = 1

    def __init__(self) -> None:
        self._labels = tuple(
            labelled(labels, value, compounds=compounds)
            for labels, value, compounds in ((self.labels, self.value, self.compounds), *self.more)
        )
        self._form = re.compile(rf"(?=[A-Z0-9]*\d)[A-Z0-9]{{{self.shortest},{self.longest}}}")

    def normalise(self, raw: str) -> str:
        """Without separators, in upper case; none where a character is hidden (`MASKED`) or it
        has fewer than `fewest_digits` digits."""
        value = SEPARATORS.sub("", raw.strip()).upper()
        if (
            not self._form.fullmatch(value)
            or MASKED.search(raw.upper())
            or sum(char.isdigit() for char in value) < self.fewest_digits
        ):
            raise ValidationError(because(ReasonCode.NOT_OF_KIND, kind=self.kind.value, value=raw))
        return value

    def find(self, text: str) -> Iterator[Candidate]:
        for label in self._labels:
            yield from after_labels(self.kind, label, text)
