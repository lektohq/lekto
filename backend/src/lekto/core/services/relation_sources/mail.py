"""The source "mail": the documents of the same mail: a letter's text and its attachments, an
outer letter and the others, and the attachments Lekto had already that a letter refers to.
One of a mail holds once made."""

from typing import ClassVar

from lekto.core.domain.ids import DocumentId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail_intake import OriginRole
from lekto.core.domain.relations import EvidenceKind, RelationState
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.relation_sources.base import Found, Seen


class Mail:
    evidence: ClassVar[EvidenceKind] = EvidenceKind.MAIL
    takes_over: ClassVar[bool] = False

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]:
        document = seen.document
        origin = await uow.mail_origins.find(document.id)
        if origin is None:
            return []
        evidence: JsonObject = {
            "kind": self.evidence.value,
            "message_id": origin.message_id,
            "subject": origin.subject,
        }
        others: list[DocumentId] = []
        cover = origin.role is OriginRole.COVER
        for item in await uow.mail_origins.of_record(origin.record_id):
            if item.document_id == document.id:
                continue
            same = item.letter == origin.letter and (cover or item.role is OriginRole.COVER)
            outer = cover and item.role is OriginRole.COVER and (origin.outer or item.outer)
            if same or outer:
                others.append(item.document_id)
        if cover:
            others.extend(origin.related)
        found = []
        for id in others:
            other = await uow.documents.find(id)
            if other is not None:
                found.append(Found(other, RelationState.SET, evidence))
        return found
