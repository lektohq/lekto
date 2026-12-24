"""Object keys of originals and derivatives in the object store.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-documents.md`.
"""

import asyncio
import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from lekto.core.domain.codes import Code, codes_from_json
from lekto.core.domain.documents import Sha256
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.ids import ContactId, DocumentId
from lekto.core.domain.jobs import JobKind
from lekto.core.domain.json_value import JsonObject, as_int
from lekto.core.domain.labels import LaidWord, layout_words
from lekto.core.domain.pipeline import Node
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._jobs import document_payload, payload_document

log = logging.getLogger(__name__)

EXCHANGE_NODES = (Node.OCR, Node.SIGNAL_LLM, Node.FIELDS)
"""The nodes that ask a language model and keep what they sent (`exchanges_key`): OCR when the
vision language model reads the pages."""


def original_key(sha256: Sha256) -> str:
    """An original; identical content is stored once, for all owners."""
    return f"originals/{sha256.hex}"


REMOVE_FILES_JOB = JobKind.DOCUMENTS_REMOVE_FILES
"""Payload: `RemoveFiles`."""


@dataclass(frozen=True)
class RemoveFiles:
    """The payload of a `REMOVE_FILES_JOB`: the files of a deleted document."""

    document_id: DocumentId
    sha256: Sha256
    page_count: int | None
    # The originals of its earlier versions (`domain.versions`); jobs queued before them have
    # none.
    earlier: tuple[Sha256, ...] = ()

    def to_json(self) -> JsonObject:
        return document_payload(self.document_id) | {
            "sha256": self.sha256.hex,
            "page_count": self.page_count,
            "earlier": [sha256.hex for sha256 in self.earlier],
        }

    @classmethod
    def from_json(cls, payload: JsonObject) -> RemoveFiles:
        """KeyError, ValueError or ValidationError for a payload that is none."""
        pages = payload.get("page_count")
        if pages is not None and as_int(pages) is None:
            raise ValueError(f"page_count {pages!r}")
        earlier = payload.get("earlier", [])
        if not isinstance(earlier, list):
            raise ValueError(f"earlier {earlier!r}")
        return cls(
            payload_document(payload),
            Sha256(str(payload["sha256"])),
            as_int(pages),
            tuple(Sha256(str(item)) for item in earlier),
        )

    @property
    def originals(self) -> tuple[Sha256, ...]:
        """The originals of all its versions, the current one first."""
        return (self.sha256, *self.earlier)


async def remove_unnamed(
    uow: UnitOfWorkFactory, store: ObjectStore, originals: Iterable[Sha256]
) -> list[Sha256]:
    """Remove each of `originals` that no document and no version names, also of a document in
    the trash, under the lock of its key, which an upload of the same file takes too; the ones
    kept."""
    kept: list[Sha256] = []
    for sha256 in originals:
        key = original_key(sha256)
        async with uow() as work:
            await work.lock(key)
            versions = work.document_versions
            if (
                await work.documents.exists(sha256=sha256)
                or await versions.find_by_sha256(sha256) is not None
                or await versions.find_in_trash_by_sha256(sha256) is not None
            ):
                kept.append(sha256)
            else:
                await store.delete(key)
            await work.commit()
    return kept


def archive_key(document: DocumentId) -> str:
    """The archive PDF (PDF/A with text layer)."""
    return f"documents/{document}/archive.pdf"


def preview_key(document: DocumentId) -> str:
    """The preview image of the first page."""
    return f"documents/{document}/preview.webp"


def page_key(document: DocumentId, number: int) -> str:
    """The image of page `number` (from 1)."""
    return f"documents/{document}/pages/{number}.webp"


def text_key(document: DocumentId) -> str:
    """The text read from the archive: plain text as it is set, pages apart by form feeds."""
    return f"documents/{document}/content.txt"


def structure_key(document: DocumentId) -> str:
    """The structure of the text: its pages, lines and words with their boxes (JSON)."""
    return f"documents/{document}/content.json"


def codes_key(document: DocumentId) -> str:
    """The codes read from the archive's pages (`domain.codes`); gone with a new archive."""
    return f"documents/{document}/codes.json"


def reading_key(document: DocumentId) -> str:
    """The words Tesseract read on the archive's pages (`domain.reading`); replaced, or gone,
    with a new archive."""
    return f"documents/{document}/reading.json"


async def load_text(store: ObjectStore, document: DocumentId) -> str:
    """The document's text. NotFoundError if it has none (it is not parsed yet). A byte that is
    no UTF-8 reads as a replacement character: every reader of the text takes it so, none fails
    on it."""
    data = await store.get(text_key(document))
    return data.decode("utf-8", errors="replace")


async def load_layout(
    store: ObjectStore, document: DocumentId
) -> Mapping[int, tuple[LaidWord, ...]]:
    """The words of the document's parsed text by page; none without it, for one of another
    kind (`layout_words`), or where it cannot be read (a store that fails too)."""
    key = structure_key(document)
    try:
        data = await store.get(key)
        pages = await asyncio.to_thread(lambda: layout_words(json.loads(data)))
    except NotFoundError:
        return {}
    except Exception as error:
        log.warning(
            "the structure of the text cannot be read: %s",
            error,
            exc_info=not isinstance(error, ValueError),
            extra={"key": key},
        )
        return {}
    return pages or {}


def exchanges_key(document: DocumentId, node: Node) -> str:
    """What `node` sent to the language model and got back, every run (`domain.exchanges`)."""
    return f"documents/{document}/exchanges/{node.value}.json"


def logo_key(contact: ContactId) -> str:
    """The logo of a contact (WebP, `ports.images.LOGO_SIZE`), uploaded or fetched."""
    return f"contacts/{contact}/logo.webp"


def classifier_key(number: int) -> str:
    """The `number`-th trained classifier (outside `documents/`: not one document's)."""
    return f"classifier/model-{number}.npz"


def derivative_keys(document: DocumentId, page_count: int | None = None) -> list[str]:
    """Everything the pipeline stores for one document with `page_count` page images."""
    return [
        archive_key(document),
        preview_key(document),
        text_key(document),
        structure_key(document),
        codes_key(document),
        reading_key(document),
        *(exchanges_key(document, node) for node in EXCHANGE_NODES),
        *(page_key(document, number) for number in range(1, (page_count or 0) + 1)),
    ]


async def load_codes(store: ObjectStore, document: DocumentId) -> tuple[Code, ...] | None:
    """The codes read from the archive's pages (`codes_key`), None while they are not (or of an
    earlier version) or cannot be read."""
    try:
        return codes_from_json(json.loads(await store.get(codes_key(document))))
    except NotFoundError:
        return None
    except ValueError, ValidationError:
        log.warning("an unreadable file of codes", extra={"document_id": str(document)})
        return None
