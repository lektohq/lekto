"""The names proposed for master data (`domain.proposals`): proposing one for a document (who
edits the document), listing them (who may create the kind; or the proposals of a document, for
who reads it), rejecting one (who may create the kind), and the job that sets a created one in
the documents it was proposed for (`SETTLE_JOB`, queued by `_proposals.settle_proposals`).

The job sets it where the document holds none of its kind (a tag: where it lacks it), also in a
confirmed document, as a change of who proposed it there (its history, events and change rules,
as by hand); one not confirmed yet stays so, its review open. A created document type in a
document that waits for a person has its fields read then, as a type corrected in the review
does. A document in the trash, or one they may no longer change, keeps what it has.

Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from lekto.core.domain.documents import MAX_TAGS, Document, DocumentChanges
from lekto.core.domain.errors import (
    AuthenticationError,
    ConcurrencyError,
    ConflictError,
    InvalidTransitionError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId, ProposalId, TagId, UserId
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.permissions import can_read_document
from lekto.core.domain.pipeline import Node, Outcome, ProcessingStatus
from lekto.core.domain.proposals import (
    PROPOSAL_KIND,
    Proposal,
    ProposalKind,
    ProposalStatus,
    ProposedAt,
    proposal_key,
)
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight, holds
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.domain.validation import one_line
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    check_right,
    controllable_document,
    load_actor,
    readable_document,
)
from lekto.core.services._jobs import LEASE, STORE_ATTEMPTS, JobRunner, enqueue_nodes, retrying
from lekto.core.services._proposals import SETTLE_JOB, changed, payload_settle
from lekto.core.services._push_queue import queue_push
from lekto.core.services.documents import DocumentService
from lekto.core.services.master_data import MASTER_DATA_LOCK
from lekto.core.services.tasks.settling import cancel_tasks

log = logging.getLogger(__name__)

_RETRY = RetryPolicy(max_attempts=5, delay=timedelta(minutes=1))
_ATTEMPTS = 3
"""Times the job works out what to set in a document that changes meanwhile."""


@dataclass(frozen=True)
class ShownDocument:
    """A document of a proposal that the caller may read (with `documents:read`), with who
    proposed it there."""

    id: DocumentId
    title: str
    proposed: ProposedAt


@dataclass(frozen=True)
class Existing:
    """The contact, document type or document tag a proposed name is already."""

    id: UUID
    name: str


@dataclass(frozen=True)
class ProposalView:
    """A proposal as the caller sees it: the documents they may read (`shown`; none without
    `documents:read`), how many others it holds (`hidden`); those in the trash are left out of
    both. `proposers`: who proposed it, the first first; for who may not create its kind only
    those of the documents shown. `exists`: not done, what its name is already (a contact's
    alias, one renamed to it), which leaves it to be rejected."""

    proposal: Proposal
    shown: tuple[ShownDocument, ...]
    hidden: int
    proposers: tuple[UserId, ...]
    exists: Existing | None = None


class ProposalService:
    job_kinds = (SETTLE_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, documents: DocumentService) -> None:
        """`documents`: sets a created name in the documents, as their proposers' change."""
        self._uow = uow
        self._clock = clock
        self._documents = documents
        self._jobs = JobRunner(uow, clock)

    async def propose(
        self, actor: Actor, document: DocumentId, kind: ProposalKind, name: str
    ) -> ProposalView:
        """Propose `name` as a new `kind` for `document`, which the caller edits: one proposal
        per kind and name, which the caller joins if there is one (open again if it was
        rejected). ConflictError if the name exists (a contact's alias too). Who may create the
        kind hears of a proposal that opened (push `proposals`)."""
        now = self._clock.now()
        async with self._uow() as uow:
            await uow.lock(MASTER_DATA_LOCK)
            user = await load_actor(uow, actor)
            await controllable_document(uow, user, document, Action.CHANGE_DOCUMENT)
            names = _Names(uow)
            await _check_new(names, kind, name)
            proposal = await uow.proposals.find_by_name(kind, name)
            if proposal is None:
                proposal = Proposal.create(
                    kind=kind, name=name, document=document, user=user.id, now=now
                )
                await uow.proposals.add(proposal)
                opened = True
            else:
                opened = proposal.propose(document, user.id, now)
                await uow.proposals.update(proposal)
            if opened:
                await queue_push(
                    uow,
                    now,
                    await _deciders(uow, kind, but=user.id),
                    PushKind.PROPOSALS,
                    {
                        PROPOSAL_KIND: kind.value,
                        "proposal_id": str(proposal.id),
                        "name": proposal.name,
                        "by": user.label,
                    },
                    about=str(proposal.id),
                )
            await uow.outbox.add([changed(proposal, now)])
            view = await _view(uow, user, proposal, names)
            await uow.commit()
        log.info(
            "name proposed",
            extra={"proposal_id": str(proposal.id), "kind": kind.value, "opened": opened},
        )
        return view

    async def list_proposals(
        self,
        actor: Actor,
        *,
        document: DocumentId | None = None,
        status: ProposalStatus | None = None,
    ) -> list[ProposalView]:
        """With `document` (which the caller reads; NotFoundError otherwise): its proposals,
        of every status unless `status` says. Without: the proposals of the kinds the caller
        may create (none if they may create none), open ones unless `status` says. The latest
        proposed first."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            if document is not None:
                await readable_document(uow, user, document)
                found = await uow.proposals.list_for_document(document)
                found = [item for item in found if status in (None, item.status)]
            else:
                kinds = {kind for kind in ProposalKind if user.may(kind.right)}
                listed = await uow.proposals.list_by_status(status or ProposalStatus.OPEN)
                found = [item for item in listed if item.kind in kinds]
            names = _Names(uow)
            views = [await _view(uow, user, item, names) for item in found]
        return sorted(views, key=_latest, reverse=True)

    async def get(self, actor: Actor, id: ProposalId) -> ProposalView:
        """A proposal for who may create its kind, or who reads one of its documents;
        NotFoundError for anybody else."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            proposal = await uow.proposals.get(id)
            view = await _view(uow, user, proposal, _Names(uow))
        if not user.may(proposal.kind.right) and not view.shown:
            raise NotFoundError("proposal", id)
        return view

    async def reject(self, actor: Actor, id: ProposalId, note: str = "") -> ProposalView:
        """The caller, who may create its kind, does not: its proposers see `note` at their
        documents. ConflictError unless it is open; NotFoundError, as for none, for who neither
        holds the right of its kind nor reads one of its documents."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            proposal = await uow.proposals.get(id)
            hidden = (
                not holds(user.held, proposal.kind.right)
                and not (await _view(uow, user, proposal, _Names(uow))).shown
            )
            if hidden:
                raise NotFoundError("proposal", id)
            check_right(user, proposal.kind.right)
            proposal.reject(user.id, note, now)
            await uow.proposals.update(proposal)
            await uow.outbox.add([changed(proposal, now)])
            view = await _view(uow, user, proposal, _Names(uow))
            await uow.commit()
        log.info("proposal rejected", extra={"proposal_id": str(id)})
        return view

    async def run_next_job(self) -> bool:
        """Claim and run a due settling (`SETTLE_JOB`); False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._settle)

    async def _settle(self, job: Job) -> None:
        """Set what was created in each document of the proposal that holds none, as the
        change of who proposed it there; one that keeps changing meanwhile (`_set`) makes the
        job run again, the documents set before keep it."""
        try:
            id, made, spared = payload_settle(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            async with self._uow() as uow:
                proposal = await uow.proposals.find(id)
            # Done with what this job sets: one created from it again later has its own job.
            done = proposal is not None and proposal.status is ProposalStatus.DONE
            set_in = 0
            if proposal is not None and done and proposal.made_id == made:
                set_in = await self._set_all(proposal, spared)
        except Exception as error:
            await self._jobs.failed(job, error, _RETRY, "setting a proposal failed")
            return
        await self._jobs.end(job, result={"documents": set_in})
        log.info("proposal settled", extra={"proposal_id": str(id), "documents": set_in})

    async def _set_all(self, proposal: Proposal, spared: DocumentId | None) -> int:
        """In how many documents of `proposal` (but `spared`) the created name was set."""
        set_in = 0
        for item in proposal.documents:
            if item.document_id != spared and await self._set(proposal, item):
                set_in += 1
        return set_in

    async def _set(self, proposal: Proposal, item: ProposedAt) -> bool:
        """Whether the created name was set in the document of `item`: not where it holds one
        (a tag: where it has it, or no room), is in the trash, or its proposer may no longer
        change it. Worked out on the document as it is: one changed meanwhile is read again,
        `_ATTEMPTS` times, then ConcurrencyError."""
        assert proposal.made_id is not None
        for attempt in range(_ATTEMPTS):
            async with self._uow() as uow:
                document = await uow.documents.find(item.document_id)
            if document is None:
                return False
            changes = _changes(proposal.kind, proposal.made_id, document)
            if changes is None:
                return False
            try:
                await self._documents.change_metadata(
                    Actor(item.user_id),
                    document.id,
                    changes,
                    based_on=document.version,
                    keep_unconfirmed=True,
                )
            except ConcurrencyError:
                if attempt + 1 == _ATTEMPTS:
                    raise
                continue
            except (
                AuthenticationError,
                NotFoundError,
                PermissionDeniedError,
                InvalidTransitionError,
                ValidationError,
            ) as error:
                log.info(
                    "proposal not set in a document",
                    extra={"proposal_id": str(proposal.id), "document_id": str(document.id)},
                    exc_info=error,
                )
                return False
            if proposal.kind is ProposalKind.DOCUMENT_TYPE:
                await self._read_fields(document.id)
            return True
        return False

    async def _read_fields(self, id: DocumentId) -> None:
        """The type just set in a document that waits for a person (`_waits`): Lekto reads its
        fields, as a type corrected in the review does. Processing runs again from `fields`,
        and the document waits again with what was read. Any other document is left as it
        is."""

        async def attempt() -> None:
            async with self._uow() as uow:
                document = await uow.documents.find(id)
                if document is None or not _waits(document):
                    return
                now = self._clock.now()
                try:
                    document.reprocess_from(Node.FIELDS, now)
                except InvalidTransitionError:
                    return
                await cancel_tasks(uow, document.id, now)
                await uow.documents.update(document)
                await enqueue_nodes(uow, document, document.processing.due(), now)
                await uow.outbox.add(document.pull_events())
                await uow.commit()
            log.info("fields read again for a type set", extra={"document_id": str(id)})

        await retrying(attempt, attempts=STORE_ATTEMPTS, backoff=True)


def _waits(document: Document) -> bool:
    """Whether `document` waits for a person: nobody confirmed it, it is not being processed
    (in the review, or failed), and it has a text to read fields from."""
    processing = document.processing
    return (
        document.confirmed_at is None
        and processing.status in (ProcessingStatus.REVIEW, ProcessingStatus.FAILED)
        and processing.outcome(Node.PARSE) in (Outcome.OK, Outcome.UNCERTAIN)
    )


def _changes(kind: ProposalKind, made: UUID, document: Document) -> DocumentChanges | None:
    """What sets `made` in `document`; None where it holds one of the kind (or the tag, or as
    many tags as it may)."""
    match kind:
        case ProposalKind.CONTACT:
            if document.contact_id is not None:
                return None
            return DocumentChanges(contact_id=ContactId(made))
        case ProposalKind.DOCUMENT_TYPE:
            if document.document_type_id is not None:
                return None
            return DocumentChanges(document_type_id=DocumentTypeId(made))
        case ProposalKind.TAG:
            tag = TagId(made)
            if tag in document.tag_ids or len(document.tag_ids) >= MAX_TAGS:
                return None
            return DocumentChanges(tag_ids=frozenset({*document.tag_ids, tag}))


class _Names:
    """What a name is already among the master data of a unit of work (read once per kind for
    all the names asked)."""

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._known: dict[ProposalKind, list[tuple[UUID, str, tuple[str, ...]]]] = {}

    async def existing(self, kind: ProposalKind, name: str) -> Existing | None:
        """The item of `kind` that `name` is: a contact's name or alias, a type's name, a
        document tag's name; compared as proposals are (`proposal_key`)."""
        key = proposal_key(name)
        for id, own, names in await self._items(kind):
            if any(proposal_key(each) == key for each in names):
                return Existing(id, own)
        return None

    async def _items(self, kind: ProposalKind) -> list[tuple[UUID, str, tuple[str, ...]]]:
        """Of each item of `kind`: its id, its name, every name it answers to."""
        if kind not in self._known:
            if kind is ProposalKind.CONTACT:
                self._known[kind] = [
                    (contact.id, contact.name, tuple(contact.names()))
                    for contact in await self._uow.contacts.list_all()
                ]
            elif kind is ProposalKind.DOCUMENT_TYPE:
                self._known[kind] = [
                    (item.id, item.name, (item.name,))
                    for item in await self._uow.document_types.list_all()
                ]
            else:
                self._known[kind] = [
                    (tag.id, tag.name, (tag.name,))
                    for tag in await self._uow.tags.list_all()
                    if tag.scope is TagScope.DOCUMENT
                ]
        return self._known[kind]


async def _check_new(names: _Names, kind: ProposalKind, name: str) -> None:
    """ConflictError if `name` is one of `kind` already (`_Names.existing`)."""
    found = await names.existing(kind, name)
    if found is None:
        return
    if kind is ProposalKind.CONTACT:
        raise ConflictError(
            because(ReasonCode.NAME_OF_CONTACT, name=one_line(name), contact=found.name)
        )
    raise ConflictError(because(ReasonCode.NAME_TAKEN, name=found.name))


async def _deciders(uow: UnitOfWork, kind: ProposalKind, *, but: UserId) -> list[UserId]:
    """Who may create `kind` now, other than `but`."""
    return [
        user.id for user in await uow.users.list_all() if user.may(kind.right) and user.id != but
    ]


async def _view(uow: UnitOfWork, user: User, proposal: Proposal, names: _Names) -> ProposalView:
    spaces: dict[object, Space] = {}
    shown: list[ShownDocument] = []
    hidden = 0
    reads = user.may(TokenRight.DOCUMENTS_READ)
    for item in proposal.documents:
        document = await uow.documents.find(item.document_id)
        if document is None:
            continue
        space = spaces.get(document.space_id)
        if space is None:
            space = spaces[document.space_id] = await uow.spaces.get(document.space_id)
        if reads and can_read_document(user, document, space):
            shown.append(ShownDocument(document.id, document.title, item))
        else:
            hidden += 1
    told = proposal.documents if user.may(proposal.kind.right) else [i.proposed for i in shown]
    proposers = tuple(dict.fromkeys(item.user_id for item in told))
    exists = None
    if proposal.status is not ProposalStatus.DONE:
        exists = await names.existing(proposal.kind, proposal.name)
    return ProposalView(proposal, tuple(shown), hidden, proposers, exists)


def _latest(view: ProposalView) -> tuple[object, ...]:
    times = [item.at for item in view.proposal.documents] or [view.proposal.created_at]
    return (max(times), str(view.proposal.id))
