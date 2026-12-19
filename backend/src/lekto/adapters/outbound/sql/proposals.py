"""The names proposed for master data, with the documents they were proposed for."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import SqlRepository, Values
from lekto.core.domain.ids import DocumentId, ProposalId, UserId
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus, ProposedAt
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import ProposalRepository


class SqlProposalRepository(SqlRepository[ProposalId, Proposal], ProposalRepository):
    kind = "proposal"
    table = t.proposals

    async def find_by_name(self, kind: ProposalKind, name: str) -> Proposal | None:
        found = await self._load(
            (t.proposals.c.kind == kind.value) & (t.proposals.c.name_key == name_key(name))
        )
        return found[0] if found else None

    async def list_for_document(self, document: DocumentId) -> list[Proposal]:
        links = t.proposal_documents
        held = select(links.c.proposal_id).where(links.c.document_id == document)
        return await self._load(t.proposals.c.id.in_(held))

    async def list_by_status(self, status: ProposalStatus) -> list[Proposal]:
        return await self._load(t.proposals.c.status == status.value)

    def _values(self, entity: Proposal) -> Values:
        return {
            "id": entity.id,
            "kind": entity.kind.value,
            "name": entity.name,
            "name_key": entity.key,
            "status": entity.status.value,
            "created_at": entity.created_at,
            "decided_at": entity.decided_at,
            "decided_by": entity.decided_by,
            "note": entity.note,
            "made_id": entity.made_id,
            "version": entity.version,
        }

    async def _entities(self, rows: Sequence[Row[Any]]) -> list[Proposal]:
        links = await self._children(t.proposal_documents, "proposal_id", [row.id for row in rows])
        return [
            Proposal(
                id=ProposalId(row.id),
                kind=ProposalKind(row.kind),
                name=row.name,
                status=ProposalStatus(row.status),
                documents=tuple(
                    ProposedAt(
                        document_id=DocumentId(link.document_id),
                        user_id=UserId(link.user_id),
                        at=link.at,
                    )
                    for link in sorted(links[row.id], key=lambda link: (link.at, link.document_id))
                ),
                created_at=row.created_at,
                decided_at=row.decided_at,
                decided_by=None if row.decided_by is None else UserId(row.decided_by),
                note=row.note,
                made_id=row.made_id,
                version=row.version,
            )
            for row in rows
        ]

    async def _write_children(self, entity: Proposal) -> None:
        await self._insert_many(
            t.proposal_documents,
            [
                {
                    "proposal_id": entity.id,
                    "document_id": item.document_id,
                    "user_id": item.user_id,
                    "at": item.at,
                }
                for item in entity.documents
            ],
        )

    async def _delete_children(self, ids: list[UUID]) -> None:
        await self._tx.write(
            delete(t.proposal_documents).where(t.proposal_documents.c.proposal_id.in_(ids))
        )
