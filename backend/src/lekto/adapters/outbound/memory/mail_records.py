"""In-memory mail records and mail origins, on the tables of the in-memory unit of work."""

import copy
from collections import Counter
from collections.abc import Collection
from datetime import datetime

from lekto.adapters.outbound.memory.database import DOCUMENTS, MAILBOXES
from lekto.adapters.outbound.memory.rows import MemoryRows, _copy
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.ids import DocumentId, MailboxId, MailRecordId, MailRuleId
from lekto.core.domain.mail_intake import (
    SETTLED,
    TAKEN_OUTCOMES,
    MailOrigin,
    MailOutcome,
    MailRecord,
)
from lekto.core.domain.mail_traits import MailMarks
from lekto.core.domain.rule_conditions import MailOf
from lekto.core.ports.repository import PAGE_SIZE, MailOriginRepository, MailRecordRepository


class MemoryMailRecordRepository(MemoryRows[MailRecordId, MailRecord], MailRecordRepository):
    async def add(self, record: MailRecord) -> None:
        if self._uow._row(MAILBOXES, record.mailbox_id) is None:
            raise self._uow._violated("mail record: no such mailbox")  # as the foreign key
        await super().add(record)

    async def known_uids(self, mailbox: MailboxId, folder: str, uidvalidity: int) -> set[int]:
        return {
            row.uid
            for row in self._all()
            if (row.mailbox_id, row.folder, row.uidvalidity) == (mailbox, folder, uidvalidity)
        }

    async def has_message(self, message_id: str) -> bool:
        return any(
            row.message_id == message_id and row.outcome in TAKEN_OUTCOMES for row in self._all()
        )

    async def page(
        self,
        mailbox: MailboxId,
        *,
        outcomes: Collection[MailOutcome] | None = None,
        rule: MailRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[MailRecord]:
        rows = [
            row for row in self._chosen(mailbox, rule) if not outcomes or row.outcome in outcomes
        ]
        rows.sort(key=lambda row: (row.fetched_at, row.id), reverse=True)
        return [_copy(row) for row in rows[offset : offset + limit]]

    async def counts(
        self, mailbox: MailboxId, *, rule: MailRuleId | None = None
    ) -> dict[MailOutcome, int]:
        return dict(Counter(row.outcome for row in self._chosen(mailbox, rule)))

    def _chosen(self, mailbox: MailboxId, rule: MailRuleId | None) -> list[MailRecord]:
        return [
            row
            for row in self._all()
            if row.mailbox_id == mailbox and (rule is None or row.rule_id == rule)
        ]

    async def waiting(self, mailbox: MailboxId) -> list[MailRecord]:
        rows = [row for row in self._all() if row.mailbox_id == mailbox and row.waiting]
        rows.sort(key=lambda row: (row.fetched_at, row.id), reverse=True)
        return [_copy(row) for row in rows]

    async def steps_due(self, mailbox: MailboxId) -> list[MailRecord]:
        rows = [row for row in self._all() if row.mailbox_id == mailbox and row.steps_due]
        rows.sort(key=lambda row: (row.fetched_at, row.id))
        return [_copy(row) for row in rows]

    async def settle(self, record: MailRecord) -> None:
        self._uow._check_open()
        current = self._uow._row(self._table, record.id)
        if current is None:
            raise NotFoundError(self._table.name, record.id)
        changed = _copy(current)
        for name in SETTLED:
            setattr(changed, name, copy.deepcopy(getattr(record, name)))
        self._uow._write(self._table, record.id, changed)

    async def forget_beyond(self, mailbox: MailboxId, *, keep: int, now: datetime) -> int:
        rows = [row for row in self._all() if row.mailbox_id == mailbox]
        rows.sort(key=lambda row: (row.fetched_at, row.id), reverse=True)
        forgotten = 0
        for row in rows[keep:]:
            if row.forgotten_at is None:
                record = _copy(row)
                record.forget(now=now)
                self._uow._write(self._table, record.id, record)
                forgotten += 1
        return forgotten


class MemoryMailOriginRepository(MemoryRows[DocumentId, MailOrigin], MailOriginRepository):
    """An origin goes with its document, as the foreign key's cascade does."""

    async def add(self, origin: MailOrigin) -> None:
        if self._uow._row(DOCUMENTS, origin.document_id) is None:
            raise self._uow._violated("mail origin: no such document")  # as the foreign key
        await super().add(origin)

    async def find(self, document: DocumentId) -> MailOrigin | None:
        if self._uow._row(DOCUMENTS, document) is None:
            return None
        return await super().find(document)

    async def of_record(self, record: MailRecordId) -> list[MailOrigin]:
        rows = [
            row
            for row in self._all()
            if row.record_id == record and self._uow._row(DOCUMENTS, row.document_id) is not None
        ]
        rows.sort(key=lambda row: (row.letter, row.role != "cover", row.document_id))
        return [_copy(row) for row in rows]

    async def list_all(self) -> list[MailOrigin]:
        """Every origin of a document still there, in no order (the unit of work's filter)."""
        return [
            _copy(row)
            for row in self._all()
            if self._uow._row(DOCUMENTS, row.document_id) is not None
        ]

    async def texts(self, trait: str) -> dict[DocumentId, tuple[str, ...]]:
        return {
            origin.document_id: head.texts(trait)
            for origin in await self.list_all()
            if (head := MailOf.of(origin)) is not None
        }

    async def marks(self) -> dict[DocumentId, MailMarks]:
        return {
            origin.document_id: origin.marks
            for origin in await self.list_all()
            if origin.marks is not None
        }
