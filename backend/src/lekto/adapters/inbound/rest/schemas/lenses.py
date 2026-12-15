"""Lenses: a user's saved looks at the documents."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.rest.schemas.conditions import (
    CONDITIONS_HELP,
    FilterAllGroup,
    FilterAnyGroup,
    conditions_domain,
    conditions_out,
    conditions_ref,
    seal_conditions,
)
from lekto.adapters.inbound.rest.schemas.refs import MAX_REF, fact_criterion, seal
from lekto.adapters.inbound.schemas import RequestBody
from lekto.adapters.inbound.states import HiddenFilter
from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.filters import Without
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
)
from lekto.core.domain.lenses import (
    MAX_CARD_FIELDS,
    MAX_FILTER_FACTS,
    MAX_FILTER_VALUES,
    MAX_NAME_LENGTH,
    MAX_QUERY_LENGTH,
    Grouping,
    Layout,
    Lens,
    LensFilter,
    LensSort,
    RelativePeriod,
)
from lekto.core.domain.validation import MAX_REFERENCES
from lekto.core.ports.identity import RefCipher


def _ids() -> Any:
    """A list of ids of one kind, empty by default."""
    return Field(default_factory=list, max_length=MAX_FILTER_VALUES)


class FactFilterBody(BaseModel):
    """A fact the documents have: of `kind`, with the value of `ref` (from
    `POST /identifiers/refs`); with no `ref` any value."""

    model_config = ConfigDict(extra="forbid")

    kind: IdentifierKind
    ref: str | None = Field(default=None, max_length=MAX_REF, description="The value's reference.")

    def domain(self, refs: RefCipher) -> FactCriterion:
        return fact_criterion(refs, self.kind, self.ref)


class FactFilterOut(BaseModel):
    """A fact the documents have, with its value and the value's reference."""

    kind: IdentifierKind
    value: str | None = Field(description="Normalised, as Lekto compares it.")
    ref: str | None = Field(description="The value's reference, for the `fact` filter.")

    @classmethod
    def of(cls, criterion: FactCriterion, refs: RefCipher) -> FactFilterOut:
        ref = None
        if criterion.value is not None:
            ref = seal(refs, criterion.kind, criterion.value)
        return cls(kind=criterion.kind, value=criterion.value, ref=ref)


