"""What a newly created contact, document type or document tag does to the names proposed for
it (`domain.proposals`), for every way it is created: the proposal it is created from, and the
one of its kind with its name, are done, and a job sets it in their documents
(`services.proposals`). Shared by the master data and the proposals."""

from datetime import datetime
from uuid import UUID

from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.events import ProposalChanged
from lekto.core.domain.ids import DocumentId, ProposalId, UserId
from lekto.core.domain.jobs import JobKind, optional_id, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import holds
from lekto.core.domain.users import User
from lekto.core.ports.unit_of_work import UnitOfWork

SETTLE_JOB = JobKind.PROPOSALS_SETTLE
"""Payload: `proposal_id`, `made_id` (what was created from it), `spared` (optional: the
document it was created from, which the person reviewing it decides)."""


async def settle_proposals(
    uow: UnitOfWork,
    kind: ProposalKind,
    made: UUID,
    name: str,
    user: UserId | None,
    now: datetime,
    *,
    chosen: ProposalId | None = None,
    spared: DocumentId | None = None,
    creator: User | None = None,
) -> None:
    """`made` of `kind` was created by `user` with `name`: `chosen` (the proposal it is created
    from: NotFoundError if there is none, ValidationError if it is of another kind,
    ConflictError if it is done) and the proposal of the kind with the name are done, and the
    job sets it in their documents (except `spared`). One of another kind is NotFoundError, as
    none, for a `creator` who does not hold the right of its kind."""
    settled: list[Proposal] = []
    if chosen is not None:
        proposal = await uow.proposals.get(chosen)
        if proposal.kind is not kind:
            if creator is not None and not holds(creator.held, proposal.kind.right):
                raise NotFoundError("proposal", chosen)
            raise ValidationError(because(ReasonCode.PROPOSAL_OF_OTHER_KIND, name=proposal.name))
        settled.append(proposal)
    named = await uow.proposals.find_by_name(kind, name)
    if named is not None and named.status is not ProposalStatus.DONE and named.id != chosen:
        settled.append(named)
    for proposal in settled:
        proposal.settle(made, user, now)
        await uow.proposals.update(proposal)
        await uow.jobs.enqueue(SETTLE_JOB, settle_payload(proposal.id, made, spared), run_at=now)
        await uow.outbox.add([changed(proposal, now)])


def changed(proposal: Proposal, now: datetime) -> ProposalChanged:
    """The event that `proposal` changed, for who decides it and its proposers."""
    return ProposalChanged(
        occurred_at=now,
        proposal_id=proposal.id,
        proposal_kind=proposal.kind,
        proposers=tuple(sorted(proposal.proposers)),
    )


def settle_payload(proposal: ProposalId, made: UUID, spared: DocumentId | None) -> JsonObject:
    return {
        "proposal_id": str(proposal),
        "made_id": str(made),
        "spared": None if spared is None else str(spared),
    }


def payload_settle(payload: JsonObject) -> tuple[ProposalId, UUID, DocumentId | None]:
    """What a `settle_payload` holds; KeyError or ValueError for a payload that is none."""
    spared = optional_id(payload, "spared")
    return (
        ProposalId(payload_id(payload, "proposal_id")),
        payload_id(payload, "made_id"),
        None if spared is None else DocumentId(spared),
    )
