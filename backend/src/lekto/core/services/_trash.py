"""Putting a document in the trash and deleting it for good, in the transaction of the unit
that does so (`domain.trash`): deleting, merging and splitting, the trash and its cleanup; and
what a document in the trash went into, as its reader may see it."""

from collections.abc import Mapping
from datetime import datetime

from lekto.core.domain.documents import Document
from lekto.core.domain.ids import DocumentId, SpaceId, UserId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.permissions import can_read_document, in_reach
from lekto.core.domain.spaces import Space
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.domain.users import User
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import cached_space
from lekto.core.services._proposals import changed
from lekto.core.services.objects import REMOVE_FILES_JOB, RemoveFiles
from lekto.core.services.tasks.settling import cancel_tasks


async def put_in_trash(
    uow: UnitOfWork,
    document: Document,
    now: datetime,
    *,
    by: UserId | None,
    reason: TrashReason,
    detail: JsonObject | None = None,
) -> None:
    """Lay `document` in the trash: its files and rows stay, its versions are marked, its tasks
    end (a late answer is refused), and who may read it now hears of it. Lists, searches and
    rules leave it out from now on; its jobs end when they find it gone."""
    trash = Trash(at=now, by=by, reason=reason, detail=detail or {})
    document.put_in_trash(trash, await readers(uow, document))
    await cancel_tasks(uow, document.id, now)
    await uow.documents.update(document)
    await uow.document_versions.mark_trashed(document.id, True)
    await uow.outbox.add(document.pull_events())


async def purge_document(uow: UnitOfWork, document: Document, now: datetime) -> None:
    """Delete `document` for good, in use or in the trash: its deletion is recorded for those
    who may read it, its tasks end, it leaves the names proposed for it (an open proposal left
    without documents goes), and the removal of its files is queued (derivatives, and the
    originals of all its versions unless another document, also one in the trash, has the same
    file)."""
    document.delete(now, await readers(uow, document))
    await cancel_tasks(uow, document.id, now)
    for proposal in await uow.proposals.list_for_document(document.id):
        if proposal.leave(document.id):
            await uow.proposals.remove(proposal.id)
        else:
            await uow.proposals.update(proposal)
        await uow.outbox.add([changed(proposal, now)])
    # The originals of its earlier versions go with it, as its current one.
    earlier = tuple(
        version.sha256
        for version in await uow.document_versions.of_document(document.id)
        if version.sha256 != document.sha256
    )
    await uow.documents.remove(document.id)
    await uow.outbox.add(document.pull_events())
    await uow.jobs.enqueue(
        REMOVE_FILES_JOB,
        RemoveFiles(document.id, document.sha256, document.page_count, earlier).to_json(),
        run_at=now,
    )


class Merged:
    """Which documents in the trash were merged into which (`merged_in_trash`), read once for
    all a transaction deletes for good, and which of them it deleted since."""

    def __init__(self, into: Mapping[DocumentId, DocumentId]) -> None:
        self._sources: dict[DocumentId, list[DocumentId]] = {}
        for source, target in into.items():
            self._sources.setdefault(target, []).append(source)
        self._gone: set[DocumentId] = set()

    @classmethod
    async def read(cls, uow: UnitOfWork) -> Merged:
        return cls(await uow.documents.merged_in_trash())

    def into(self, target: DocumentId) -> list[DocumentId]:
        """The documents in the trash merged into `target`, whose versions are its."""
        return [id for id in self._sources.get(target, []) if id not in self._gone]

    def gone(self, id: DocumentId) -> bool:
        """Whether the document was deleted for good since (`purge_trashed`)."""
        return id in self._gone

    def deleted(self, id: DocumentId) -> None:
        self._gone.add(id)


async def purge_trashed(
    uow: UnitOfWork, document: Document, now: datetime, merged: Merged | None = None
) -> int:
    """Delete `document`, which lies in the trash, for good, and with it the documents in the
    trash merged into it, whose versions are its (`purge_document`). Returns how many went.
    `merged`: read once for several documents of one transaction."""
    merged = await Merged.read(uow) if merged is None else merged
    purged = 0
    sources = await uow.documents.find_many(merged.into(document.id), with_trash=True)
    for source in sources.values():
        purged += await purge_trashed(uow, source, now, merged)
    await purge_document(uow, document, now)
    merged.deleted(document.id)
    return purged + 1


async def went_into(
    uow: UnitOfWork, user: User, document: Document, spaces: dict[SpaceId, Space] | None = None
) -> dict[DocumentId, str]:
    """The documents `document`, in the trash, went into (`Trash.into`) by their title now,
    those `user` may read (also in the trash); none for a document in use. `spaces`: the spaces
    the request read already (`cached_space`)."""
    if document.trash is None:
        return {}
    spaces = {} if spaces is None else spaces
    found: dict[DocumentId, str] = {}
    for id in document.trash.into():
        other = await uow.documents.find_with_trash(id)
        if other is not None:
            space = await cached_space(uow, spaces, other.space_id)
            if can_read_document(user, other, space):
                found[other.id] = other.title
    return found


async def readers(uow: UnitOfWork, document: Document) -> list[UserId]:
    """The users who have the document within their reach now (`in_reach`): the editors of its
    space, and while it is green its readers (if their accounts are active). Admins hear of it
    through their rights, not this list."""
    space = await uow.spaces.get(document.space_id)
    found = []
    for candidate in set(space.members):
        user = await uow.users.find(candidate)
        if user is not None and in_reach(user, document, space):
            found.append(candidate)
    return sorted(found)
