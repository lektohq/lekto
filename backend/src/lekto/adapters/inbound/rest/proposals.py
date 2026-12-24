"""`/proposals`: names proposed for master data by who may not create them, for who may."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area, right
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.proposals import (
    ProposalCreate,
    ProposalOut,
    ProposalReject,
)
from lekto.core.domain.ids import DocumentId, ProposalId
from lekto.core.domain.proposals import ProposalStatus
from lekto.core.domain.rights import TokenRight

router = APIRouter(
    route_class=area(TokenRight.MASTER_DATA_READ, TokenRight.MASTER_DATA_WRITE),
    prefix="/proposals",
    tags=["proposals"],
    dependencies=PROTECTED,
)

DECIDERS = (
    "Who may create the kind decides: `manage:contacts_create`, "
    "`manage:document_types_create` or `manage:tags_create` (or maintaining it, an admin)."
)
CREATED_NOTE = (
    " Creating the name, by any way (`POST /contacts`, `/document-types`, `/tags` with "
    "`from_proposal_id` or the same name regardless of case, a preset's import), makes it "
    "`done`: Lekto then sets it in its documents where they hold none of the kind (a tag: "
    "where they lack it), also in confirmed ones, as a change of who proposed it there, with its "
    "history, events and change rules; a document in the trash, or one they may no longer "
    "change, keeps what it has."
)


@router.get(
    "",
    summary="List proposals",
    description=(
        "Without `document_id`: the proposals of the kinds the caller may create (none if they "
        "may create none), open ones unless `status` says. With `document_id`, for who reads the "
        "document: its proposals, of every status unless `status` says, with a rejection's "
        "note. " + DECIDERS + " The latest proposed first; a document's title only where the "
        "caller may read it, with `documents:read`."
    ),
    response_model=list[ProposalOut],
    responses=problem_responses(401, 403, 404, 422),
)
async def list_proposals(
    user: CurrentUser,
    context: Context,
    document_id: Annotated[
        UUID | None, Query(description="The proposals made for this document.")
    ] = None,
    status: Annotated[ProposalStatus | None, Query()] = None,
) -> list[ProposalOut]:
    views = await context.services.proposals.list_proposals(
        user,
        document=None if document_id is None else DocumentId(document_id),
        status=status,
    )
    return [ProposalOut.of(view) for view in views]


@router.get(
    "/{id}",
    summary="A proposal",
    description="For who may create its kind, or who reads one of its documents; 404 else.",
    response_model=ProposalOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def get_proposal(id: UUID, user: CurrentUser, context: Context) -> ProposalOut:
    return ProposalOut.of(await context.services.proposals.get(user, ProposalId(id)))


@router.post(
    "",
    status_code=201,
    summary="Propose a name",
    description=(
        "Proposes `name` as a new contact, document type or document tag for a document the "
        "caller edits (403 if they only read it), for who may not create it. One proposal per "
        "kind and name regardless of case: the caller joins the one there is, which opens again "
        "if it was rejected. A name of the kind that exists (of a contact, an alias too): 409. "
        + DECIDERS
        + " They hear of a proposal that opens (notification `proposals`)."
        + CREATED_NOTE
    ),
    response_model=ProposalOut,
    responses=problem_responses(401, 403, 404, 409, 422),
    openapi_extra=right(TokenRight.DOCUMENTS_WRITE),
)
async def propose(body: ProposalCreate, user: CurrentUser, context: Context) -> ProposalOut:
    view = await context.services.proposals.propose(
        user, DocumentId(body.document_id), body.kind, body.name
    )
    return ProposalOut.of(view)


@router.post(
    "/{id}/reject",
    summary="Reject a proposal",
    description=(
        DECIDERS + " The name is not created; who proposed it sees the `note` at their "
        "documents. Not open: 409 (`proposal_decided`). Proposed again, it opens again. Who "
        "neither decides nor reads one of its documents gets 404, as for none."
    ),
    response_model=ProposalOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def reject(
    id: UUID, body: ProposalReject, user: CurrentUser, context: Context
) -> ProposalOut:
    return ProposalOut.of(await context.services.proposals.reject(user, ProposalId(id), body.note))
