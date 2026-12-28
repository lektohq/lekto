"""Master data: contacts, document types, tags, field definitions. Everyone reads them;
admins change them. Deleting works only for what nothing uses
(`.knowledge/architecture/lekto-reasons-rest.md`)."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from types import GenericAlias
from typing import Any, Concatenate, Protocol, Self
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from lekto.adapters.inbound.limits import in_words
from lekto.adapters.inbound.rest.auth import MASTER_DATA_AREA, PROTECTED, CurrentUser, right
from lekto.adapters.inbound.rest.context import ApiContext, Context
from lekto.adapters.inbound.rest.params import (
    ADMINS_ONLY,
    CountAll,
    DocumentCounts,
    needs,
    tag_rights,
)
from lekto.adapters.inbound.rest.paths import PREFIX
from lekto.adapters.inbound.rest.presets import EXPORT, export
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.common import NoFields
from lekto.adapters.inbound.rest.schemas.documents import DocumentCountOut
from lekto.adapters.inbound.rest.schemas.master_data import (
    ContactCreate,
    ContactOut,
    ContactPatch,
    DocumentTypeCreate,
    DocumentTypeOut,
    DocumentTypePatch,
    FieldAssignmentsIn,
    FieldComputedOut,
    FieldCreate,
    FieldOut,
    FieldPatch,
    FieldRecomputeOut,
    FieldSwitchIn,
    FieldSwitchOut,
    FieldValuesOut,
    IdentifierAttach,
    IdentifierIn,
    MasterDataOut,
    TagCreate,
    TagOut,
    TagPatch,
)
from lekto.adapters.inbound.rest.schemas.pipeline import QueuedOut
from lekto.adapters.inbound.rest.schemas.presets import PresetExportOut
from lekto.adapters.inbound.rest.schemas.retention import (
    RetentionOutlookIn,
    RetentionOutlookOut,
    period_domain,
)
from lekto.adapters.inbound.rest.upload import read_upload, upload_body
from lekto.adapters.inbound.schemas import maybe
from lekto.core.domain.identifiers import Identifier
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    ProposalId,
    TagId,
    UserId,
)
from lekto.core.domain.master_data import MasterData, TagScope
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.rights import CONTACTS, DOCUMENT_TYPES, Actor, TokenRight, Upkeep
from lekto.core.domain.tag_tree import MAX_LEVELS, TagTree
from lekto.core.ports.images import LOGO_SIZE
from lekto.core.ports.repository import CountBy
from lekto.core.services.automation import VALUES_DAYS, VALUES_SHOWN
from lekto.core.services.logos import LOGO_MAX_SIZE, LOGO_TYPE
from lekto.core.services.master_data import MasterDataService
from lekto.core.services.template_fields import COMPUTED_SHOWN

COUNTS = (
    "Everyone reads them. With `document_counts`, each comes with how many documents within "
    "the caller's reach have it (a field: a value for it), counted in one query; admins count "
    "every document with `all_users` (others: 403)."
)


@dataclass(frozen=True, kw_only=True)
class Kind[K: UUID, E: MasterData, C: BaseModel, P: BaseModel, O: MasterDataOut]:
    """One kind of named master data for `_simple`: the service's methods for it, the rights of a
    role to create and to maintain it, the bodies that create (`C`) and change it (`P`), and its
    answer (`O`, made with `of`). The bodies'
    fields, as validated (a nested body stays a model), are the methods' keyword arguments, as
    `arguments` turns them."""

    path: str
    noun: str  # in summaries: "List document types"
    name: str  # in route names: `create_document_type`
    plural: str  # in the list's route name: `list_document_types`
    id: Callable[[UUID], K]
    list: Callable[[MasterDataService, Actor], Awaitable[list[E]]]
    create: Callable[Concatenate[MasterDataService, Actor, ...], Awaitable[E]]
    get: Callable[[MasterDataService, Actor, K], Awaitable[E]]
    change: Callable[Concatenate[MasterDataService, Actor, K, ...], Awaitable[E]]
    delete: Callable[[MasterDataService, Actor, K], Awaitable[None]]
    upkeep: Upkeep
    create_in: type[C]
    patch_in: type[P]
    out: type[O]
    of: Callable[[E], O]
    counted: CountBy
    arguments: Callable[[dict[str, Any]], dict[str, Any]] = lambda given: given


def _simple[K: UUID, E: MasterData, C: BaseModel, P: BaseModel, O: MasterDataOut](
    kind: Kind[K, E, C, P, O],
) -> APIRouter:
    """List, create, read, change and delete one kind of named master data; a patch passes
    only the fields given."""
    router = APIRouter(
        route_class=MASTER_DATA_AREA,
        prefix=f"/{kind.path}",
        tags=["master data"],
        dependencies=PROTECTED,
    )

    @router.get(
        "",
        name=f"list_{kind.plural}",
        summary=f"List {kind.noun}s",
        description=COUNTS,
        response_model=GenericAlias(list, (kind.out,)),
        responses=problem_responses(401, 403, 422),
    )
    async def list_items(
        user: CurrentUser,
        context: Context,
        document_counts: DocumentCounts = False,
        all_users: CountAll = False,
    ) -> list[O]:
        found = [kind.of(item) for item in await kind.list(context.services.master_data, user)]
        counts = await _counts(context, user, kind.counted, document_counts, all_users)
        return found if counts is None else _with_counts(found, counts)

    @router.post(
        "",
        name=f"create_{kind.name}",
        status_code=201,
        summary=f"Create a {kind.noun}",
        description=needs(kind.upkeep.create)
        + " Names are unique regardless of case. A group in `group_ids` (a topic in "
        "`topic_ids`) that does not exist is `404`, one of another scope `422`.",
        response_model=kind.out,
        responses=problem_responses(401, 403, 404, 409, 422),
    )
    @_body(kind.create_in)
    async def create(body: C, user: CurrentUser, context: Context) -> O:
        given = kind.arguments(dict(body))
        return kind.of(await kind.create(context.services.master_data, user, **given))

    @router.get(
        "/{id}",
        name=f"get_{kind.name}",
        summary=f"A {kind.noun}",
        response_model=kind.out,
        responses=problem_responses(401, 404, 422),
    )
    async def get(id: UUID, user: CurrentUser, context: Context) -> O:
        return kind.of(await kind.get(context.services.master_data, user, kind.id(id)))

    @router.patch(
        "/{id}",
        name=f"change_{kind.name}",
        summary=f"Change a {kind.noun}",
        description=needs(kind.upkeep.maintain)
        + " A group in `group_ids` (a topic in `topic_ids`) that does not exist is `404`, one "
        "of another scope `422`.",
        response_model=kind.out,
        responses=problem_responses(401, 403, 404, 409, 422),
    )
    @_body(kind.patch_in)
    async def patch(id: UUID, body: P, user: CurrentUser, context: Context) -> O:
        given = kind.arguments(
            {name: value for name, value in body if name in body.model_fields_set}
        )
        return kind.of(await kind.change(context.services.master_data, user, kind.id(id), **given))

    @router.delete(
        "/{id}",
        name=f"delete_{kind.name}",
        status_code=204,
        summary=f"Delete a {kind.noun}",
        description=needs(kind.upkeep.maintain) + " Only while no document uses it (409).",
        responses=problem_responses(401, 403, 404, 409, 422),
    )
    async def delete(id: UUID, user: CurrentUser, context: Context) -> None:
        await kind.delete(context.services.master_data, user, kind.id(id))

    return router


def _body[F: Callable[..., Awaitable[object]]](model: type[BaseModel]) -> Callable[[F], F]:
    """Puts `model` into the endpoint's annotation of `body`, where FastAPI reads the body's
    model."""

    def put(endpoint: F) -> F:
        endpoint.__annotations__["body"] = model
        return endpoint

    return put


class _Counted(Protocol):
    """An answer with a `document_count`."""

    id: UUID

    def model_copy(
        self, *, update: Mapping[str, Any] | None = None, deep: bool = False
    ) -> Self: ...


async def _counts(
    context: ApiContext, user: Actor, by: CountBy, document_counts: bool, all_users: bool
) -> Mapping[UUID, int] | None:
    """The document counts of a listing when asked for (`document_counts`), else None. With
    `all_users`, the service is asked either way: it refuses everyone but admins (403), whether
    or not the counts are wanted."""
    if not document_counts and not all_users:
        return None
    counts = await context.services.documents.document_counts(user, by, all_users=all_users)
    return counts if document_counts else None


def _with_counts[O: _Counted](items: list[O], counts: Mapping[UUID, int]) -> list[O]:
    """The items with their `document_count` from `counts` (0 for one not counted)."""
    return [item.model_copy(update={"document_count": counts.get(item.id, 0)}) for item in items]


def _identifier(item: IdentifierIn, *, rejected: bool = False) -> Identifier:
    """As written, normalised (ValidationError, 422, if it is none), with its topic; a rejected
    one has none."""
    topic = None if rejected or item.topic_id is None else TagId(item.topic_id)
    user = None if rejected or item.user_id is None else UserId(item.user_id)
    return Identifier.parse(item.kind, item.value, topic_id=topic, user_id=user)


def _spared(given: dict[str, Any]) -> dict[str, Any]:
    """The document a new contact or type, or an identifier entered by hand, is made from
    (`from_document_id`) as the one their judging again spares (`spared`,
    `services._rejudge`); the proposal it is made from (`from_proposal_id`)."""
    made_from = given.pop("from_document_id", None)
    if made_from is not None:
        given["spared"] = DocumentId(made_from)
    proposal = given.pop("from_proposal_id", None)
    if proposal is not None:
        given["from_proposal"] = ProposalId(proposal)
    return given


def _document_type_arguments(given: dict[str, Any]) -> dict[str, Any]:
    """The fields of a type's body as required or not, by field; its retention period."""
    if given.get("fields") is not None:
        given["fields"] = {FieldId(item.field_id): item.required for item in given["fields"]}
    if given.get("retention") is not None:
        given["retention"] = period_domain(given["retention"])
    return _spared(given)


