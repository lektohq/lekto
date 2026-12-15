"""Changing many documents at once (`domain.bulk`): the person's selection, resolved when they
start, and a background job that works through it.

- Who: anyone, on the documents they may edit; the others are skipped with the reason. With
  `all_users` (admins only) the selection covers every user's documents.
- The selection: ids named one by one (a page or a few, at most `MAX_IDS`), or every document
  a filter finds (at most `MAX_DOCUMENTS`: more is refused), or with words every hit of the
  search (its pages reach at most `MAX_HITS`; more are not taken). A search whose total is a
  lower bound, with a filter the index does not hold, is refused: its hits are not all known.
- Each document goes through the service a person uses on one (`DocumentService`,
  `PipelineService`), in a transaction of its own: rights, events, change rules and decisions
  hold as by hand. A document that is as the action wants it already counts as unchanged and
  is left alone (one in the trash, to delete it); one being processed is skipped, except to
  delete, restore or delete it for good. `restore` and `purge` act on documents in the trash
  only (named by id: a filter finds those in use). An error on one document
  does not stop the others. After `BATCH` documents the job hands the worker back and continues
  in a new job.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-documents.md`.
"""

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

from lekto.core.domain.bulk import (
    MAX_DOCUMENTS,
    MAX_IDS,
    BulkAction,
    BulkKind,
    BulkOperation,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    AuthenticationError,
    ConcurrencyError,
    DomainError,
    NotFoundError,
    SearchUnavailableError,
    ValidationError,
)
from lekto.core.domain.fields import field_from_input, field_from_json, field_to_json
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import BulkOperationId, DocumentId
from lekto.core.domain.jobs import Job
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.reasons import Action, Reason, ReasonCode, because
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import PAGE_LIMIT, DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import admin_only, load_actor, load_lister
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, LEASE, JobRunner, reason_of
from lekto.core.services._moves import move_target
from lekto.core.services.documents import DocumentService
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.search import SearchService
from lekto.core.services.trash import TrashService

log = logging.getLogger(__name__)

BULK_JOB = "documents.bulk"
"""Job kind of a bulk operation; payload: operation id (`_enqueue`, `_operation_id`)."""
_OPERATION = "operation_id"
BATCH = 25
"""Documents per job; the next job continues."""


@dataclass(frozen=True)
class Selection:
    """The documents an action is for: `ids`, or (None) every document `filter` and `in_inbox`
    find (`inbox_filter`), with `text` every hit of the search; with `all_users` (admins only)
    any user's."""

    ids: tuple[DocumentId, ...] | None = None
    filter: DocumentFilter = field(default_factory=DocumentFilter)
    text: str | None = None
    all_users: bool = False
    in_inbox: bool | None = None

    def __post_init__(self) -> None:
        """Ids or a filter and words, not both; whether the filter takes the hidden documents
        does not count (named by id, a hidden one is taken)."""
        named = replace(self.filter, hidden=None)
        if self.ids is not None and (
            self.text is not None or named != DocumentFilter() or self.in_inbox is not None
        ):
            raise ValidationError(because(ReasonCode.BULK_IDS_AND_FILTER))


