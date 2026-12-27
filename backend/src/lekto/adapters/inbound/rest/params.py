"""Query parameters that routes share: the filter of documents (`GET /documents`,
`POST /documents/search`), the switches to every user's documents and rules (`all_users`),
document counts, the page of an intake channel's log, the order of a list and the time zone;
and how their descriptions say who may call them
(`.knowledge/architecture/lekto-reasons-rest.md`)."""

from dataclasses import replace
from datetime import date
from enum import StrEnum
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, Query
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator

from lekto.adapters.inbound.lanes import LANES, LaneFilter
from lekto.adapters.inbound.limits import MAX_SELECTED
from lekto.adapters.inbound.rest.auth import CurrentUser
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.schemas.conditions import MAX_CONDITIONS_REF, open_conditions
from lekto.adapters.inbound.rest.schemas.refs import fact_criterion
from lekto.adapters.inbound.schemas import MAX_POSITION, maybe
from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.filters import Without
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import ContactId, DocumentTypeId, FieldId, SpaceId, TagId, id_reference
from lekto.core.domain.inbox import OPEN_TABS, InboxTab, InboxWanted
from lekto.core.domain.lenses import MAX_FILTER_FACTS, MAX_FILTER_VALUES, HiddenFilter, LensSort
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.periods import Period
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.identity import RefCipher
from lekto.core.ports.repository import PAGE_LIMIT, DocumentFilter, DocumentOrder, SortKey

ADMINS_ONLY = "Admins only."
DOCUMENT_EDITORS = "Editors of the document's space and admins."


def needs(right: TokenRight) -> str:
    """The sentence of an endpoint's description for who holds `right`, a right of a role that
    admins hold as well; 403 for others."""
    return f"Needs `{right.value}`, from a role or as an admin (403)."


def tag_rights(*, creating: bool = False) -> str:
    """The same for a tag, whose scope decides the right."""

    def right(scope: TagScope) -> str:
        return (scope.upkeep.create if creating else scope.upkeep.maintain).value

    return (
        f"Needs the right of its scope, from a role or as an admin (403): "
        f"`{right(TagScope.DOCUMENT)}` for a document tag or topic, `{right(TagScope.CONTACT)}` "
        f"for a contact group, `{right(TagScope.DOCUMENT_TYPE)}` for a type group."
    )


SESSION_ONLY_NOTE = " Needs a session; API tokens are refused (403)."

MAX_IDS = MAX_FILTER_VALUES
"""Ids of one kind a filter names at most: as many as a lens holds."""
MAX_FACTS = MAX_FILTER_FACTS
"""Facts a filter names at most: as many as a lens holds."""
MAX_ZONE = 64
"""Characters of an IANA time zone name."""


type Ids = Annotated[list[UUID] | None, Query(max_length=MAX_IDS)]


