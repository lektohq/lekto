"""In-memory repository of the proposals."""

from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.rows import MemoryRepository, _copy
from lekto.core.domain.ids import (
    DocumentId,
    ProposalId,
)
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus, proposal_key
from lekto.core.ports.repository import (
    ProposalRepository,
)

if TYPE_CHECKING:
    pass


class MemoryProposalRepository(MemoryRepository[ProposalId, Proposal], ProposalRepository):
    async def find_by_name(self, kind: ProposalKind, name: str) -> Proposal | None:
        key = proposal_key(name)
        return next(
            (_copy(row) for row in self._all() if row.kind is kind and row.key == key), None
        )

    async def list_for_document(self, document: DocumentId) -> list[Proposal]:
        return [_copy(row) for row in self._all() if row.at(document) is not None]

    async def list_by_status(self, status: ProposalStatus) -> list[Proposal]:
        return [_copy(row) for row in self._all() if row.status is status]
