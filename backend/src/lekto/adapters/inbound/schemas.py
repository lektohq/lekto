"""Response bodies that more than one inbound adapter (REST, MCP) returns."""

from collections.abc import Callable, Iterable
from datetime import date
from typing import Annotated, Any, overload
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, model_validator

from lekto.core.domain.changes import UNSET, Unset
from lekto.core.domain.fields import FieldValue, field_to_json
from lekto.core.domain.reasons import Reason, ReasonCode
from lekto.core.domain.rule_planner import Effect, Note, NoteKind, RuleReport
from lekto.core.domain.rules import RuleScope
from lekto.core.services._access import DocumentRef
from lekto.core.services.rules.running import Send


def maybe[V, D](convert: Callable[[V], D], value: V | None) -> D | None:
    """`value` converted; None stays None."""
    return None if value is None else convert(value)


def refuse_nul(value: object, where: str = "") -> None:
    """ValueError if a text in `value` (a body or a tool's arguments as read: texts, lists,
    objects, their keys too) holds a NUL character. Checked where a request comes in, not in
    the core."""
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError(f"{where or 'a text'} holds a NUL character")
    elif isinstance(value, dict):
        for key, item in value.items():
            refuse_nul(key, f"{where} key" if where else "a key")
            refuse_nul(item, f"{where}.{key}" if where else str(key))
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            refuse_nul(item, f"{where}[{index}]")


class RequestBody(BaseModel):
    """A JSON request body of the REST API: no key it does not know (`extra="forbid"`) and no
    NUL in any of its texts (`refuse_nul`). What a body holds (a condition, a value) forbids
    unknown keys itself."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _without_nul(cls, data: Any) -> Any:
        refuse_nul(data)
        return data

    @overload
    def given[V](self, name: str, value: V) -> V | Unset: ...

    @overload
    def given[V, D](
        self, name: str, value: V | None, convert: Callable[[V], D]
    ) -> D | Unset | None: ...

    def given(self, name: str, value: Any, convert: Callable[[Any], Any] | None = None) -> Any:
        """The `value` of the field `name` of a change, converted: UNSET where the request leaves
        it out, None where it says null."""
        if name not in self.model_fields_set:
            return UNSET
        return value if convert is None else maybe(convert, value)


class ResponseBody(BaseModel):
    """A JSON response body of the REST API, or a part of one, that always has all its fields: the
    OpenAPI document calls each required, one with a default too. Not for a model that requests
    take as well, nor for one with a field that an answer leaves out where it is null (a problem,
    the users)."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


MAX_POSITION = 2**31 - 1
"""The largest offset into a list and the largest version number REST and MCP take: what a
column `integer` holds on Postgres."""


class MoneyValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(examples=["12.50"], description="Decimal number as text, exact.")
    currency: str = Field(examples=["EUR"], description="ISO 4217 code.")


class PeriodValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date = Field(examples=["2026-09-01"], description="First day, included.")
    end: date = Field(
        examples=["2026-09-30"], description="Last day, included; a single day has start = end."
    )


FieldJson = Annotated[
    str | bool | MoneyValue | PeriodValue,
    Field(
        description=(
            "By data type: text, choice and link: string; number: decimal as string; date: "
            "`YYYY-MM-DD`; boolean: true/false; amount: `{amount, currency}`; period: "
            "`{start, end}` as `YYYY-MM-DD`, both days included."
        )
    ),
]


FieldValueIn = Annotated[
    JsonValue,
    Field(
        description=(
            'By data type: text, choice and link: string; number: decimal as string (`"84.20"`) '
            "or a whole JSON number; date: `YYYY-MM-DD`; boolean: true/false; amount: "
            "`{amount, currency}` with the amount the same way; period: `{start, end}` as "
            "`YYYY-MM-DD`, both days included. A JSON number with a decimal point or an "
            "exponent is refused: send it as a string. The field's data type decides what is "
            "valid."
        )
    ),
]
"""A field value as a request gives it: any JSON, read against the field's data type."""


