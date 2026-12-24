"""The tools of names proposed for master data: proposing one for a document, and the list for
who may create them."""

from typing import Annotated, Literal

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.mcp.names import people
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.core.domain.ids import UserId, short_id
from lekto.core.domain.proposals import ProposalKind, ProposalStatus
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.validation import MAX_NAME
from lekto.core.services.proposals import ProposalView

Kind = Literal["contact", "document_type", "tag"]


class ProposedOut(BaseModel):
    id: str
    title: str
    by: str


class ProposalOut(BaseModel):
    id: str
    kind: str
    name: str
    status: str
    documents: list[ProposedOut]
    other_documents: int | None = None
    note: str | None = None


class ProposalsOut(BaseModel):
    proposals: list[ProposalOut]


def _out(view: ProposalView, names: dict[UserId, str]) -> ProposalOut:
    proposal = view.proposal
    return ProposalOut(
        id=short_id(proposal.id),
        kind=proposal.kind.value,
        name=proposal.name,
        status=proposal.status.value,
        documents=[
            ProposedOut(
                id=short_id(item.id),
                title=item.title,
                by=names.get(item.proposed.user_id, str(item.proposed.user_id)),
            )
            for item in view.shown
        ],
        other_documents=view.hidden or None,
        note=proposal.note or None,
    )


def add_proposal_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "proposals_list",
        "The names proposed as a new contact, document type or document tag by who may not "
        "create them, of the kinds you may create, the latest first, with the documents you may "
        "read (with documents:read); open ones unless status says. Creating one (in the web UI) "
        "sets it in their documents.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def proposals_list(
        ctx: Context,
        status: Annotated[
            Literal["open", "rejected", "done"] | None, Field(description="Default: open.")
        ] = None,
    ) -> str:
        user = principal_of(ctx).actor
        views = await context.services.proposals.list_proposals(
            user, status=None if status is None else ProposalStatus(status)
        )
        names = await people(context, user)
        return compact(ProposalsOut(proposals=[_out(view, names) for view in views]))

    @tools.write(
        "documents_propose",
        "Propose a name for a document (edit access) as a new contact, document type or "
        "document tag that does not exist yet, for who may not create it: who may create the "
        "kind decides; once created, it is set in the document where it holds none. The same "
        "name proposed by others joins theirs. A name that exists is refused: use it instead.",
        idempotent=True,
        needs=TokenRight.DOCUMENTS_WRITE,
    )
    async def documents_propose(
        ctx: Context,
        id: str,
        kind: Kind,
        name: Annotated[str, Field(min_length=1, max_length=MAX_NAME)],
    ) -> str:
        user = principal_of(ctx).actor
        document = await context.services.documents.resolve(user, id)
        view = await context.services.proposals.propose(user, document, ProposalKind(kind), name)
        return compact(_out(view, await people(context, user)))
