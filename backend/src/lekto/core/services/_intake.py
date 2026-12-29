"""How a document, or a new version of its original, comes in, whichever way it does
(`PipelineService` receives a file and replaces one, `EditingService` splits a document's pages
off and merges documents, `services.separating` splits a stack at its sheets).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-pipeline.md`.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from lekto.core.domain import media_types
from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import (
    ACTOR,
    PERSON,
    TRIGGER_UPLOAD,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
    ProcessingHistory,
)
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._jobs import enqueue_nodes
from lekto.core.services.objects import derivative_keys, original_key, remove_unnamed
from lekto.core.services.rules.running import space_choice
from lekto.core.services.tasks.settling import cancel_tasks


@dataclass(frozen=True)
class Originals:
    """The originals `storing_originals` puts into the store."""

    store: ObjectStore
    stored: list[Sha256] = field(default_factory=list)

    async def put(self, sha256: Sha256, path: Path, media_type: str) -> None:
        self.stored.append(sha256)
        await self.store.upload(original_key(sha256), path, content_type=media_type)


@asynccontextmanager
async def storing_originals(uow: UnitOfWorkFactory, store: ObjectStore) -> AsyncIterator[Originals]:
    """Where a file's bytes go to the store before a document names them: should the block break
    off, those it put go again, but one that a document names after all (a commit cancelled while
    the database answered it). Around the unit of work that stores the document: the removal
    takes the lock of the key, which an upload may hold there."""
    originals = Originals(store)
    try:
        yield originals
    except BaseException:
        await asyncio.shield(remove_unnamed(uow, store, originals.stored))
        raise


async def media_type_of(path: Path, accepted: tuple[str, ...] = media_types.SUPPORTED) -> str:
    """The media type of a received file by how it starts (`media_types.of_upload`, with its
    errors)."""

    def head() -> bytes:
        with path.open("rb") as file:
            return file.read(media_types.SNIFF_SIZE)

    return media_types.of_upload(await asyncio.to_thread(head), accepted)


SPLIT_FROM = "split_from"
"""Key of the document a part was split off, in the output of its receive node."""


async def store_received(
    uow: UnitOfWork,
    document: Document,
    version: DocumentVersion,
    result: NodeResult,
    *,
    pipeline_version: str,
    started: datetime,
    now: datetime,
    chooser: UserId | None = None,
    trigger: str = TRIGGER_UPLOAD,
    via: ViaToken | None = None,
) -> None:
    """Store `document`, which came in (`Document.receive` with the receive node's `result`,
    begun at `started`), with its first `version`: the receive in its log, where a person chose
    its space the choice of `chooser` (through `trigger`, the API token `via`), the jobs of its
    first run and its events."""
    await uow.documents.add(document)
    await uow.document_versions.add(version)
    await log_run(
        uow,
        document.id,
        Node.RECEIVE,
        1,
        result,
        version=pipeline_version,
        started=started,
        now=now,
    )
    if chooser is not None:
        await uow.processing_log.append(
            space_choice(
                document,
                node=Node.RECEIVE,
                actor=chooser,
                trigger=trigger,
                version=pipeline_version,
                now=now,
                via=via,
            )
        )
    await enqueue_nodes(uow, document, document.processing.due(), now)
    await uow.outbox.add(document.pull_events())


async def store_part(
    uow: UnitOfWork,
    source: Document,
    sha256: Sha256,
    size: int,
    *,
    number: int,
    detail: JsonObject,
    created_by: UserId | None,
    chooser: UserId | None,
    trigger: str,
    edited: bool,
    pipeline_version: str,
    now: datetime,
) -> Document:
    """A new document of pages split off `source`, its file a PDF (`sha256`, `size`) named after
    the source's as its part `number`: as the source came in (its uploader, space, channel,
    receipt, and the mail or folder it came from), its version 1 `split` with `detail`, by
    `created_by`.
    `chooser`: who chose its space, the source's (through `trigger`); none where rules may.
    `edited`: a person put its pages together, and its run ends in the inbox."""
    result = NodeResult(
        outcome=Outcome.OK,
        output={
            "sha256": sha256.hex,
            "size": size,
            "media_type": media_types.PDF,
            SPLIT_FROM: str(source.id),
        },
    )
    document = Document.receive(
        uploaded_by=source.uploaded_by,
        space_id=source.space_id,
        sha256=sha256,
        original_filename=f"{source.file_title} ({number}).pdf",
        media_type=media_types.PDF,
        result=result,
        now=now,
        channel=source.channel,
        received=source.created_at,
        space_chosen=chooser is not None,
        edited=edited,
    )
    version = DocumentVersion(
        document_id=document.id,
        number=1,
        sha256=sha256,
        original_filename=document.original_filename,
        media_type=media_types.PDF,
        kind=VersionKind.SPLIT,
        created_at=now,
        created_by=created_by,
        detail=detail,
    )
    await store_received(
        uow,
        document,
        version,
        result,
        pipeline_version=pipeline_version,
        started=now,
        now=now,
        chooser=chooser,
        trigger=trigger,
    )
    mail = await uow.mail_origins.find(source.id)
    if mail is not None:
        await uow.mail_origins.add(replace(mail, document_id=document.id))
    folder = await uow.folder_origins.find(source.id)
    if folder is not None:
        await uow.folder_origins.add(replace(folder, document_id=document.id))
    return document


async def store_new_version(
    uow: UnitOfWork,
    document: Document,
    sha256: Sha256,
    *,
    filename: str,
    media_type: str,
    kind: VersionKind,
    created_by: UserId,
    detail: JsonObject,
    pipeline_version: str,
    now: datetime,
) -> list[str]:
    """Make the file `sha256` the document's original as its next version, numbered after its
    last (`Document.new_version`), and start its run anew: the tasks of the runs before end. One
    held for the trash is taken in with it, by `created_by`.

    Returns the keys of the earlier version's derivatives. The caller deletes them
    (`delete_derivatives`) when nothing but the commit is left to fail."""
    versions = await uow.document_versions.of_document(document.id)
    pages = document.page_count
    held = document.held_for_trash
    document.new_version(sha256, filename, media_type, now)
    if held:
        await log_taken_in(uow, document, created_by, version=pipeline_version, now=now)
    await uow.document_versions.add(
        DocumentVersion(
            document_id=document.id,
            number=max((version.number for version in versions), default=0) + 1,
            sha256=sha256,
            original_filename=document.original_filename,
            media_type=media_type,
            kind=kind,
            created_at=now,
            created_by=created_by,
            detail=detail,
        )
    )
    await start_run(uow, document, now)
    return derivative_keys(document.id, pages)


async def log_taken_in(
    uow: UnitOfWork, document: Document, actor: UserId, *, version: str, now: datetime
) -> None:
    """Append that `actor` took in the document held for the trash (`Document.take_in`): its
    receive node is done in the current run, with what it had received."""
    held = ProcessingHistory(await uow.processing_log.list_for(document.id)).latest(Node.RECEIVE)
    await uow.processing_log.append(
        NodeRun.beside(
            document.id,
            document.processing.run,
            node=Node.RECEIVE,
            model_version=PERSON,
            input={ACTOR: str(actor)},
            output={} if held is None else held.result.output,
            version=version,
            now=now,
        )
    )


async def start_run(uow: UnitOfWork, document: Document, now: datetime) -> None:
    """Store the document with its new run: the tasks of the runs before end (a late answer is
    refused), the nodes due are queued."""
    await cancel_tasks(uow, document.id, now)
    await uow.documents.update(document)
    await enqueue_nodes(uow, document, document.processing.due(), now)
    await uow.outbox.add(document.pull_events())


async def log_run(
    uow: UnitOfWork,
    document: DocumentId,
    node: Node,
    run: int,
    result: NodeResult,
    *,
    version: str,
    started: datetime,
    now: datetime,
) -> None:
    """Append what `node` did from `started` to `now` to the document's processing log."""
    await uow.processing_log.append(
        NodeRun(
            document_id=document,
            node=node,
            run=run,
            result=result,
            pipeline_version=version,
            started_at=started,
            duration=now - started,
        )
    )


async def delete_derivatives(store: ObjectStore, keys: Sequence[str]) -> None:
    """Delete the derivatives `store_new_version` returned."""
    for key in keys:
        await store.delete(key)
