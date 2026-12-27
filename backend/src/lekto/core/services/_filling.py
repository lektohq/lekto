"""Queueing the reading of the fields that came with another type of a done document
(`services.filling` reads them); shared by whoever changes the type."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Self

from lekto.core.domain.documents import Document, DocumentChanges, Unset
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import DocumentId, FieldId
from lekto.core.domain.jobs import JobKind
from lekto.core.domain.json_value import JsonObject, as_uuid
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._jobs import document_payload, payload_document

FILL_JOB = JobKind.FIELDS_FILL
"""Read the fields that came with another type of a done document; payload: `FillJob`."""


@dataclass(frozen=True)
class FillJob:
    """The payload of a `FILL_JOB`: the document, the fields to read, and when its type was
    changed (what a person decided since is theirs)."""

    document_id: DocumentId
    fields: tuple[FieldId, ...]
    since: datetime

    def to_json(self) -> JsonObject:
        return document_payload(self.document_id) | {
            "fields": [str(id) for id in self.fields],
            "since": self.since.isoformat(),
        }

    @classmethod
    def from_json(cls, payload: JsonObject) -> Self:
        """KeyError, TypeError or ValueError for a payload that is none."""
        fields = payload["fields"]
        if not isinstance(fields, list):
            raise TypeError(f"fields {fields!r}")
        ids = [as_uuid(item) for item in fields]
        if None in ids:
            raise ValueError(f"fields {fields!r}")
        return cls(
            document_id=payload_document(payload),
            fields=tuple(FieldId(id) for id in ids if id is not None),
            since=datetime.fromisoformat(str(payload["since"])),
        )


async def queue_filling(
    uow: UnitOfWork,
    before: Document,
    after: Document,
    changes: DocumentChanges,
    definitions: Mapping[FieldId, FieldDefinition],
    now: datetime,
) -> None:
    """`changes` turned `before` into `after`: if they gave a done document another type, a
    `FILL_JOB` for the fields that came with it and are empty, but not for one `changes` leave
    empty."""
    if isinstance(changes.document_type_id, Unset) or not after.done:
        return
    old, new = before.document_type_id, after.document_type_id
    if new is None or new == old or not after.processing.has_text:
        return
    fields = tuple(
        id
        for id, item in definitions.items()
        if item.is_read
        and item.applies_to(new)
        and not item.applies_to(old)
        and id not in after.fields
        and id not in changes.fields
    )
    if fields:
        await uow.jobs.enqueue(FILL_JOB, FillJob(after.id, fields, now).to_json(), run_at=now)
