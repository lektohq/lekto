"""Documents: upload, details, changes, processing."""

from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, ClassVar, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, ConfigDict, Field, Json, field_validator

from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.rest.schemas.common import FormFields
from lekto.adapters.inbound.rest.schemas.document_states import (
    HiddenOut,
    ResubmissionOut,
    RetentionOut,
)
from lekto.adapters.inbound.rest.schemas.spaces import MemberOut
from lekto.adapters.inbound.schemas import (
    DocumentRefOut,
    FieldJson,
    FieldValueIn,
    ReasonOut,
    RequestBody,
    ResponseBody,
    RuleReportOut,
    field_json,
    maybe,
)
from lekto.core.domain.aggregates import FieldSum
from lekto.core.domain.documents import (
    MAX_TAGS,
    MAX_TITLE,
    REPROCESSABLE_NODES,
    Channel,
    Document,
    RuleReview,
)
from lekto.core.domain.exchanges import (
    ModelCall,
    RunExchange,
    completion_tokens,
    prompt_tokens,
)
from lekto.core.domain.fields import decimal_text
from lekto.core.domain.ids import DocumentId, RuleId
from lekto.core.domain.imports import MAX_REVIEW_REASON, MAX_REVIEWS
from lekto.core.domain.pipeline import (
    TRIGGER_TYPE,
    Lane,
    Node,
    NodeRun,
    NodeState,
    NodeStatus,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.reading import DocumentReading, VisionAdvice
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.ports.repository import ORDER_LIMIT
from lekto.core.services.classification.prompts import FACTS_SCHEMA
from lekto.core.services.documents import DocumentFacets
from lekto.core.services.documents import ListedDocument as Listed
from lekto.core.services.objects import EXCHANGE_NODES
from lekto.core.services.search import SearchItem

ReprocessNode = StrEnum(  # type: ignore[misc]
    "ReprocessNode", {node.name: node.value for node in REPROCESSABLE_NODES}
)
"""Nodes processing can restart from (`documents.REPROCESSABLE_NODES`); receiving and
separating (only when a document comes in) cannot be repeated."""

ExchangeNode = StrEnum(  # type: ignore[misc]
    "ExchangeNode", {node.name: node.value for node in EXCHANGE_NODES}
)
"""Nodes that ask a language model (OCR: the vision language model)."""


class DocumentAccepted(ResponseBody):
    id: UUID
    status_url: str = Field(description="Where to follow the processing.")


class NodeStateOut(ResponseBody):
    node: Node
    status: NodeStatus = Field(
        description=(
            "`waiting`: not run yet (it runs once the nodes it needs are done); `running`: a "
            "worker is at it; `delegated`: waits for answers to its tasks (running "
            "externally); `done`: has an outcome; `skipped`: left out in this run."
        )
    )
    outcome: Outcome | None = Field(description="Set once the node is done.")
    started_at: datetime | None
    finished_at: datetime | None
    deadline: datetime | None = Field(
        default=None,
        description=(
            "A delegated node: when the last of its open tasks ends at the latest; none while "
            "they wait to be sent."
        ),
    )

    @classmethod
    def of(cls, node: Node, state: NodeState) -> NodeStateOut:
        return cls(
            node=node,
            status=state.status,
            outcome=state.outcome,
            started_at=state.started_at,
            finished_at=state.finished_at,
            deadline=state.deadline,
        )


class Processing(ResponseBody):
    status: ProcessingStatus = Field(
        description=(
            "`processing`: nodes are due or running; `review`: stopped before filing until the "
            "uncertain fields are confirmed; `completed`; `failed`: a node failed (nodes still "
            "running finish, nothing new starts)."
        )
    )
    run: int = Field(description="Grows with every retry or reprocessing.")
    nodes: list[NodeStateOut] = Field(
        description=(
            "The state of every node of the graph in the current run, in graph order: every "
            "node after the nodes it needs."
        )
    )
    vision: bool = Field(
        description=(
            "A person asked that this run read the pages with the vision language model "
            "(`POST /documents/{id}/vision`): the OCR node sends every page to it."
        )
    )


# A document as the API shows it, for the examples of the schemas.
_DOCUMENT_EXAMPLE: dict[str, Any] = {
    "id": "01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b",
    "title": "Electricity bill March",
    "original_filename": "scan_0042.pdf",
    "media_type": "application/pdf",
    "channel": "web",
    "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "uploaded_by": "01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b",
    "space_id": "01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b",
    "access": "edit",
    "contact_id": "01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b",
    "document_type_id": None,
    "topic_id": None,
    "tag_ids": [],
    "document_date": "2026-03-31",
    "fields": {
        "01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b": {
            "amount": "84.20",
            "currency": "EUR",
        }
    },
    "lane": "green",
    "confirmable": False,
    "first_lane": "green",
    "page_count": 2,
    "confirmed_at": None,
    "space_confirmed_at": None,
    "processing": {
        "status": "completed",
        "run": 1,
        "vision": False,
        "nodes": [
            {
                "node": "receive",
                "status": "done",
                "outcome": "ok",
                "started_at": "2026-04-02T08:15:00Z",
                "finished_at": "2026-04-02T08:15:00Z",
            },
            {
                "node": "ocr",
                "status": "done",
                "outcome": "ok",
                "started_at": "2026-04-02T08:15:01Z",
                "finished_at": "2026-04-02T08:15:40Z",
            },
        ],
    },
    "created_at": "2026-04-02T08:15:00Z",
    "updated_at": "2026-04-02T08:16:10Z",
}


class TrashOut(ResponseBody):
    """Since when and why a document lies in the trash."""

    trashed_at: datetime
    trashed_by: UUID | None = Field(
        description="The person (kept when their account is deleted); null if a rule put it there."
    )
    reason: TrashReason = Field(
        description=(
            "`deleted`: a person deleted it; `merged`: it was merged into another document "
            "(`merged_into`), which took its versions; `split`: it was split into other "
            "documents (`split_into`); `rule`: a rule's step `trash` laid it there "
            "(`trashed_by` null)."
        )
    )
    merged_into: DocumentRefOut | None = Field(
        description="With `merged` only, if the caller may read that document: its title now."
    )
    split_into: list[DocumentRefOut] = Field(
        description="With `split` only: those of the parts the caller may read, their titles now."
    )
    purge_at: datetime = Field(
        description=(
            "When Lekto deletes it for good (`LEKTO_TRASH_DAYS` after `trashed_at`), unless it "
            "is restored before."
        )
    )

    @classmethod
    def of(cls, trash: Trash, kept: timedelta, into: Mapping[DocumentId, str]) -> TrashOut:
        """`into`: the documents it went into that the caller may read (`DocumentView.into`)."""
        named = [DocumentRefOut(id=id, title=title) for id, title in into.items()]
        return cls(
            trashed_at=trash.at,
            trashed_by=trash.by,
            reason=trash.reason,
            merged_into=named[0] if trash.reason is TrashReason.MERGED and named else None,
            split_into=named if trash.reason is TrashReason.SPLIT else [],
            purge_at=trash.purged_at(kept),
        )


class RuleReviewOut(ResponseBody):
    """A review a rule asked of the document outside processing (a change, a date, applying the
    rule)."""

    reason: ReasonOut = Field(description="Why, as the rule writes it (`rule`: its name).")
    rule_id: UUID
    version: int = Field(description="The rule's version that asked.")
    since: datetime = Field(description="When the rule first asked, while the review is open.")
    by_resubmission: bool = Field(
        description=(
            "The rule has the trigger `date` on `resubmission` (switched on or off, of any "
            "space): while the resubmission is due, `POST /documents/{id}/resubmission/later` "
            "ends this review instead of confirming it."
        )
    )

    @classmethod
    def of(cls, review: RuleReview, by_resubmission: bool) -> RuleReviewOut:
        return cls(
            reason=ReasonOut.of(review.reason),
            rule_id=review.rule_id,
            version=review.version,
            since=review.since,
            by_resubmission=by_resubmission,
        )


class DocumentDetails(ResponseBody):
    """A document's metadata and processing state, with the caller's access."""

    model_config = ConfigDict(json_schema_extra={"examples": [_DOCUMENT_EXAMPLE]})

    id: UUID
    title: str
    original_filename: str
    media_type: str = Field(examples=["application/pdf"])
    channel: Channel = Field(
        description=f"How the document arrived: {listed(Channel)}; `web` is the web UI."
    )
    sha256: str = Field(
        description="SHA-256 of the original file, in lower-case hex.",
        examples=["9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"],
    )
    uploaded_by: UUID | None = Field(
        description=(
            "Who put the document into Lekto (kept when their account is deleted); information "
            "only, no rights come with it."
        )
    )
    space_id: UUID = Field(description="The space it lies in: its members have the rights.")
    access: SpaceRole = Field(
        description=(
            "What the caller may do: `read`, or `edit` (change, confirm, move, delete); admins "
            "edit every document."
        )
    )
    contact_id: UUID | None
    document_type_id: UUID | None
    topic_id: UUID | None = Field(
        description="A topic (tag of scope `topic`) the contact enables; at most one."
    )
    tag_ids: list[UUID]
    document_date: date | None
    fields: dict[UUID, FieldJson] = Field(description="Values by field id.")
    lane: Lane | None = Field(description="None while processing runs.")
    confirmable: bool = Field(
        description=(
            "Whether it waits for a person who may edit it to confirm it (`POST "
            "/documents/{id}/confirm`): yellow or red and not being processed, or green under a "
            "review rules asked for (`reviews`)."
        )
    )
    first_lane: Lane | None = Field(
        description=(
            "The lane the document's first processing run ended in by itself, where it first "
            "stopped: `green` went through without a review, `yellow` needed one, `red` failed. "
            "It never changes afterwards, neither by a confirmation nor by a later run. Null "
            "while the first run is still processing, and for older documents whose processing "
            "log does not tell."
        ),
    )
    page_count: int | None = Field(
        description="Pages of the document, once its page images are rendered (`pages` node)."
    )
    confirmed_at: datetime | None = Field(
        description=(
            "When a person last set or confirmed the metadata (in the inbox, or by changing "
            "contact, type, topic, tags, date or fields; adding or removing tags set by hand "
            "alone does not count), or it was taken over with the source system's; null while "
            "it is the pipeline's own. Confirmed documents train the classifier."
        )
    )
    space_confirmed_at: datetime | None = Field(
        default=None,
        description=(
            "When a person last decided the space: confirming in the inbox (also keeping it), "
            "moving or handing the document over, choosing it on upload, or a migration; null "
            "while the pipeline or rules placed it. Such documents teach the classifier the "
            "space."
        ),
    )
    processing: Processing
    reviews: list[RuleReviewOut] = Field(
        default=[],
        description=(
            "For editors: the reviews rules asked of the document outside processing, one for "
            "each rule. A green document with one stands in its editors' inbox under `review` "
            "until a person confirms it (`POST /documents/{id}/confirm`), also in bulk; "
            "confirming a yellow or red document ends them too. Empty for readers."
        ),
    )
    resubmission: ResubmissionOut | None = Field(
        default=None,
        description=(
            "For editors: the day they want to look at it again (`PUT "
            "/documents/{id}/resubmission`); null without one, and always for readers."
        ),
    )
    retention: RetentionOut | None = Field(
        default=None,
        description=(
            "The day it is kept until, from the periods of its type, type groups and tags or set "
            "by a person (`GET /documents/{id}/retention`); null without one. A rule by the date "
            "`retention` says what happens then."
        ),
    )
    hidden: HiddenOut | None = Field(
        default=None,
        description=(
            "Since when it is hidden (`PUT /documents/{id}/hidden`); null while it is shown."
        ),
    )
    trash: TrashOut | None = Field(
        default=None,
        description=(
            "Since when and why it lies in the trash; null while it is in use. A document in "
            "the trash is read only (`GET /documents/{id}`, its pages, text, files, versions, "
            "relations and origin); every change answers 409 `in_trash` until it is restored."
        ),
    )
    created_at: datetime = Field(
        description=(
            "When the document came in: when Lekto received it, unless a migration took over "
            "the source system's date or it was set since (`PATCH`). `sort=created_at` orders "
            "by it."
        )
    )
    updated_at: datetime

    @classmethod
    def of(
        cls,
        document: Document,
        access: SpaceRole,
        *,
        by_resubmission: Collection[RuleId],
        kept: timedelta | None = None,
        into: Mapping[DocumentId, str] | None = None,
        **more: Any,
    ) -> Self:
        """The details of `document`, and of a subclass its `more` fields, built in one go.
        `by_resubmission`: the rules whose reviews "later" ends
        (`DocumentService.rules_by_resubmission`); `kept`: how long the trash keeps a document,
        for one that lies there; `into`: the documents it went into that the caller may read
        (`DocumentView.into`)."""
        state = document.processing
        trash = document.trash
        return cls(
            id=document.id,
            title=document.title,
            original_filename=document.original_filename,
            media_type=document.media_type,
            channel=document.channel,
            sha256=document.sha256.hex,
            uploaded_by=document.uploaded_by,
            space_id=document.space_id,
            access=access,
            contact_id=document.contact_id,
            document_type_id=document.document_type_id,
            topic_id=document.topic_id,
            tag_ids=sorted(document.tag_ids),
            document_date=document.document_date,
            fields={key: field_json(value) for key, value in sorted(document.fields.items())},
            lane=document.lane,
            confirmable=document.confirmable,
            first_lane=document.first_lane,
            page_count=document.page_count,
            confirmed_at=document.confirmed_at,
            space_confirmed_at=document.space_confirmed_at,
            processing=Processing(
                status=state.status,
                run=state.run,
                nodes=[NodeStateOut.of(node, item) for node, item in state.nodes.items()],
                vision=state.vision,
            ),
            reviews=[
                RuleReviewOut.of(review, review.rule_id in by_resubmission)
                for review in document.reviews
            ]
            if access is SpaceRole.EDIT
            else [],
            resubmission=None
            if document.resubmission is None or access is not SpaceRole.EDIT
            else ResubmissionOut.of(document.resubmission),
            retention=maybe(RetentionOut.of, document.retention),
            hidden=maybe(HiddenOut.of, document.hidden),
            trash=None if trash is None or kept is None else TrashOut.of(trash, kept, into or {}),
            created_at=document.created_at,
            updated_at=document.updated_at,
            **more,
        )


class ListedDocument(DocumentDetails):
    """A document of a list or a search, with whether it stands in the caller's inbox."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{**_DOCUMENT_EXAMPLE, "in_inbox": True}]}
    )

    in_inbox: bool = Field(
        description=(
            "It stands open in the caller's inbox (`GET /inbox`; with `all_users`, in every "
            "user's): in processing, yellow, red, green under a review a rule asked for (until "
            "it is confirmed), or new and not seen by the caller."
        )
    )

    @classmethod
    def listed(
        cls, item: Listed | SearchItem, by_resubmission: Collection[RuleId]
    ) -> ListedDocument:
        return cls.of(
            item.document, item.access, by_resubmission=by_resubmission, in_inbox=item.in_inbox
        )


class DocumentPage(ResponseBody):
    items: list[ListedDocument]
    next_cursor: str | None = Field(
        description="Pass as `cursor` for the next page; null on the last page."
    )


class TrashPage(ResponseBody):
    items: list[DocumentDetails] = Field(
        description="The documents in the trash, the latest put there first, each with `trash`."
    )
    next_cursor: str | None = Field(
        description="Pass as `cursor` for the next page; null on the last page."
    )


class ValueCount(ResponseBody):
    id: UUID | None = Field(description="The contact, type, topic or tag; null: without one.")
    count: int


class MonthCount(ResponseBody):
    month: str = Field(description="ISO 8601, `2026-09`.", examples=["2026-09"])
    count: int


class YearCount(ResponseBody):
    year: int
    count: int
    months: list[MonthCount] = Field(description="Its months with documents, newest first.")


class DocumentCountOut(ResponseBody):
    total: int = Field(description="How many documents.")


class DocumentOrderOut(ResponseBody):
    ids: list[UUID] = Field(
        description=f"The documents in the order of the list, the first {ORDER_LIMIT}."
    )
    total: int = Field(description="Documents that match the filter.")


class FieldSumOut(ResponseBody):
    field_id: UUID
    currency: str | None = Field(description="An amount's ISO 4217 code; none for a number.")
    total: str = Field(examples=["2931.40"], description="Decimal number as text, exact.")
    documents: int = Field(description="Documents with a value.")

    @classmethod
    def of(cls, sum: FieldSum) -> FieldSumOut:
        return cls(
            field_id=sum.field,
            currency=sum.currency,
            total=decimal_text(sum.total),
            documents=sum.documents,
        )


class DocumentSumsOut(ResponseBody):
    sums: list[FieldSumOut] = Field(
        description=(
            "By field and currency, in the order of `field_id`; a field without values in none."
        )
    )


class DocumentFacetsOut(ResponseBody):
    """How many documents of the filter have each value, for the filters of the document view.
    Contacts, types, groups, topics and the period combine as either-or and count without
    their own choice (what one more would add); tags count with the whole filter."""

    total: int = Field(description="The documents of the whole filter.")
    contacts: list[ValueCount] = Field(description="Most first; null: without a contact.")
    document_types: list[ValueCount] = Field(description="Most first; null: without a type.")
    contact_groups: list[ValueCount] = Field(
        description="Most first; a group counts the documents of its contacts and those below."
    )
    document_type_groups: list[ValueCount] = Field(
        description="Most first; a group counts the documents of its types and those below."
    )
    topics: list[ValueCount] = Field(
        description="Most first; a topic counts the documents with it or one below it."
    )
    tags: list[ValueCount] = Field(
        description="Most first; a tag counts the documents with it or one below it."
    )
    years: list[YearCount] = Field(description="By document date, newest first.")
    undated: int = Field(description="Documents without a document date.")

    @classmethod
    def of(cls, facets: DocumentFacets) -> DocumentFacetsOut:
        def counted(counts: Mapping[Any, int]) -> list[ValueCount]:
            ranked = sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))
            return [ValueCount(id=id, count=count) for id, count in ranked]

        years: dict[int, list[MonthCount]] = {}
        for month, count in sorted(facets.months.items(), reverse=True):
            years.setdefault(int(month[:4]), []).append(MonthCount(month=month, count=count))
        return cls(
            total=facets.total,
            contacts=counted(facets.contacts),
            document_types=counted(facets.document_types),
            contact_groups=counted(facets.contact_groups),
            document_type_groups=counted(facets.document_type_groups),
            topics=counted(facets.topics),
            tags=counted(facets.tags),
            years=[
                YearCount(year=year, count=sum(month.count for month in months), months=months)
                for year, months in years.items()
            ],
            undated=facets.undated,
        )


class DocumentPatch(RequestBody):
    """Fields left out stay as they are; null removes a value. A new contact that does not
    enable the document's topic removes the topic; a topic given must be one the contact
    enables (422), unless an admin gives it: it is then enabled at the contact."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Electricity bill March",
                    "contact_id": "01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b",
                    "tag_ids": ["01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b"],
                    "document_date": "2026-03-31",
                    "fields": {
                        "01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b": {
                            "amount": "84.20",
                            "currency": "EUR",
                        }
                    },
                }
            ]
        },
    )

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    contact_id: UUID | None = None
    document_type_id: UUID | None = None
    topic_id: UUID | None = None
    tag_ids: list[UUID] | None = Field(default=None, max_length=MAX_TAGS)
    document_date: date | None = None
    fields: dict[UUID, FieldValueIn] | None = Field(
        default=None,
        description="Values by field id, in the form of `fields` above; null removes.",
    )
    created_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When the document came in, with a time zone; not in the future, not null. Changed "
            "alone, it confirms nothing and the rules do not run."
        ),
    )


