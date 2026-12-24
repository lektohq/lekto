"""`/documents/{id}/resubmission`, `/retention` and `/hidden`: a document's resubmission,
retention date and state hidden (`.knowledge/plans/resubmission.md`,
`.knowledge/plans/retention.md`)."""

from uuid import UUID

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import DOCUMENT_EDITORS
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.document_states import (
    LaterIn,
    ResubmissionIn,
    ResubmissionState,
    RetentionIn,
    RetentionState,
)
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.rights import Actor, TokenRight

router = APIRouter(
    route_class=area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE),
    prefix="/documents",
    tags=["documents"],
    dependencies=PROTECTED,
)

IN_TRASH = " A document in the trash: 409 `in_trash`."


async def _resubmission(context: Context, user: Actor, id: DocumentId) -> ResubmissionState:
    resubmission, rules = await context.services.documents.resubmission_view(user, id)
    return ResubmissionState.of(resubmission, rules)


@router.get(
    "/{id}/resubmission",
    summary="A document's resubmission",
    description=(
        DOCUMENT_EDITORS
        + " The day its editors want to look at it again, and the rules it sets off: "
        "without one the resubmission only stands at the document. Readers see none (403)."
    ),
    response_model=ResubmissionState,
    responses=problem_responses(401, 403, 404, 422),
)
async def get_resubmission(id: UUID, user: CurrentUser, context: Context) -> ResubmissionState:
    return await _resubmission(context, user, DocumentId(id))


@router.put(
    "/{id}/resubmission",
    summary="Set a document's resubmission",
    description=(
        DOCUMENT_EDITORS
        + " Replaces the one it has. A day before today (in the time zone of `TZ`): "
        "422 `resubmission_in_past`; today sets off a rule by the date `resubmission` with its "
        "next run. Confirming the document (`POST /documents/{id}/confirm`) ends a due one; a "
        "later one stays." + IN_TRASH
    ),
    response_model=ResubmissionState,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def set_resubmission(
    id: UUID, body: ResubmissionIn, user: CurrentUser, context: Context
) -> ResubmissionState:
    await context.services.documents.resubmit(user, DocumentId(id), body.day, body.note)
    return await _resubmission(context, user, DocumentId(id))


@router.delete(
    "/{id}/resubmission",
    status_code=204,
    summary="Remove a document's resubmission",
    description=DOCUMENT_EDITORS + " Nothing changes for one without." + IN_TRASH,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def remove_resubmission(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.documents.clear_resubmission(user, DocumentId(id))


@router.post(
    "/{id}/resubmission/later",
    summary="Look at a document again later",
    description=(
        DOCUMENT_EDITORS + ' "Later" in the inbox: the due resubmission (today or before) moves to '
        "`day`; the reviews the rules by the date `resubmission` asked for end (switched on or "
        "off, of any space: `by_resubmission` of `reviews`), those of other rules stay; nothing "
        "is confirmed. Without a due resubmission: 409 "
        "`resubmission_not_due`; a day before today: 422 `resubmission_in_past`." + IN_TRASH
    ),
    response_model=ResubmissionState,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def later(id: UUID, body: LaterIn, user: CurrentUser, context: Context) -> ResubmissionState:
    await context.services.documents.later(user, DocumentId(id), body.day, body.note)
    return await _resubmission(context, user, DocumentId(id))


@router.get(
    "/{id}/retention",
    summary="A document's retention date and where it comes from",
    description=(
        "Whoever reads the document: the day it is kept until, and every period of its type, "
        "type groups and tags that holds for it with the day it gives; the latest wins, for "
        "good above all, a day a person set over every period. Only a done document (green, "
        "out of processing) gets the day of its periods."
    ),
    response_model=RetentionState,
    responses=problem_responses(401, 404, 422),
)
async def get_retention(id: UUID, user: CurrentUser, context: Context) -> RetentionState:
    return RetentionState.of(await context.services.documents.retention_view(user, DocumentId(id)))


@router.put(
    "/{id}/retention",
    summary="Set a document's retention date by hand",
    description=(
        DOCUMENT_EDITORS
        + " Kept until `until`, or for good (`never`): it holds over every period, an "
        "earlier day too, until it is reset (`DELETE`). A day already past sets off no rule by "
        "itself; a rule by the date `retention` finds it on its dry run." + IN_TRASH
    ),
    response_model=RetentionState,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def set_retention(
    id: UUID, body: RetentionIn, user: CurrentUser, context: Context
) -> RetentionState:
    await context.services.documents.set_retention(user, DocumentId(id), body.until)
    return RetentionState.of(await context.services.documents.retention_view(user, DocumentId(id)))


@router.delete(
    "/{id}/retention",
    summary="Reset a document's retention date",
    description=(
        DOCUMENT_EDITORS
        + " Lets go of the day set by hand: the document has the one of its periods "
        "again (none while it is not done)." + IN_TRASH
    ),
    response_model=RetentionState,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def reset_retention(id: UUID, user: CurrentUser, context: Context) -> RetentionState:
    await context.services.documents.reset_retention(user, DocumentId(id))
    return RetentionState.of(await context.services.documents.retention_view(user, DocumentId(id)))


@router.put(
    "/{id}/hidden",
    status_code=204,
    summary="Hide a document",
    description=(
        DOCUMENT_EDITORS
        + " It leaves the lists, searches, counts, lenses, the stream, the expected "
        "documents and the inbox's new ones unless a filter asks for it (`hidden`); it is read, "
        "changed and run by rules as before. Nothing changes for one hidden already." + IN_TRASH
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def hide(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.documents.hide(user, DocumentId(id))


@router.delete(
    "/{id}/hidden",
    status_code=204,
    summary="Show a hidden document again",
    description=DOCUMENT_EDITORS + " Nothing changes for one shown." + IN_TRASH,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def unhide(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.documents.unhide(user, DocumentId(id))