def _contact_arguments(given: dict[str, Any]) -> dict[str, Any]:
    """The identifiers of a contact's body as `Identifier`s."""
    for key in ("identifiers", "rejected_identifiers"):
        if given.get(key) is not None:
            rejected = key == "rejected_identifiers"
            given[key] = [_identifier(item, rejected=rejected) for item in given[key]]
    return _spared(given)


contacts = _simple(
    Kind(
        path="contacts",
        noun="contact",
        name="contact",
        plural="contacts",
        id=ContactId,
        list=MasterDataService.list_contacts,
        create=MasterDataService.create_contact,
        get=MasterDataService.get_contact,
        change=MasterDataService.change_contact,
        delete=MasterDataService.delete_contact,
        upkeep=CONTACTS,
        create_in=ContactCreate,
        patch_in=ContactPatch,
        out=ContactOut,
        of=ContactOut.of,
        counted=CountBy.CONTACT,
        arguments=_contact_arguments,
    )
)


@contacts.post(
    "/logos/fetch",
    status_code=202,
    summary="Fetch the missing logos",
    description=(
        needs(TokenRight.MANAGE_SYSTEM)
        + " Only with `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` (503 otherwise; `GET "
        "/pipeline` tells, `logo_fetch`). The worker fetches the logo of every contact without "
        "one that has a domain entered among its identifiers (a learned one only once taken over)"
        " whose fetch has not failed (one that failed is tried again at the contact, `POST "
        "/contacts/{id}/logo/fetch`). A contact queued already is not queued twice."
    ),
    response_model=QueuedOut,
    responses=problem_responses(401, 403, 503),
)
async def fetch_logos(user: CurrentUser, context: Context) -> QueuedOut:
    return QueuedOut(queued=await context.services.logos.request_fetch_all(user))


