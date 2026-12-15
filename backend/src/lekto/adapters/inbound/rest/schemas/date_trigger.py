"""The date block: a date of the document, shifted and to the end of a month, quarter or
year; the trigger `date` of a rule, the day of its step `set_resubmission`, a retention
period."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.core.domain.date_trigger import Bound, DateBase
from lekto.core.domain.dates import MAX_SHIFT, End, Unit


class DateShiftSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(
        ge=-MAX_SHIFT,
        le=MAX_SHIFT,
        description="Negative: before the base date, positive: after it; 0: on the day itself.",
    )
    unit: Unit


class DateTriggerSchema(BaseModel):
    """When a rule with the trigger `date` runs on a document: on the day its base date
    reaches, shifted by `shift`, then, with `end_of`, at the end of the month, quarter or year
    of that day. It runs once a day at `LEKTO_RULE_DATE_TIME` in the time zone of `TZ`, for
    the days since the run before; days before the rule's date was set or it was switched on
    (`dates_since`) do not set it off."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "base": "field",
                    "field_id": "01999d5e-6666-7c1e-b6a3-2f4d5e6f7a8b",
                    "shift": {"count": -14, "unit": "days"},
                }
            ]
        },
    )

    base: DateBase = Field(
        description=(
            "`document_date`; `added`: the day it came in, in the time zone of `TZ`; `field`: "
            "a date field (`field_id`), or the start or end of a period field (`bound`); "
            "`resubmission` and `retention`: the document's resubmission and retention date "
            "(the trigger of a rule, the step `set_resubmission`); `run_day`: the day the rule "
            "runs (only the step `set_resubmission`). A retention period counts from the first "
            "three."
        )
    )
    field_id: UUID | None = Field(default=None, description="The field of the base `field`.")
    bound: Bound | None = Field(
        default=None, description="Of a period field: its `start` or `end`; none for a date."
    )
    shift: DateShiftSchema | None = Field(
        default=None, description="None: on the base date itself."
    )
    end_of: End | None = Field(
        default=None,
        description="After the shift: the last day of the month, quarter or year of that day.",
    )
