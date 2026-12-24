"""The tools that look at many documents: list them by filters, or count and sum them on the
server (`.knowledge/decisions/2026-11-01-mcp.md`, decisions 1 and 7)."""

from dataclasses import replace
from datetime import date
from typing import Annotated, Literal, get_args

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.lanes import LANES, LaneFilter
from lekto.adapters.inbound.mcp.names import Names, find
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.adapters.inbound.schemas import MAX_POSITION, FieldJson, field_json
from lekto.adapters.inbound.states import HiddenFilter
from lekto.core.domain.aggregates import Aggregate, FieldSum, GroupBy, GroupKey
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import SUMMED_TYPES, decimal_text
from lekto.core.domain.ids import FieldId, LensId, short_id
from lekto.core.domain.lenses import MAX_FILTER_VALUES, MAX_QUERY_LENGTH
from lekto.core.domain.periods import Period
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.repository import DocumentFilter, DocumentOrder, SortKey, each_tag

MAX_SHOWN_FIELDS = 10
"""Fields a listing shows at most (`fields`)."""
LIST_SIZE = 20
"""Documents one list returns unless the client asks for more."""
LIST_MAX = 50

type LaneName = Literal["green", "yellow", "red", "processing"]
type GroupName = Literal["year", "month", "contact", "document_type", "topic", "tag"]

if set(get_args(LaneName.__value__)) != {lane.value for lane in LaneFilter}:
    raise RuntimeError("LaneName must name every LaneFilter")  # one lane more reaches both


_CREATED = DocumentOrder(SortKey.CREATED)


class ListItem(BaseModel):
    id: str
    title: str
    lane: str | None
    contact: str | None
    document_type: str | None
    topic: str | None
    tags: list[str]
    document_date: date | None
    hidden: bool | None  # only true
    fields: dict[str, FieldJson]


class ListOut(BaseModel):
    items: list[ListItem]
    next_offset: int | None


type SumOut = dict[str, str] | str | None
"""An amount's sum per currency, a number's sum, as decimal text; None for none."""


class GroupOut(BaseModel):
    key: str | None  # none: without one
    count: int
    sum: SumOut


class CountOut(BaseModel):
    count: int
    sum: SumOut
    groups: list[GroupOut] | None
    hits_only: bool | None  # words: as far as the search reaches


