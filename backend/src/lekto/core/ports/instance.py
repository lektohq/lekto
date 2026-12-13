"""The instance itself: its stable id (`.knowledge/closed/instance-id-fas.md`)."""

from typing import Protocol
from uuid import UUID

from lekto.core.domain.configuration import ConfigurationView
from lekto.core.domain.date_trigger import DateRun
from lekto.core.domain.releases import UpdateCheck


class InstanceRepository(Protocol):
    async def id(self) -> UUID:
        """The instance's id: random, made once (revision 0083), kept in the database. Made here
        in this unit if it is missing; units that make it at the same time get the same one."""
        ...

    async def update_check(self) -> UpdateCheck | None:
        """The last look at the releases; None if there was none yet."""
        ...

    async def record_update_check(self, check: UpdateCheck) -> None:
        """Keep `check` as the last look at the releases."""
        ...

    async def worker_configuration(self) -> ConfigurationView | None:
        """The configuration the worker kept when it last started; None if none did yet, or if
        it is of a shape this version does not read (kept by another version)."""
        ...

    async def record_worker_configuration(self, view: ConfigurationView) -> None:
        """Keep `view` as the worker's configuration, in place of the one before."""
        ...

    async def date_run(self) -> DateRun | None:
        """The last run of the dates (rules with the trigger `date`); None before the first."""
        ...

    async def record_date_run(self, run: DateRun) -> None:
        """Keep `run` as the last run of the dates."""
        ...
