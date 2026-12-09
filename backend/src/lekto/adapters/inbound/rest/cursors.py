"""Cursors of pages of documents (`GET /documents`, `GET /inbox`, the preview of applying a
rule): the id of the document a page ends with, in base64url; the inbox listed by group adds
the group it ended in (`InboxGroup.rank`, one byte), the trash when it was put there
(microseconds since 1970, eight bytes). Clients pass `next_cursor` back as `cursor` and do not
read it."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Query

from lekto.core.domain.encoding import base64url, from_base64url
from lekto.core.domain.errors import InputError
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.inbox import InboxGroup
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.repository import TrashPosition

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


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND = timedelta(microseconds=1)
_TIME = 8  # bytes of when a document was put in the trash


def encode_trash_cursor(position: TrashPosition) -> str:
    """The cursor of a page of the trash ending at `position`."""
    micros = (position.at - _EPOCH) // _MICROSECOND
    return base64url(position.id.bytes + micros.to_bytes(_TIME, "big", signed=True))


def decode_trash_cursor(cursor: str | None) -> TrashPosition | None:
    """Where the page of a trash `cursor` ended; None without one. InputError if it is not a
    cursor."""
    if not cursor:
        return None
    try:
        data = from_base64url(cursor)
        if len(data) != _ID + _TIME:
            raise ValueError("length")
        micros = int.from_bytes(data[_ID:], "big", signed=True)
        return TrashPosition(
            at=_EPOCH + micros * _MICROSECOND, id=DocumentId(UUID(bytes=data[:_ID]))
        )
    except ValueError, OverflowError:
        raise InputError("cursor", because(ReasonCode.CURSOR_INVALID)) from None
