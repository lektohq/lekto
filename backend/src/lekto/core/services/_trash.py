"""Putting a document in the trash and deleting it for good, in the transaction of the unit
that does so (`domain.trash`): deleting, merging and splitting, the trash and its cleanup."""

from datetime import datetime

from lekto.core.domain.documents import Document
from lekto.core.domain.ids import UserId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.permissions import in_reach
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.ports.unit_of_work import UnitOfWork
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
    who may read it, its tasks end, and the removal of its files is queued (derivatives, and
    the originals of all its versions unless another document, also one in the trash, has the
    same file)."""
    document.delete(now, await readers(uow, document))
    await cancel_tasks(uow, document.id, now)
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


async def purge_trashed(uow: UnitOfWork, document: Document, now: datetime) -> int:
    """Delete `document`, which lies in the trash, for good, and with it the documents in the
    trash merged into it, whose versions are its (`purge_document`). Returns how many went."""
    purged = 0
    for source in await uow.documents.merged_into(document.id):
        purged += await purge_trashed(uow, source, now)
    await purge_document(uow, document, now)
    return purged + 1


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
