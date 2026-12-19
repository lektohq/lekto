"""The configuration of the API and the worker, for who manages the system (`manage:system`)
(`.knowledge/decisions/2026-12-07-settings-page.md`).

The composition hands in the service's own view of its settings. The worker keeps it in the
database when it starts (`record`); the API puts its own beside the kept one (`overview`).
Infrastructure is not changed here: the settings come from the environment and the
configuration file only.
"""

from dataclasses import replace

from lekto.core.domain.configuration import ConfigurationOverview, ConfigurationView, side_by_side
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._access import require_right
from lekto.core.services.rules.dates import DATES_JOB


class ConfigurationService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, own: ConfigurationView) -> None:
        self._uow = uow
        self._clock = clock
        self._own = own

    async def record(self) -> None:
        """Keep this service's view as the worker's, with the time."""
        async with self._uow() as uow:
            view = replace(self._own, recorded_at=self._clock.now())
            await uow.instance.record_worker_configuration(view)
            await uow.commit()

    async def overview(self, actor: Actor) -> ConfigurationOverview:
        """This service's settings (the API's) beside the worker's, with the last and the next
        run of the rules by date. `manage:system`."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_SYSTEM)
            worker = await uow.instance.worker_configuration()
            last = await uow.instance.date_run()
            next_run = await uow.jobs.next_due(kinds=[DATES_JOB])
        return replace(side_by_side(self._own, worker), dates_last=last, dates_next=next_run)
