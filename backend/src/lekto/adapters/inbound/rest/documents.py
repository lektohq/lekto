"""Documents: list, metadata, moving, deleting, files; upload, processing log, retry and
reprocessing; the inbox with its tabs, summary and seen, review and confirmation.

Documents the caller may not read are "not found", the same as documents that do not exist:
the list leaves them out, filters and pages only ever see readable ones.

Why it is built so: `.knowledge/architecture/lekto-reasons-rest.md`.
"""

import asyncio
import base64
import os
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi import Path as FastApiPath
from fastapi.responses import FileResponse
from pydantic import ValidationError as PydanticValidationError
from starlette.types import Receive, Scope, Send

from lekto.adapters.inbound.rest.auth import (
    DOCUMENTS_AREA,
    PROTECTED,
    READS,
    UPLOADS,
    Authenticated,
    CurrentUser,
    Via,
    right,
)
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.cursors import (
    Cursor,
    decode_cursor,
    decode_inbox_cursor,
    decode_trash_cursor,
    encode_cursor,
    encode_inbox_cursor,
    encode_trash_cursor,
)
from lekto.adapters.inbound.rest.details import detailed, details, each_detailed
from lekto.adapters.inbound.rest.params import (
    DOCUMENT_EDITORS,
    AllDocuments,
    AllInboxes,
    DocumentListSort,
    InInbox,
    Listed,
    SortField,
    order_of,
)
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.common import NoFields
from lekto.adapters.inbound.rest.schemas.conditions import (
    MAX_CONDITIONS_REF,
    ConditionsIn,
    ConditionsOut,
    conditions_domain,
    conditions_out,
    conditions_ref,
    open_conditions,
)
from lekto.adapters.inbound.rest.schemas.documents import (
    DocumentAccepted,
    DocumentChanged,
    DocumentCountOut,
    DocumentDetails,
    DocumentFacetsOut,
    DocumentOrderOut,
    DocumentOutOfReach,
    DocumentPage,
    DocumentPatch,
    DocumentPreviewOut,
    DocumentSumsOut,
    DocumentTextOut,
    ExchangeNode,
    FieldSumOut,
    ImportedMetadataIn,
    ImportedReviewIn,
    ListedDocument,
    LogEntry,
    MoveRequest,
    ReadingOut,
    ReprocessRequest,
    RunExchangeOut,
    TrashPage,
    UploadFields,
    VisibilityOut,
)
from lekto.adapters.inbound.rest.schemas.editing import (
    DOCUMENTS,
    ORIGINALS,
    PARTS,
    TARGET,
    EditedDocuments,
    EditFields,
    PagePreviews,
)
from lekto.adapters.inbound.rest.schemas.facts import FactDecisionIn, FactsOut
from lekto.adapters.inbound.rest.schemas.files import DocumentFilesOut
from lekto.adapters.inbound.rest.schemas.inbox import (
    QUESTIONS_LISTED,
    ConfirmRequest,
    InboxItemOut,
    InboxOrderOut,
    InboxPage,
    InboxPlaceOut,
    InboxSeenOut,
    InboxSummaryOut,
    ReviewOut,
)
from lekto.adapters.inbound.rest.schemas.open_identifiers import PlaceOut
from lekto.adapters.inbound.rest.schemas.refs import MAX_REF, opened
from lekto.adapters.inbound.rest.upload import (
    as_body,
    form_body,
    read_upload,
    read_uploads,
    upload_body,
)
from lekto.adapters.inbound.schemas import MAX_POSITION, RuleReportOut, maybe
from lekto.core.domain.classification import field_id_of
from lekto.core.domain.documents import (
    MAX_DOCUMENT_PAGES,
    UNSET,
    Channel,
    DocumentChanges,
    Sha256,
    changed_fields,
)
from lekto.core.domain.editing import MAX_ADDED, MAX_PREVIEW_PAGES
from lekto.core.domain.errors import InputError, PermissionDeniedError, ValidationError
from lekto.core.domain.fields import MAX_SUMMED_FIELDS, FieldDefinition, field_from_input
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
)
from lekto.core.domain.imports import ImportedMetadata, ImportedReview
from lekto.core.domain.inbox import DONE_PERIOD, InboxTab
from lekto.core.domain.media_types import PDF
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.validation import to_utc
from lekto.core.ports.pages import PAGE_MEDIA_TYPE
from lekto.core.ports.repository import PAGE_LIMIT, PAGE_SIZE
from lekto.core.services.documents import DocumentFile, DocumentView, FileInfo, MetadataChange
from lekto.core.services.editing import AddedFile
from lekto.core.services.rules.running import RuleRun

router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/documents", tags=["documents"], dependencies=PROTECTED
)

inbox = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/inbox", tags=["inbox"], dependencies=PROTECTED
)


_UPLOAD_BODY = upload_body(
    "PDF, JPEG, PNG, TIFF or a mail (`.eml`); recognised by content.", UploadFields
)


@router.post(
    "",
    status_code=202,
    summary="Upload a document",
    description=(
        "Stores the file and starts processing in the background, in the uploader's personal "
        "space unless `space_id` names another. The file is hashed while it is received; every "
        "file exists once per installation, so one that lies in Lekto already is rejected with "
        "409, naming the document if the caller may read it (otherwise it lies in a space they "
        "cannot see). 415 for a type Lekto does not take (`file_type_unsupported`, naming the "
        "types it takes), 422 for an empty file (`file_empty`). Follow the progress at "
        "`status_url` or with `GET /events`."
    ),
    response_model=DocumentAccepted,
    responses={
        202: {
            "description": "Accepted; processing runs in the background.",
            "headers": {
                "Location": {
                    "description": "The status of the document.",
                    "schema": {"type": "string"},
                }
            },
            "content": {
                "application/json": {
                    "example": {
                        "id": "01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b",
                        "status_url": "/api/v1/documents/01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b",
                    }
                }
            },
        },
        **problem_responses(400, 401, 403, 404, 409, 413, 415, 422),
    },
    openapi_extra={**_UPLOAD_BODY, **UPLOADS},
)
async def upload(
    request: Request, response: Response, principal: Authenticated, context: Context
) -> DocumentAccepted:
    received = await read_upload(request, UploadFields, max_size=context.max_upload_size)
    try:
        form = received.fields
        # An upload token (a shortcut on a phone) uploads for its own user, as a user does.
        if principal.only_uploads:
            given = [name for name in ("uploaded_by", "channel", "metadata") if getattr(form, name)]
            if given:
                raise PermissionDeniedError(
                    because(ReasonCode.UPLOAD_ONLY_TOKEN_FIELDS, fields=given)
                )
        # The intake channel: as the caller says (`migration` only), else by credentials.
        channel = Channel.API if principal.session is None else Channel.WEB
        if form.channel is not None:
            channel = Channel(form.channel)
        imported = (
            None
            if form.metadata is None
            else await _imported_metadata(form.metadata, principal.actor, context)
        )
        document = await context.services.pipeline.receive(
            principal.actor,
            received.file,
            filename=received.filename,
            space=maybe(SpaceId, form.space_id),
            channel=channel,
            uploaded_by=maybe(UserId, form.uploaded_by),
            imported=imported,
            via=principal.via,
        )
    finally:
        await received.remove()
    url = str(request.url_for("get_document", id=document.id).path)
    response.headers["Location"] = url
    return DocumentAccepted(id=document.id, status_url=url)