@contacts.post(
    "/{id}/identifiers",
    summary="Attach an identifier to a contact",
    description=(
        needs(TokenRight.MANAGE_CONTACTS)
        + " Enters one identifier by hand (as found on a document, see `GET "
        "/documents/{id}/facts`), with a topic the contact enables (422 otherwise) or none; the "
        "contact's other identifiers stay as they are. One the contact learned or rejected is "
        "then entered by hand; one another contact learned or rejected moves here; 409 if "
        "another contact has it entered by hand. If it did not count for the contact before, "
        "the documents waiting for a person whose contact is open and that show it are judged "
        "again (the worker processes them again from the judge, without asking the language "
        "model), except `from_document_id`; other documents use it from their next processing "
        "on."
    ),
    response_model=ContactOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def attach_identifier(
    id: UUID, body: IdentifierAttach, user: CurrentUser, context: Context
) -> ContactOut:
    identifier = _identifier(body)
    spared = _spared(body.model_dump(include={"from_document_id"}))
    return ContactOut.of(
        await context.services.master_data.add_identifier(user, ContactId(id), identifier, **spared)
    )


LOGO_PATH = f"{PREFIX}/contacts/{{id}}/logo"
_LOGO_BODY = upload_body(
    f"PNG, JPEG or WebP, recognised by content; at most {LOGO_MAX_SIZE} bytes.", NoFields
)


@contacts.put(
    "/{id}/logo",
    summary="Upload a contact's logo",
    description=(
        needs(TokenRight.MANAGE_CONTACTS)
        + f" One part `file`: a PNG, JPEG or WebP image of at most {LOGO_MAX_SIZE // 1024**2} MiB "
        "(413 "
        "otherwise); another kind, SVG among them, is 415, an image that cannot be read 422. "
        f"Lekto keeps it scaled to fit {LOGO_SIZE} px as WebP, in place of any other logo; a "
        "fetched "
        "one never replaces it."
    ),
    response_model=ContactOut,
    responses=problem_responses(400, 401, 403, 404, 413, 415, 422),
    openapi_extra=_LOGO_BODY,
)
async def upload_logo(
    id: UUID, request: Request, user: CurrentUser, context: Context
) -> ContactOut:
    received = await read_upload(request, NoFields, max_size=LOGO_MAX_SIZE)
    try:
        data = await asyncio.to_thread(received.file.path.read_bytes)
    finally:
        await received.remove()
    return ContactOut.of(await context.services.logos.upload(user, ContactId(id), data))


@contacts.delete(
    "/{id}/logo",
    status_code=204,
    summary="Remove a contact's logo",
    description=needs(TokenRight.MANAGE_CONTACTS) + " The contact shows its initials again.",
    responses=problem_responses(401, 403, 404, 422),
)
async def remove_logo(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.logos.remove(user, ContactId(id))


@contacts.post(
    "/{id}/logo/fetch",
    status_code=202,
    summary="Fetch a contact's logo from its website",
    description=(
        needs(TokenRight.MANAGE_CONTACTS)
        + " Only with `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` (503 otherwise; `GET "
        "/pipeline` tells, `logo_fetch`). The worker asks the website at each of the contact's "
        "entered domains in turn (a learned one only once taken over) "
        "for its icon (HTTPS to public addresses only), also one whose fetch failed before, "
        "and stores the first that fits in place of a fetched logo; `ContactOut.logo` or "
        "`logo_failure` tell the outcome. 409 while the contact has an uploaded logo (it is "
        "never replaced), 422 without a domain entered among its identifiers."
    ),
    response_class=Response,
    responses={202: {"description": "Queued"}, **problem_responses(401, 403, 404, 409, 422, 503)},
)
async def fetch_logo(id: UUID, user: CurrentUser, context: Context) -> Response:
    await context.services.logos.request_fetch(user, ContactId(id))
    return Response(status_code=202)


LOGO_CACHE = "private, max-age=86400"
"""How long a logo may be cached; its URL carries its version."""


@contacts.get(
    "/{id}/logo",
    summary="A contact's logo",
    description=(
        f"Everyone reads it: WebP, up to {LOGO_SIZE} px. Unlike the API's other answers it may "
        f"be cached (`Cache-Control: {LOGO_CACHE}`): its URL in `ContactOut.logo.url` "
        "carries its version. 404 without a logo."
    ),
    response_class=Response,
    responses={
        200: {"content": {LOGO_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
        **problem_responses(401, 404, 422),
    },
)
async def get_logo(id: UUID, user: CurrentUser, context: Context) -> Response:
    stored = await context.services.logos.logo(user, ContactId(id))
    return Response(
        stored.data,
        media_type=LOGO_TYPE,
        headers={"Cache-Control": LOGO_CACHE},
    )


document_types = _simple(
    Kind(
        path="document-types",
        noun="document type",
        name="document_type",
        plural="document_types",
        id=DocumentTypeId,
        list=MasterDataService.list_document_types,
        create=MasterDataService.create_document_type,
        get=MasterDataService.get_document_type,
        change=MasterDataService.change_document_type,
        delete=MasterDataService.delete_document_type,
        upkeep=DOCUMENT_TYPES,
        create_in=DocumentTypeCreate,
        patch_in=DocumentTypePatch,
        out=DocumentTypeOut,
        of=DocumentTypeOut.of,
        counted=CountBy.DOCUMENT_TYPE,
        arguments=_document_type_arguments,
    )
)
tags = APIRouter(
    route_class=MASTER_DATA_AREA, prefix="/tags", tags=["master data"], dependencies=PROTECTED
)


async def _tree(context: ApiContext, user: Actor) -> TagTree:
    return TagTree.of(await context.services.master_data.list_tags(user))


@tags.get(
    "",
    summary="List tags",
    description=(
        "Tags of every scope, or of `scope`: document tags, contact groups, type groups, "
        "topics. In the order of their trees: each after its parent, siblings by name (scopes "
        "in this order). Everyone reads them. With `document_counts`, each comes with how many "
        "documents within the caller's reach it stands for (`TagOut.document_count`); admins "
        "count every document with `all_users` (others: 403). A contact group or topic comes "
        "with its contacts (`contact_count`), a type group with its document types "
        "(`document_type_count`), whoever asks."
    ),
    response_model=list[TagOut],
    responses=problem_responses(401, 403, 422),
)
async def list_tags(
    user: CurrentUser,
    context: Context,
    scope: TagScope | None = None,
    document_counts: DocumentCounts = False,
    all_users: CountAll = False,
) -> list[TagOut]:
    tree = await _tree(context, user)
    scopes = list(TagScope) if scope is None else [scope]
    found = [TagOut.of(tag, tree) for wanted in scopes for tag in tree.of_scope(wanted)]
    counts = await _counts(context, user, CountBy.TAG, document_counts, all_users)
    if counts is None:
        return found
    members = await context.services.master_data.tag_members(user)

    def with_members(item: TagOut) -> TagOut:
        if item.scope in (TagScope.CONTACT, TagScope.TOPIC):
            return item.model_copy(
                update={"contact_count": members.contacts.get(TagId(item.id), 0)}
            )
        if item.scope is TagScope.DOCUMENT_TYPE:
            return item.model_copy(
                update={"document_type_count": members.document_types.get(TagId(item.id), 0)}
            )
        return item

    return [with_members(item) for item in _with_counts(found, counts)]


@tags.post(
    "",
    status_code=201,
    summary="Create a tag",
    description=(tag_rights(creating=True) + " Names are unique per scope, regardless of case."),
    response_model=TagOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def create_tag(body: TagCreate, user: CurrentUser, context: Context) -> TagOut:
    tag = await context.services.master_data.create_tag(
        user,
        body.name,
        scope=body.scope,
        parent_id=maybe(TagId, body.parent_id),
        assignment=body.assignment,
        shown=body.shown,
        icon=body.icon,
        color=body.color,
        retention=None if body.retention is None else period_domain(body.retention),
        from_proposal=maybe(ProposalId, body.from_proposal_id),
    )
    return TagOut.of(tag, await _tree(context, user))


@tags.get(
    "/{id}",
    summary="A tag",
    response_model=TagOut,
    responses=problem_responses(401, 404, 422),
)
async def get_tag(id: UUID, user: CurrentUser, context: Context) -> TagOut:
    tag = await context.services.master_data.get_tag(user, TagId(id))
    return TagOut.of(tag, await _tree(context, user))


@tags.patch(
    "/{id}",
    summary="Change a tag",
    description=(
        tag_rights() + " Name, parent (of the same scope, not below the tag itself; at most "
        f"{in_words(MAX_LEVELS)} levels), assignment, whether documents show it, icon and colour; "
        "`closed` closes a document tag or opens it again. The scope "
        "stays. A new name or parent brings the search index of the documents concerned up to "
        "date. After a new parent, a job leaves documents (for a group: contacts or document "
        "types) that carry the tag and one now above it only the one below; a topic needs "
        "none."
    ),
    response_model=TagOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_tag(id: UUID, body: TagPatch, user: CurrentUser, context: Context) -> TagOut:
    tag = await context.services.master_data.change_tag(
        user,
        TagId(id),
        name=body.name,
        parent_id=body.given("parent_id", body.parent_id, TagId),
        assignment=body.assignment,
        shown=body.shown,
        icon=body.given("icon", body.icon),
        color=body.given("color", body.color),
        closed=body.closed,
        retention=body.given("retention", body.retention, period_domain),
    )
    return TagOut.of(tag, await _tree(context, user))


@tags.delete(
    "/{id}",
    status_code=204,
    summary="Delete a tag",
    description=tag_rights()
    + " Only a tag without tags below it that nothing uses: no document carries it (as a "
    "tag or its topic), no contact or document type is in it, no contact enables it as a "
    "topic, no rule refers to it (409).",
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def delete_tag(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.master_data.delete_tag(user, TagId(id))


OUTLOOK = (
    ADMINS_ONLY + " What a retention period, not yet saved, would mean today: how many documents "
    "in use it holds for, and how many of those done it would leave expired at once. A period "
    "sets off no rule by itself; a rule by the date `retention` finds those on its dry run. "
    "A base field that holds no date is 422. It counts every user's documents: an admin's "
    "token needs `admin:count_all` besides `admin:manage` (403 without)."
)


@document_types.post(
    "/{id}/retention-outlook",
    summary="What a retention period of a document type would mean",
    description=OUTLOOK,
    response_model=RetentionOutlookOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def document_type_retention_outlook(
    id: UUID, body: RetentionOutlookIn, user: CurrentUser, context: Context
) -> RetentionOutlookOut:
    period = None if body.retention is None else period_domain(body.retention)
    outlook = await context.services.retention.outlook(
        user, period, document_type=DocumentTypeId(id)
    )
    return RetentionOutlookOut.of(outlook)


@tags.post(
    "/{id}/retention-outlook",
    summary="What a retention period of a tag would mean",
    description=OUTLOOK + " Only a document tag or a type group (422 otherwise).",
    response_model=RetentionOutlookOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def tag_retention_outlook(
    id: UUID, body: RetentionOutlookIn, user: CurrentUser, context: Context
) -> RetentionOutlookOut:
    period = None if body.retention is None else period_domain(body.retention)
    outlook = await context.services.retention.outlook(user, period, tag=TagId(id))
    return RetentionOutlookOut.of(outlook)


@document_types.put(
    "/{id}/fields",
    summary="Set the fields of a document type",
    description=(
        needs(TokenRight.MANAGE_FIELDS)
        + " Exactly these fields belong to the type besides the global ones, each "
        "required or optional; in one transaction. A field taken off is no longer for the "
        "type: 409 while documents of the type have a value for it or the type's title "
        "pattern uses it; 422 for a field of no other type, or a global one. A job computes a "
        "template field the type takes on its documents; 422 if template fields then read each "
        "other in a cycle. Returns the fields of the type, global ones aside."
    ),
    response_model=list[FieldOut],
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def assign_fields(
    id: UUID, body: FieldAssignmentsIn, user: CurrentUser, context: Context
) -> list[FieldOut]:
    type_id = DocumentTypeId(id)
    await context.services.master_data.assign_fields(
        user, type_id, {FieldId(item.field_id): item.required for item in body.fields}
    )
    return [
        FieldOut.of(item)
        for item in await context.services.master_data.list_fields(user)
        if item.document_type_ids is not None and type_id in item.document_type_ids
    ]


fields = APIRouter(
    route_class=MASTER_DATA_AREA, prefix="/fields", tags=["master data"], dependencies=PROTECTED
)


@fields.get(
    "",
    summary="List field definitions",
    description="By `position`, the same by name. " + COUNTS,
    response_model=list[FieldOut],
    responses=problem_responses(401, 403, 422),
)
async def list_fields(
    user: CurrentUser,
    context: Context,
    document_counts: DocumentCounts = False,
    all_users: CountAll = False,
) -> list[FieldOut]:
    found = [FieldOut.of(item) for item in await context.services.master_data.list_fields(user)]
    counts = await _counts(context, user, CountBy.FIELD, document_counts, all_users)
    return found if counts is None else _with_counts(found, counts)


@fields.post(
    "",
    status_code=201,
    summary="Create a field definition",
    description=(
        needs(TokenRight.MANAGE_FIELDS_CREATE)
        + " Global (`document_type_ids` null) or for some document types; `choice` "
        "needs `choices`."
    ),
    response_model=FieldOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def create_field(body: FieldCreate, user: CurrentUser, context: Context) -> FieldOut:
    item = await context.services.master_data.create_field(
        user,
        body.name,
        body.data_type,
        document_type_ids=(
            None
            if body.document_type_ids is None
            else [DocumentTypeId(id) for id in body.document_type_ids]
        ),
        choices=body.choices,
        required=body.required,
        required_document_type_ids=[DocumentTypeId(id) for id in body.required_document_type_ids],
        description=body.description,
        assignment=body.assignment,
        template=body.template,
        position=body.position,
    )
    return FieldOut.of(item)


@fields.get(
    "/{id}",
    summary="A field definition",
    response_model=FieldOut,
    responses=problem_responses(401, 404, 422),
)
async def get_field(id: UUID, user: CurrentUser, context: Context) -> FieldOut:
    return FieldOut.of(await context.services.master_data.get_field(user, FieldId(id)))


@fields.get(
    "/{id}/documents/count",
    openapi_extra=right(TokenRight.DOCUMENTS_COUNT),
    summary="How many documents have a value for a field",
    description=(
        needs(TokenRight.MANAGE_FIELDS)
        + " Every document with a value for it, also those outside the caller's reach, and only "
        "their number: how many values go with a field computed from a template when it is "
        "deleted, and how many a template replaces. Documents in the trash are left out."
    ),
    response_model=DocumentCountOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def count_documents_with_value(
    id: UUID, user: CurrentUser, context: Context
) -> DocumentCountOut:
    total = await context.services.master_data.documents_with_value(user, FieldId(id))
    return DocumentCountOut(total=total)


@fields.get(
    "/{id}/values",
    openapi_extra=right(TokenRight.DOCUMENTS_READ),
    summary="What became of the values read for a field",
    description=(
        f"For the last {VALUES_DAYS} days: how many values the automation read were taken, "
        "accepted, corrected or added by a person, counted over every document, and the latest "
        f"{VALUES_SHOWN} on documents within the caller's reach with what was read, what was "
        "kept and the quote of the language model."
    ),
    response_model=FieldValuesOut,
    responses=problem_responses(401, 404, 422),
)
async def field_values(id: UUID, user: CurrentUser, context: Context) -> FieldValuesOut:
    return FieldValuesOut.of(await context.services.automation.field_values(user, FieldId(id)))


@fields.get(
    "/{id}/computed",
    openapi_extra=right(TokenRight.DOCUMENTS_READ),
    summary="What Lekto computed for a template field",
    description=(
        f"The latest {COMPUTED_SHOWN} values Lekto computed for a field from its template, on "
        "documents within the caller's reach, each document once: the value, when and why. "
        "Read from the documents' logs (`fields:template` entries)."
    ),
    response_model=FieldComputedOut,
    responses=problem_responses(401, 404, 422),
)
async def computed_values(id: UUID, user: CurrentUser, context: Context) -> FieldComputedOut:
    return FieldComputedOut.of(
        await context.services.template_fields.computed_values(user, FieldId(id))
    )


def _types(ids: Iterable[UUID]) -> list[DocumentTypeId]:
    return [DocumentTypeId(id) for id in ids]


@fields.patch(
    "/{id}",
    summary="Change a field definition",
    description=(
        needs(TokenRight.MANAGE_FIELDS)
        + " Name, description, choices, scope, who sets it (with its template) and "
        "position; the data type stays. Values documents use are never changed: removing a used "
        "choice or narrowing the scope past documents with values is a conflict (409). A field "
        "computed from a template is computed anew on the documents (`template`)."
    ),
    response_model=FieldOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_field(id: UUID, body: FieldPatch, user: CurrentUser, context: Context) -> FieldOut:
    item = await context.services.master_data.change_field(
        user,
        FieldId(id),
        name=body.name,
        choices=body.choices,
        document_type_ids=body.given("document_type_ids", body.document_type_ids, _types),
        required=body.required,
        required_document_type_ids=maybe(_types, body.required_document_type_ids),
        description=body.given("description", body.description),
        assignment=body.assignment,
        template=body.given("template", body.template),
        position=body.position,
    )
    return FieldOut.of(item)


@fields.post(
    "/{id}/recompute",
    status_code=202,
    summary="Compute a template field anew",
    description=(
        needs(TokenRight.MANAGE_FIELDS)
        + " A job computes the field from its template on every document it "
        "applies to; no rule runs, a changed value sends `document.updated`. Lekto does this "
        "itself when what a template reads changes. 422 for a field not computed from a "
        "template."
    ),
    response_model=FieldRecomputeOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def recompute_field(id: UUID, user: CurrentUser, context: Context) -> FieldRecomputeOut:
    return FieldRecomputeOut(
        documents=await context.services.template_fields.recompute(user, FieldId(id))
    )


@fields.post(
    "/{id}/switch-preview",
    summary="What computing a field from a template would change",
    description=(
        needs(TokenRight.MANAGE_FIELDS)
        + " Before switching a field to a template, or changing its template: of "
        "the documents with a value, how many would change, become empty or had their value "
        "from a person. Nothing is stored. 422 for a template the field cannot have (as `PATCH` "
        "checks it)."
    ),
    response_model=FieldSwitchOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def preview_field_switch(
    id: UUID, body: FieldSwitchIn, user: CurrentUser, context: Context
) -> FieldSwitchOut:
    preview = await context.services.template_fields.preview_switch(
        user, FieldId(id), body.template
    )
    return FieldSwitchOut.of(preview)


@fields.delete(
    "/{id}",
    status_code=204,
    summary="Delete a field definition",
    description=needs(TokenRight.MANAGE_FIELDS)
    + " Only while no document has a value for it (409), and no template field reads it (409); "
    "a field computed from a template goes with its values.",
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def delete_field(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.master_data.delete_field(user, FieldId(id))


ROUTERS = [contacts, document_types, tags, fields]


TYPE_FIELDS = (
    " With `fields` (the default) the fields of the type come along, naming only the types the "
    "preset holds."
)


@document_types.get(
    "/{id}/export",
    summary="Export a document type as a preset",
    description=EXPORT + TYPE_FIELDS,
    response_model=PresetExportOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def export_document_type(
    id: UUID, user: CurrentUser, context: Context, fields: bool = True
) -> PresetExportOut:
    return await export(context, user, PresetKind.DOCUMENT_TYPE, id, fields=fields)


@tags.get(
    "/{id}/export",
    summary="Export a tag as a preset",
    description=EXPORT,
    response_model=PresetExportOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def export_tag(id: UUID, user: CurrentUser, context: Context) -> PresetExportOut:
    return await export(context, user, PresetKind.TAG, id)


@fields.get(
    "/{id}/export",
    summary="Export a field definition as a preset",
    description=EXPORT,
    response_model=PresetExportOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def export_field(id: UUID, user: CurrentUser, context: Context) -> PresetExportOut:
    return await export(context, user, PresetKind.FIELD, id)