class LensFilterBody(BaseModel):
    """The filters as `GET /documents` takes them, with a list for each repeated parameter."""

    model_config = ConfigDict(extra="forbid")

    contact_ids: list[UUID] = _ids()
    document_type_ids: list[UUID] = _ids()
    contact_group_ids: list[UUID] = _ids()
    document_type_group_ids: list[UUID] = _ids()
    topic_ids: list[UUID] = _ids()
    tag_ids: list[UUID] = _ids()
    space_ids: list[UUID] = _ids()
    field_id: UUID | None = None
    field_from: date | None = Field(
        default=None,
        description="With `field_id` of a date or period field, as `field_from` of the list.",
    )
    field_to: date | None = Field(
        default=None,
        description="With `field_id` of a date or period field, as `field_to` of the list.",
    )
    document_date_from: date | None = None
    document_date_to: date | None = None
    document_period: RelativePeriod | None = Field(
        default=None,
        description=(
            "A period that moves with the day the lens is opened; not together with "
            "`document_date_from` or `_to`."
        ),
    )
    facts: list[FactFilterBody] = Field(
        default_factory=list,
        max_length=MAX_FILTER_FACTS,
        description="Facts the documents have, each (`fact` of `GET /documents`).",
    )
    not_contact_ids: list[UUID] = _ids()
    not_document_type_ids: list[UUID] = _ids()
    not_contact_group_ids: list[UUID] = _ids()
    not_document_type_group_ids: list[UUID] = _ids()
    not_topic_ids: list[UUID] = _ids()
    not_tag_ids: list[UUID] = _ids()
    not_space_ids: list[UUID] = _ids()
    without: list[Without] = Field(
        default_factory=list,
        max_length=len(Without),
        description="Kinds a document may also lack (`without` of `GET /documents`).",
    )
    in_inbox: bool | None = Field(
        default=None,
        description=(
            "Only the documents that stand open in the owner's inbox (true) or those that do "
            "not (false), as `in_inbox` of `GET /documents`."
        ),
    )
    hidden: HiddenFilter = Field(
        default=HiddenFilter.FALSE,
        description="The hidden documents, as `hidden` of `GET /documents`: left out by default.",
    )
    expired: bool | None = Field(
        default=None, description="As `expired` of `GET /documents`, as of the day it is opened."
    )
    resubmission: bool | None = Field(
        default=None, description="As `resubmission` of `GET /documents`."
    )
    conditions: FilterAllGroup | FilterAnyGroup | None = Field(
        default=None,
        description=(
            "Conditions as `POST /documents/conditions` takes them, here as written: the "
            f"lens's own. {CONDITIONS_HELP} A lens that searches for words is no condition; "
            "conditions too long for the reference of an address are refused "
            "(`conditions_too_long`), and so are those that would make a lens containing "
            "this one, however deep, fail (`lens_condition_breaks`, naming it)."
        ),
    )

    def domain(self, refs: RefCipher, owner: UserId) -> LensFilter:
        """The filter for the lens of `owner`; ValidationError (`conditions_too_long`) for
        conditions no address would take the reference of (`conditions_ref`)."""
        conditions = None if self.conditions is None else conditions_domain(self.conditions)
        if conditions is not None:
            conditions_ref(refs, owner, conditions)
        return LensFilter(
            contact_ids=tuple(ContactId(id) for id in self.contact_ids),
            document_type_ids=tuple(DocumentTypeId(id) for id in self.document_type_ids),
            contact_group_ids=tuple(TagId(id) for id in self.contact_group_ids),
            document_type_group_ids=tuple(TagId(id) for id in self.document_type_group_ids),
            topic_ids=tuple(TagId(id) for id in self.topic_ids),
            tag_ids=tuple(TagId(id) for id in self.tag_ids),
            space_ids=tuple(SpaceId(id) for id in self.space_ids),
            field_id=None if self.field_id is None else FieldId(self.field_id),
            field_from=self.field_from,
            field_to=self.field_to,
            date_from=self.document_date_from,
            date_to=self.document_date_to,
            relative_period=self.document_period,
            facts=tuple(item.domain(refs) for item in self.facts),
            not_contact_ids=tuple(ContactId(id) for id in self.not_contact_ids),
            not_document_type_ids=tuple(DocumentTypeId(id) for id in self.not_document_type_ids),
            not_contact_group_ids=tuple(TagId(id) for id in self.not_contact_group_ids),
            not_document_type_group_ids=tuple(TagId(id) for id in self.not_document_type_group_ids),
            not_topic_ids=tuple(TagId(id) for id in self.not_topic_ids),
            not_tag_ids=tuple(TagId(id) for id in self.not_tag_ids),
            not_space_ids=tuple(SpaceId(id) for id in self.not_space_ids),
            without=tuple(self.without),
            in_inbox=self.in_inbox,
            hidden=self.hidden.hidden,
            expired=self.expired,
            resubmitted=self.resubmission,
            conditions=conditions,
        )


class LensFilterOut(BaseModel):
    """The filters of a lens as `LensFilterBody`, each fact with its value, the conditions with
    their reference."""

    contact_ids: list[UUID]
    document_type_ids: list[UUID]
    contact_group_ids: list[UUID]
    document_type_group_ids: list[UUID]
    topic_ids: list[UUID]
    tag_ids: list[UUID]
    space_ids: list[UUID]
    field_id: UUID | None
    field_from: date | None
    field_to: date | None
    document_date_from: date | None
    document_date_to: date | None
    document_period: RelativePeriod | None
    facts: list[FactFilterOut]
    not_contact_ids: list[UUID]
    not_document_type_ids: list[UUID]
    not_contact_group_ids: list[UUID]
    not_document_type_group_ids: list[UUID]
    not_topic_ids: list[UUID]
    not_tag_ids: list[UUID]
    not_space_ids: list[UUID]
    without: list[Without]
    in_inbox: bool | None
    hidden: HiddenFilter
    expired: bool | None
    resubmission: bool | None
    conditions: FilterAllGroup | FilterAnyGroup | None
    conditions_ref: str | None = Field(
        description="The conditions' reference, for `conditions` of `GET /documents`."
    )

    @classmethod
    def of(cls, filter: LensFilter, refs: RefCipher, owner: UserId) -> LensFilterOut:
        return cls(
            contact_ids=list(filter.contact_ids),
            document_type_ids=list(filter.document_type_ids),
            contact_group_ids=list(filter.contact_group_ids),
            document_type_group_ids=list(filter.document_type_group_ids),
            topic_ids=list(filter.topic_ids),
            tag_ids=list(filter.tag_ids),
            space_ids=list(filter.space_ids),
            field_id=filter.field_id,
            field_from=filter.field_from,
            field_to=filter.field_to,
            document_date_from=filter.date_from,
            document_date_to=filter.date_to,
            document_period=filter.relative_period,
            facts=[FactFilterOut.of(item, refs) for item in filter.facts],
            not_contact_ids=list(filter.not_contact_ids),
            not_document_type_ids=list(filter.not_document_type_ids),
            not_contact_group_ids=list(filter.not_contact_group_ids),
            not_document_type_group_ids=list(filter.not_document_type_group_ids),
            not_topic_ids=list(filter.not_topic_ids),
            not_tag_ids=list(filter.not_tag_ids),
            not_space_ids=list(filter.not_space_ids),
            without=list(filter.without),
            in_inbox=filter.in_inbox,
            hidden=HiddenFilter.of(filter.hidden),
            expired=filter.expired,
            resubmission=filter.resubmitted,
            conditions=None if filter.conditions is None else conditions_out(filter.conditions),
            conditions_ref=None
            if filter.conditions is None
            else seal_conditions(refs, owner, filter.conditions),
        )