_VERSION_BODY = upload_body("PDF, JPEG, PNG or TIFF; recognised by content.", NoFields)


@router.post(
    "/{id}/versions",
    status_code=202,
    summary="Replace a document's file with a new version",
    description=(
        DOCUMENT_EDITORS
        + " The file becomes the next version of the document's original; the earlier "
        "ones stay (`GET /documents/{id}/files`). Processing runs again from OCR: what a person "
        "confirmed stays, what the new version reads differently is suggested, and the "
        "document waits in the inbox for a review. 409 for a file in Lekto already (any "
        "version of any document) and while the document is processed; 415 for a mail or "
        "another type, and for a document that is a mail (`mail_file_not_replaceable`); 422 "
        "for an empty file."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(400, 401, 403, 404, 409, 413, 415, 422),
    openapi_extra=_VERSION_BODY,
)
async def new_version(
    id: UUID, request: Request, user: CurrentUser, context: Context
) -> DocumentDetails:
    received = await read_upload(request, NoFields, max_size=context.max_upload_size)
    try:
        view = await context.services.pipeline.new_version(
            user, DocumentId(id), received.file, filename=received.filename
        )
    finally:
        await received.remove()
    return await details(context, view)


_PREVIEW_BODY = upload_body("PDF, JPEG, PNG or TIFF; recognised by content.", NoFields)


@router.post(
    "/{id}/edit/pages",
    summary="Show the pages of a file to add to an edit",
    description=(
        DOCUMENT_EDITORS + " Before they add a file to an edit of the document's pages (`POST "
        "/documents/{id}/edit`): its pages as images, as large as a document's page images "
        "(`GET /documents/{id}/pages/{number}`). Nothing is stored. 415 for a file "
        "that is no PDF or image; 422 for an empty one, one whose pages cannot be read, or "
        f"one of more than {MAX_PREVIEW_PAGES} pages."
    ),
    response_model=PagePreviews,
    responses=problem_responses(400, 401, 403, 404, 413, 415, 422),
    openapi_extra=_PREVIEW_BODY,
)
async def preview_pages(
    id: UUID, request: Request, user: CurrentUser, context: Context
) -> PagePreviews:
    received = await read_upload(request, NoFields, max_size=context.max_upload_size)
    try:
        images = await context.services.editing.preview(user, DocumentId(id), received.file)
    finally:
        await received.remove()
    return PagePreviews(pages=await asyncio.to_thread(_data_urls, images))


def _data_urls(images: list[bytes]) -> list[str]:
    """Each WebP image as a data URL (blocking: some 75 KB each)."""
    return [f"data:{PAGE_MEDIA_TYPE};base64,{base64.b64encode(image).decode()}" for image in images]


_EDIT_BODY = form_body(
    EditFields,
    {
        "files": {
            "type": "array",
            "maxItems": MAX_ADDED,
            "items": {"type": "string", "format": "binary"},
            "description": (
                "Files whose pages the parts take (sources 1, 2, …): PDF, JPEG, PNG or TIFF, "
                "recognised by content. They become no originals of their own; together within "
                "the upload limit."
            ),
        },
    },
)


@router.post(
    "/{id}/edit",
    status_code=202,
    summary="Edit a document's pages",
    description=(
        DOCUMENT_EDITORS
        + " Puts parts together from the pages of the document's original and of the "
        "files sent along: turned, in another order, without some, split into several. The "
        "part that `replaces` the document becomes its next version (as `POST "
        "/documents/{id}/versions`); every other part becomes a new document in its space, "
        "with its uploader and receipt; without a part that replaces it, the document is "
        "deleted. With `documents`, it merges them: the part that replaces (one must) becomes "
        "the next version of the `target`; the other documents are deleted, their versions "
        "become the target's, their relations name it. The caller needs to edit every one. "
        "All of it happens at once, and each document is processed again and waits in the "
        "inbox. 409 while a document is processed or if its file changed meanwhile (since it "
        "was read, with `originals`); 415 for a "
        "mail and for a file that is no PDF or image; 422 for an empty "
        "file, for parts that do not fit the pages (a page twice, one a source does not have, "
        "more than one part that replaces the document, none in a merge, no page of a document "
        f"merged, a part of more than {MAX_DOCUMENT_PAGES} pages and more than the document has, "
        "or no change), a document twice, or a target or a document in `originals` that is none "
        "of them."
    ),
    response_model=EditedDocuments,
    responses=problem_responses(400, 401, 403, 404, 409, 413, 415, 422),
    openapi_extra=_EDIT_BODY,
)
async def edit_pages(
    id: UUID, request: Request, user: CurrentUser, context: Context
) -> EditedDocuments:
    received = await read_uploads(
        request,
        EditFields,
        max_size=context.max_upload_size,
        file_field="files",
        max_files=MAX_ADDED,
    )
    try:
        form = received.fields
        parts = _form_field("parts", form.parts, PARTS.validate_json)
        documents, target = [], None
        if form.documents is not None:
            documents = _form_field("documents", form.documents, DOCUMENTS.validate_json)
        if form.target is not None:
            target = _form_field("target", form.target, TARGET.validate_python)
        originals = {}
        if form.originals is not None:
            originals = _form_field("originals", form.originals, ORIGINALS.validate_json)
        result = await context.services.editing.edit(
            user,
            DocumentId(id),
            [part.to_domain() for part in parts],
            [AddedFile(item.file, item.filename) for item in received.files],
            [DocumentId(document) for document in documents],
            maybe(DocumentId, target),
            {DocumentId(document): Sha256(sha256) for document, sha256 in originals.items()},
        )
    finally:
        await received.remove()
    return EditedDocuments(
        documents=await each_detailed(
            context,
            result.documents,
            lambda view, rules: DocumentDetails.of(
                view.document, view.access, by_resubmission=rules
            ),
        ),
        deleted=result.deleted,
        merged=list(result.merged),
    )


def _form_field[T](name: str, text: str, read: Callable[[str], T]) -> T:
    """The form field `name` read from its `text` by `read`; its errors read as those of a JSON
    body."""
    try:
        return read(text)
    except PydanticValidationError as error:
        raise as_body(error, name) from None


@router.get(
    "",
    summary="List documents",
    description=(
        "The documents within the caller's reach, newest first: every document in the spaces "
        "they edit, the green ones in the spaces they read. Admins may read every "
        "document and list them all with `all_users` (others: 403). Filters combine; "
        "`contact_id`, `document_type_id`, `space_id`, `tag_id`, `contact_group_id`, "
        "`document_type_group_id`, `topic_id` and `lane` may repeat (any contact, type, "
        "space, group, topic or lane, all tags; `processing`: no lane yet), as may `fact` (all "
        "facts), `ids` (any of them), `without`, and each `not_…` (none of them; a document "
        "without one of the kind stays). A tag matches the "
        "documents with it or a tag below it; a group those whose contact (type) is in it or a "
        "group below it; a topic the documents with it or one below it. "
        "`field_id`: a value for the field is set; with `field_from` and `field_to` (either end "
        "open) the value of a date field lies between them, that of a period field shares a "
        "day with them. `document_date_from` and "
        "`document_date_to`: the document date lies between them, both days included, "
        "either end open (a document without a date does not match). `sort` orders by "
        "arrival (the default, newest first), document date, title, or (`field` with "
        "`sort_field_id`) the value of a field of type date, period (by its first day), number "
        "or amount (by its value); documents without a date or value come last. Each document "
        "says whether "
        "it stands in the caller's inbox (`in_inbox`); the parameter `in_inbox` keeps those that "
        "do (true) or do not (false). To search by words and meaning use "
        "`POST /documents/search`."
    ),
    response_model=DocumentPage,
    responses=problem_responses(401, 403, 422),
)
async def list_documents(
    user: CurrentUser,
    context: Context,
    filter: Listed,
    sort: DocumentListSort = DocumentListSort.CREATED_DESC,  # type: ignore[attr-defined]
    sort_field_id: SortField = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_LIMIT)] = PAGE_SIZE,
    cursor: Cursor = None,
    offset: Annotated[
        int,
        Query(
            ge=0,
            le=MAX_POSITION,
            description="Skip so many documents (pages by number); with `cursor`, after it.",
        ),
    ] = 0,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> DocumentPage:
    views = await context.services.documents.query(
        user,
        filter,
        order=order_of(sort, maybe(FieldId, sort_field_id)),
        after=decode_cursor(cursor),
        offset=offset,
        limit=limit,
        all_users=all_users,
        in_inbox=in_inbox,
    )
    next_cursor = encode_cursor(views[-1].document.id) if len(views) == limit else None
    return DocumentPage(
        items=await each_detailed(context, views, ListedDocument.listed),
        next_cursor=next_cursor,
    )