def document_filter(
    contact_id: Ids = None,
    document_type_id: Ids = None,
    tag_id: Ids = None,
    space_id: Ids = None,
    lane: Annotated[list[LaneFilter] | None, Query(max_length=len(LaneFilter))] = None,
    field_id: UUID | None = None,
    field_from: Annotated[
        date | None,
        Query(
            description=(
                "With `field_id` of a date or period field: its value lies on or after this day "
                "(a period: ends on or after it). 422 without `field_id`, or for a field of "
                "another type."
            )
        ),
    ] = None,
    field_to: Annotated[
        date | None,
        Query(
            description=(
                "With `field_id` of a date or period field: its value lies on or before this "
                "day (a period: starts on or before it)."
            )
        ),
    ] = None,
    contact_group_id: Ids = None,
    document_type_group_id: Ids = None,
    topic_id: Ids = None,
    document_date_from: date | None = None,
    document_date_to: date | None = None,
    fact: Annotated[
        list[str] | None,
        Query(
            max_length=MAX_FACTS,
            description=(
                "A fact the document has (none a person rejected), as `kind:ref`: the value by "
                "its reference (`ref`, from `POST /identifiers/refs` or an answer that names "
                "the value), never as written; `kind` alone for any value (`invoice_number`, "
                "`contract_number:<ref>`). Several: all of them. A person's facts (the kinds "
                "that are a person's alone) only for admins (403); 422 for an unknown kind or a "
                "reference that names no value of the kind."
            ),
        ),
    ] = None,
    not_contact_id: Ids = None,
    not_document_type_id: Ids = None,
    not_tag_id: Ids = None,
    not_space_id: Ids = None,
    not_contact_group_id: Ids = None,
    not_document_type_group_id: Ids = None,
    not_topic_id: Ids = None,
    without: Annotated[
        list[Without] | None,
        Query(
            max_length=len(Without),
            description=(
                "Kinds a document may also lack: with values of the kind chosen, one of them or "
                "none; without, only documents that have none (`tags`: all chosen tags, or no "
                "tag at all)."
            ),
        ),
    ] = None,
    conditions: Annotated[
        str | None,
        Query(
            max_length=MAX_CONDITIONS_REF,
            description=(
                "Conditions as the rules have them (a field, a fact, the documents it refers "
                "to, the channel, the mail and the folder it came with, a lens), by their "
                "reference from `POST /documents/conditions`, never as written: only the "
                "caller's own opens (422 otherwise)."
            ),
        ),
    ] = None,
    hidden: Annotated[
        HiddenFilter,
        Query(
            description=(
                "The hidden documents: left out (`false`, the default), only they (`true`), or "
                "both (`any`)."
            )
        ),
    ] = HiddenFilter.FALSE,
    expired: Annotated[
        bool | None,
        Query(
            description=(
                "Only the documents whose retention date has come, today (in the time zone of "
                "`TZ`) or before (true), or those without one or with a later one (false)."
            )
        ),
    ] = None,
    resubmission: Annotated[
        bool | None,
        Query(
            description=(
                "Only the documents with a resubmission set (true) or without one (false), as "
                "their editors see it: in a space the caller only reads, a document counts as "
                "without one."
            )
        ),
    ] = None,
    *,
    context: Context,
    user: CurrentUser,
) -> DocumentFilter:
    """The query parameters of the document list as a filter (the search takes the same).
    Several contacts, types, spaces, contact groups, type groups or topics: one of them (each
    kind one set). Each tag is a set of its own: all of them. The service adds the tags below
    them. `document_date_from`, `document_date_to`: the document date lies between them, both
    days included (either end may stay open). `field_from`, `field_to` likewise for the value of
    the field `field_id`: a date lies between them, a period shares a day with them. `not_…`:
    none of them (a document without one of the kind stays; a tag, group or topic with those
    below it). The hidden documents are left out unless `hidden` says otherwise."""

    chosen = DocumentFilter.chosen(
        contacts=(ContactId(id) for id in contact_id or ()),
        document_types=(DocumentTypeId(id) for id in document_type_id or ()),
        tags=(TagId(id) for id in tag_id or ()),
        contact_groups=(TagId(id) for id in contact_group_id or ()),
        document_type_groups=(TagId(id) for id in document_type_group_id or ()),
        topics=(TagId(id) for id in topic_id or ()),
        spaces=(SpaceId(id) for id in space_id or ()),
        field=maybe(FieldId, field_id),
        field_values=_field_values(field_id, field_from, field_to),
        document_dates=_dates(document_date_from, document_date_to),
        facts=(_fact(item, context.refs) for item in dict.fromkeys(fact or ())),
    )
    return replace(
        chosen,
        lanes=frozenset(LANES[item] for item in lane) if lane else None,
        not_contacts=frozenset(ContactId(id) for id in not_contact_id or ()),
        not_document_types=frozenset(DocumentTypeId(id) for id in not_document_type_id or ()),
        not_tags=frozenset(TagId(id) for id in not_tag_id or ()),
        not_spaces=frozenset(SpaceId(id) for id in not_space_id or ()),
        not_contact_groups=frozenset(TagId(id) for id in not_contact_group_id or ()),
        not_document_type_groups=frozenset(TagId(id) for id in not_document_type_group_id or ()),
        not_topics=frozenset(TagId(id) for id in not_topic_id or ()),
        without=frozenset(without or ()),
        conditions=None
        if conditions is None
        else open_conditions(context.refs, user.id, conditions),
        hidden=hidden.hidden,
        expired=expired,
        resubmitted=resubmission,
    )


def _fact(written: str, refs: RefCipher) -> FactCriterion:
    """A fact of the filter as `kind:ref` or `kind`, the value by its reference (base64url, no
    colon). 422 with the reason for one that is none."""
    parts = [part.strip() for part in written.split(":")]
    if len(parts) > 2 or not parts[0]:
        raise ValidationError(because(ReasonCode.FACT_CRITERION_EMPTY))
    kind, ref = parts[0], parts[1] if len(parts) == 2 else ""
    if kind not in IdentifierKind:
        raise ValidationError(because(ReasonCode.FACT_KIND_UNKNOWN, kind=kind))
    return fact_criterion(refs, IdentifierKind(kind), ref or None)


def _dates(start: date | None, end: date | None, *, to: str = "document_date_to") -> Period | None:
    """The period of the document dates (or of the parameter `to` ends); an end before the
    start is a 422 at its place."""
    if start is not None and end is not None and end < start:
        raise _invalid(to, "the end of the period lies before its start", end.isoformat())
    return Period.between(start, end)


def _field_values(field: UUID | None, start: date | None, end: date | None) -> Period | None:
    """The period of the field's values; one without the field is a 422 at `field_id`."""
    period = _dates(start, end, to="field_to")
    if period is not None and field is None:
        raise _invalid("field_id", "`field_from` and `field_to` need the field", None)
    return period


def _invalid(parameter: str, message: str, value: str | None) -> RequestValidationError:
    return RequestValidationError(
        [{"type": "value_error", "loc": ("query", parameter), "msg": message, "input": value}]
    )


Filter = Annotated[DocumentFilter, Depends(document_filter)]