class ImportedReviewIn(RequestBody):
    """Why a person should look at a document taken over from another system."""

    reason: str = Field(min_length=1, max_length=MAX_REVIEW_REASON)
    field: str | None = Field(
        default=None,
        description=(
            "The field the reason is about (`contact`, `document_type`, `topic`, `tags`, "
            "`document_date`, `title` or `field:<id>`); it is open in the inbox and, without "
            "a value, needs a decision. Null: the document as a whole."
        ),
    )
    code: ReasonCode | None = Field(
        default=None,
        description=(
            "A reason the migration gives of its own: its code (`paperless_*_review`, see "
            "`x-reasons`), with `reason` as its English text; clients translate it. None for a "
            "reason a person wrote."
        ),
    )
    params: dict[str, Any] = Field(
        default_factory=dict, description="The code's parameters (`name`: the Paperless object)."
    )


class ImportedMetadataIn(RequestBody):
    """The metadata a document taken over from another system comes with (form field
    `metadata` of `POST /documents`, as JSON)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Electricity bill March",
                    "contact_id": "01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b",
                    "tag_ids": ["01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b"],
                    "document_date": "2026-03-31",
                    "fields": {"01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b": "84.20"},
                    "created_at": "2026-04-02T09:15:00+02:00",
                }
            ]
        },
    )

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    contact_id: UUID | None = None
    document_type_id: UUID | None = None
    tag_ids: list[UUID] = Field(default_factory=list, max_length=MAX_TAGS)
    document_date: date | None = None
    fields: dict[UUID, FieldValueIn] = Field(
        default_factory=dict, description="Values by field id, as in `PATCH /documents/{id}`."
    )
    created_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When the document came in at the source system, with a time zone; not in the "
            "future. It becomes the document's `created_at`."
        ),
    )
    review: list[ImportedReviewIn] = Field(
        default_factory=list,
        max_length=MAX_REVIEWS,
        description=(
            "Reasons to have a person look at the document: it waits in the inbox (yellow) "
            "with the values applied, and is filed once confirmed."
        ),
    )


METADATA_LIMIT = 48 * 1024  # bytes of the metadata field


class UploadFields(FormFields):
    """The text fields of the form of `POST /documents`; a blank one counts as not given."""

    LIMITS: ClassVar[Mapping[str, int]] = {"metadata": METADATA_LIMIT}

    space_id: UUID | None = Field(
        default=None,
        description=("Target space, one the caller edits; default: the uploader's personal space."),
        json_schema_extra={"format": "uuid"},
    )
    channel: Literal["migration"] | None = Field(
        default=None,
        description=(
            "The intake channel, for rules. Default: `web` with a session, `api` with an "
            "API token; `migration` for imports from another system (admins only)."
        ),
        json_schema_extra={"enum": [Channel.MIGRATION.value]},
    )
    uploaded_by: UUID | None = Field(
        default=None,
        description=(
            "Admins only: the active user named as the document's uploader. Default: the "
            "caller. Without `space_id` the document goes to their personal space."
        ),
        json_schema_extra={"format": "uuid"},
    )
    metadata: Json[ImportedMetadataIn] | None = Field(
        default=None,
        description=(
            "Admins only, with `channel=migration`: JSON of the metadata the document comes "
            f"with (up to {METADATA_LIMIT // 1024} KiB), as `ImportedMetadataIn` (its "
            "`contentSchema`). Classification and field extraction apply it instead of asking "
            "the language model; the other nodes and the rules run as usual."
        ),
        json_schema_extra={
            "contentMediaType": "application/json",
            "contentSchema": {"$ref": "#/components/schemas/ImportedMetadataIn"},
        },
    )

    @field_validator("*", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class MoveRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"space_id": "01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b"}]},
    )

    space_id: UUID


class DocumentTextOut(ResponseBody):
    """A piece of the text read from the archive; offsets and lengths count characters."""

    text: str
    offset: int
    total_length: int
    next_offset: int | None = Field(description="Where the next piece starts; null at the end.")


class LogEntry(ResponseBody):
    """One execution of one node."""

    node: Node
    run: int
    outcome: Outcome
    reason: str | None = Field(description="Why, in English; several reasons joined by `; `.")
    reasons: list[ReasonOut] = Field(
        default_factory=list,
        description=(
            "The reasons with their codes, in the same order; for an entry written before they "
            "had codes, one as written (`text`)."
        ),
    )
    confidence: float | None = Field(
        description=(
            "The judge's and the fields node's summary of their checks, not a probability: the "
            "lowest of their fields' (`FieldCheckOut.confidence`)."
        )
    )
    model_version: str | None = Field(examples=["ocrmypdf 17.13.0, tesseract 5.5.0"])
    by: UUID | None = Field(
        description=(
            "The person who confirmed the step, or who set off an entry beside processing (a "
            "change, a rule applied on request, a space they chose); null for what Lekto did by "
            "itself. The account may be gone."
        )
    )
    via_token: str | None = Field(
        description=(
            "The name of the API token `by` acted through, as it was then; null in the web UI."
        )
    )
    input: dict[str, Any]
    output: dict[str, Any]
    pipeline_version: str
    started_at: datetime
    duration_ms: float

    @classmethod
    def of(cls, run: NodeRun) -> LogEntry:
        result = run.result
        by, via = result.decided_by
        return cls(
            node=run.node,
            run=run.run,
            outcome=result.outcome,
            reason=result.reason,
            reasons=[ReasonOut.of(reason) for reason in result.reasons],
            confidence=result.confidence,
            model_version=result.model_version,
            by=by,
            via_token=None if via is None else via.name,
            input=dict(result.input),
            output=dict(result.output),
            pipeline_version=run.pipeline_version,
            started_at=run.started_at,
            duration_ms=run.duration.total_seconds() * 1000,
        )


class AnswerPartOut(ResponseBody):
    """A part of a model's answer, in characters (Unicode code points) from 0."""

    start: int = Field(description="First character, from 0.")
    end: int = Field(description="After the last character.")