_FIELD_JSON: TypeAdapter[str | bool | MoneyValue | PeriodValue] = TypeAdapter(FieldJson)


def field_json(value: FieldValue) -> str | bool | MoneyValue | PeriodValue:
    """A value as the API writes it: its JSON form (`field_to_json`) as the response schema
    has it."""
    return _FIELD_JSON.validate_python(field_to_json(value))


class DocumentRefOut(ResponseBody):
    """A document as a list names it (one the caller may read)."""

    id: UUID
    title: str

    @classmethod
    def of(cls, ref: DocumentRef) -> DocumentRefOut:
        return cls(id=ref.id, title=ref.title)


class ReasonOut(BaseModel):
    """A reason with its code: a client translates `code` with `params`; the English text
    stands beside it (`reason`). The codes, their parameters and how each parameter is written
    are in the OpenAPI document (`x-reasons`). `text` is a reason as written: by a person, or
    from before reasons had codes (its `params` hold the `text`)."""

    code: ReasonCode
    params: dict[str, Any] = Field(examples=[{"contact": "Stadtwerke"}])
    subject: str | None = Field(
        default=None,
        description="The custom field the reason is about, by its name (put before the text).",
    )
    rule: str | None = Field(
        default=None, description="The rule the reason comes from, by its name."
    )
    field: str | None = Field(
        default=None,
        description=(
            "Among a node's reasons: the built-in field it is about (`contact`, "
            "`document_type`, `topic`, `tags`, `document_date`, `title`, `space`, `review`)."
        ),
    )

    @classmethod
    def of(cls, reason: Reason) -> ReasonOut:
        return cls(
            code=reason.code,
            params=dict(reason.params),
            subject=reason.subject,
            rule=reason.rule,
            field=reason.field,
        )


class RuleEffectOut(ResponseBody):
    field: str = Field(
        description="`space`, `contact`, `document_type`, `topic`, `title`, `tags`, ..."
    )
    old: Any
    new: Any

    @classmethod
    def of(cls, effect: Effect) -> RuleEffectOut:
        return cls.model_validate(effect.to_json())


class RuleNoteOut(ResponseBody):
    field: str
    kind: NoteKind = Field(
        description=(
            "`overruled`: a person decided the field; `refused`: not allowed (rights, scope, "
            "unconfirmed values); `conflict`: rules or values disagree; `skipped`: something "
            "it refers to is gone or does not apply, or a template writes a missing value; "
            "`review`: the rule holds the document for a review; `yielded`: a document type's "
            "title pattern gave way to another rule that sets the title."
        )
    )
    reason: str = Field(description="Why, in English.")
    reasons: list[ReasonOut] = Field(description="Why, with its code (one reason).")

    @classmethod
    def of(cls, note: Note) -> RuleNoteOut:
        return cls(
            field=note.field,
            kind=note.kind,
            reason=note.reason.text,
            reasons=[ReasonOut.of(note.reason)],
        )


class RuleReportOut(ResponseBody):
    """What one rule did."""

    rule_id: UUID
    version: int
    name: str
    scope: RuleScope
    applied: list[RuleEffectOut]
    notes: list[RuleNoteOut] = Field(description="Actions that were not applied, and why.")
    sends: list[UUID] = Field(
        default_factory=list,
        description=(
            "The webhooks the rule sends through (`send_webhook`): once the document is filed, "
            "or, after a change, once it is stored, if their owner may read the document."
        ),
    )

    @classmethod
    def of(cls, report: RuleReport, sends: Iterable[Send] = ()) -> RuleReportOut:
        """`sends`: those of the run; the report's rule's are shown."""
        data = report.to_json()
        data["sends"] = [str(send.webhook_id) for send in sends if send.rule_id == report.rule_id]
        return cls.model_validate(data)
