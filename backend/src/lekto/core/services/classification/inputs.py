"""What the processing log says went to a model, whichever way it went: the text, and the ids of
the fields and spaces by the keys the model answers with."""

from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from lekto.core.domain.documents import Document
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import TRUNCATED
from lekto.core.services.objects import text_key

FIELDS = "fields"
SPACES = "spaces"


class _WithId(Protocol):
    @property
    def id(self) -> UUID: ...


def text_input(document: Document, text: str, *, sent: int, truncated: bool) -> JsonObject:
    """`sent`: the characters of `text` that went; `truncated`: whether that left some out."""
    return {
        "text": text_key(document.id),
        "characters": len(text),
        "sent": sent,
        TRUNCATED: truncated,
    }


def ids_by_key(items: Mapping[str, _WithId]) -> JsonObject:
    return {key: str(item.id) for key, item in items.items()}
