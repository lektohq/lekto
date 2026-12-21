"""The answer to a task."""

from typing import Annotated, Any, Literal

from pydantic import Field, RootModel

from lekto.adapters.inbound.schemas import RequestBody
from lekto.core.domain.tasks import MAX_PRODUCER, MAX_REASON
from lekto.core.domain.validation import LINE_BREAKING

PRODUCER_PATTERN = rf"^[^{LINE_BREAKING}]*[^\s{LINE_BREAKING}][^{LINE_BREAKING}]*$"
"""A text on one line (no control character, no line separator) with a character other than
white space."""


class _Envelope(RequestBody):
    producer: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_PRODUCER,
        pattern=PRODUCER_PATTERN,
        description="What answered, for the log: one line.",
    )


class TaskAnswerOk(_Envelope):
    """An answer: `status` `ok` with `answer`, and no `reason`."""

    status: Literal["ok"]
    answer: Any = Field(
        description=("Any JSON. A rule step's answer is `steps.<name>` for the steps after it."),
    )


class TaskAnswerError(_Envelope):
    """No answer: `status` `error` with `reason`, and no `answer`."""

    status: Literal["error"]
    reason: str = Field(
        min_length=1,
        pattern=r"\S",
        description=f"Why; shown as plain text, cut to {MAX_REASON} characters.",
    )


class TaskAnswer(
    RootModel[Annotated[TaskAnswerOk | TaskAnswerError, Field(discriminator="status")]]
):
    """The envelope of an answer to a task. Lekto reads it itself (an envelope that is not
    valid uses the token up); this model describes it exactly as it reads it."""

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"status": "ok", "producer": "my-flow 1.2", "answer": {"paid": True}},
                {"status": "error", "reason": "the accounting system is down"},
            ]
        }
    }
