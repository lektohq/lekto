"""Editing a document's pages (`domain.editing`; `.knowledge/decisions/2026-11-10-versions.md`): the
parts are put together from the document's original and the files a person adds, and stored in one
transaction. The part that replaces the document becomes its next version (as
`PipelineService.new_version`); every other part becomes a new document in its space, with the
uploader, channel and receipt of the document it was split off; without a part that replaces it, the
document is deleted (as `DocumentService.delete`). Each of them runs anew and waits in the inbox
(`Processing.new_version`).

With the pages of other documents, the edit merges them
(`.knowledge/decisions/2026-11-10-separator-and-merge.md`): one of them, the target, gets the part
that replaces it as its next version (`VersionKind.MERGED`). Every other document goes: its versions
become the target's (numbered after the target's, with where they came from), its relations name the
target (one with the target, or with another of them, goes; one the target has already stays the
target's), and it is deleted as `DocumentService.delete` does. Its files stay, as versions of the
target.

The parts' files are stored before the transaction. Every one is new (the composer makes each
file unique), so no other document names it and the removal of a deleted document's files never
takes one; if the transaction fails, they are removed again.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-documents.md`.
"""

import asyncio
import logging
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from lekto.core.domain import media_types
from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.editing import (
    MAX_ADDED,
    MAX_MERGED,
    MAX_PREVIEW_PAGES,
    EditPart,
    check_parts,
)
from lekto.core.domain.errors import (
    ConcurrencyError,
    UnprocessableDocumentError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.pipeline import (
    TRIGGER_EDIT,
)
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.relations import Relation
from lekto.core.domain.rights import Actor
from lekto.core.domain.trash import TrashReason, merged_detail
from lekto.core.domain.users import User
from lekto.core.domain.versions import VersionKind
from lekto.core.ports.clock import Clock
from lekto.core.ports.composer import PageComposer, PageSource
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.pages import PageRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import access_to, controllable_document, load_actor
from lekto.core.services._intake import delete_derivatives, store_new_version, store_part
from lekto.core.services._trash import put_in_trash
from lekto.core.services.documents import DocumentView
from lekto.core.services.nodes import work_directory
from lekto.core.services.objects import original_key, remove_unnamed
from lekto.core.services.pipeline import VERSION_MEDIA_TYPES, IncomingFile
from lekto.core.services.relations import RELATIONS_LOCK, find_pair, relation_events

log = logging.getLogger(__name__)

MOVED = "moved"
"""Key of where a version of a merged document came from (its document, title and number
there), in its detail at the target."""


@dataclass(frozen=True)
class AddedFile:
    """A file a person adds to an edit, in a local temporary location, with its name."""

    file: IncomingFile
    filename: str


@dataclass(frozen=True)
class EditResult:
    """The documents an edit leaves, in the order of the parts: the edited one (the target of a
    merge) where a part replaces it, a new one for each other part. `deleted`: no part replaced
    the document, and it is gone. `merged`: the other documents of a merge, gone, their
    versions the target's."""

    documents: tuple[DocumentView, ...]
    deleted: bool
    merged: tuple[DocumentId, ...] = ()


@dataclass(frozen=True)
class _Part:
    part: EditPart
    file: IncomingFile


class EditingService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        object_store: ObjectStore,
        composer: PageComposer,
        pages: PageRenderer,
        *,
        pipeline_version: str,
    ) -> None:
        """`pages`: renders the pages of a file a person is about to add, as large as a
        document's page images."""
        self._uow = uow
        self._clock = clock
        self._store = object_store
        self._composer = composer
        self._pages = pages
        self._version = pipeline_version

    async def preview(self, actor: Actor, id: DocumentId, file: IncomingFile) -> list[bytes]:
        """Editors and admins, before they add `file` to an edit of the document: its pages as
        WebP images as large as a document's page images, in their order; nothing is stored.
        UnsupportedMediaTypeError unless a PDF or an image; ValidationError if it is empty or its
        pages cannot be read (`_readable`) or it has more than `MAX_PREVIEW_PAGES`."""
        kind = await _kind(file.path)
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await controllable_document(uow, user, id, Action.EDIT_PAGES)
        with _readable():
            pages = await self._composer.count_pages(PageSource(file.path, kind))
        if pages > MAX_PREVIEW_PAGES:
            raise ValidationError(
                because(ReasonCode.PREVIEW_TOO_MANY_PAGES, pages=pages, max=MAX_PREVIEW_PAGES)
            )
        async with work_directory() as work:
            target = work / "pages"
            await asyncio.to_thread(target.mkdir)
            with _readable():
                rendered = await self._pages.render_pages(file.path, media_type=kind, target=target)
            return [
                await asyncio.to_thread((target / f"{number}.webp").read_bytes)
                for number in range(1, rendered.pages + 1)
            ]

    async def edit(
        self,
        actor: Actor,
        id: DocumentId,
        parts: Sequence[EditPart],
        added: Sequence[AddedFile] = (),
        documents: Sequence[DocumentId] = (),
        target: DocumentId | None = None,
    ) -> EditResult:
        """Editors and admins: make `parts` of the document's pages, the pages of `added`
        (sources 1, 2, … in their order) and those of `documents` (the sources after them),
        and store them (see the module). With `documents`, the part that replaces makes the
        next version of `target`, the document or one of them (the document by default).
        ValidationError for parts that do not fit the pages (`check_parts`; a merge needs a
        part that replaces and a page of every document), more than `MAX_ADDED` files or
        `MAX_MERGED` documents, a document twice (or the document among `documents`), or a
        target that is none of them;
        UnsupportedMediaTypeError for an added file that is no PDF or image, and for a mail,
        whose pages are not a file; ValidationError also for a file whose pages cannot be read
        (`_readable`); InvalidTransitionError while one of them is processed; ConcurrencyError
        if a file changed meanwhile. Each document needs the caller's right to edit its
        pages."""
        if len(added) > MAX_ADDED:
            raise ValidationError(f"files: at most {MAX_ADDED}")
        if len(documents) > MAX_MERGED:
            raise ValidationError(f"documents: at most {MAX_MERGED}")
        involved = (id, *documents)
        if len(set(involved)) != len(involved):
            raise ValidationError("documents: each once, and not the document edited")
        goal = id if target is None else target
        if goal not in involved:
            raise ValidationError("target: the document edited or one of `documents`")
        kinds = [await _kind(item.file.path) for item in added]
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            found = [await _editable(uow, user, each) for each in involved]
        async with work_directory() as work:
            originals = []
            for number, document in enumerate(found):
                path = work / f"original-{number}"
                await self._store.download(original_key(document.sha256), path)
                originals.append(PageSource(path, document.media_type))
            sources = [
                originals[0],
                *(
                    PageSource(item.file.path, kind)
                    for item, kind in zip(added, kinds, strict=True)
                ),
                *originals[1:],
            ]
            with _readable():
                counts = [await self._composer.count_pages(source) for source in sources]
                check_parts(parts, counts, merged=len(documents))
                files = [work / f"part-{number}.pdf" for number in range(1, len(parts) + 1)]
                await self._composer.compose(
                    sources, {file: part.pages for file, part in zip(files, parts, strict=True)}
                )
                made = [
                    _Part(part, await asyncio.to_thread(IncomingFile.of, file))
                    for file, part in zip(files, parts, strict=True)
                ]
            try:
                for item in made:
                    key = original_key(item.file.sha256)
                    await self._store.upload(key, item.file.path, content_type=media_types.PDF)
                result = await self._store_parts(
                    actor,
                    {document.id: document.sha256 for document in found},
                    goal,
                    made,
                    [item.filename for item in added],
                )
            except BaseException:
                # A part's file goes only if no document names it.
                stored = [item.file.sha256 for item in made]
                await asyncio.shield(remove_unnamed(self._uow, self._store, stored))
                raise
        log.info(
            "pages edited",
            extra={
                "document_id": str(id),
                "parts": len(parts),
                "new_documents": len(parts) - (0 if result.deleted else 1),
                "deleted": result.deleted,
                "merged": len(result.merged),
            },
        )
        return result

    async def _store_parts(
        self,
        actor: Actor,
        files: dict[DocumentId, Sha256],
        goal: DocumentId,
        parts: Sequence[_Part],
        added: Sequence[str],
    ) -> EditResult:
        """`files`: the documents edited, the first the one whose pages were edited, each with
        its file then; `goal`: the one the part that replaces makes the next version of."""
        now = self._clock.now()
        async with self._uow() as uow:
            if len(files) > 1:
                # A merge moves relations: one change of them at a time, the lock taken first
                # (`relations.RELATIONS_LOCK`).
                await uow.lock(RELATIONS_LOCK)
            # Rights, files and processing, checked again in this transaction.
            user = await load_actor(uow, actor)
            found = []
            for each, sha256 in files.items():
                document, _ = await controllable_document(uow, user, each, Action.EDIT_PAGES)
                if document.sha256 != sha256:
                    raise ConcurrencyError(
                        "the document's file changed while its pages were edited"
                    )
                _require_editable(document)
                found.append(document)
            document = next(item for item in found if item.id == goal)
            others = [item for item in found if item.id != goal]
            versions = await uow.document_versions.of_document(document.id)
            current = max((version.number for version in versions), default=1)
            # The version each document's file is at the target: the others' versions become
            # its own first. The pages of every part name their sources by these.
            taken = await self._take_versions(uow, document, others, current)
            here = {item.id: current if item.id == goal else taken[item.sha256] for item in found}
            sources: list[JsonValue] | None = (
                [
                    {"document": str(item.id), "title": item.title, "version": here[item.id]}
                    for item in found
                ]
                if others
                else None
            )
            edited = here[found[0].id]
            created: list[Document] = []
            for number, item in enumerate(parts, start=1):
                if not item.part.replaces:
                    created.append(
                        await self._split_off(
                            uow, actor, document, item, number, edited, added, sources
                        )
                    )
            replacing = next((item for item in parts if item.part.replaces), None)
            stale: list[str] = []
            if replacing is None:  # not in a merge (`check_parts`)
                parts_made: list[JsonValue] = [
                    {"id": str(new.id), "title": new.title} for new in created
                ]
                await put_in_trash(
                    uow,
                    document,
                    now,
                    by=user.id,
                    reason=TrashReason.SPLIT,
                    detail={"documents": parts_made},
                )
            else:
                detail: JsonObject = {
                    **_pages(replacing.part, added),
                    "from": edited,
                    "split_off": [str(new.id) for new in created],
                }
                if sources is not None:
                    detail["documents"] = sources
                kind = VersionKind.MERGED if others else VersionKind.EDITED
                stale = await self._replace(uow, actor, document, replacing, kind, detail, now)
                going = {item.id for item in others}
                moved: list[Relation] = []
                for other in others:
                    moved += await _move_relations(uow, other.id, document.id, going)
                    await put_in_trash(
                        uow,
                        other,
                        now,
                        by=user.id,
                        reason=TrashReason.MERGED,
                        detail=merged_detail(document.id, document.title),
                    )
                await uow.outbox.add(relation_events(moved, now))
            remaining = iter(created)
            documents = [document if item.part.replaces else next(remaining) for item in parts]
            views = tuple(
                [DocumentView(item, await access_to(uow, user, item)) for item in documents]
            )
            await delete_derivatives(self._store, stale)
            await uow.commit()
        return EditResult(
            documents=views,
            deleted=replacing is None,
            merged=tuple(item.id for item in others),
        )

    async def _take_versions(
        self, uow: UnitOfWork, target: Document, others: Sequence[Document], current: int
    ) -> dict[Sha256, int]:
        """Make the versions of `others` the target's, numbered after `current` in their order;
        returns the number each one's current file has at the target. Each names where it came
        from (`MOVED`); one merged into another of them before keeps naming its own document,
        which takes it back from the target (`TrashService.restore`)."""
        number = current
        taken: dict[Sha256, int] = {}
        for other in others:
            for version in await uow.document_versions.of_document(other.id):
                number += 1
                detail = version.detail
                if MOVED not in detail:
                    moved: JsonObject = {
                        "document": str(other.id),
                        "title": other.title,
                        "version": version.number,
                    }
                    detail = {**detail, MOVED: moved}
                await uow.document_versions.move(
                    version, replace(version, document_id=target.id, number=number, detail=detail)
                )
                taken[version.sha256] = number
        return taken

    async def _split_off(
        self,
        uow: UnitOfWork,
        actor: Actor,
        source: Document,
        item: _Part,
        number: int,
        version: int,
        added: Sequence[str],
        sources: list[JsonValue] | None,
    ) -> Document:
        """A new document of the part `number`, in the source's space; a person chose that.
        `version`: the source's version whose pages are source 0; `sources`: in a merge, the
        documents merged into the source, each with the version its file is there (as a merged
        version's detail names them)."""
        detail: JsonObject = {
            **_pages(item.part, added),
            "document": str(source.id),
            "title": source.title,
            "version": version,
        }
        if sources is not None:
            detail["documents"] = sources
        return await store_part(
            uow,
            source,
            item.file.sha256,
            item.file.size,
            number=number,
            detail=detail,
            created_by=actor.id,
            chooser=actor.id,
            trigger=TRIGGER_EDIT,
            edited=True,
            pipeline_version=self._version,
            now=self._clock.now(),
        )

    async def _replace(
        self,
        uow: UnitOfWork,
        actor: Actor,
        document: Document,
        item: _Part,
        kind: VersionKind,
        detail: JsonObject,
        now: datetime,
    ) -> list[str]:
        """The part as the document's next version (as `PipelineService.new_version`); returns
        the keys of the earlier version's derivatives (`store_new_version`)."""
        return await store_new_version(
            uow,
            document,
            item.file.sha256,
            filename=f"{document.file_title}.pdf",
            media_type=media_types.PDF,
            kind=kind,
            created_by=actor.id,
            detail=detail,
            now=now,
        )


