"""The trash (`domain.trash`): what lies there, restoring, deleting for good, and what comes in
red because its file lies there.

- Who may read a document sees it in the trash; who may edit it restores it; only admins delete
  it for good there, everyone else waits for its time (`LEKTO_TRASH_DAYS`), after which the
  cleanup deletes it (`MaintenanceService`).
- A document merged into another comes back with its versions, which the other one held since
  (their old numbers); the other keeps its pages and current version. Where the other was
  merged on into a third, it takes them back from the third, and so on; restoring it takes
  editing the one that holds them too. It waits while the one that holds them lies in the trash
  for another reason, and goes for good with it. A document restored so leaves the versions of
  the documents merged into it before where they lie: those name the one that holds them from
  then on.
- A file that lies in the trash and comes in again holds its new document red
  (`PipelineService.receive`): a person takes it in (`PipelineService.take_in`), restores the
  old one in its place (`restore` with `replacing`) or discards it (`discard`).

Why it is built so: `.knowledge/plans/trash.md`.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.errors import InvalidTransitionError, NotFoundError, PermissionDeniedError
from lekto.core.domain.ids import DocumentId, SpaceId
from lekto.core.domain.permissions import can_edit_document, can_read_document, document_access
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import Space
from lekto.core.domain.trash import TrashReason, kept_for
from lekto.core.domain.users import User
from lekto.core.domain.versions import DocumentVersion
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import PAGE_LIMIT, PAGE_SIZE, TrashPosition
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    admin_only,
    cached_space,
    controllable_document,
    duplicate_of,
    load_actor,
    load_lister,
    readable_document,
)
from lekto.core.services._jobs import enqueue_nodes
from lekto.core.services._trash import Merged, purge_document, purge_trashed, went_into
from lekto.core.services.documents import DocumentView
from lekto.core.services.editing import MOVED

log = logging.getLogger(__name__)

PURGE_BATCH = 50
"""How many documents the cleanup deletes for good in one transaction."""


@dataclass(frozen=True)
class TrashPage:
    """A page of the trash, the latest put there first; `next`: where the next page starts,
    None on the last one."""

    items: tuple[DocumentView, ...]
    next: TrashPosition | None


class TrashService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, *, days: int) -> None:
        """`days`: how long the trash keeps a document (`LEKTO_TRASH_DAYS`, `kept_for`)."""
        self._uow = uow
        self._clock = clock
        self._kept = kept_for(days)

    @property
    def kept(self) -> timedelta:
        """How long a document lies in the trash before it goes for good."""
        return self._kept

    async def query(
        self,
        actor: Actor,
        *,
        after: TrashPosition | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
        all_users: bool = False,
    ) -> TrashPage:
        """The documents in the trash the caller may read, the latest put there first, after
        the page ending at `after` or from the `offset`-th on; with `all_users` (admins only),
        every one."""
        limit = max(1, min(limit, PAGE_LIMIT))
        async with self._uow() as uow:
            user = await load_lister(uow, actor, all_users, Action.LIST_ALL_DOCUMENTS)
            found = await uow.documents.query_trash(
                None if all_users else user.id, after=after, offset=offset, limit=limit + 1
            )
            spaces: dict[SpaceId, Space] = {}
            items = []
            for document in found[:limit]:
                space = await cached_space(uow, spaces, document.space_id)
                access = document_access(user, document, space)
                if access is None:
                    log.error(
                        "the repository listed a document in the trash the user may not read",
                        extra={"document_id": str(document.id), "user_id": str(actor.id)},
                    )
                    continue
                into = await went_into(uow, user, document, spaces)
                items.append(DocumentView(document, access, into))
        last = found[limit - 1] if len(found) > limit else None
        following = None
        if last is not None and last.trash is not None:
            following = TrashPosition(at=last.trash.at, id=last.id)
        return TrashPage(tuple(items), following)

    async def count(self, actor: Actor, *, all_users: bool = False) -> int:
        """How many documents in the trash the caller may read; with `all_users` (admins
        only, `admin:count_all` as every number of all users), all of them."""
        async with self._uow() as uow:
            user = await load_lister(
                uow, actor, all_users, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_COUNT_ALL
            )
            return await uow.documents.count_trash(None if all_users else user.id)

    async def restore(
        self, actor: Actor, id: DocumentId, *, replacing: DocumentId | None = None
    ) -> DocumentView:
        """Editors and admins: take the document out of the trash, as it was when it went
        there (`Document.restore`); one merged into another takes its versions back, which
        takes editing the one that holds them too. `replacing`: a document that came in red
        because its file is this one's (`trash.holds`): it goes for good first, without the
        trash.

        NotFoundError if the caller cannot read it; PermissionDeniedError if they only read it,
        or may not edit the one that holds its versions (`merged_into_uneditable`,
        `merged_into_uneditable_unseen`); InvalidTransitionError if it does not lie in the
        trash (`not_in_trash`), if the one that holds its versions lies there
        (`merged_into_trashed`, `merged_into_trashed_unseen`) or if `replacing` is no such
        document (`no_trashed_twin`); DuplicateDocumentError if one of its files lies in Lekto
        again."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, space = await self._trashed(uow, user, id, Action.RESTORE_DOCUMENT)
            now = self._clock.now()
            holder, back = await self._versions_back(uow, user, document)
            if replacing is not None:
                await self._discard_twin(uow, user, document, back, replacing, now)
            moving = {version.sha256 for version, _ in back}
            await self._check_files(uow, user, document, moving)
            for version, number in back:
                detail = {key: value for key, value in version.detail.items() if key != MOVED}
                await uow.document_versions.move(
                    version, replace(version, document_id=document.id, number=number, detail=detail)
                )
            if holder is not None:
                # The documents merged into this one before left their versions with the holder.
                merged = (await Merged.read(uow)).into(document.id)
                for source in (await uow.documents.find_many(merged, with_trash=True)).values():
                    source.merged_on(holder.id, holder.title)
                    await uow.documents.update(source)
            due = document.restore(now)
            await uow.documents.update(document)
            await uow.document_versions.mark_trashed(document.id, False)
            await enqueue_nodes(uow, document, due, now)
            await uow.outbox.add(document.pull_events())
            access = document_access(user, document, space)
            assert access is not None  # readable
            await uow.commit()
        return DocumentView(document, access)

    async def purge(self, actor: Actor, id: DocumentId) -> int:
        """Admins: delete a document in the trash for good now, and the documents merged into
        it that lie there (their versions are its). Returns how many went. NotFoundError if it
        does not exist; InvalidTransitionError (`not_in_trash`) for one in use."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            admin_only(user, Action.PURGE_DOCUMENT, TokenRight.ADMIN_DOCUMENTS_ALL)
            document = await uow.documents.find_with_trash(id)
            if document is None:
                raise NotFoundError("document", id)
            if document.trash is None:
                raise InvalidTransitionError(because(ReasonCode.NOT_IN_TRASH, id=str(id)))
            purged = await purge_trashed(uow, document, self._clock.now())
            await uow.commit()
        return purged

    async def discard(self, actor: Actor, id: DocumentId) -> None:
        """Editors and admins: delete a document that came in red because its file lies in the
        trash (`trash.holds`) for good, without the trash: the file lies there already.
        InvalidTransitionError (`no_trashed_twin`) for any other document."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.DELETE_DOCUMENT)
            if not document.held_for_trash:
                raise InvalidTransitionError(because(ReasonCode.NO_TRASHED_TWIN, id=str(id)))
            await purge_document(uow, document, self._clock.now())
            await uow.commit()

    async def purge_due(self, now: datetime) -> int:
        """Delete for good what lay in the trash for its time (`kept`), and the documents merged
        into it; in transactions of `PURGE_BATCH` documents. Returns how many went."""
        before = now - self._kept
        purged = 0
        while True:
            async with self._uow() as uow:
                due = await uow.documents.trash_due(before, limit=PURGE_BATCH)
                merged = await Merged.read(uow)
                for document in due:
                    # One merged into another of the batch went with it already.
                    if not merged.gone(document.id):
                        purged += await purge_trashed(uow, document, now, merged)
                await uow.commit()
            if len(due) < PURGE_BATCH:
                return purged

    async def _trashed(
        self, uow: UnitOfWork, user: User, id: DocumentId, action: Action
    ) -> tuple[Document, Space]:
        """The document in the trash and its space, if `user` edits it: NotFoundError if they
        cannot read it, PermissionDeniedError if they only read it, InvalidTransitionError if
        it is in use."""
        document, space = await readable_document(uow, user, id, with_trash=True)
        if not can_edit_document(user, document, space):
            raise PermissionDeniedError(because(ReasonCode.EDITORS_ONLY, action=action.value))
        if document.trash is None:
            raise InvalidTransitionError(because(ReasonCode.NOT_IN_TRASH, id=str(id)))
        return document, space

    async def _versions_back(
        self, uow: UnitOfWork, user: User, document: Document
    ) -> tuple[Document | None, list[tuple[DocumentVersion, int]]]:
        """For a document merged into another: the document that holds its versions, and the
        versions it gives back, each with its number then; for any other, none. The holder is
        the one it was merged into, or, where that one lies in the trash merged on into
        another, that one, and so on. InvalidTransitionError while the holder lies in the trash
        for another reason; PermissionDeniedError if it gives versions back and `user` may not
        edit the holder. Either names the holder if `user` may read it (`merged_into_trashed`,
        `merged_into_uneditable`), else not (`merged_into_trashed_unseen`,
        `merged_into_uneditable_unseen`)."""
        trash = document.trash
        if trash is None or trash.reason is not TrashReason.MERGED:
            return None, []
        while True:
            [into] = trash.into()
            target = await uow.documents.find_with_trash(into)
            if target is None:  # it goes for good with its sources (`purge_trashed`)
                raise NotFoundError("document", into)
            if target.trash is None:
                break
            if target.trash.reason is not TrashReason.MERGED:
                space = await uow.spaces.get(target.space_id)
                raise InvalidTransitionError(
                    because(ReasonCode.MERGED_INTO_TRASHED, title=target.title)
                    if can_read_document(user, target, space)
                    else because(ReasonCode.MERGED_INTO_TRASHED_UNSEEN)
                )
            trash = target.trash
        back = []
        for version in await uow.document_versions.of_document(target.id):
            moved = version.detail.get(MOVED)
            if isinstance(moved, dict) and moved.get("document") == str(document.id):
                number = moved.get("version")
                if isinstance(number, int):
                    back.append((version, number))
        space = await uow.spaces.get(target.space_id)
        if back and not can_edit_document(user, target, space):
            raise PermissionDeniedError(
                because(ReasonCode.MERGED_INTO_UNEDITABLE, title=target.title)
                if can_read_document(user, target, space)
                else because(ReasonCode.MERGED_INTO_UNEDITABLE_UNSEEN)
            )
        return target, back

    async def _discard_twin(
        self,
        uow: UnitOfWork,
        user: User,
        document: Document,
        back: list[tuple[DocumentVersion, int]],
        twin: DocumentId,
        now: datetime,
    ) -> None:
        """Delete `twin` for good, a document held red because its file is one of `document`'s
        (`trash.holds`); InvalidTransitionError (`no_trashed_twin`) if it is no such one."""
        new, _ = await controllable_document(uow, user, twin, Action.RESTORE_DOCUMENT)
        files = await self._files(uow, document) | {version.sha256 for version, _ in back}
        if not new.held_for_trash or new.sha256 not in files:
            raise InvalidTransitionError(because(ReasonCode.NO_TRASHED_TWIN, id=str(twin)))
        await purge_document(uow, new, now)

    async def _check_files(
        self, uow: UnitOfWork, user: User, document: Document, moving: set[Sha256]
    ) -> None:
        """DuplicateDocumentError if a file of `document` lies in Lekto, in use, again: every
        file exists once per installation. `moving`: its versions held by the document it was
        merged into, which come back with it."""
        for sha256 in sorted(await self._files(uow, document) - moving, key=lambda s: s.hex):
            if (error := await duplicate_of(uow, user, sha256)) is not None:
                raise error

    @staticmethod
    async def _files(uow: UnitOfWork, document: Document) -> set[Sha256]:
        versions = await uow.document_versions.of_document(document.id)
        return {document.sha256, *(version.sha256 for version in versions)}
