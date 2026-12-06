"""Cursors of pages of documents (`GET /documents`, `GET /inbox`, the preview of applying a
rule): the id of the document a page ends with, in base64url; the inbox listed by group adds
the group it ended in (`InboxGroup.rank`, one byte). Clients pass `next_cursor` back as
`cursor` and do not read it."""

from typing import Annotated
from uuid import UUID

from fastapi import Query

from lekto.core.domain.encoding import base64url, from_base64url
from lekto.core.domain.errors import InputError
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.inbox import InboxGroup
from lekto.core.domain.reasons import ReasonCode, because

MAX_CURSOR = 64
"""Characters of a `next_cursor` the API takes back."""

Cursor = Annotated[str | None, Query(max_length=MAX_CURSOR, description="`next_cursor`.")]
"""The `cursor` parameter of a page."""


def encode_cursor(id: DocumentId) -> str:
    return base64url(id.bytes)


def decode_cursor(cursor: str | None) -> DocumentId | None:
    """The document of `cursor`; None without one. InputError if it is not a cursor."""
    if not cursor:
        return None
    try:
        return DocumentId(UUID(bytes=from_base64url(cursor)))
    except ValueError:
        raise InputError("cursor", because(ReasonCode.CURSOR_INVALID)) from None


_GROUPS = tuple(InboxGroup)
_ID = 16  # bytes of a document id


def encode_inbox_cursor(id: DocumentId, group: InboxGroup | None) -> str:
    """The cursor of a page of the inbox ending at the document `id`, in `group` where the inbox
    is listed by group."""
    return base64url(id.bytes + (b"" if group is None else bytes([group.rank])))


def decode_inbox_cursor(cursor: str | None) -> tuple[DocumentId | None, InboxGroup | None]:
    """The document and the group of an inbox `cursor`; (None, None) without one.
    InputError if it is not a cursor."""
    if not cursor:
        return None, None
    try:
        data = from_base64url(cursor)
        if len(data) not in (_ID, _ID + 1):
            raise ValueError("length")
        group = _GROUPS[data[_ID]] if len(data) > _ID else None
        return DocumentId(UUID(bytes=data[:_ID])), group
    except ValueError, IndexError:
        raise InputError("cursor", because(ReasonCode.CURSOR_INVALID)) from None
