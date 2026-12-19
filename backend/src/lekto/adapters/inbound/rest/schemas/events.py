"""The event stream."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventMessage(BaseModel):
    """A domain event, thin: fetch the document for details. Fields beyond `type`, `id`,
    `occurred_at` and `document_id` depend on the type (`classifier.trained`: `number` and
    `examples` of the new model; `mailbox.fetched`: the `mailbox_id`, its new `mails` and the
    mails without a rule a rule took `later`; `intake_folder.scanned`: the `folder_id` and the
    `files` it took in; `proposal.changed`: the `proposal_id` and its `proposal_kind`;
    `search.meaning_ready`: the `query`; `document.date_reached`: the
    `date` of the document that reached its day (`document_date`, `field.<key>`,
    `field.<key>.start` or `.end`) and the `day`: today, the day of the run before for a date set
    to it after that run, or a past day the daily run makes up for; once per document, date and
    day)."""

    model_config = ConfigDict(extra="allow")

    type: str = Field(examples=["document.node_completed"])
    id: UUID
    occurred_at: datetime
    document_id: UUID | None = Field(
        default=None,
        description=(
            "The document; absent from `classifier.trained`, `mailbox.fetched`, "
            "`intake_folder.scanned`, `proposal.changed` and `search.meaning_ready`."
        ),
    )