async def _editable(uow: UnitOfWork, user: User, id: DocumentId) -> Document:
    """The document whose pages the user may edit now (`_require_editable`)."""
    document, _ = await controllable_document(uow, user, id, Action.EDIT_PAGES)
    _require_editable(document)
    return document


async def _move_relations(
    uow: UnitOfWork, source: DocumentId, target: DocumentId, going: Collection[DocumentId]
) -> list[Relation]:
    """The relations of `source`, merged into `target`, name the target from now on, in the
    same direction; returns them, for their events (`relation_events`). One with the target or
    with another document of the merge (`going`) goes; one the target has with the same
    document already stays the target's. Under `RELATIONS_LOCK`."""
    relations = uow.document_relations
    moved = []
    for relation in await relations.of_document(source):
        await relations.remove(relation.newer, relation.older)
        other = relation.other(source)
        if other == target or other in going:
            continue
        if await find_pair(uow, target, other) is not None:
            continue
        newer, older = (target, other) if relation.newer == source else (other, target)
        moved.append(replace(relation, newer=newer, older=older))
        await relations.put(moved[-1])
    return moved


def _require_editable(document: Document) -> None:
    """InvalidTransitionError while the document is processed; UnsupportedMediaTypeError for a
    mail, whose pages are set from it, not a file of pages."""
    document.require_idle()
    if document.media_type not in VERSION_MEDIA_TYPES:
        raise UnsupportedMediaTypeError(because(ReasonCode.MAIL_PAGES_NOT_EDITABLE))


@contextmanager
def _readable() -> Iterator[None]:
    """A file of the request whose pages cannot be read (UnprocessableDocumentError, as the
    worker's nodes raise it) as a ValidationError with the same reason."""
    try:
        yield
    except UnprocessableDocumentError as error:
        raise ValidationError(error.reason) from None


async def _kind(path: Path) -> str:
    """The media type of an added file; ValidationError if it is empty,
    UnsupportedMediaTypeError unless a PDF or an image."""
    return media_types.of_upload(await asyncio.to_thread(_head, path), VERSION_MEDIA_TYPES)


def _head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(media_types.SNIFF_SIZE)


def _pages(part: EditPart, added: Sequence[str]) -> JsonObject:
    """What a version's detail says of the pages it was made of: each page's source (0 the
    edited version, 1, 2, … the files in `added`), page and turn."""
    return {"pages": [pick.to_json() for pick in part.pages], "added": list(added)}
