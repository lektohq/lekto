"""Field definitions and the values they accept.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-facts.md`.
"""

import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Self
from urllib.parse import urlsplit

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.evidence import (
    currencies_in,
    fold_umlauts,
    is_currency_code,
    normalise,
    read_amount,
    read_date,
    read_number,
    read_period,
    truth_value,
)
from lekto.core.domain.ids import DocumentTypeId, FieldId, new_id
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.master_data import Assignment, MasterData, checked_description
from lekto.core.domain.periods import Period
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.sorting import sort_key, strip_accents
from lekto.core.domain.validation import require_name

_CURRENCY = re.compile(r"[A-Z]{3}")


class FieldType(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    AMOUNT = "amount"
    DATE = "date"
    BOOLEAN = "boolean"
    CHOICE = "choice"
    LINK = "link"
    PERIOD = "period"


@dataclass(frozen=True)
class Money:
    """An amount with its ISO 4217 currency code, e.g. `Money(Decimal("12.50"), "EUR")`."""

    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite():
            raise ValidationError(f"amount must be a finite Decimal, got {self.amount!r}")
        if not isinstance(self.currency, str) or not _CURRENCY.fullmatch(self.currency):
            raise ValidationError(f"currency must be an ISO 4217 code, got {self.currency!r}")


@dataclass(frozen=True)
class Url:
    """An absolute http or https URL."""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or any(char.isspace() for char in self.value):
            raise ValidationError(because(ReasonCode.NOT_A_URL, value=self.value))
        try:
            parts = urlsplit(self.value)
            host = parts.hostname
        except ValueError:
            raise ValidationError(because(ReasonCode.NOT_A_URL, value=self.value)) from None
        if parts.scheme not in {"http", "https"} or not host:
            raise ValidationError(because(ReasonCode.URL_NOT_HTTP, value=self.value))


type FieldValue = str | Decimal | Money | date | bool | Url | Period

SORTABLE_TYPES = frozenset({FieldType.DATE, FieldType.PERIOD, FieldType.NUMBER, FieldType.AMOUNT})
"""The types whose values a list sorts by (`sort_value`)."""

SUMMED_TYPES = frozenset({FieldType.NUMBER, FieldType.AMOUNT})
"""The data types whose values a list adds up."""

MAX_SUMMED_FIELDS = 10
"""Fields one request adds up at most."""

DATED_TYPES = frozenset({FieldType.DATE, FieldType.PERIOD})
"""The types whose values a filter compares with a period (`holds_dates`)."""


def sort_value(value: FieldValue | None) -> date | Decimal | None:
    """What a value sorts by: a date as it is, a period by its first day, a number as it is, an
    amount by its value whatever its currency; None for other types and no value."""
    match value:
        case Money():
            return value.amount
        case Period():
            return value.start
        case bool():
            return None
        case Decimal() | date():
            return value
    return None


MAX_CHOICES = 200
"""Choices of a `choice` field at most; each is a name (`MAX_NAME` characters)."""
MAX_FIELD_POSITION = 9999
"""How far from 0 a field's `position` lies at most, either way."""
MAX_TYPE_FIELDS = 500
"""Fields that belong to a document type besides the global ones at most."""


@dataclass(kw_only=True)
class FieldDefinition(MasterData):
    """A freely definable field with a fixed data type.

    Scope: `document_type_ids is None` means global (every document); otherwise the field
    applies only to documents of one of the listed types. `choices` is used by CHOICE only.

    A field is required or optional where it applies: a global one as `required` says, a
    typed one for the types in `required_types` (a part of its types). Extraction must find
    a required field; an optional one may stay empty.

    `description` tells the language model what belongs in the field: it goes into the prompts.

    `assignment`: a `manual` field is never asked of the language model; a person or a rule
    sets it. Required, it keeps the document open until a person has set it
    (`.knowledge/architecture/fields.md`). A `template` field is computed from `template` (a
    Liquid template, checked by the services) and set by nothing else
    (`.knowledge/plans/template-fields.md`); only it has a template.

    `position`: where it stands among the fields: smaller first, the same
    by name (`field_order`).
    """

    id: FieldId
    data_type: FieldType
    document_type_ids: frozenset[DocumentTypeId] | None = None
    choices: tuple[str, ...] = ()
    required: bool = False
    required_types: frozenset[DocumentTypeId] = frozenset()
    description: str | None = None
    assignment: Assignment = Assignment.AUTO
    template: str | None = None
    position: int = 0

    def __post_init__(self) -> None:
        super().__post_init__()
        self.template = _checked_template(self.assignment, self.template)
        self.position = checked_position(self.position)
        self.required_types = frozenset(self.required_types)
        self.description = checked_description(self.description)
        if self.document_type_ids is None:
            if self.required_types:
                raise ValidationError(because(ReasonCode.FIELD_GLOBAL_REQUIRED))
        else:
            if self.required:
                raise ValidationError(because(ReasonCode.FIELD_TYPED_REQUIRED))
            if not self.required_types <= self.document_type_ids:
                raise ValidationError(because(ReasonCode.FIELD_REQUIRED_OWN_TYPES))
        if self.data_type is FieldType.CHOICE:
            choices = checked_choices(self.choices)
            if not choices:
                raise ValidationError(because(ReasonCode.CHOICE_NEEDS_CHOICES))
            self.choices = choices
        elif self.choices:
            raise ValidationError(because(ReasonCode.ONLY_CHOICE_FIELDS_CHOICES))

    @classmethod
    def create(
        cls,
        *,
        name: str,
        data_type: FieldType,
        now: datetime,
        document_type_ids: Collection[DocumentTypeId] | None = None,
        choices: Collection[str] = (),
        required: bool = False,
        required_types: Collection[DocumentTypeId] = (),
        description: str | None = None,
        assignment: Assignment = Assignment.AUTO,
        template: str | None = None,
        position: int = 0,
    ) -> Self:
        return cls(
            id=FieldId(new_id()),
            name=name,
            data_type=data_type,
            document_type_ids=None if document_type_ids is None else frozenset(document_type_ids),
            choices=tuple(choices),
            required=required,
            required_types=frozenset(required_types),
            description=description,
            assignment=assignment,
            template=template,
            position=position,
            created_at=now,
        )

    def assign(self, assignment: Assignment, template: str | None = None) -> None:
        """Who sets it from now on: the model reads it, a person or a rule sets it, or Lekto
        computes it from `template` (checked by the caller). Values stay as they are."""
        self.template = _checked_template(assignment, template)
        self.assignment = assignment

    def place(self, position: int) -> None:
        """Where it stands among the fields (`field_order`)."""
        self.position = replace(self, position=position).position

    def describe(self, description: str | None) -> None:
        """What belongs in the field, for the language model; None or empty removes it."""
        self.description = checked_description(description)

    def change_choices(self, choices: Collection[str]) -> frozenset[str]:
        """New choices for a choice field; returns the choices that are gone. Values in
        use are the caller's to check."""
        if self.data_type is not FieldType.CHOICE:
            raise ValidationError(because(ReasonCode.ONLY_CHOICE_FIELDS_CHOICES))
        old = set(self.choices)
        changed = replace(self, choices=tuple(choices))
        self.choices = changed.choices
        return frozenset(old - set(self.choices))

    def change_scope(self, document_type_ids: Collection[DocumentTypeId] | None) -> bool:
        """Global (None) or for these document types; returns whether the scope got narrower
        (then values of documents outside it are the caller's to check)."""
        new = None if document_type_ids is None else frozenset(document_type_ids)
        if new is not None and not new:
            raise ValidationError(because(ReasonCode.FIELD_NEEDS_TYPE))
        old, self.document_type_ids = self.document_type_ids, new
        if new is None:
            self.required_types = frozenset()
        else:
            self.required, self.required_types = False, self.required_types & new
        return new is not None and (old is None or not old <= new)

    def require(
        self, *, required: bool | None = None, types: Collection[DocumentTypeId] | None = None
    ) -> None:
        """Required or optional: `required` while global, `types` the types it is required
        for (of its own); None leaves a part as it is."""
        if required is not None:
            if required and self.document_type_ids is not None:
                raise ValidationError(because(ReasonCode.FIELD_TYPED_REQUIRED))
            self.required = required
        if types is not None:
            types = frozenset(types)
            if types and self.document_type_ids is None:
                raise ValidationError(because(ReasonCode.FIELD_GLOBAL_REQUIRED))
            if not types <= (self.document_type_ids or frozenset()):
                raise ValidationError(because(ReasonCode.FIELD_REQUIRED_OWN_TYPES))
            self.required_types = types

    def is_required_for(self, document_type_id: DocumentTypeId | None) -> bool:
        """Whether extraction must find it in a document of that type (it applies to it)."""
        if self.document_type_ids is None:
            return self.required
        return document_type_id in self.required_types

    @property
    def is_global(self) -> bool:
        return self.document_type_ids is None

    @property
    def is_read(self) -> bool:
        """Whether the language model reads it (not a field set by hand or computed)."""
        return self.assignment is Assignment.AUTO

    @property
    def is_computed(self) -> bool:
        """Whether Lekto computes it from its template: nothing else sets it."""
        return self.assignment is Assignment.TEMPLATE

    @property
    def key(self) -> str:
        """The field in templates: `field.la_brutto` (`template_key` of its name)."""
        return template_key(self.name)

    def applies_to(self, document_type_id: DocumentTypeId | None) -> bool:
        if self.document_type_ids is None:
            return True
        return document_type_id in self.document_type_ids

    def validate(self, value: object) -> FieldValue:
        """Return the value if it fits the data type, else raise ValidationError."""
        match self.data_type:
            case FieldType.TEXT if isinstance(value, str) and value.strip():
                return value
            case FieldType.NUMBER if isinstance(value, Decimal) and value.is_finite():
                return value
            case FieldType.NUMBER if isinstance(value, int) and not isinstance(value, bool):
                return Decimal(value)
            case FieldType.AMOUNT if isinstance(value, Money):
                return value
            case FieldType.DATE if isinstance(value, date) and not isinstance(value, datetime):
                return value
            case FieldType.BOOLEAN if isinstance(value, bool):
                return value
            case FieldType.CHOICE if isinstance(value, str) and value in self.choices:
                return value
            case FieldType.LINK if isinstance(value, Url):
                return value
            case FieldType.PERIOD if isinstance(value, Period):
                return value
        raise self.refusal(value)

    def refusal(self, value: object) -> ValidationError:
        """The error for a value that does not fit, the value shortened."""
        return self.refuses(f"{value!r:.100}")

    def refuses(self, what: str) -> ValidationError:
        """The error for `what` the field does not accept."""
        return ValidationError(
            because(
                ReasonCode.FIELD_VALUE_REFUSED,
                field=self.name,
                type=self.data_type.value,
                value=what,
            )
        )


MAX_FIELD_TEMPLATE = 4000
"""Characters of a template field's template."""


def checked_position(position: int) -> int:
    """A field's position: a whole number at most `MAX_FIELD_POSITION` from 0; ValidationError
    otherwise."""
    if not isinstance(position, int) or isinstance(position, bool):
        raise ValidationError(f"position must be an int, got {position!r}")
    if abs(position) > MAX_FIELD_POSITION:
        raise ValidationError(
            f"position: {-MAX_FIELD_POSITION} to {MAX_FIELD_POSITION}, got {position}"
        )
    return position


def checked_choices(choices: Collection[str]) -> tuple[str, ...]:
    """The choices of a `choice` field: names, each once, at most `MAX_CHOICES`; ValidationError
    otherwise (none at all is the field's to refuse)."""
    checked = tuple(require_name(choice, "choice") for choice in choices)
    if len(set(checked)) != len(checked):
        raise ValidationError(because(ReasonCode.CHOICES_NOT_UNIQUE))
    if len(checked) > MAX_CHOICES:
        raise ValidationError(because(ReasonCode.INPUT_TOO_MANY, max=MAX_CHOICES))
    return checked


def _checked_template(assignment: Assignment, template: str | None) -> str | None:
    """The template a field with `assignment` has: one, not blank and not too long, for a
    template field; none for another."""
    if assignment is not Assignment.TEMPLATE:
        if template is not None and template.strip():
            raise ValidationError(because(ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS))
        return None
    if template is None or not template.strip():
        raise ValidationError(because(ReasonCode.TEMPLATE_FIELD_NEEDS_TEMPLATE))
    if len(template) > MAX_FIELD_TEMPLATE:
        raise ValidationError(because(ReasonCode.INPUT_TOO_LONG, max=MAX_FIELD_TEMPLATE))
    return template


def field_order(field: FieldDefinition) -> tuple[int, str]:
    """How fields are listed: by `position`, the same by name."""
    return field.position, sort_key(field.name)


def holds_dates(field: FieldDefinition | None) -> bool:
    """Whether `field` is there and holds dates or periods (`DATED_TYPES`): only the values of
    such a field a document filter or a lens compares with a period."""
    return field is not None and field.data_type in DATED_TYPES


def is_date(field: FieldDefinition | None) -> bool:
    """Whether `field` is there and holds a day: only such a field is the deadline of a lens."""
    return field is not None and field.data_type is FieldType.DATE


def sortable(field: FieldDefinition | None) -> bool:
    """Whether `field` is there and a list sorts by it (`SORTABLE_TYPES`)."""
    return field is not None and field.data_type in SORTABLE_TYPES


# --- values as JSON ----------------------------------------------------------------------


def decimal_text(value: Decimal) -> str:
    """A decimal in plain notation (`53350000`, `12.50`), never `5.335E+7`."""
    return format(value, "f")


def field_to_json(value: FieldValue) -> JsonValue:
    """The JSON form of a value, the one the API, rules and the processing log use: text, choice
    and link as text; number as decimal text; amount as `{amount, currency}`; date as ISO text;
    period as `{start, end}` in ISO text; yes/no as boolean."""
    match value:
        case bool() | str():
            return value
        case Decimal():
            return decimal_text(value)
        case Money():
            return {"amount": decimal_text(value.amount), "currency": value.currency}
        case date():
            return value.isoformat()
        case Url():
            return value.value
        case Period():
            return {"start": value.start.isoformat(), "end": value.end.isoformat()}


def field_from_json(definition: FieldDefinition, data: object) -> FieldValue:
    """The value of `definition` from its JSON form (as `field_to_json` writes it; a number may
    also be a JSON number), checked against the definition. ValidationError if it does not
    fit."""
    value: object = data
    try:
        match definition.data_type:
            case FieldType.NUMBER if _numeric(data):
                value = Decimal(str(data))
            case FieldType.AMOUNT if isinstance(data, dict) and set(data) == _AMOUNT_KEYS:
                if _numeric(data["amount"]):
                    value = Money(Decimal(str(data["amount"])), data["currency"])
            case FieldType.DATE if isinstance(data, str):
                value = date.fromisoformat(data)
            case FieldType.LINK if isinstance(data, str):
                value = Url(data)
            case FieldType.PERIOD if isinstance(data, dict) and set(data) == _PERIOD_KEYS:
                start, end = data["start"], data["end"]
                if isinstance(start, str) and isinstance(end, str):
                    value = Period(date.fromisoformat(start), date.fromisoformat(end))
    except InvalidOperation, ValueError, ValidationError:
        raise definition.refusal(data) from None
    return definition.validate(value)


def field_from_input(definition: FieldDefinition, data: object) -> FieldValue:
    """`field_from_json` for a value given now (the API, MCP, a rule saved): an amount's
    currency is an active ISO 4217 code, as reading a text takes it, not any three capitals
    (`PCS`); a number, or an amount's `amount`, is text (`"84.20"`) or a whole JSON number, never
    a float (a JSON number with a decimal point or an exponent), which would round a long
    number. What is stored (a suggestion, a rule, imported metadata) is read with
    `field_from_json`, which takes any three capitals as `Money` does and a float as it is."""
    match definition.data_type:
        case FieldType.NUMBER if isinstance(data, float):
            raise _refused_float(definition)
        case FieldType.AMOUNT if isinstance(data, dict) and isinstance(data.get("amount"), float):
            raise _refused_float(definition)
    value = field_from_json(definition, data)
    require_known_currency(definition, value, data)
    return value


_FLOAT = "a JSON number with a decimal point or an exponent"
_AS_TEXT = 'send it as text, e.g. "84.20"'
FLOAT_REFUSED = f"{_FLOAT} is refused: {_AS_TEXT}"
"""Why a float is refused where no field takes the value."""


def _refused_float(definition: FieldDefinition) -> ValidationError:
    """The refusal of a float: it names the form and the way, not the float as it arrived."""
    return definition.refuses(f"{_FLOAT}: {_AS_TEXT}")


def require_known_currency(definition: FieldDefinition, value: FieldValue, data: object) -> None:
    """ValidationError if `value` (read from `data`) is an amount in no active currency."""
    if isinstance(value, Money) and not is_currency_code(value.currency):
        raise definition.refusal(data)


_AMOUNT_KEYS = {"amount", "currency"}
_PERIOD_KEYS = {"start", "end"}


def _numeric(value: object) -> bool:
    return isinstance(value, int | float | str) and not isinstance(value, bool)


# --- values as a template writes them --------------------------------------------------------


@dataclass(frozen=True)
class Writing:
    """How templates write values (`TemplateRenderer.writing`): `language` (ISO 639-1, of
    `LEKTO_LOCALE_CODE`) the way an ambiguous number is meant, `currency` the one an amount
    without its own has (`LEKTO_LOCALE_CURRENCY`). No defaults."""

    language: str
    currency: str


_PLAIN_AMOUNT = re.compile(
    r"(?:(?P<before>[A-Z]{3})\s*)?(?P<amount>[+-]?(?:\d+(?:\.\d*)?|\.\d+))(?:\s*(?P<after>[A-Z]{3}))?"
)
_WORDS = re.compile(r"[^\W\d_]+\.?")


def read_written(
    definition: FieldDefinition,
    text: str,
    writing: Writing,
    *,
    received: date | None = None,
) -> FieldValue | None:
    """The value of `definition` that `text` writes (what a rule's template rendered); None if it
    cannot be read. First the forms in which templates write values themselves, the field's JSON
    form (`field_from_json`: a number as its decimal text, `1234.5`, `.5`, `1.234` is one point
    two three four; a day in ISO 8601), a period as `Period.notation` (`2026-Q3`; one in that form
    that names no period, `2026-Q5`, is none), an amount as such a number with an ISO 4217 code
    before or after it, or without one. Otherwise as a person writes it, as Lekto reads a model's
    value (`2.111,68 €`, `12. März 2026`, `KW 38/2026`, `ja`): an ambiguous number the way
    `writing.language` means it, an amount without a currency in `writing.currency`, a two-digit
    year the reading nearest to `received` (the day the document came in). A number or an amount
    is only the value: no words but a currency's (`Fällig in 14 Tagen` is no amount, `7 Stück`
    no number). A period without a year (`September`) is not read. A choice must be one of the
    options as written; text and links are taken without the spaces around them; nothing is
    empty."""
    raw = " ".join(text.split())
    if not raw:
        return None
    kind = definition.data_type
    if kind in (FieldType.NUMBER, FieldType.DATE):
        try:
            return field_from_json(definition, raw)
        except ValidationError:
            pass  # not the JSON form: as a person writes it
    value: object = None
    try:
        match kind:
            case FieldType.TEXT | FieldType.CHOICE:
                value = text.strip()
            case FieldType.NUMBER if _only_currencies(raw, allowed=False):
                value = read_number(raw, language=writing.language)
            case FieldType.AMOUNT:
                value = _amount(raw, writing)
            case FieldType.DATE:
                value = read_date(raw, received=received)
            case FieldType.PERIOD:
                value = Period.from_notation(raw)
                if value is None:
                    read = read_period(raw, received=received)
                    value = None if read is None or read[1] else read[0]
            case FieldType.BOOLEAN:
                value = truth_value(raw)
            case FieldType.LINK:
                value = Url(text.strip())
        return None if value is None else definition.validate(value)
    except InvalidOperation, ValueError, ValidationError:
        return None


def _amount(raw: str, writing: Writing) -> Money | None:
    plain = _PLAIN_AMOUNT.fullmatch(raw)
    if plain and not (plain["before"] and plain["after"]):
        code = plain["before"] or plain["after"]
        if code is None:
            return Money(Decimal(plain["amount"]), writing.currency)
        return Money(Decimal(plain["amount"]), code) if is_currency_code(code) else None
    if not _only_currencies(raw, allowed=True):
        return None
    found = read_amount(raw, language=writing.language, default=writing.currency)
    return None if found is None else Money(*found)


def _only_currencies(raw: str, *, allowed: bool) -> bool:
    """Whether `raw` has no words but those of a currency (`EUR`, `Euro`), or none at all."""
    words = _WORDS.findall(normalise(raw))
    return all(allowed and currencies_in(word) for word in words)


_NOT_KEY = re.compile(r"[^a-z0-9]+")


def template_key(name: str) -> str:
    """A field's name as templates write it: lower case, umlauts as `ae`, `oe`, `ue`, `ß` as
    `ss`, other accents dropped, anything else an underscore (`LA_Brutto` → `la_brutto`,
    `Fällig am` → `faellig_am`); `f_` before a leading digit."""
    folded = fold_umlauts(unicodedata.normalize("NFKC", name).casefold())
    key = _NOT_KEY.sub("_", strip_accents(folded)).strip("_") or "field"
    return f"f_{key}" if key[0].isdigit() else key