class SentImageOut(ResponseBody):
    """A page image that went with a call: its page and size, not its content."""

    page: int = Field(description="The page, from 1.")
    width: int = Field(description="Pixels, as sent.")
    height: int = Field(description="Pixels, as sent.")


class ModelCallOut(ResponseBody):
    """One request to the language model and its answer. A call of the signal or the fields node
    (since `propose-6`, `extract-6`) sent `system`, `document`, `task` and, after an unfit
    answer, `retry`, each a message in this order; a call of one message has it in `user`."""

    system: str = Field(description="The system message, the same for every call.")
    user: str = Field(
        description="The one message of a call that sent one: a page the VLM read, the context "
        "a webhook got for a model call (without the task and the links; its "
        "`document.page_images` is how many page images were offered), a call before "
        "`propose-6`; else empty."
    )
    document: str = Field(description="The document's text in its markers; else empty.")
    task: str = Field(description="What the call wanted, after the document; else empty.")
    retry: str | None = Field(
        description="After an answer that did not fit: what was wrong, sent last."
    )
    request: Literal["", "facts", "type"] = Field(
        description="A further request about the document (`facts`: the facts with their "
        "role; `type`: the fields of the type it was given once it was done); empty for the "
        "node's first request and its attempts."
    )
    images: list[SentImageOut] = Field(
        description="The page images that went in the document's message after its text "
        "(`LEKTO_LLM_PAGE_IMAGES`); empty without, and for a webhook, which fetches them "
        "itself (see `user`)."
    )
    answer: str = Field(description="The model's text as it came.")
    read: AnswerPartOut | None = Field(
        description="The part of `answer` Lekto read where it read a part: the last JSON object "
        "of an answer that is no JSON as a whole (a model that corrected itself); the rest was "
        "discarded. Null where it read the whole answer."
    )
    model: str = Field(examples=["qwen3:8b"])
    input_tokens: int | None = Field(
        description="All tokens of the input, read from `usage` in either form, those read from "
        "the cache and written to it included; null where the endpoint reported none."
    )
    output_tokens: int | None = Field(
        description="All tokens of the output, read from `usage` in either form; null where the "
        "endpoint reported none."
    )
    usage: dict[str, Any] = Field(
        description=(
            "The endpoint's usage report as it sent it: OpenAI's (`prompt_tokens`, "
            "`completion_tokens`) or Anthropic's (`input_tokens` beside "
            "`cache_creation_input_tokens` and `cache_read_input_tokens`, `output_tokens`), "
            "with some endpoints (Ollama through OpenWebUI) durations and speeds; empty if "
            "none."
        )
    )

    @classmethod
    def of(cls, call: ModelCall) -> ModelCallOut:
        return cls(
            system=call.system,
            user=call.user,
            document=call.document,
            task=call.task,
            retry=call.retry,
            request=_further_request(call.request),
            images=[
                SentImageOut(page=image.page, width=image.width, height=image.height)
                for image in call.images
            ],
            answer=call.answer,
            read=None
            if (part := call.read_part()) is None
            else AnswerPartOut(start=part[0], end=part[1]),
            model=call.model,
            input_tokens=prompt_tokens(call.usage),
            output_tokens=completion_tokens(call.usage),
            usage=dict(call.usage),
        )