def listed_filter(
    filter: Filter,
    ids: Annotated[
        list[str] | None,
        Query(
            max_length=MAX_SELECTED,
            description=(
                "Documents by id: the whole id, or its end of at least 8 characters (a short "
                "id, as MCP names documents; an end several documents share finds each). "
                "Several: any of them. The list, its order, its count, its facets and an action "
                "on many take it; the search does not."
            ),
        ),
    ] = None,
) -> DocumentFilter:
    """The filter of the list (`document_filter`) with the documents it names by id."""
    if not ids:
        return filter
    references = {id_reference(item) for item in ids}
    if None in references:
        raise _invalid(
            "ids",
            "an id is the whole id or its end of at least 8 hex characters",
            next(item for item in ids if id_reference(item) is None),
        )
    return replace(filter, ids=frozenset(item for item in references if item is not None))


Listed = Annotated[DocumentFilter, Depends(listed_filter)]
InInbox = Annotated[
    bool | None,
    Query(
        description=(
            "Only the documents that stand open in the caller's inbox (true) or those that do "
            "not (false), as `in_inbox` marks them and `GET /inbox/summary` counts them: in "
            "processing, to review, to intervene, or new and not seen by the caller since; in "
            "the spaces the caller edits, with `all_users` in every user's inbox (with the "
            "caller's own seen). The list, its order, its count, its sums, its facets, the "
            "search, the stream and an action on many take it."
        )
    ),
]
OpenInboxTab = StrEnum(  # type: ignore[misc]
    "OpenInboxTab", {tab.name: tab.value for tab in OPEN_TABS}
)
OpenInboxTab.__doc__ = "The tabs of an inbox but `done`."


def inbox_wanted(
    in_inbox: InInbox = None,
    inbox_tab: Annotated[
        OpenInboxTab | None,
        Query(
            description=(
                "Only the documents that stand under this tab of the caller's inbox, as "
                "`GET /inbox` lists them; with `all_users` of every user's inbox. The inbox "
                "lists the hidden ones too: take them with `hidden=any`. Not beside `in_inbox`."
            )
        ),
    ] = None,
) -> InboxWanted:
    if inbox_tab is None:
        return in_inbox
    if in_inbox is not None:
        raise _invalid("inbox_tab", "give in_inbox or inbox_tab, not both", inbox_tab)
    return InboxTab(inbox_tab)


Inboxed = Annotated[InboxWanted, Depends(inbox_wanted)]
AllDocuments = Annotated[
    bool, Query(description="Every user's documents instead of the caller's reach (admins).")
]
CountAll = Annotated[
    bool, Query(description="Count every user's documents instead of the caller's reach (admins).")
]
AllInboxes = Annotated[
    bool,
    Query(
        description="Every user's inbox instead of the caller's, with the caller's seen (admins)."
    ),
]
AllRules = Annotated[
    bool, Query(description="The rules of every space instead of the caller's (admins).")
]
AllSpaces = Annotated[bool, Query(description="Every space instead of the caller's (admins).")]
DocumentCounts = Annotated[
    bool, Query(description="Count the documents of each (`document_count`).")
]
LogOffset = Annotated[int, Query(ge=0, le=MAX_POSITION)]
"""Where a page of an intake channel's log (mails, files) starts."""
LogLimit = Annotated[int, Query(ge=1, le=PAGE_LIMIT)]
"""How many entries a page of an intake channel's log holds at most."""


DocumentListSort = StrEnum(  # type: ignore[misc]
    "DocumentListSort",
    {sort.name: sort.value for sort in LensSort if sort is not LensSort.RELEVANCE},
)
DocumentListSort.__doc__ = (
    "The keys of `DocumentSort`, and `field`: by the value of the field `sort_field_id`.\n"
    "Only the list sorts by a field."
)
DocumentSort = StrEnum(  # type: ignore[misc]
    "DocumentSort",
    {
        sort.name: sort.value
        for sort in LensSort
        if sort is not LensSort.RELEVANCE and not sort.by_field
    },
)
DocumentSort.__doc__ = (
    "A key to sort by, descending with a `-` before it. Documents without a date come last\n"
    "either way."
)
# Both are a lens's sorts (`LensSort`) without `relevance`, the search's without `field` too:
# a key the lenses gain reaches the list and the search.

SortField = Annotated[
    UUID | None, Query(description="The field to sort by with `sort=field` or `-field`.")
]


def order_of(sort: str, field: FieldId | None = None) -> DocumentOrder:
    """A key of `DocumentListSort` or `DocumentSort` as an order; ValidationError unless
    `field` is given exactly for `field` and `-field`."""
    return DocumentOrder(SortKey(sort.lstrip("-")), ascending=not sort.startswith("-"), field=field)


def _zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        raise ValueError(f"unknown time zone: {name!r:.80}") from None
    return name


Zone = Annotated[
    str,
    Query(
        max_length=MAX_ZONE,
        description="The IANA time zone the days and months are counted in.",
        examples=["Europe/Berlin"],
    ),
    AfterValidator(_zone),
]