def add_listing_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "documents_list",
        "Documents by filters, newest first; or, with group_by or sum, counted: count and the "
        "sum of an amount field per currency or of a number field, per group too. Filters by "
        "name as in documents_search, lane, document_date_from/_to (YYYY-MM-DD); query: with "
        "these words; lens: the filters of a lens (others given replace its own). hidden: leaves "
        "the hidden documents out (false, the default), only they (true), or both (any); "
        "expired: whose retention date has come; resubmission: with one set. fields: names of "
        "fields to show.",
        needs=TokenRight.DOCUMENTS_READ,
    )
    async def documents_list(
        ctx: Context,
        contact: str | None = None,
        document_type: str | None = None,
        tags: Annotated[list[str] | None, Field(max_length=MAX_FILTER_VALUES)] = None,
        topics: Annotated[list[str] | None, Field(max_length=MAX_FILTER_VALUES)] = None,
        lane: LaneName | None = None,
        document_date_from: date | None = None,
        document_date_to: date | None = None,
        query: Annotated[str | None, Field(min_length=1, max_length=MAX_QUERY_LENGTH)] = None,
        lens: str | None = None,
        hidden: HiddenFilter | None = None,
        expired: bool | None = None,
        resubmission: bool | None = None,
        group_by: GroupName | None = None,
        sum: str | None = None,
        fields: Annotated[list[str] | None, Field(max_length=MAX_SHOWN_FIELDS)] = None,
        limit: Annotated[int, Field(ge=1, le=LIST_MAX)] = LIST_SIZE,
        offset: Annotated[int, Field(ge=0, le=MAX_POSITION)] = 0,
    ) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        filter, words = await _lens(context, user, lens)
        if contact is not None:
            filter = replace(filter, contacts=frozenset({names.find_contact(contact)}))
        if document_type is not None:
            chosen = frozenset({names.find_document_type(document_type)})
            filter = replace(filter, document_types=chosen)
        if tags:
            filter = replace(filter, tags=each_tag(names.find_tag(t) for t in tags))
        if topics:
            filter = replace(filter, topics=frozenset(names.find_topic(t) for t in topics))
        if lane is not None:
            filter = replace(filter, lanes=frozenset({LANES[LaneFilter(lane)]}))
        if document_date_from is not None or document_date_to is not None:
            period = Period.between(document_date_from, document_date_to)
            filter = replace(filter, document_dates=period)
        if hidden is not None:
            filter = replace(filter, hidden=hidden.hidden)
        if expired is not None:
            filter = replace(filter, expired=expired)
        if resubmission is not None:
            filter = replace(filter, resubmitted=resubmission)
        words = query or words
        if group_by is not None or sum is not None:
            summed = None if sum is None else _summed(names, sum)
            among = (
                None if words is None else await context.require_search().hits(user, words, filter)
            )
            counted = await context.services.documents.aggregate(
                user,
                filter,
                by=None if group_by is None else GroupBy(group_by),
                field=summed,
                among=among,
            )
            return compact(_counted(counted, group_by, names, words is not None))
        shown = [names.find_field(name).id for name in fields or ()]
        if words is not None:
            page = await context.require_search().search(
                user, words, filter, offset=offset, limit=limit
            )
            documents = [item.document for item in page.items]
            following = page.next_offset
        else:
            # In REST's order without `sort`: newest first by when they came in.
            listed = await context.services.documents.query(
                user, filter, order=_CREATED, offset=offset, limit=limit + 1
            )
            documents = [item.document for item in listed[:limit]]
            following = offset + limit if len(listed) > limit else None
        return compact(
            ListOut(
                items=[
                    ListItem(
                        id=short_id(document.id),
                        title=document.title,
                        lane=None if document.lane is None else document.lane.value,
                        contact=names.contact(document.contact_id),
                        document_type=names.document_type(document.document_type_id),
                        topic=names.topic(document.topic_id),
                        tags=names.tag_names(document.tag_ids),
                        document_date=document.document_date,
                        hidden=document.hidden is not None or None,
                        fields={
                            names.field_name(id): field_json(document.fields[id])
                            for id in shown
                            if id in document.fields
                        },
                    )
                    for document in documents
                ],
                next_offset=following,
            )
        )


async def _lens(
    context: ApiContext, user: Actor, name: str | None
) -> tuple[DocumentFilter, str | None]:
    """The filter and the words of the caller's lens named `name`; without a name, none but
    the hidden documents left out."""
    if name is None:
        return DocumentFilter(hidden=False), None
    lenses = {lens.id: lens for lens in await context.services.lenses.list_lenses(user)}
    lens = lenses[LensId(find("lens", name, {id: lens.name for id, lens in lenses.items()}))]
    return context.services.lenses.documents_of(lens), lens.query


def _summed(names: Names, name: str) -> FieldId:
    definition = names.find_field(name)
    if definition.data_type not in SUMMED_TYPES:
        raise ValidationError(f"the field '{definition.name}' holds no amount or number")
    return definition.id


def _sum(sums: tuple[FieldSum, ...]) -> SumOut:
    """The sums of one field: per currency for an amount, as it is for a number."""
    if len(sums) == 1 and sums[0].currency is None:
        return decimal_text(sums[0].total)
    return {
        each.currency: decimal_text(each.total) for each in sums if each.currency is not None
    } or None


def _counted(counted: Aggregate, by: GroupName | None, names: Names, words: bool) -> CountOut:
    def key(value: GroupKey) -> str | None:
        if value is None or isinstance(value, str):
            return value
        match by:
            case "contact":
                return names.contact(value)
            case "document_type":
                return names.document_type(value)
            case "topic":
                return names.topic(value)
        return next(iter(names.tag_names([value])), None)

    return CountOut(
        count=counted.total,
        sum=_sum(counted.sums),
        groups=(
            None
            if counted.groups is None
            else [GroupOut(key=key(g.key), count=g.count, sum=_sum(g.sums)) for g in counted.groups]
        ),
        hits_only=True if words else None,
    )
