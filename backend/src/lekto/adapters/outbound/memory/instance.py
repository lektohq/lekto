"""The instance's id, the last look at the releases, the worker's configuration and the last run
of the dates, kept with the in-memory database."""

import uuid
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

from lekto.adapters.outbound.memory.database import Table
from lekto.core.domain.configuration import ConfigurationView
from lekto.core.domain.date_trigger import DateRun
from lekto.core.domain.releases import UpdateCheck
from lekto.core.ports.instance import InstanceRepository

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


@dataclass
class InstanceRow:
    """The one row of the instance, keyed by its id."""

    id: UUID
    update_check: UpdateCheck | None = None
    worker_configuration: ConfigurationView | None = None
    date_run: DateRun | None = None


INSTANCE: Table[InstanceRow] = Table("instance", lambda _: ["the instance"])


class MemoryInstanceRepository(InstanceRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def id(self) -> UUID:
        rows = self._uow._rows(INSTANCE)
        if rows:
            return rows[0].id
        row = InstanceRow(uuid.uuid4())
        self._uow._write(INSTANCE, row.id, row)
        return row.id

    async def update_check(self) -> UpdateCheck | None:
        rows = self._uow._rows(INSTANCE)
        return rows[0].update_check if rows else None

    async def record_update_check(self, check: UpdateCheck) -> None:
        id = await self.id()
        row = next(row for row in self._uow._rows(INSTANCE) if row.id == id)
        self._uow._write(INSTANCE, id, replace(row, update_check=check))

    async def worker_configuration(self) -> ConfigurationView | None:
        rows = self._uow._rows(INSTANCE)
        return rows[0].worker_configuration if rows else None

    async def record_worker_configuration(self, view: ConfigurationView) -> None:
        id = await self.id()
        row = next(row for row in self._uow._rows(INSTANCE) if row.id == id)
        self._uow._write(INSTANCE, id, replace(row, worker_configuration=view))

    async def date_run(self) -> DateRun | None:
        rows = self._uow._rows(INSTANCE)
        return rows[0].date_run if rows else None

    async def record_date_run(self, run: DateRun) -> None:
        id = await self.id()
        row = next(row for row in self._uow._rows(INSTANCE) if row.id == id)
        self._uow._write(INSTANCE, id, replace(row, date_run=run))
