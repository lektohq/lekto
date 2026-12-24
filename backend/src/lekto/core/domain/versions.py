"""Versions of a document's original (`.knowledge/architecture/versions-and-pdf-edit.md`,
`.knowledge/decisions/2026-11-10-versions.md`,
`.knowledge/decisions/2026-11-10-separator-and-merge.md`): a document has versions 1, 2, …, each an
original that never changes. A new version comes in when a person replaces the file or edits the
pages, or when the stack it came in as is split at its separator sheets; none is overwritten. The
document carries its current one's hash, name and media type; the derivatives (archive PDF, text,
pages) are the current version's."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from lekto.core.domain.documents import Sha256
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.validation import require_name, require_utc

MADE_OF = "pages"
"""Key of the pages a version was made of, in its detail: each `domain.editing.PagePick`."""
ADDED = "added"
"""Key of the names of the files added in an edit there."""
MADE_FROM = "from"
"""Key of the version of the same document it was made from there."""
SOURCES = "documents"
"""Key of the documents merged into it there, each an `origin`."""
SPLIT_OFF = "split_off"
"""Key of the documents made of the other parts there."""
MOVED = "moved"
"""Key of where a version of a merged document came from there, an `origin`."""
SHEETS = "sheets"
"""Key of the pages of the stack that were separator sheets there."""
STACK_PAGES = "stack_pages"
"""Key of how many pages the stack had there."""
ORIGIN_ID, ORIGIN_TITLE, ORIGIN_VERSION = "document", "title", "version"
"""Keys of an `origin`; the detail of a version split off holds one itself."""


def origin(id: DocumentId, title: str, version: int) -> JsonObject:
    """A document something of a version came from: its id, its title then and which of its
    versions."""
    return {ORIGIN_ID: str(id), ORIGIN_TITLE: title, ORIGIN_VERSION: version}


def origin_id(detail: JsonValue) -> DocumentId | None:
    """The document an `origin` names; None if `detail` holds none."""
    named = detail.get(ORIGIN_ID) if isinstance(detail, dict) else None
    return DocumentId(UUID(named)) if isinstance(named, str) else None


class VersionKind(StrEnum):
    RECEIVED = "received"  # how the document came in
    REPLACED = "replaced"  # a person put another file in its place
    EDITED = "edited"  # a person edited its pages
    SPLIT = "split"  # its first: pages split off another document (`domain.editing`, a stack)
    SEPARATED = "separated"  # the first part of the stack it came in as (`domain.separating`)
    MERGED = "merged"  # pages of other documents merged into it (`domain.editing`)


@dataclass(frozen=True, kw_only=True)
class DocumentVersion:
    """Version `number` (from 1) of the original of `document_id`. `created_by`: who made it
    (the uploader for the first; None where nobody is known). `detail`: what it was made from
    (an edit: the version and its pages, `domain.editing`)."""

    document_id: DocumentId
    number: int
    sha256: Sha256
    original_filename: str
    media_type: str
    kind: VersionKind
    created_at: datetime
    created_by: UserId | None = None
    detail: JsonObject = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ValidationError("a version is numbered from 1")
        require_name(self.original_filename, "original filename", max_length=None)
        require_name(self.media_type, "media type", max_length=None)
        require_utc(self.created_at)
