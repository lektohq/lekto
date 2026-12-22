"""In-memory mailbox repository, on the tables of the in-memory unit of work."""

from lekto.adapters.outbound.memory.rows import MemoryRepository, _copy
from lekto.core.domain.ids import MailboxId
from lekto.core.domain.mail import Mailbox
from lekto.core.ports.repository import MailboxRepository


class MemoryMailboxRepository(MemoryRepository[MailboxId, Mailbox], MailboxRepository):
    async def list_all(self) -> list[Mailbox]:
        return [_copy(row) for row in self._all()]
