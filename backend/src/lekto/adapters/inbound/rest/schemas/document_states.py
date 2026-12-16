"""A document's resubmission, retention date and state hidden."""

from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lekto.adapters.inbound.rest.schemas.date_trigger import DateTriggerSchema
from lekto.adapters.inbound.rest.schemas.retention import KeptForGood, period_out
from lekto.adapters.inbound.schemas import RequestBody
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.resubmission import MAX_NOTE, Resubmission
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.rules import Rule
from lekto.core.services.retention import HeldSource, RetentionView


def _day(until: date | None) -> date | None:
    return None if until == KEPT_FOR_GOOD else until


class ResubmissionOut(BaseModel):
    """The day the document's editors want to look at it again; only they see it."""

    day: date
    note: str = Field(description="Why, as a person or a rule's template wrote it.")
    set_at: datetime
    set_by: UUID | None = Field(
        description="The person who set it (kept when their account is deleted); null for a rule."
    )
    rule_id: UUID | None = Field(description="The rule that set it, if one did.")

    @classmethod
    def of(cls, resubmission: Resubmission) -> Self:
        return cls(
            day=resubmission.day,
            note=resubmission.note,
            set_at=resubmission.at,
            set_by=resubmission.by,
            rule_id=resubmission.rule_id,
        )


class RetentionOut(BaseModel):
    """The day the document is kept until."""

    until: date | None = Field(description="Null: kept for good.")
    kept_for_good: bool
    origin: RetentionOrigin = Field(
        description=(
            "`manual`: a person set it, it holds over every period; else the type, a type "
            "group or a document tag whose period it comes from (`source_id`)."
        )
    )
    source_id: UUID | None = Field(
        description=(
            "The type, type group or tag; null for `manual`. A document not done keeps the date "
            "it had, also from one deleted since: then the ID stays and names none that exists."
        )
    )
    set_by: UUID | None = Field(
        description="For `manual`: the person (kept when their account is deleted)."
    )
    set_at: datetime | None = Field(description="For `manual`: when.")

    @classmethod
    def of(cls, retention: Retention) -> Self:
        return cls(
            until=_day(retention.until),
            kept_for_good=retention.kept_for_good,
            origin=retention.origin,
            source_id=retention.source_id,
            set_by=retention.by,
            set_at=retention.at,
        )


class HiddenOut(BaseModel):
    """Since when the document is hidden: out of lists, searches, counts, lenses and the inbox's
    new ones unless a filter asks for it (`hidden`), still read, changed and run by rules."""

    since: datetime
    by: UUID | None = Field(
        description="The person who hid it (kept when their account is deleted); null for a rule."
    )
    rule_id: UUID | None = Field(description="The rule that hid it, if one did.")
    rule_version: int | None

    @classmethod
    def of(cls, hidden: Hidden) -> Self:
        return cls(
            since=hidden.at, by=hidden.by, rule_id=hidden.rule_id, rule_version=hidden.rule_version
        )


class ResubmissionIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"day": "2027-01-15", "note": "Kündigung prüfen"}]}
    )

    day: date = Field(description="Today or later (422 `resubmission_in_past` otherwise).")
    note: str = Field(default="", max_length=MAX_NOTE)


class LaterIn(RequestBody):
    model_config = ConfigDict(json_schema_extra={"examples": [{"day": "2027-01-22"}]})

    day: date = Field(description="Today or later (422 `resubmission_in_past` otherwise).")
    note: str | None = Field(
        default=None, max_length=MAX_NOTE, description="Null: the note it has stays."
    )


class RetentionIn(RequestBody):
    """A day (`until`), or for good (`never`)."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"until": "2036-12-31"}, {"never": True}]}
    )

    until: date | None = None
    never: Literal[True] | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.until is None) == (self.never is None):
            raise ValueError("either until or never")
        return self


class RuleRef(BaseModel):
    id: UUID
    name: str


class ResubmissionState(BaseModel):
    """A document's resubmission, and the rules it sets off."""

    resubmission: ResubmissionOut | None
    rules: list[RuleRef] = Field(
        description=(
            "The rules switched on with the trigger `date` on `resubmission` that reach the "
            "document (global, or of its space), whatever their conditions say. Empty: the "
            "resubmission sets nothing off by itself; a rule must say what happens on the day."
        )
    )

    @classmethod
    def of(cls, resubmission: Resubmission | None, rules: list[Rule]) -> Self:
        return cls(
            resubmission=None if resubmission is None else ResubmissionOut.of(resubmission),
            rules=[RuleRef(id=rule.id, name=rule.definition.name) for rule in rules],
        )


class RetentionSourceOut(BaseModel):
    """A period that holds for the document, with the day it gives."""

    origin: RetentionOrigin = Field(description="`document_type`, `document_type_group`, `tag`.")
    source_id: UUID
    period: DateTriggerSchema | KeptForGood
    until: date | None = Field(description="Null: kept for good, or its base date is missing.")
    kept_for_good: bool

    @classmethod
    def of(cls, held: HeldSource) -> Self:
        period = period_out(held.source.period)
        assert period is not None
        return cls(
            origin=held.source.origin,
            source_id=held.source.id,
            period=period,
            until=_day(held.until),
            kept_for_good=held.until == KEPT_FOR_GOOD,
        )


class RetentionState(BaseModel):
    """A document's retention date and where it comes from."""

    retention: RetentionOut | None
    done: bool = Field(
        description=(
            "Green and out of processing: only then the periods give it a date; until it is, "
            "it keeps the one it has."
        )
    )
    sources: list[RetentionSourceOut] = Field(
        description="Every period that holds for it; the latest day wins, for good above all."
    )

    @classmethod
    def of(cls, view: RetentionView) -> Self:
        return cls(
            retention=None if view.retention is None else RetentionOut.of(view.retention),
            done=view.done,
            sources=[RetentionSourceOut.of(held) for held in view.sources],
        )