def _further_request(request: str) -> Literal["", "facts", "type"]:
    if request == FACTS_SCHEMA:
        return FACTS_SCHEMA
    return TRIGGER_TYPE if request == TRIGGER_TYPE else ""


class RunExchangeOut(ResponseBody):
    """What a node sent to the language model in one processing run."""

    run: int
    calls: list[ModelCallOut] = Field(
        description="One call, or two after an answer that did not fit the schema; then those "
        "of a further request (`request`)."
    )

    @classmethod
    def of(cls, exchange: RunExchange) -> RunExchangeOut:
        return cls(run=exchange.run, calls=[ModelCallOut.of(call) for call in exchange.calls])


class ReprocessRequest(RequestBody):
    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"examples": [{"from_node": "judge"}]}
    )

    from_node: ReprocessNode = Field(
        description="Discard the results from this node on and process again from there."
    )


class DocumentChanged(DocumentDetails):
    rules: list[RuleReportOut] | None = Field(
        default=None,
        description=(
            "For editors: the rules the change set off (they hold now and did not before) "
            "and what they did. Nothing turns yellow; what could not be applied is listed."
        ),
    )


class DocumentOutOfReach(ResponseBody):
    """After a change: the rules filed the document where the caller can no longer read it.
    The change is stored; nothing else about the document is shown."""

    id: UUID
    access: None = Field(default=None, description="The caller can no longer read the document.")