@router.get(
    "/order",
    summary="The order of a list of documents",
    description=(
        "The ids of the documents `GET /documents` lists for the same parameters, in its order: "
        "to step from one to the next without reading them. Admins get every user's with "
        "`all_users` (others: 403)."
    ),
    response_model=DocumentOrderOut,
    responses=problem_responses(401, 403, 422),
)
async def documents_order(
    user: CurrentUser,
    context: Context,
    filter: Listed,
    sort: DocumentListSort = DocumentListSort.CREATED_DESC,  # type: ignore[attr-defined]
    sort_field_id: SortField = None,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> DocumentOrderOut:
    found = await context.services.documents.order(
        user,
        filter,
        order=order_of(sort, maybe(FieldId, sort_field_id)),
        all_users=all_users,
        in_inbox=in_inbox,
    )
    return DocumentOrderOut(ids=list(found.ids), total=found.total)


@router.get(
    "/count",
    openapi_extra=right(TokenRight.DOCUMENTS_COUNT),
    summary="How many documents match a filter",
    description=(
        "How many documents within the caller's reach match the filter (the parameters of "
        "`GET /documents`), as `/facets` counts its total. Admins count every document with "
        "`all_users` (others: 403)."
    ),
    response_model=DocumentCountOut,
    responses=problem_responses(401, 403, 422),
)
async def count_documents(
    user: CurrentUser,
    context: Context,
    filter: Listed,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> DocumentCountOut:
    total = await context.services.documents.count(
        user, filter, all_users=all_users, in_inbox=in_inbox
    )
    return DocumentCountOut(total=total)


@router.get(
    "/sums",
    openapi_extra=right(TokenRight.DOCUMENTS_READ),
    summary="Sums of fields over the documents of a filter",
    description=(
        "The sum of each amount or number field `sum_field_id` over the documents `/count` counts "
        "(the filter of `GET /documents`), exactly; an amount per currency. A field of another "
        "data type: 422. Admins add up every document with `all_users`, through a token only "
        "with `admin:documents_all`, not `admin:count_all` alone (others: 403)."
    ),
    response_model=DocumentSumsOut,
    responses=problem_responses(401, 403, 422),
)
async def sum_documents(
    user: CurrentUser,
    context: Context,
    filter: Listed,
    sum_field_id: Annotated[
        list[UUID],
        Query(min_length=1, max_length=MAX_SUMMED_FIELDS, description="The fields to add up."),
    ],
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> DocumentSumsOut:
    fields = [FieldId(id) for id in dict.fromkeys(sum_field_id)]
    sums = await context.services.documents.sums(
        user, filter, fields, all_users=all_users, in_inbox=in_inbox
    )
    order = {id: index for index, id in enumerate(fields)}
    sums.sort(key=lambda sum: order[sum.field])
    return DocumentSumsOut(sums=[FieldSumOut.of(sum) for sum in sums])


@router.get(
    "/facets",
    summary="Counts for the filters of the documents",
    description=(
        "How many documents within the caller's reach that match the filter (the parameters "
        "of `GET /documents`) have each contact, type, group of contacts and types, topic, "
        "tag and month of their document date. Contacts, types, groups, topics and the period "
        "combine as either-or: each counts without its own choice, so it tells what one more "
        "would add. Tags combine as all-of and count with the whole filter. A tag, topic or "
        "group counts the documents with it or one below it, each once. Admins count every "
        "document with `all_users` (others: 403)."
    ),
    response_model=DocumentFacetsOut,
    responses=problem_responses(401, 403, 422),
)
async def document_facets(
    user: CurrentUser,
    context: Context,
    filter: Listed,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> DocumentFacetsOut:
    facets = await context.services.documents.facets(
        user, filter, all_users=all_users, in_inbox=in_inbox
    )
    return DocumentFacetsOut.of(facets)


@router.post(
    "/conditions",
    openapi_extra=READS,
    summary="The reference to conditions of the filter",
    description=(
        "The reference to a tree of conditions for addresses (`conditions` of "
        "`GET /documents` and the search): the conditions go in the body, the reference in "
        "the URL, so no value stands in an address. Only the caller opens it; nothing is "
        "stored. 404 for a lens that is not the caller's, 403 for a condition on a person's "
        "facts (as the `fact` filter), 422 for what does not fit: a field that is missing or "
        "whose type takes not the operator or value, a lens that contains itself, lenses "
        "within lenses more than 3 deep, a lens that searches for words, and conditions whose "
        f"reference would be longer than {MAX_CONDITIONS_REF} characters "
        "(`conditions_too_long`): no address would take it."
    ),
    response_model=ConditionsOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def make_conditions_ref(
    body: ConditionsIn, user: CurrentUser, context: Context
) -> ConditionsOut:
    conditions = conditions_domain(body.conditions)
    await context.services.documents.check_conditions(user, conditions)
    return ConditionsOut(
        conditions=conditions_out(conditions),
        ref=conditions_ref(context.refs, user.id, conditions),
    )


@router.get(
    "/conditions/{ref}",
    summary="The conditions a reference names",
    description=(
        "To show the conditions of an address. Only who made the reference opens it: 422 "
        "for another's, or one that names nothing."
    ),
    response_model=ConditionsOut,
    responses=problem_responses(401, 422),
)
async def open_conditions_ref(
    ref: Annotated[str, FastApiPath(max_length=MAX_CONDITIONS_REF)],
    user: CurrentUser,
    context: Context,
) -> ConditionsOut:
    conditions = open_conditions(context.refs, user.id, ref)
    return ConditionsOut(conditions=conditions_out(conditions), ref=ref)


@router.get(
    "/trash",
    summary="List the trash",
    description=(
        "The deleted documents the caller may read, the latest put in the trash first, each "
        "with `trash`: since when and why it lies there, and when Lekto deletes it for good "
        "(`LEKTO_TRASH_DAYS` after). Lists, searches, counts, the inbox and rules leave them "
        "out. Admins list every user's with `all_users` (others: 403)."
    ),
    response_model=TrashPage,
    responses=problem_responses(401, 403, 422),
)
async def list_trash(
    user: CurrentUser,
    context: Context,
    limit: Annotated[int, Query(ge=1, le=PAGE_LIMIT)] = PAGE_SIZE,
    cursor: Cursor = None,
    all_users: AllDocuments = False,
) -> TrashPage:
    page = await context.services.trash.query(
        user, after=decode_trash_cursor(cursor), limit=limit, all_users=all_users
    )
    kept = context.services.trash.kept
    return TrashPage(
        items=await each_detailed(
            context,
            page.items,
            lambda view, rules: DocumentDetails.of(
                view.document, view.access, by_resubmission=rules, kept=kept, into=view.into
            ),
        ),
        next_cursor=maybe(encode_trash_cursor, page.next),
    )


@router.get(
    "/trash/count",
    openapi_extra=right(TokenRight.DOCUMENTS_COUNT),
    summary="How many documents lie in the trash",
    description=(
        "The documents in the trash the caller may read; admins count every user's with "
        "`all_users` (others: 403)."
    ),
    response_model=DocumentCountOut,
    responses=problem_responses(401, 403, 422),
)
async def count_trash(
    user: CurrentUser, context: Context, all_users: AllDocuments = False
) -> DocumentCountOut:
    return DocumentCountOut(total=await context.services.trash.count(user, all_users=all_users))


@router.delete(
    "/trash/{id}",
    status_code=204,
    summary="Delete a document in the trash for good",
    description=(
        "Admins, through a token with `admin:documents_all`: deletes the document now, without "
        "waiting for its time, with its files; the documents merged into it that lie in the "
        "trash go with it (their versions are its). A document in use: 409 `not_in_trash`."
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def purge_document(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.trash.purge(user, DocumentId(id))


@router.get(
    "/{id}",
    name="get_document",
    summary="A document",
    description=(
        "Metadata, processing state and lane, and the caller's access; for a document in the "
        "trash also `trash`."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(401, 404, 422),
)
async def get_document(id: UUID, user: CurrentUser, context: Context) -> DocumentDetails:
    view = await context.services.documents.view(user, DocumentId(id))
    kept = context.services.trash.kept
    return await detailed(
        context,
        view,
        lambda view, rules: DocumentDetails.of(
            view.document, view.access, by_resubmission=rules, kept=kept, into=view.into
        ),
    )


Confirm = Annotated[
    bool,
    Query(
        description=(
            "`false`: admins only, for a document taken over from another system (channel "
            "`migration`): the change aligns it with its source and neither confirms it nor "
            "counts as a person's decision; the checks and the rules are the same."
        )
    ),
]


@router.patch(
    "/{id}",
    summary="Change a document's metadata",
    description=(
        DOCUMENT_EDITORS + " Referenced contact, type, tags and "
        "fields must exist; field values must fit their type and apply to the document type. "
        "On a filed document, the change sets off the rules of its space and the global ones "
        "with trigger `change` that hold after it and did not before; fields set in the "
        "change stay as they are. `rules` says what the rules did. Another document type of a "
        "finished document has the empty fields that come with it read in the background; "
        "where a value is unsure, the document goes back to the inbox. If the rules filed the "
        "document where the caller can no longer read it, the answer has only its `id` and "
        "`access: null`."
    ),
    response_model=DocumentChanged | DocumentOutOfReach,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def update_document(
    id: UUID,
    body: DocumentPatch,
    user: CurrentUser,
    via: Via,
    context: Context,
    confirm: Confirm = True,
) -> DocumentChanged | DocumentOutOfReach:
    changes = await _changes(body, user, context)
    change = await context.services.documents.change_metadata(
        user, DocumentId(id), changes, confirm=confirm, via=via, read_fields=confirm
    )
    return await _changed(context, change)


@router.post(
    "/{id}/dry-run",
    summary="Try a metadata change",
    description=(
        "What `PATCH /documents/{id}` with this body would do, without storing anything: the "
        "document afterwards, the fields that would change, what the rules would do and who "
        "would see it (the members of the space it would lie in). Editors and admins."
    ),
    response_model=DocumentPreviewOut,
    responses=problem_responses(401, 403, 404, 409, 422),
    openapi_extra=READS,
)
async def preview_change(
    id: UUID,
    body: DocumentPatch,
    user: CurrentUser,
    context: Context,
    confirm: Confirm = True,
) -> DocumentPreviewOut:
    changes = await _changes(body, user, context)
    change = await context.services.documents.change_metadata(
        user, DocumentId(id), changes, dry_run=True, confirm=confirm
    )
    readable = change.access is not None
    document = (
        None
        if change.access is None
        else await details(context, DocumentView(change.document, change.access))
    )
    return DocumentPreviewOut(
        document=document,
        changed=changed_fields(change.before, change.document) if change.before else [],
        rules=_rule_reports(change.rules),
        visibility=(VisibilityOut.of(change.space) if readable else None),
    )


@router.post(
    "/{id}/move",
    status_code=204,
    summary="Move a document to another space",
    description=(
        "Editors of the document's space move it into a space they edit, or hand it over into "
        "another active user's personal space (they need not be a member there); an admin "
        "moves any document anywhere. Readers do not move. A green document becomes new for the "
        "target's editors who could not read it before."
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def move_document(
    id: UUID, body: MoveRequest, user: CurrentUser, via: Via, context: Context
) -> None:
    await context.services.documents.move(user, DocumentId(id), SpaceId(body.space_id), via=via)


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete a document",
    description=(
        DOCUMENT_EDITORS + " The document goes to the trash: read "
        "only there, out of lists, searches, counts, the inbox and rules, until it is "
        "restored (`POST /documents/{id}/restore`) or its time is up (`LEKTO_TRASH_DAYS`); "
        "then Lekto deletes it for good. One in the trash already: 409 `in_trash`."
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def delete_document(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.documents.delete(user, DocumentId(id))


Replacing = Annotated[
    UUID | None,
    Query(
        description=(
            "A document that came in red because its file is this one's (receive failed with "
            "`file_in_trash`): it is deleted for good first, without the trash."
        )
    ),
]


@router.post(
    "/{id}/restore",
    summary="Restore a document from the trash",
    description=(
        DOCUMENT_EDITORS + " The document is back as it was when it went to the trash; processing "
        "that ran then starts again. One merged into another takes its versions back with "
        "their old numbers (where the other was merged on, from the document that holds them "
        "now), which takes editing that one too; the other keeps its pages and current "
        "version. 403: `merged_into_uneditable` if the caller may not edit the document that "
        "holds them (`merged_into_uneditable_unseen` if they may not read it). 409: "
        "`not_in_trash`; "
        "`merged_into_trashed` while the document that holds them lies in the trash for "
        "another reason (restore that one first; `merged_into_trashed_unseen` if the caller "
        "may not read it); `duplicate_of` if one of its files lies in Lekto again; "
        "`no_trashed_twin` if `replacing` is no document held for this one's file."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def restore_document(
    id: UUID, user: CurrentUser, context: Context, replacing: Replacing = None
) -> DocumentDetails:
    view = await context.services.trash.restore(
        user, DocumentId(id), replacing=maybe(DocumentId, replacing)
    )
    return await details(context, view)


@router.post(
    "/{id}/accept",
    status_code=202,
    summary="Take in a document whose file lies in the trash",
    description=(
        DOCUMENT_EDITORS
        + " A document that came in red because its file lies in the trash (receive "
        "failed with `file_in_trash`) is processed from the nodes after receiving; the one in "
        "the trash stays there. Any other document: 409 `no_trashed_twin`."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def accept_document(id: UUID, user: CurrentUser, context: Context) -> DocumentDetails:
    return await details(context, await context.services.pipeline.take_in(user, DocumentId(id)))


@router.post(
    "/{id}/discard",
    status_code=204,
    summary="Discard a document whose file lies in the trash",
    description=(
        DOCUMENT_EDITORS
        + " A document that came in red because its file lies in the trash (receive "
        "failed with `file_in_trash`) is deleted for good, without the trash: the file lies "
        "there already. Any other document: 409 `no_trashed_twin`."
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def discard_document(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.trash.discard(user, DocumentId(id))


_BINARY = {"type": "string", "format": "binary"}


def _file_route(file: DocumentFile, summary: str, media: str, disposition: str) -> None:
    @router.get(
        f"/{{id}}/{file.value}",
        name=f"get_document_{file.value}",
        summary=summary,
        description="Needs read access. 404 while the file does not exist (yet).",
        response_class=FileResponse,
        responses={
            200: {"content": {media: {"schema": _BINARY}}},
            **problem_responses(401, 404, 422),
        },
    )
    async def download(id: UUID, user: CurrentUser, context: Context) -> FileResponse:
        return await _download(context, user, DocumentId(id), file, disposition)


_file_route(DocumentFile.ORIGINAL, "The original file", "application/octet-stream", "attachment")


@router.get(
    "/{id}/versions/{number}/original",
    summary="The original of a version of the document",
    description=(
        "Needs read access. The file of version `number` (from 1) of the document's original, "
        "an earlier one included (`GET /documents/{id}/files` lists them). 404 for a version "
        "the document does not have."
    ),
    response_class=FileResponse,
    responses={
        200: {"content": {"application/octet-stream": {"schema": _BINARY}}},
        **problem_responses(401, 404, 422),
    },
)
async def version_original(
    id: UUID,
    number: Annotated[int, FastApiPath(ge=1, le=MAX_POSITION)],
    user: CurrentUser,
    context: Context,
) -> FileResponse:
    return await _sent(
        lambda target: context.services.documents.download_version(
            user, DocumentId(id), number, target
        ),
        "attachment",
    )


_file_route(DocumentFile.ARCHIVE, "The archive PDF (PDF/A with text layer)", PDF, "inline")
_file_route(DocumentFile.PREVIEW, "The preview image of the first page", PAGE_MEDIA_TYPE, "inline")


@router.get(
    "/{id}/pages/{number}",
    summary="The image of one page",
    description=(
        "Needs read access. Pages are numbered from 1 up to `page_count`; 404 while the page "
        "images do not exist (yet) or for a number the document does not have."
    ),
    response_class=FileResponse,
    responses={
        200: {"content": {PAGE_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
        **problem_responses(401, 404, 422),
    },
)
async def get_document_page(
    id: UUID, number: Annotated[int, FastApiPath(ge=1)], user: CurrentUser, context: Context
) -> FileResponse:
    return await _download(context, user, DocumentId(id), DocumentFile.PAGE, "inline", page=number)


async def _download(
    context: Context,
    user: Actor,
    id: DocumentId,
    file: DocumentFile,
    disposition: str,
    *,
    page: int = 1,
) -> FileResponse:
    return await _sent(
        lambda target: context.services.documents.download(user, id, file, target, page=page),
        disposition,
    )


async def _sent(write: Callable[[Path], Awaitable[FileInfo]], disposition: str) -> FileResponse:
    """The file `write` puts at a temporary path, removed once sent (or when it fails)."""
    descriptor, name = await asyncio.to_thread(tempfile.mkstemp, prefix="lekto-download-")
    os.close(descriptor)
    path = Path(name)
    try:
        info = await write(path)
    except BaseException:
        await asyncio.shield(asyncio.to_thread(path.unlink, missing_ok=True))
        raise
    return _CopyResponse(
        path,
        media_type=info.media_type,
        filename=info.filename,
        content_disposition_type=disposition,
        # `Cache-Control: no-store` and `nosniff` come from the `NoStore` middleware, as for
        # every answer. A file shown in the browser runs no scripts and reaches nothing of
        # this site.
        headers={"Content-Security-Policy": "sandbox; default-src 'none'"},
    )


class _CopyResponse(FileResponse):
    """The temporary copy of a file, removed however the answer ends, also when Starlette
    answers a broken or unsatisfiable `Range` with 400 or 416."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.shield(asyncio.to_thread(Path(self.path).unlink, missing_ok=True))


@router.get(
    "/{id}/text",
    summary="The recognised text of a document",
    description=(
        "Needs read access. The text read from the archive, plain text as it is set (the "
        "pages apart by a form feed on a line of its own), in pieces of at most "
        "`LEKTO_API_MAX_TEXT` "
        "characters (a larger `limit` gives as many); continue with `next_offset`. 409 while "
        "the document has no text yet (it is not parsed)."
    ),
    response_model=DocumentTextOut,
    responses=problem_responses(401, 404, 409, 422),
)
async def document_text(
    id: UUID,
    user: CurrentUser,
    context: Context,
    offset: Annotated[int, Query(ge=0, description="First character.")] = 0,
    limit: Annotated[
        int | None, Query(ge=1, description="Characters; without it, as many as one answer holds.")
    ] = None,
) -> DocumentTextOut:
    piece = await context.services.documents.read_text(
        user, DocumentId(id), offset=offset, limit=limit
    )
    return DocumentTextOut(
        text=piece.text,
        offset=piece.offset,
        total_length=piece.total_length,
        next_offset=piece.next_offset,
    )


@router.get(
    "/{id}/structure",
    summary="The parsed structure of a document",
    description=(
        "Needs read access. The structure of the text: `pages` with `number`, `width` and "
        "`height` (points), `turn` (how far to turn the page clockwise to read it upright: 0, "
        "90, 180 or 270 degrees) and their `lines` with `text`, `box` and `words` (each with "
        "`text` and `box`); a box is `[x1, y1, x2, y2]` in fractions of the page as shown, from "
        "its top left. Can be large. 409 while the document is not parsed."
    ),
    response_class=Response,
    responses={
        200: {"content": {"application/json": {"schema": {"type": "object"}}}},
        **problem_responses(401, 404, 409, 422),
    },
)
async def document_structure(id: UUID, user: CurrentUser, context: Context) -> Response:
    data = await context.services.documents.read_structure(user, DocumentId(id))
    return Response(data, media_type="application/json")


@router.get(
    "/{id}/exchanges/{node}",
    summary="What a node sent to the language model",
    description=(
        DOCUMENT_EDITORS + " As the log. The messages, the answer and the usage report of "
        "every call of `node` to the language model, per processing run, oldest first; empty "
        "if it never asked one (also for runs from before the messages were kept). For `ocr`, "
        "the vision language model's calls, one per page; the page image stands in the "
        "message as a placeholder."
    ),
    response_model=list[RunExchangeOut],
    responses=problem_responses(401, 403, 404, 422),
)
async def model_exchanges(
    id: UUID, node: ExchangeNode, user: CurrentUser, context: Context
) -> list[RunExchangeOut]:
    exchanges = await context.services.documents.exchanges(user, DocumentId(id), Node(node.value))
    return [RunExchangeOut.of(exchange) for exchange in exchanges]


@router.get(
    "/{id}/log",
    summary="Processing log of a document",
    description=DOCUMENT_EDITORS + " Every execution of every node, oldest first.",
    response_model=list[LogEntry],
    responses=problem_responses(401, 403, 404, 422),
)
async def processing_log(id: UUID, user: CurrentUser, context: Context) -> list[LogEntry]:
    return [
        LogEntry.of(run)
        for run in await context.services.documents.processing_log(user, DocumentId(id))
    ]


@router.post(
    "/{id}/retry",
    status_code=202,
    summary="Repeat the failed node",
    description=DOCUMENT_EDITORS + " Processing continues with the following nodes.",
    response_model=DocumentDetails,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def retry(id: UUID, user: CurrentUser, context: Context) -> DocumentDetails:
    return await details(context, await context.services.pipeline.retry(user, DocumentId(id)))


@router.post(
    "/{id}/vision",
    status_code=202,
    summary="Read the document with the vision language model",
    description=(
        DOCUMENT_EDITORS + " Sends every page as an image to the vision language model "
        "(`LEKTO_VISION_*`, named in `GET /pipeline`) and processes the document again from "
        "`ocr`: the model's text becomes the archive's text layer and is checked like any "
        "other OCR. Every page, also one with text of its own, is read only when a person asks "
        "so; by itself the model reads what OCR reads, where `LEKTO_VISION_READ` says so (`read` "
        "in `GET /pipeline`). The advice is in `GET /documents/{id}/reading`. "
        "409 without a model, while processing runs, or past a failed node."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def read_with_vision(id: UUID, user: CurrentUser, context: Context) -> DocumentDetails:
    return await details(
        context, await context.services.pipeline.read_with_vision(user, DocumentId(id))
    )


@router.get(
    "/{id}/facts",
    summary="What a document shows of its contact",
    description=(
        "Needs read access. The names of contacts and the identifiers (IBAN, customer "
        "numbers, mail domains) its text shows, each with where it stands (`spans`, characters "
        "of `GET /documents/{id}/text`), and the codes on its pages (QR, Data Matrix, Code 128, "
        "...) with what they hold: a GiroCode read as its credit transfer. Found as the facts "
        "signal finds them now, so an identifier attached since counts at once. 409 while the "
        "document has no text yet."
    ),
    response_model=FactsOut,
    responses=problem_responses(401, 404, 409, 422),
)
async def document_facts(id: UUID, user: CurrentUser, context: Context) -> FactsOut:
    return FactsOut.of(await context.services.documents.facts(user, DocumentId(id)))


@router.get(
    "/{id}/places/{kind}/{ref}",
    summary="Where an identifier stands in a document",
    description=(
        "Needs read access. The document's fact of `kind` with the value of `ref` (none a "
        "person rejected): the text around it and each place the pages show it, the one the "
        "fact was read at as `own`. 404 for a document without such a fact; a person's kinds "
        "only for admins (403); 422 for a reference that names no value of the kind."
    ),
    response_model=PlaceOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def document_place(
    id: UUID,
    kind: IdentifierKind,
    ref: Annotated[str, FastApiPath(max_length=MAX_REF)],
    user: CurrentUser,
    context: Context,
) -> PlaceOut:
    value = opened(context.refs, kind, ref)
    return PlaceOut.of(
        await context.services.documents.identifier_place(user, DocumentId(id), kind, value)
    )


@router.post(
    "/{id}/facts/decisions",
    summary="Decide about a fact of a document",
    description=(
        DOCUMENT_EDITORS + " They add a fact, correct its value or role, "
        "reject it or withdraw a decision; a person's kinds of facts only admins. A decision "
        "outlasts a new processing. The first decision about a document's facts counts as a "
        "verdict on them. Answers the facts as `GET /documents/{id}/facts`. 404 for a fact the "
        "document does not have; 409 for adding one it has, while it has no text, and with "
        "`at_contact` for a value another contact entered by hand or that is a person's; 422 "
        "for a value that is none of its kind, adding without a role, and `at_contact` on a "
        "document without a contact or for a kind a contact does not keep."
    ),
    response_model=FactsOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def decide_document_fact(
    id: UUID, body: FactDecisionIn, user: CurrentUser, via: Via, context: Context
) -> FactsOut:
    await context.services.documents.decide_fact(user, DocumentId(id), body.decision(), via=via)
    return FactsOut.of(await context.services.documents.facts(user, DocumentId(id)))


@router.get(
    "/{id}/files",
    summary="A document's files and their metadata",
    description=(
        "Needs read access. When the document was added and last changed, its original's "
        "name and media type, and for the original and the archive (null while there is none) "
        "their size, SHA-256 and what they say about themselves: a PDF's version, PDF/A level, "
        "pages, document information and XMP; an image's format, size, resolution and EXIF; "
        "a mail's header lines. "
        "The files are read for it, so it takes a moment for large ones."
    ),
    response_model=DocumentFilesOut,
    responses=problem_responses(401, 404, 422),
)
async def document_files(id: UUID, user: CurrentUser, context: Context) -> DocumentFilesOut:
    return DocumentFilesOut.of(await context.services.documents.files(user, DocumentId(id)))


@router.get(
    "/{id}/reading",
    summary="How the text of a document was read",
    description=(
        DOCUMENT_EDITORS + " As the log. Whether the archive's text is the vision language "
        "model's, the words and unsure words of each page its latest OCR recognised, and "
        "whether reading it with the model is advised."
    ),
    response_model=ReadingOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def reading(id: UUID, user: CurrentUser, context: Context) -> ReadingOut:
    return ReadingOut.of(await context.services.pipeline.reading(user, DocumentId(id)))


@router.post(
    "/{id}/reprocess",
    status_code=202,
    summary="Process again from a node",
    description=(
        DOCUMENT_EDITORS + " Discards the results from `from_node` on, e.g. after a model "
        "change. Not while processing runs, not past a failed node, and not from `file` while "
        "uncertain fields wait for confirmation. From `ocr`, the vision language model reads "
        "pages by itself where `LEKTO_VISION_READ` says so (`read` in `GET /pipeline`), a "
        "migrated document's too; a reading a person had asked for (`asked` in "
        "`GET /documents/{id}/reading`) is not made again: ask for it with "
        "`POST /documents/{id}/vision` instead."
    ),
    response_model=DocumentDetails,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def reprocess(
    id: UUID, body: ReprocessRequest, user: CurrentUser, context: Context
) -> DocumentDetails:
    node = Node(body.from_node.value)
    return await details(
        context, await context.services.pipeline.reprocess_from(user, DocumentId(id), node)
    )


@router.put(
    "/{id}/seen",
    status_code=204,
    summary="Mark a document as seen",
    description=(
        "The caller saw the document: if it stands in their inbox as new, it leaves it (`done`, "
        "`GET /inbox`); seen again later, it keeps that time. The web UI calls it when the "
        "document view opens; reading a document "
        "(`GET /documents/{id}`, MCP) does not. Needs read access; nothing changes for a "
        "document that is new for no one, or one in a space the caller only reads (it never "
        "stands in their inbox). Seen is per user and changes nothing else: not "
        "`confirmed_at`, the training, rules or the lane."
    ),
    responses=problem_responses(401, 403, 404, 422),
)
async def mark_seen(id: UUID, user: CurrentUser, via: Via, context: Context) -> None:
    await context.services.inbox.mark_seen(user, DocumentId(id), via=via)


@router.delete(
    "/{id}/seen",
    status_code=204,
    summary="Mark a document as new again",
    description=(
        "Forgets that the caller saw the document: while it is new, it stands in their inbox "
        "under `new` again. Needs read access."
    ),
    responses=problem_responses(401, 403, 404, 422),
)
async def mark_unseen(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.inbox.mark_unseen(user, DocumentId(id))


@router.get(
    "/{id}/review",
    summary="What the model proposed for a document",
    description=(
        DOCUMENT_EDITORS + " The open nodes and fields, and the latest classification and "
        "field extraction by the model: each field as proposed, checked and applied."
    ),
    response_model=ReviewOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def review(id: UUID, user: CurrentUser, context: Context) -> ReviewOut:
    found = await context.services.documents.review(user, DocumentId(id))
    return await detailed(context, found, ReviewOut.of)


@router.post(
    "/{id}/confirm",
    status_code=202,
    summary="Confirm a document from the inbox",
    description=(
        DOCUMENT_EDITORS + " For yellow and red documents that are "
        "not being processed, and for green ones under a review rules asked for (`reviews`): "
        "such a one is confirmed as it is, without `changes` or `space_id` (422 otherwise); "
        "the review ends and nothing runs again. `space_id` moves the document as "
        "`POST /documents/{id}/move` "
        "does: into a space the caller edits, or another user's personal space; an admin "
        "chooses any space. "
        "Without `resume_at` processing resumes with `apply_rules`, or with `fields` if the "
        "document has a text and gets another type than it has (in `changes`, or with the "
        "suggestion accepted where it has none): the fields of that type are read, but not of a "
        "document taken over with its `metadata`. With another type Lekto drops from `changes` "
        "the values of fields that only the old type has (they need no decision) and, where it "
        "reads the fields, for an open one that is not set by hand and that no person decided "
        "before, what says nothing new: null, its suggestion, or the value the document has. "
        "Every open field of the nodes before `resume_at` (and of `apply_rules` when processing "
        "resumes with it) needs a decision: a value or null in `changes`, a value the document "
        "already has (it is kept), or its suggestion with `accept_suggestions`. Otherwise 422 "
        "lists the open fields in `open_fields`. Where Lekto chose `fields`, those of "
        "`apply_rules` need one too, and custom fields none. "
        "The fields `space`, `title` and `review` always "
        "have a value: confirming keeps it, `space_id` moves the document, and an open `space` "
        "the judge suggested another one for moves there with `accept_suggestions` (it may "
        "show the document to more people). The "
        "results before `resume_at` count as confirmed; processing continues from there up to "
        "filing, and the rules leave what the person decided or changed as it is. From "
        "`fields` on, the fields read again replace the ones the document has, but not those "
        "`changes` sets nor, where Lekto chose `fields`, those a person decided before: they count "
        "as decided. Otherwise the type's title pattern is rendered "
        "with the decided values (while the title is the machine's). If the caller cannot read the "
        "document where it lies now (handed over, or moved into a space they only read, where it "
        "is not green yet), the answer is `DocumentOutOfReach`. Editors of `space_id` who "
        "could not read the document before find it as new once it is green. Confirming ends the "
        "reviews rules asked for as well."
    ),
    response_model=DocumentDetails | DocumentOutOfReach,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def confirm(
    id: UUID, body: ConfirmRequest, user: CurrentUser, via: Via, context: Context
) -> DocumentDetails | DocumentOutOfReach:
    changes = await _changes(body.changes, user, context, part="changes.")
    view = await context.services.pipeline.confirm(
        user,
        DocumentId(id),
        changes,
        accept_suggestions=body.accept_suggestions,
        resume_at=None if body.resume_at is None else Node(body.resume_at.value),
        space=maybe(SpaceId, body.space_id),
        via=via,
    )
    return DocumentOutOfReach(id=id) if view is None else await details(context, view)


@inbox.get(
    "",
    summary="The caller's inbox",
    description=(
        "The documents in the spaces the caller edits that wait for them: in processing, "
        "yellow or green under a review rules asked for (`review`, `document.reviews`), red "
        "(`intervene`), and new ones, which went green without a "
        "person's decision and are not seen by the caller since (`PUT /documents/{id}/seen`); "
        "each with its open nodes and fields. They stand in groups by what is to be done "
        "(`group`), in the order of the groups, newest first in each: red (`intervene`), the "
        "questions a yellow document leaves open in the order of its details "
        f"({QUESTIONS_LISTED}; `review`: a rule asks for it, also of a green document), "
        "`processing`, `new`. A yellow document stands once under each of its questions; "
        "`GET /inbox/summary` counts the "
        "groups. Documents "
        "in spaces the caller only reads never stand there. `tab` takes one of them, or "
        f"`done`: what left the inbox in the last {DONE_PERIOD.days} days, "
        "with how (confirmed out of yellow, red or a review, or seen), when and by whom, "
        "newest first by "
        "when it left, without groups (a `cursor` whose document is no longer done: 422). With "
        "`all_users` (admins, others: 403) every user's inbox, with the caller's own seen. "
        "Confirm yellow and red documents and reviews with `POST /documents/{id}/confirm`, or "
        "repeat a "
        "failed node with `retry`."
    ),
    response_model=InboxPage,
    responses=problem_responses(401, 403, 422),
)
async def list_inbox(
    user: CurrentUser,
    context: Context,
    tab: Annotated[
        InboxTab | None, Query(description="One tab; without it, everything but `done`.")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_LIMIT)] = PAGE_SIZE,
    cursor: Cursor = None,
    all_users: AllInboxes = False,
) -> InboxPage:
    after, group = decode_inbox_cursor(cursor)
    items = await context.services.inbox.items(
        user,
        tab=tab,
        after=after,
        after_group=group,
        limit=limit,
        all_users=all_users,
        grouped=True,
    )
    last = items[-1] if len(items) == limit else None
    next_cursor = None if last is None else encode_inbox_cursor(last.document.id, last.group)
    return InboxPage(
        items=await each_detailed(context, items, InboxItemOut.of), next_cursor=next_cursor
    )


@inbox.get(
    "/order",
    summary="The order of the caller's inbox",
    description=(
        "What stands open in the caller's inbox, each document once, in the order in which "
        "`GET /inbox` lists it first: to step from one to the next without reading them. With "
        "`all_users` (admins, others: 403) every user's inbox."
    ),
    response_model=InboxOrderOut,
    responses=problem_responses(401, 403, 422),
)
async def inbox_order(
    user: CurrentUser, context: Context, all_users: AllInboxes = False
) -> InboxOrderOut:
    found = await context.services.inbox.order(user, all_users=all_users)
    return InboxOrderOut(
        places=[InboxPlaceOut(id=id, tab=tab) for id, tab in found.places], total=found.total
    )


@inbox.get(
    "/summary",
    openapi_extra=right(TokenRight.DOCUMENTS_COUNT),
    summary="What the caller's inbox holds",
    description=(
        "How many documents stand under each tab of the caller's inbox (as `GET /inbox`), "
        "everything open together, the worst lane among the open ones (red before yellow "
        "before green; null with nothing open but documents in processing), and how many "
        "entries stand in each group of what is open (`groups`: a yellow document once per "
        "question). With `all_users` (admins, others: 403) every user's inbox."
    ),
    response_model=InboxSummaryOut,
    responses=problem_responses(401, 403, 422),
)
async def inbox_summary(
    user: CurrentUser, context: Context, all_users: AllInboxes = False
) -> InboxSummaryOut:
    summary = await context.services.inbox.summary(user, all_users=all_users, grouped=True)
    return InboxSummaryOut.of(summary)


@inbox.post(
    "/seen",
    summary="Mark everything new in the inbox as seen",
    description=(
        "Marks every document that stands under `new` in the caller's inbox as seen by them "
        "(with `all_users`, admins, others: 403: in every user's inbox, for the caller). They "
        "go to `done`."
    ),
    response_model=InboxSeenOut,
    responses=problem_responses(401, 403, 422),
)
async def mark_all_seen(
    user: CurrentUser, via: Via, context: Context, all_users: AllInboxes = False
) -> InboxSeenOut:
    marked = await context.services.inbox.mark_all_seen(user, all_users=all_users, via=via)
    return InboxSeenOut(marked=marked)


async def _changed(
    context: Context, change: MetadataChange
) -> DocumentChanged | DocumentOutOfReach:
    if change.access is None:
        return DocumentOutOfReach(id=change.document.id)
    return await detailed(
        context,
        DocumentView(change.document, change.access),
        lambda view, rules: DocumentChanged.of(
            view.document,
            view.access,
            by_resubmission=rules,
            rules=_rule_reports(change.rules),
        ),
    )


def _rule_reports(rules: RuleRun | None) -> list[RuleReportOut] | None:
    """What the rules a change ran did, by rule; None where none ran."""
    if rules is None:
        return None
    return [RuleReportOut.of(report, rules.sends) for report in rules.plan.reports]


async def _changes(
    body: DocumentPatch, user: Actor, context: Context, *, part: str = ""
) -> DocumentChanges:
    """The changes a request gives; `part` is where in it they stand (`changes.`)."""
    given = body.model_fields_set
    fields: dict[FieldId, object] = {}
    if body.fields:
        definitions = {a.id: a for a in await context.services.master_data.list_fields(user)}
        for field_id, given_value in body.fields.items():
            definition = definitions.get(FieldId(field_id))
            value: object = given_value
            if definition is not None and given_value is not None:
                try:
                    value = field_from_input(definition, given_value)
                except ValidationError as error:
                    raise InputError(f"{part}fields.{field_id}", error.reason) from None
            fields[FieldId(field_id)] = value
    if "title" in given and body.title is None:
        raise ValidationError("title: must not be null")
    if "created_at" in given and body.created_at is None:
        raise ValidationError("created_at: must not be null")
    return DocumentChanges(
        title=body.title if body.title is not None else UNSET,
        contact_id=body.given("contact_id", body.contact_id, ContactId),
        document_type_id=body.given("document_type_id", body.document_type_id, DocumentTypeId),
        topic_id=body.given("topic_id", body.topic_id, TagId),
        tag_ids=(
            frozenset(TagId(tag) for tag in body.tag_ids or ()) if "tag_ids" in given else UNSET
        ),
        document_date=body.given("document_date", body.document_date),
        fields=fields,
        created_at=UNSET if body.created_at is None else to_utc(body.created_at, "created_at"),
    )


async def _imported_metadata(
    body: ImportedMetadataIn, user: Actor, context: Context
) -> ImportedMetadata:
    """The metadata field as domain values (field values by their definitions; a review may
    name existing fields only)."""
    definitions = {a.id: a for a in await context.services.master_data.list_fields(user)}
    fields = {}
    for field_id, raw in body.fields.items():
        definition = definitions.get(FieldId(field_id))
        if definition is None:
            raise ValidationError(f"metadata.fields: field {field_id} does not exist")
        if raw is None:
            raise ValidationError(f"metadata.fields.{field_id}: must not be null")
        fields[FieldId(field_id)] = raw
    try:
        return ImportedMetadata(
            title=body.title,
            contact_id=maybe(ContactId, body.contact_id),
            document_type_id=(maybe(DocumentTypeId, body.document_type_id)),
            tag_ids=frozenset(TagId(tag) for tag in body.tag_ids),
            document_date=body.document_date,
            fields={key: field_from_input(definitions[key], raw) for key, raw in fields.items()},
            created_at=None if body.created_at is None else to_utc(body.created_at, "created_at"),
            review=tuple(_review(item, definitions) for item in body.review),
        )
    except ValidationError as error:
        raise ValidationError(f"metadata: {error}") from None


def _review(
    body: ImportedReviewIn, definitions: Mapping[FieldId, FieldDefinition]
) -> ImportedReview:
    review = ImportedReview(
        reason=body.reason, field=body.field, code=body.code, params=dict(body.params)
    )
    field_id = maybe(field_id_of, review.field)
    if field_id is not None and field_id not in definitions:
        raise ValidationError(f"review: field {field_id} does not exist")
    return review