SORT_HELP = (
    "`relevance` (only with `query`), or a key of `GET /documents`; `field` and `-field` sort "
    "by `sort_field_id` (not with `query`). None: as the list or the search sorts by default."
)
GROUPING_HELP = (
    "What the documents stand under: `month` of their document date, `due`: how soon "
    "`due_field_id` is due (overdue, within seven days, later, none), `document_type`, "
    "`contact`."
)
CARD_FIELDS_HELP = f"The fields a card shows, in this order; at most {MAX_CARD_FIELDS}."
DUE_HELP = "A date field: the deadline of the documents (yellow from seven days before, red after)."


class LensCreate(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "To pay",
                    "filter": {"tag_ids": ["01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f80"]},
                    "grouping": "due",
                    "due_field_id": "01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f81",
                    "card_field_ids": [
                        "01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f82",
                        "01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f81",
                    ],
                }
            ]
        },
    )

    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH, description="Unique per user.")
    filter: LensFilterBody = Field(default_factory=LensFilterBody)
    query: str | None = Field(default=None, max_length=MAX_QUERY_LENGTH, description="Words.")
    sort: LensSort | None = Field(default=None, description=SORT_HELP)
    sort_field_id: UUID | None = None
    grouping: Grouping = Field(default=Grouping.NONE, description=GROUPING_HELP)
    layout: Layout = Layout.GRID
    card_field_ids: list[UUID] = Field(
        default_factory=list, max_length=MAX_CARD_FIELDS, description=CARD_FIELDS_HELP
    )
    due_field_id: UUID | None = Field(default=None, description=DUE_HELP)


class LensPatch(RequestBody):
    """Parts left out stay as they are; `null` clears `query`, `sort`, `sort_field_id` and
    `due_field_id`."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "Bills"}]})

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LENGTH)
    filter: LensFilterBody | None = None
    query: str | None = Field(default=None, max_length=MAX_QUERY_LENGTH)
    sort: LensSort | None = Field(default=None, description=SORT_HELP)
    sort_field_id: UUID | None = None
    grouping: Grouping | None = Field(default=None, description=GROUPING_HELP)
    layout: Layout | None = None
    card_field_ids: list[UUID] | None = Field(
        default=None, max_length=MAX_CARD_FIELDS, description=CARD_FIELDS_HELP
    )
    due_field_id: UUID | None = Field(default=None, description=DUE_HELP)


class LensOrder(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "ids": [
                        "01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f83",
                        "01a1f0c2-7c5e-7d43-9b1e-3c4b5d6e7f84",
                    ]
                }
            ]
        },
    )

    ids: list[UUID] = Field(
        max_length=MAX_REFERENCES,
        description="Each of the caller's lenses once, in the new order.",
    )


class LensOut(BaseModel):
    id: UUID
    name: str
    position: int = Field(description="Where it stands among the user's lenses, from 0.")
    filter: LensFilterOut
    query: str | None
    sort: LensSort | None
    sort_field_id: UUID | None
    grouping: Grouping
    layout: Layout
    card_field_ids: list[UUID]
    due_field_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, lens: Lens, refs: RefCipher) -> LensOut:
        return cls(
            id=lens.id,
            name=lens.name,
            position=lens.position,
            filter=LensFilterOut.of(lens.filter, refs, lens.owner_id),
            query=lens.query,
            sort=lens.sort,
            sort_field_id=lens.sort_field_id,
            grouping=lens.grouping,
            layout=lens.layout,
            card_field_ids=list(lens.card_field_ids),
            due_field_id=lens.due_field_id,
            created_at=lens.created_at,
            updated_at=lens.updated_at,
        )
