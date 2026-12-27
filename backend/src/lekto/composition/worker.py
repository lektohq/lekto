"""Start the worker service: build the container and services, run until SIGTERM or SIGINT.

Why it is built so: `.knowledge/architecture/lekto-reasons-composition.md`.
"""

import asyncio
import logging
import signal

from lekto.adapters.inbound.services import Services
from lekto.adapters.inbound.worker import RunsJobs, Worker
from lekto.composition.container import Container, opened
from lekto.composition.settings import Settings
from lekto.core.services.indexing import SUBSCRIBER
from lekto.core.services.push import SUBSCRIBER as PUSH_SUBSCRIBER
from lekto.core.services.retention import SUBSCRIBER as RETENTION_SUBSCRIBER
from lekto.core.services.template_fields import SUBSCRIBER as TEMPLATE_FIELDS_SUBSCRIBER
from lekto.core.services.webhooks import SUBSCRIBER as WEBHOOK_SUBSCRIBER

log = logging.getLogger(__name__)


async def run_worker(settings: Settings) -> None:
    """Run the worker until it receives SIGTERM or SIGINT; then finish running jobs (up to
    `LEKTO_WORKER_SHUTDOWN_TIMEOUT`) and close the database engine and the object store. First
    it keeps its configuration for the admins' page of the settings."""
    async with opened(settings) as (container, services):
        await record_configuration(services)
        worker = build_worker(container, settings, services)
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, worker.stop)
        try:
            await worker.run()
        finally:
            for signum in (signal.SIGTERM, signal.SIGINT):
                loop.remove_signal_handler(signum)


async def record_configuration(services: Services) -> None:
    """Keep the worker's configuration; a failure (the database not ready yet) is only a
    warning: the worker runs without it, and the page says so."""
    try:
        await services.configuration.record()
    except Exception:
        log.warning("the worker's configuration could not be kept", exc_info=True)


def build_worker(container: Container, settings: Settings, services: Services) -> Worker:
    """The worker over `services`, with the indexing, the webhooks, the push messages, the
    template fields and the retention dates subscribed to the events."""
    if services.indexing is not None:
        container.event_bus.subscribe(SUBSCRIBER, services.indexing.on_event)
    container.event_bus.subscribe(WEBHOOK_SUBSCRIBER, services.webhook_delivery.on_event)
    # Always, also without a VAPID key.
    container.event_bus.subscribe(PUSH_SUBSCRIBER, services.push.on_event)
    # Always: whether a field is computed is asked per event.
    container.event_bus.subscribe(TEMPLATE_FIELDS_SUBSCRIBER, services.template_fields.on_event)
    container.event_bus.subscribe(RETENTION_SUBSCRIBER, services.retention.on_event)
    return Worker(
        jobs=jobs_of(services),
        webhooks=services.webhook_delivery,
        event_bus=container.event_bus,
        unit_of_work=container.unit_of_work,
        clock=container.clock,
        wakeup=container.wakeup,
        concurrency=settings.worker_concurrency,
        poll_interval=settings.worker_poll_interval,
        dispatch_interval=settings.event_poll_interval,
        shutdown_timeout=settings.worker_shutdown_timeout,
        webhook_concurrency=settings.webhook_concurrency,
    )


def jobs_of(services: Services) -> tuple[RunsJobs, ...]:
    """The services that run jobs, in the order a free loop of the worker asks them: the
    cleanup first, a mailbox's fetch and a folder's run before the pipeline, the pipeline, the
    template fields and the retention dates, rule applications and changes of many documents
    before the index (the daily run of the dates with the rule applications), training late, the
    look for a newer Lekto last. The webhooks have loops of their own."""
    wanted: tuple[RunsJobs | None, ...] = (
        services.maintenance,
        services.tasks,
        services.mail_intake,
        services.folder_intake,
        services.push,
        services.pipeline,
        services.filling,
        services.template_fields,
        services.retention,
        services.dates,
        services.rule_applications,
        services.bulk,
        services.indexing,
        services.master_data,
        services.proposals,
        services.logos,
        services.classifier,
        services.updates,
    )
    return tuple(service for service in wanted if service is not None)