class BulkService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        documents: DocumentService,
        pipeline: PipelineService,
        search: SearchService | None = None,
        trash: TrashService | None = None,
    ) -> None:
        """`trash`: restores and deletes for good from the trash (`restore`, `purge`)."""
        self._uow = uow
        self._clock = clock
        self._documents = documents
        self._pipeline = pipeline
        self._search = search
        self._trash = trash
        self._jobs = JobRunner(uow, clock)

    job_kinds = (BULK_JOB,)

    async def start(
        self,
        actor: Actor,
        selection: Selection,
        action: BulkAction,
        *,
        via: ViaToken | None = None,
    ) -> BulkOperation:
        """Resolve the selection and queue the action on its documents (through the API token
        `via`, which each change carries). ValidationError for
        an empty selection, too many ids or more than `MAX_DOCUMENTS` documents of a filter;
        NotFoundError for a tag, contact, type, topic, space or field the action names that does
        not exist (told once here, not with every document); ValidationError for a field value
        that does not fit its field, and for the day of a resubmission before today
        (`resubmission_in_past`); PermissionDeniedError for
        `all_users` without being an admin, or to delete for good (`purge`);
        SearchUnavailableError for words without a search index."""
        if action.kind is BulkKind.PURGE:
            async with self._uow() as uow:
                admin_only(
                    await load_actor(uow, actor),
                    Action.PURGE_DOCUMENT,
                    TokenRight.ADMIN_DOCUMENTS_ALL,
                )
        if action.day is not None:
            Resubmission(day=action.day, at=self._clock.now()).require_ahead(
                self._documents.today()
            )
        documents = await self._resolve(actor, selection)
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            action = await _check_action(uow, user, action)
            now = self._clock.now()
            operation = BulkOperation.create(
                user_id=user.id,
                action=action,
                documents=documents,
                now=now,
                via=via,
                rights=actor.rights,
            )
            await uow.bulk_operations.add(operation)
            await _enqueue(uow, operation.id, now)
            await uow.commit()
        return operation

    async def get(self, actor: Actor, id: BulkOperationId) -> BulkOperation:
        """For the user who started it and for admins."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            operation = await uow.bulk_operations.find(id)
        if operation is None or not (
            operation.user_id == actor.id or user.may(TokenRight.ADMIN_DOCUMENTS_ALL)
        ):
            raise NotFoundError("bulk operation", id)
        return operation

    async def _resolve(self, actor: Actor, selection: Selection) -> tuple[DocumentId, ...]:
        if selection.ids is not None:
            if len(selection.ids) > MAX_IDS:
                raise ValidationError(because(ReasonCode.BULK_TOO_MANY, max=MAX_IDS))
            if selection.all_users:  # as a filter over every user's documents asks
                async with self._uow() as uow:
                    await load_lister(uow, actor, True, Action.LIST_ALL_DOCUMENTS)
            return tuple(dict.fromkeys(selection.ids))
        if selection.text is not None:
            return await self._hits(actor, selection)
        total = await self._documents.count(
            actor, selection.filter, all_users=selection.all_users, in_inbox=selection.in_inbox
        )
        if total > MAX_DOCUMENTS:
            raise ValidationError(because(ReasonCode.BULK_TOO_MANY, max=MAX_DOCUMENTS))
        found: dict[DocumentId, None] = {}
        after: DocumentId | None = None
        while True:
            page = await self._documents.query(
                actor,
                selection.filter,
                after=after,
                limit=PAGE_LIMIT,
                all_users=selection.all_users,
                in_inbox=selection.in_inbox,
            )
            found.update((item.document.id, None) for item in page)
            if len(page) < PAGE_LIMIT or len(found) >= MAX_DOCUMENTS:
                return tuple(found)[:MAX_DOCUMENTS]
            after = page[-1].document.id

    async def _hits(self, actor: Actor, selection: Selection) -> tuple[DocumentId, ...]:
        """Every hit of the search, as far as its pages reach (`MAX_HITS`); ValidationError
        where they are not all known (`SearchService.hits`)."""
        if self._search is None:
            raise SearchUnavailableError("the installation has no search index")
        assert selection.text is not None
        return await self._search.hits(
            actor,
            selection.text,
            selection.filter,
            all_users=selection.all_users,
            in_inbox=selection.in_inbox,
            complete=True,
        )

    # --- worker ----------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Claim and run a due bulk job. Returns False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._attempt)

    async def _attempt(self, job: Job) -> None:
        try:
            await self._run(job)
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            if isinstance(error, ConcurrencyError) and job.tries < CONFLICT_ATTEMPTS:
                await self._jobs.again(job, reason_of(error), self._clock.now())
                return
            log.exception("bulk operation failed", extra={"job_id": str(job.id)})
            await self._abort(job, error)

    async def _abort(self, job: Job, error: Exception) -> None:
        """An unexpected error: end the operation, and fail its job as every given up job
        fails, the admins told (`JobRunner.end`). The payload was read before (`_run` ends an
        unreadable one as invalid)."""

        async def stop(uow: UnitOfWork) -> None:
            operation = await uow.bulk_operations.find(_operation_id(job))
            if operation is not None and not operation.finished:
                operation.finish(self._clock.now(), error="stopped by an internal error")
                await uow.bulk_operations.update(operation)

        await self._jobs.end(job, error=reason_of(error), also=stop)

    async def _run(self, job: Job) -> None:
        try:
            id = _operation_id(job)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        for _ in range(BATCH):
            if await self._next_document(id):
                await self._jobs.end(job)
                return
        await self._jobs.end(job, also=lambda uow: _enqueue(uow, id, self._clock.now()))

    async def _next_document(self, id: BulkOperationId) -> bool:
        """Act on the next document of the operation; True if it is finished."""
        async with self._uow() as uow:
            operation = await uow.bulk_operations.find(id)
            if operation is None or operation.finished:
                return True
            if not operation.remaining:
                operation.finish(self._clock.now())
                await uow.bulk_operations.update(operation)
                await uow.commit()
                return True
        document = operation.remaining[0]
        try:
            outcome = await self._act(operation, document)
        except AuthenticationError:
            outcome = None  # the person was deactivated: the rest stops
        except ConcurrencyError:
            outcome = because(ReasonCode.SKIP_CHANGED_MEANWHILE)
        except DomainError as error:
            outcome = error.reason
        async with self._uow() as uow:
            operation = await uow.bulk_operations.get(id)
            if outcome is None:
                operation.finish(self._clock.now(), error="the user is no longer active")
            elif outcome is True:
                operation.record_changed()
            elif outcome is False:
                operation.record_unchanged()
            else:
                operation.record_skipped(document, outcome)
            await uow.bulk_operations.update(operation)
            await uow.commit()
        return outcome is None

    async def _act(self, operation: BulkOperation, id: DocumentId) -> bool | Reason:
        """Do the operation's action to the document as its person would by hand: True if it
        changed, False if it was as the action wants it already, else the reason it was
        skipped. Raises the errors of the services."""
        actor = Actor(operation.user_id, operation.rights)
        action, via = operation.action, operation.via
        try:
            view = await self._documents.view(actor, id)
        except NotFoundError:
            return because(ReasonCode.SKIP_NOT_AVAILABLE)
        document = view.document
        if not view.access.can_edit:
            return because(ReasonCode.NO_WRITE_ACCESS_TO_DOCUMENT, id=str(id))
        if document.trash is not None:
            if action.kind is BulkKind.DELETE:
                return False
            if action.kind not in _FROM_TRASH:
                return because(ReasonCode.IN_TRASH, id=str(id))
        elif action.kind in _FROM_TRASH:
            return because(ReasonCode.NOT_IN_TRASH, id=str(id))
        if document.lane is None and action.kind not in _EVEN_PROCESSED:
            return because(ReasonCode.BEING_PROCESSED, id=str(id))
        if action.kind is BulkKind.SET_FIELD:
            return await self._set_field(actor, document, action, via)
        if _already(action, document):
            return False
        match action.kind:
            case BulkKind.MOVE:
                assert action.space is not None
                await self._documents.move(actor, id, action.space, via=via)
            case BulkKind.CONFIRM:
                await self._pipeline.confirm(actor, id, DocumentChanges(), via=via)
            case BulkKind.REPROCESS:
                assert action.node is not None
                await self._pipeline.reprocess_from(actor, id, action.node)
            case BulkKind.DELETE:
                await self._documents.delete(actor, id)
            case BulkKind.RESTORE:
                assert self._trash is not None
                await self._trash.restore(actor, id)
            case BulkKind.PURGE:
                assert self._trash is not None
                await self._trash.purge(actor, id)
            case BulkKind.RESUBMIT:
                assert action.day is not None
                await self._documents.resubmit(actor, id, action.day, action.note)
            case BulkKind.HIDE:
                await self._documents.hide(actor, id)
            case BulkKind.UNHIDE:
                await self._documents.unhide(actor, id)
            case _:
                changes = _changes(action, document)
                await self._documents.change_metadata(actor, id, changes, via=via)
        return True

    async def _set_field(
        self, actor: Actor, document: Document, action: BulkAction, via: ViaToken | None
    ) -> bool | Reason:
        """Set or remove the action's field as a person would on the document; a document whose
        type the field does not apply to is skipped. The value is read anew against the field
        as it is now (its choices may have changed since the start)."""
        assert action.field is not None
        async with self._uow() as uow:
            definition = await uow.fields.find(action.field)
        if definition is None:
            return because(ReasonCode.SKIP_NOT_AVAILABLE)
        if definition.is_computed:  # switched to a template since the start
            return because(ReasonCode.FIELD_IS_TEMPLATE, name=definition.name)
        value = None if action.value is None else field_from_json(definition, action.value)
        if document.fields.get(action.field) == value:
            return False
        if not definition.applies_to(document.document_type_id):
            return because(ReasonCode.FIELD_NOT_FOR_TYPE, field=definition.name)
        changes = DocumentChanges(fields={action.field: value})
        await self._documents.change_metadata(actor, document.id, changes, via=via)
        return True


_FROM_TRASH = frozenset({BulkKind.RESTORE, BulkKind.PURGE})
"""The actions on documents in the trash."""

_EVEN_PROCESSED = _FROM_TRASH | {BulkKind.DELETE}
"""The actions on a document also while it is processed."""


def _already(action: BulkAction, document: Document) -> bool:
    """Whether `document` is as `action` wants it (nothing to do)."""
    match action.kind:
        case BulkKind.CHANGE_TAGS:
            return (
                action.add <= frozenset(document.tag_ids) and not action.remove & document.tag_ids
            )
        case BulkKind.SET_CONTACT:
            return document.contact_id == action.contact
        case BulkKind.SET_DOCUMENT_TYPE:
            return document.document_type_id == action.document_type
        case BulkKind.SET_TOPIC:
            return document.topic_id == action.topic
        case BulkKind.MOVE:
            return document.space_id == action.space
        case BulkKind.CONFIRM:
            return document.lane is Lane.GREEN and not document.under_review
        case BulkKind.RESUBMIT:
            current = document.resubmission
            return current is not None and (current.day, current.note) == (
                action.day,
                action.note,
            )
        case BulkKind.HIDE:
            return document.hidden is not None
        case BulkKind.UNHIDE:
            return document.hidden is None
        case _:
            return False


def _changes(action: BulkAction, document: Document) -> DocumentChanges:
    match action.kind:
        case BulkKind.CHANGE_TAGS:
            return DocumentChanges(
                tag_ids=(frozenset(document.tag_ids) | action.add) - action.remove
            )
        case BulkKind.SET_CONTACT:
            return DocumentChanges(contact_id=action.contact)
        case BulkKind.SET_DOCUMENT_TYPE:
            return DocumentChanges(document_type_id=action.document_type)
        case BulkKind.SET_TOPIC:
            return DocumentChanges(topic_id=action.topic)
        case _:
            raise AssertionError(f"no metadata change: {action.kind}")


async def _check_action(uow: UnitOfWork, user: User, action: BulkAction) -> BulkAction:
    """The action with its field value in the stored JSON form. NotFoundError for what the
    action names that does not exist; for a space, as moving one document checks it
    (`move_target`): NotFoundError for one the person neither sees nor hands over to,
    SpaceWriteDeniedError for one they only read; ValidationError for a field value that does
    not fit its field (as given now, `field_from_input`), and for a template field (nothing but
    its template sets it)."""
    for tag in sorted(action.add | action.remove):
        await uow.tags.get(tag)
    if action.topic is not None:
        await uow.tags.get(action.topic)
    if action.contact is not None:
        await uow.contacts.get(action.contact)
    if action.document_type is not None:
        await uow.document_types.get(action.document_type)
    if action.space is not None:
        await move_target(uow, user, action.space)
    if action.field is not None:
        definition = await uow.fields.get(action.field)
        if definition.is_computed:
            raise ValidationError(because(ReasonCode.FIELD_IS_TEMPLATE, name=definition.name))
        if action.value is not None:
            value = field_to_json(field_from_input(definition, action.value))
            return replace(action, value=value)
    return action


def _operation_id(job: Job) -> BulkOperationId:
    """The operation of a `BULK_JOB`'s payload (`_enqueue`); KeyError or ValueError for a
    payload that is none."""
    return BulkOperationId(UUID(str(job.payload[_OPERATION])))


async def _enqueue(uow: UnitOfWork, id: BulkOperationId, now: datetime) -> None:
    payload: JsonObject = {_OPERATION: str(id)}
    await uow.jobs.enqueue(BULK_JOB, payload, run_at=now, dedup_key=f"{BULK_JOB}:{id}")
