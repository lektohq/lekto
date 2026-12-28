"""The retention period of a type, a type group or a document tag, and what it would mean."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.rest.schemas.date_trigger import DateTriggerSchema
from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.retention_periods import (
    RetentionPeriod,
    period_from_json,
    period_to_json,
)
from lekto.core.services.retention import Outlook


class KeptForGood(BaseModel):
    """Kept for good: the documents never expire, whatever other period holds for them."""

    model_config = ConfigDict(extra="forbid")

    never: Literal[True]


RETENTION_HELP = (
    "How long its documents are kept: from a date of the document (`base` `document_date`, "
    "`added` or `field`: a date field, or the start or end of a period field), shifted and to "
    "the end of a month, quarter or year as the trigger `date` of a rule, or for good "
    "(`never`). Of all periods that hold for a document the latest wins, for good above all; a "
    "date a person set holds over every period. A document gets its retention date once it is "
    "done (green, out of processing). Null: none; a tag or type group without one takes the one "
    "above it."
)

RetentionBody = Annotated[
    DateTriggerSchema | KeptForGood,
    Field(examples=[{"base": "document_date", "shift": {"count": 10, "unit": "years"}}]),
]


def period_domain(body: DateTriggerSchema | KeptForGood) -> RetentionPeriod:
    """The period of a body; ValidationError for a base a period does not count from."""
    return period_from_json(body.model_dump(mode="json"))


def period_out(period: RetentionPeriod | None) -> DateTriggerSchema | KeptForGood | None:
    if period is None:
        return None
    if period.kept_for_good:
        return KeptForGood(never=True)
    return DateTriggerSchema.model_validate(period_to_json(period))


class RetentionOutlookIn(RequestBody):
    """A period not yet saved at an existing type or tag."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"retention": {"base": "document_date", "end_of": "year"}}]}
    )

    retention: RetentionBody | None = Field(description="The period; null: none.")


class RetentionOutlookOut(ResponseBody):
    """What the period would mean today, before it is saved: no rule sets off for the
    documents it leaves expired, a rule by the date `retention` finds them on its dry run."""

    documents: int = Field(description="The documents in use of the type or with the tag.")
    expired: int = Field(
        description=(
            "Of them those done whose retention date would be today or before; one whose date "
            "a person set does not count."
        )
    )

    @classmethod
    def of(cls, outlook: Outlook) -> RetentionOutlookOut:
        return cls(documents=outlook.documents, expired=outlook.expired)
