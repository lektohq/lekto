"""Changing many documents at once: `POST /documents/bulk` and `GET /documents/bulk/{id}`."""

from uuid import UUID

from fastapi import APIRouter, Request, Response

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, Via, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import AllDocuments, InInbox, Listed
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.bulk import BulkOperationOut, BulkRequest
from lekto.core.domain.bulk import MAX_DOCUMENTS, MAX_IDS
from lekto.core.domain.ids import BulkOperationId, DocumentId
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.search_index import MAX_HITS
from lekto.core.services.bulk import Selection

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/documents/bulk", tags=["documents"], dependencies=PROTECTED
)


@router.post(
    "",
    status_code=202,
    summary="Change many documents at once",
    description=(
        "Does one action to the selected documents in the background; follow it at "
        f"`GET /documents/bulk/{{id}}`. The selection: `document_ids` (at most {MAX_IDS}), or "
        "every document the query parameters find, as `GET /documents` (at most "
        f"{MAX_DOCUMENTS}, more: 422) or with `q` in the body as "
        f"`POST /documents/search` (the hits it reaches, at most {MAX_HITS}; 422 "
        "`bulk_search_too_wide` where its total is a lower bound, `total_at_least`); it is "
        "fixed now. "
        "Each document goes through the "
        "same change as one by hand, rights included: one the caller may not edit, one being "
        "processed (except to delete, restore or purge it) or one that changed meanwhile is "
        "skipped with the reason, one that is as the action wants it already stays as it is. "
        "`delete` puts documents in the trash; `restore` takes them out, `purge` (admins, "
        "others: 403) deletes them for good: both act on documents in the trash, named by "
        "`document_ids`, and skip others with `not_in_trash`. A tag, contact, "
        "type, topic, space or field the action names that does not exist: 404; a value that "
        "does not fit its field: 422. Admins act on "
        "every user's documents with `all_users` (others: 403)."
    ),
    response_model=BulkOperationOut,
    responses=problem_responses(401, 403, 404, 422, 503),
)
async def start_bulk(
    body: BulkRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    via: Via,
    context: Context,
    filter: Listed,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> BulkOperationOut:
    q = body.q
    operation = await context.services.bulk.start(
        user,
        Selection(
            ids=(
                None
                if body.document_ids is None
                else tuple(DocumentId(id) for id in body.document_ids)
            ),
            filter=filter,
            text=q,
            all_users=all_users,
            in_inbox=in_inbox,
        ),
        body.action.action(),
        via=via,
    )
    response.headers["Location"] = str(request.url_for("get_bulk", id=operation.id).path)
    return BulkOperationOut.of(operation)


@router.get(
    "/{id}",
    summary="Progress of a change of many documents",
    description="For the user who started it and admins.",
    response_model=BulkOperationOut,
    responses=problem_responses(401, 404, 422),
)
async def get_bulk(id: UUID, user: CurrentUser, context: Context) -> BulkOperationOut:
    return BulkOperationOut.of(await context.services.bulk.get(user, BulkOperationId(id)))