class VisibilityOut(ResponseBody):
    """Who sees the document: the members of its space; readers only once it is green."""

    space_id: UUID
    members: list[MemberOut] = Field(
        description="The space's members with their roles; readers see the document once green."
    )

    @classmethod
    def of(cls, space: Space) -> VisibilityOut:
        return cls(
            space_id=space.id,
            members=[
                MemberOut(user_id=user, role=role) for user, role in sorted(space.members.items())
            ],
        )


class DocumentPreviewOut(ResponseBody):
    """What a change would do; nothing is stored."""

    document: DocumentDetails | None = Field(
        description="The document after the change; null if the caller could not read it then."
    )
    changed: list[str] = Field(
        description="Fields that would change: `title`, `contact`, `document_type`, `topic`, "
        "`tags`, `document_date`, `field:<id>`, `space`."
    )
    rules: list[RuleReportOut] | None = Field(
        description="For editors: the rules the change would set off, and what they would do."
    )
    visibility: VisibilityOut | None = Field(
        description="Who would see the document; null if the caller could not read it then."
    )


class PageReadingOut(ResponseBody):
    page: int = Field(description="From 1.")
    words: int = Field(description="The words recognised on the page.")
    unsure: int = Field(
        description=(
            "Of them, those the reader was unsure of: below 60 % of Tesseract's confidence, "
            "or what the vision language model could not read."
        )
    )
    content: int | None = Field(
        description=(
            "Of the words, those that are content: not dot leaders, rules, stray marks of one "
            "or two characters, or small print. Null where content was not counted (read "
            "before it was, or by the vision language model)."
        )
    )
    content_unsure: int | None = Field(
        description="Of the content words, those the reader was unsure of; null with `content`."
    )
    poor: bool = Field(
        description=(
            "The page counts as poorly read (`LEKTO_OCR_POOR_READING_THRESHOLD`): by its content "
            "words where counted, else by all."
        )
    )


class ReadingOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "vision": False,
                    "asked": False,
                    "pages": [
                        {
                            "page": 1,
                            "words": 50,
                            "unsure": 6,
                            "content": 42,
                            "content_unsure": 4,
                            "poor": True,
                        }
                    ],
                    "advice": "poor_page",
                }
            ]
        }
    )

    vision: bool = Field(description="The archive's text was read by the vision language model.")
    asked: bool = Field(
        description=(
            "A person asked the model for that reading (`POST /documents/{id}/vision`): it "
            "read every page. False where the model read by itself as `LEKTO_VISION_READ` says "
            "(`read` in `GET /pipeline`), and where it did not read."
        )
    )
    pages: list[PageReadingOut] = Field(
        description=(
            "Each page the reader recognised, by the archive's latest OCR; none for pages "
            "with text of their own, and for documents read before the readings were logged."
        )
    )
    advice: VisionAdvice | None = Field(
        description=(
            "Why reading the document with the vision language model is advised, if it is: "
            "`no_text`, the OCR found no text (red); `nothing_recognised`, classification "
            "recognised nothing in the text read (red); `poor_page`, it waits for a person and "
            "a page was read poorly. None once the model has read it."
        )
    )

    @classmethod
    def of(cls, reading: DocumentReading) -> ReadingOut:
        return cls(
            vision=reading.vision,
            asked=reading.asked,
            pages=[
                PageReadingOut(
                    page=page.page,
                    words=page.words,
                    unsure=page.unsure,
                    content=page.content,
                    content_unsure=page.content_unsure,
                    poor=page.page in reading.poor,
                )
                for page in reading.pages
            ],
            advice=reading.advice,
        )
