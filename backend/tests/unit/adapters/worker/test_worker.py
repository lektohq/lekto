"""The worker service on in-memory adapters: runs jobs, delivers events, stops cleanly.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import fields, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from lekto.adapters.inbound.services import Services
from lekto.adapters.inbound.worker import RunsJobs, Worker
from lekto.adapters.outbound.memory import MemoryEventBus, MemorySearchIndex
from lekto.adapters.outbound.memory.clock import ManualClock
from lekto.adapters.outbound.memory.job_queue import MemoryJobQueue
from lekto.composition.container import Container, build_memory_container
from lekto.composition.container import build_services as build_all_services
from lekto.composition.worker import build_worker, jobs_of
from lekto.core.domain.date_trigger import DateRun
from lekto.core.domain.documents import Document
from lekto.core.domain.events import DocumentReceived, DomainEvent, LaneChanged
from lekto.core.domain.ids import JobId
from lekto.core.domain.jobs import Job, JobState, JobStatus
from lekto.core.domain.pipeline import Lane, Node, NodeResult
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.services._jobs import NODE_JOB
from lekto.core.services.indexing import SUBSCRIBER
from lekto.core.services.maintenance import CLEANUP_JOB
from lekto.core.services.objects import REMOVE_FILES_JOB
from lekto.core.services.push import SUBSCRIBER as PUSH_SUBSCRIBER
from lekto.core.services.retention import SUBSCRIBER as RETENTION_SUBSCRIBER
from lekto.core.services.rules.dates import DATES_JOB
from lekto.core.services.template_fields import SUBSCRIBER as TEMPLATE_FIELDS_SUBSCRIBER
from lekto.core.services.webhooks import SUBSCRIBER as WEBHOOK_SUBSCRIBER
from tests import builders
from tests.api import until
from tests.builders import DEFAULT_SETTINGS, SAMPLES, incoming

FAST = timedelta(milliseconds=10)


def worker(
    container: Container,
    services: Services,
    *,
    shutdown_timeout: timedelta = timedelta(seconds=5),
    concurrency: int = 2,
    poll_interval: timedelta = FAST,
    also: Sequence[RunsJobs | None] = (),
) -> Worker:
    """A worker that polls often, on the cleanup, the pipeline and the services in `also`, in the
    order of the composition."""
    running = (services.maintenance, services.pipeline, *also)
    return Worker(
        jobs=[service for service in jobs_of(services) if any(service is one for one in running)],
        webhooks=None,
        event_bus=container.event_bus,
        unit_of_work=container.unit_of_work,
        clock=container.clock,
        wakeup=container.wakeup,
        concurrency=concurrency,
        poll_interval=poll_interval,
        dispatch_interval=FAST,
        shutdown_timeout=shutdown_timeout,
        webhook_concurrency=DEFAULT_SETTINGS.webhook_concurrency,
    )


@asynccontextmanager
async def running(service: Worker) -> AsyncIterator[asyncio.Task[None]]:
    task = asyncio.create_task(service.run())
    try:
        yield task
    finally:
        service.stop()
        await asyncio.wait_for(task, timeout=10)


async def owner(container: Container) -> User:
    return await builders.seed_user(container.unit_of_work)


async def lane(services: Services, user: User, document: Document) -> Lane | None:
    return (await services.documents.get(Actor(user.id), document.id)).lane


class Held:
    """A node at work until a test lets it `finish`."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.finish = asyncio.Event()

    async def run(self, document: Document) -> NodeResult:
        self.started.set()
        await self.finish.wait()
        return builders.OK


async def turns() -> None:
    """Let everything go on that does not wait for time to pass, however slow the machine is."""
    for _ in range(500):
        await asyncio.sleep(0)


async def at_rest(container: Container) -> None:
    """Wait until the cleanup the worker queues at its start is done and its loops wait."""

    async def cleaned() -> bool:
        async with container.unit_of_work() as uow:
            now = container.clock.now()
            return bool(
                await uow.jobs.find(now=now, states=(JobState.DONE,), kind=CLEANUP_JOB, limit=1)
            )

    await until(cleaned, every=0.001, what="the cleanup of the start")
    await turns()


def build_services(container: Container) -> Services:
    services = build_all_services(container)
    builders.skip_classification(services.pipeline)
    return services


def scheduling(name: str, schedule: Callable[[], Awaitable[None]], seen: list[str]) -> Any:
    """`schedule` of the service `name`, noting that it was called."""

    async def schedule_noted() -> None:
        seen.append(name)
        await schedule()

    return schedule_noted


def with_ocr(services: Services, executor: Held) -> Services:
    pipeline = services.pipeline
    pipeline.replace_executor(Node.OCR, executor)
    return replace(services, pipeline=pipeline)


async def test_documents_are_processed_and_events_delivered() -> None:
    container = build_memory_container()
    services = build_services(container)
    received: list[DomainEvent] = []

    async def record(event: DomainEvent) -> None:
        received.append(event)

    container.event_bus.subscribe("test", record)
    user = await owner(container)
    async with running(worker(container, services)):
        document = await services.pipeline.receive(
            Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
        )
        await until(lambda: received and received[-1].type == LaneChanged.type)
    assert await lane(services, user, document) is Lane.GREEN
    assert received[0].type == DocumentReceived.type


async def test_documents_reach_the_search_index() -> None:
    container = build_memory_container()
    services = build_services(container)
    index = container.search_index
    assert isinstance(index, MemorySearchIndex) and services.indexing is not None
    container.event_bus.subscribe(SUBSCRIBER, services.indexing.on_event)
    user = await owner(container)
    async with running(worker(container, services, also=[services.indexing])):
        document = await services.pipeline.receive(
            Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="invoice.pdf"
        )
        await until(lambda: index.documents.get(document.id) is not None)
        await until(lambda: index.documents[document.id].lane_value == "green")
    assert index.documents[document.id].filename == "invoice.pdf"
    async with container.unit_of_work() as uow:  # the reconciliation is scheduled as well
        job = await uow.jobs.claim(now=container.clock.now() + timedelta(days=1), lease=FAST)
    assert job is not None


def counted(calls: list[str], name: str, count: int) -> Callable[[], Awaitable[bool]]:
    """A `run_next_job` that runs `count` jobs, each noted in `calls` by `name`."""

    async def run_next_job() -> bool:
        nonlocal count
        if not count:
            return False
        count -= 1
        calls.append(name)
        return True

    return run_next_job


async def test_the_pipeline_goes_before_the_index(monkeypatch: pytest.MonkeyPatch) -> None:
    container = build_memory_container()
    services = build_services(container)
    assert services.indexing is not None
    calls: list[str] = []
    monkeypatch.setattr(services.pipeline, "run_next_job", counted(calls, "pipeline", 3))
    monkeypatch.setattr(services.indexing, "run_next_job", counted(calls, "index", 3))
    async with running(worker(container, services, also=[services.indexing])):
        await until(lambda: len(calls) == 6)
    assert calls == ["pipeline"] * 3 + ["index"] * 3


async def test_rule_applications_and_bulk_changes_go_before_the_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Someone follows their progress; the index jobs they cause wait until they are done.
    container = build_memory_container()
    services = build_services(container)
    assert services.indexing is not None
    calls: list[str] = []
    monkeypatch.setattr(services.indexing, "run_next_job", counted(calls, "index", 3))
    monkeypatch.setattr(services.rule_applications, "run_next_job", counted(calls, "rules", 3))
    monkeypatch.setattr(services.bulk, "run_next_job", counted(calls, "bulk", 3))
    service = worker(
        container,
        services,
        also=[services.indexing, services.rule_applications, services.bulk],
    )
    async with running(service):
        await until(lambda: len(calls) == 9)
    assert calls == ["rules"] * 3 + ["bulk"] * 3 + ["index"] * 3


async def test_a_moved_tag_is_normalised_at_its_documents() -> None:
    container = build_memory_container()
    services = build_services(container)
    user = await owner(container)
    admin = await builders.seed_user(container.unit_of_work, role=Role.ADMIN)
    master = services.master_data
    insurance = await master.create_tag(Actor(admin.id), "Insurance")
    health = await master.create_tag(Actor(admin.id), "Health")
    async with container.unit_of_work() as uow:
        space = await uow.spaces.get_personal(user.id)
        document = builders.run_pipeline(builders.document(user, space))
        document.tag_ids = {insurance.id, health.id}
        await uow.documents.add(document)
        await uow.commit()
    async with running(worker(container, services, also=[master])):
        await master.change_tag(Actor(admin.id), health.id, parent_id=insurance.id)

        async def moved() -> bool:
            return (await services.documents.get(Actor(user.id), document.id)).tag_ids == {
                health.id
            }

        await until(moved, every=0.01, what="the tag of the document moved")


async def test_the_cleanup_is_scheduled_at_start() -> None:
    container = build_memory_container()
    services = build_services(container)

    async def next_job() -> Job | None:
        """The job due first, claimed without a commit: it stays queued."""
        async with container.unit_of_work() as uow:
            return await uow.jobs.claim(now=container.clock.now() + timedelta(days=1), lease=FAST)

    async with running(worker(container, services)):
        await until(next_job, what="a job is queued")
    job = await next_job()
    assert job is not None and job.kind == CLEANUP_JOB


async def test_the_worker_the_composition_builds_runs_the_dates_every_day() -> None:
    """Queued at the start for the next 07:00 in the zone of `TZ`, run when it is due, and
    queued again for the next morning."""
    settings = builders.service_settings(
        worker_poll_interval=FAST, event_poll_interval=FAST, zone=builders.ZONE
    )
    clock = ManualClock(datetime(2026, 12, 14, 12, 0, tzinfo=UTC))
    container = build_memory_container(clock)
    services = build_all_services(container, settings)
    service = build_worker(container, settings, services)
    morning = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)  # 07:00 in Berlin

    async def queued() -> list[Job]:
        return await builders.queued_jobs(container.unit_of_work, DATES_JOB, now=clock.now())

    async def last_run() -> DateRun | None:
        async with container.unit_of_work() as uow:
            return await uow.instance.date_run()

    async with running(service):
        await until(queued, what="the run of the dates is queued")
        [job] = await queued()
        assert job.run_at == morning
        assert await last_run() is None
        async with container.unit_of_work() as uow:  # the morning comes
            await uow.jobs.hasten(DATES_JOB, run_at=clock.now())
            await uow.commit()
        await until(last_run, what="the run of the dates ran")
    assert await last_run() == DateRun(date(2026, 12, 14), clock.now())
    [next_job] = await queued()
    assert next_job.run_at == morning


async def test_the_worker_the_composition_builds_runs_every_kind_of_job_its_services_have(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each kind of job a service lists under the full configuration is run by a loop of the
    worker, and each service that queues a first job does at the start."""
    container = builders.released_container(monkeypatch)
    settings = builders.settings_of()
    services = build_all_services(container, settings)
    held = {
        field.name: getattr(services, field.name)
        for field in fields(services)
        if getattr(services, field.name) is not None
    }
    running_jobs = {name: held[name] for name in held if hasattr(held[name], "job_kinds")}
    queuing = {name: held[name] for name in held if hasattr(held[name], "schedule")}
    scheduled: list[str] = []
    for name, owner in queuing.items():
        monkeypatch.setattr(owner, "schedule", scheduling(name, owner.schedule, scheduled))
    service = build_worker(container, settings, services)

    async with running(service):
        pass

    runs = set(service.job_kinds)
    assert len(running_jobs) >= 10
    for name, owner in running_jobs.items():
        assert owner.job_kinds, name
        assert set(owner.job_kinds) <= runs, name
    assert sorted(scheduled) == sorted(queuing)


def test_the_worker_the_composition_builds_hands_the_events_to_each_follower(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each service that follows the events is subscribed to the bus under its name: the
    search index, the webhooks, the push messages, the template fields and the retention
    dates; one missing would let its work go stale without a failure."""
    container = build_memory_container()
    settings = builders.settings_of()
    services = build_all_services(container, settings)
    subscribed: dict[str, object] = {}
    monkeypatch.setattr(
        container.event_bus, "subscribe", lambda name, handler: subscribed.update({name: handler})
    )
    build_worker(container, settings, services)
    following = {
        field.name: getattr(services, field.name).on_event
        for field in fields(services)
        if hasattr(getattr(services, field.name), "on_event")
    }
    assert len(following) >= 5
    assert [name for name, handler in following.items() if handler not in subscribed.values()] == []
    assert len(subscribed) == len(following)
    assert services.indexing is not None
    assert subscribed == {
        SUBSCRIBER: services.indexing.on_event,
        WEBHOOK_SUBSCRIBER: services.webhook_delivery.on_event,
        PUSH_SUBSCRIBER: services.push.on_event,
        TEMPLATE_FIELDS_SUBSCRIBER: services.template_fields.on_event,
        RETENTION_SUBSCRIBER: services.retention.on_event,
    }


async def test_stop_lets_running_jobs_finish() -> None:
    container = build_memory_container()
    node = Held()
    services = with_ocr(build_services(container), node)
    user = await owner(container)
    document = await services.pipeline.receive(
        Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
    )
    service = worker(container, services)
    async with running(service) as task:
        await node.started.wait()
        service.stop()
        await turns()
        assert not task.done()
        node.finish.set()
    log = await services.documents.processing_log(Actor(user.id), document.id)
    nodes = [entry.node for entry in log]
    assert Node.OCR in nodes and Node.PARSE not in nodes  # nothing new after stop
    assert set(nodes) <= {Node.RECEIVE, Node.SEPARATE, Node.OCR, Node.PAGES}


async def test_jobs_still_running_after_the_timeout_are_released() -> None:
    container = build_memory_container()
    node = Held()
    services = with_ocr(build_services(container), node)
    user = await owner(container)
    await services.pipeline.receive(
        Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
    )
    async with running(worker(container, services, shutdown_timeout=FAST)):
        await node.started.wait()
    async with container.unit_of_work() as uow:  # the pages may wait too
        now = container.clock.now()
        claimed = [await uow.jobs.claim(now=now, lease=FAST, kinds=[NODE_JOB]) for _ in "12"]
    (job,) = [job for job in claimed if job is not None and job.payload["node"] == Node.OCR]
    assert (job.attempts, job.last_error) == (2, "interrupted: the worker stopped")


@pytest.mark.parametrize("loops", [2, 1])
async def test_a_long_job_holds_up_no_other_loop(loops: int) -> None:
    """One loop sits at an OCR that does not end; a document that comes in meanwhile starts in
    another loop at once, not after it. With one loop, it waits."""
    container = build_memory_container()
    node = Held()
    services = with_ocr(build_services(container), node)
    user = await owner(container)
    first = await services.pipeline.receive(
        Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
    )
    async with running(worker(container, services, shutdown_timeout=FAST, concurrency=loops)):
        await node.started.wait()  # the first document's OCR holds a loop
        second = await services.pipeline.receive(
            Actor(user.id), incoming((SAMPLES / "text.pdf").read_bytes()), filename="b.pdf"
        )

        async def separated() -> bool:
            log = await services.documents.processing_log(Actor(user.id), second.id)
            return any(entry.node is Node.SEPARATE for entry in log)

        if loops == 1:
            await turns()
            assert not await separated()
            node.finish.set()
        await until(separated)
        log = await services.documents.processing_log(Actor(user.id), first.id)
        at_it = Node.OCR not in {entry.node for entry in log}
        assert at_it == (loops == 2)


async def test_a_failing_loop_keeps_running(monkeypatch: pytest.MonkeyPatch) -> None:
    container = build_memory_container()
    services = build_services(container)
    user = await owner(container)
    await services.pipeline.receive(
        Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
    )
    container.event_bus.subscribe("test", _ignore)  # without a subscriber nothing is due
    calls = 0
    original = MemoryEventBus.dispatch

    async def flaky(self: MemoryEventBus, *, limit: int = 100) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("database gone")
        return await original(self, limit=limit)

    monkeypatch.setattr(MemoryEventBus, "dispatch", flaky)
    async with running(worker(container, services)):
        await until(lambda: calls >= 2)


async def _ignore(event: DomainEvent) -> None:
    pass


async def enqueue_removal(container: Container, run_at: timedelta) -> JobId:
    """A `documents.remove_files` job with an empty payload: the maintenance fails it as
    invalid as soon as it runs, which is what these tests look for."""
    async with container.unit_of_work() as uow:
        job = await uow.jobs.enqueue(REMOVE_FILES_JOB, {}, run_at=container.clock.now() + run_at)
        await uow.commit()
    assert job is not None
    return job


async def status(container: Container, job: JobId) -> JobStatus:
    async with container.unit_of_work() as uow:
        return (await uow.jobs.get(job)).status


async def finished(container: Container, job: JobId) -> bool:
    return (await status(container, job)) is JobStatus.FAILED


def counting_claims(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    claims = [0]
    original = MemoryJobQueue.claim

    async def claim(self: MemoryJobQueue, **kwargs: Any) -> Job | None:
        claims[0] += 1
        return await original(self, **kwargs)

    monkeypatch.setattr(MemoryJobQueue, "claim", claim)
    return claims


async def test_a_job_due_later_runs_on_time_without_polling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = ManualClock()
    container = build_memory_container(clock=clock)
    claims = counting_claims(monkeypatch)
    later = 10 * FAST
    async with running(worker(container, build_services(container))):
        await at_rest(container)
        before = claims[0]
        job = await enqueue_removal(container, later)
        await asyncio.sleep(later.total_seconds())
        assert await status(container, job) is JobStatus.QUEUED, "not before it is due"
        assert claims[0] == before, "a worker without a due job claims nothing"
        clock.advance(later)
        await until(lambda: finished(container, job))
        await turns()
        before = claims[0]
        await asyncio.sleep(later.total_seconds())
        assert claims[0] == before, "an idle worker claims nothing"


async def test_an_expired_lease_is_taken_up_again() -> None:
    # The clock moves only when told: the lease holds however slow the runner is.
    clock = ManualClock()
    container = build_memory_container(clock=clock)
    job = await enqueue_removal(container, timedelta(0))
    async with container.unit_of_work() as uow:
        claimed = await uow.jobs.claim(now=clock.now(), lease=timedelta(milliseconds=300))
        await uow.commit()
    assert claimed is not None and claimed.id == job
    async with running(worker(container, build_services(container))):
        await at_rest(container)
        assert await status(container, job) is JobStatus.RUNNING, "held by its lease"
        clock.advance(timedelta(seconds=1))
        await until(lambda: finished(container, job))
    async with container.unit_of_work() as uow:
        assert (await uow.jobs.get(job)).attempts == 2


@pytest.mark.parametrize("stale", [0, 2])
async def test_a_due_job_taken_meanwhile_is_neither_warned_of_nor_waited_for(
    stale: int, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A busy loop or another worker may take a due job before the loops woken for it look,
    and until its claim is committed the queue still shows the job due (`stale` more looks):
    no warning, and a job that comes next starts without waiting the poll interval."""
    container = build_memory_container()
    claim_of, next_due_of = MemoryJobQueue.claim, MemoryJobQueue.next_due
    taken: list[Job] = []
    armed = False
    uncommitted = 0  # looks that still show the taken job due

    async def claim(self: MemoryJobQueue, **kwargs: Any) -> Job | None:
        nonlocal uncommitted
        job = await claim_of(self, **kwargs)
        if armed and job is not None and not taken:
            taken.append(job)  # another worker was first
            uncommitted = stale
            return None
        return job

    async def next_due(self: MemoryJobQueue, **kwargs: Any) -> Any:
        nonlocal uncommitted
        if uncommitted:
            uncommitted -= 1
            return taken[0].run_at
        return await next_due_of(self, **kwargs)

    monkeypatch.setattr(MemoryJobQueue, "claim", claim)
    monkeypatch.setattr(MemoryJobQueue, "next_due", next_due)
    service = worker(container, build_services(container), poll_interval=timedelta(seconds=30))
    async with running(service):
        await at_rest(container)
        armed = True
        await enqueue_removal(container, timedelta(0))
        await until(lambda: bool(taken))
        await turns()  # the round that found nothing is over
        job = await enqueue_removal(container, timedelta(0))
        await until(lambda: finished(container, job))
    assert "due jobs were not claimed" not in caplog.text


async def test_a_due_job_nobody_claims_is_not_polled_at_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A job that stays due while no loop takes it (a fault): the coordinator warns and does not
    spin."""
    clock = ManualClock()
    container = build_memory_container(clock=clock)
    await enqueue_removal(container, timedelta(0))
    claims = counting_claims(monkeypatch)
    looks = 0
    original = MemoryJobQueue.next_due

    async def next_due(self: MemoryJobQueue, **kwargs: Any) -> Any:
        nonlocal looks
        looks += 1
        return await original(self, **kwargs)

    async def nothing(self: MemoryJobQueue, **kwargs: Any) -> None:
        claims[0] += 1
        return None

    monkeypatch.setattr(MemoryJobQueue, "next_due", next_due)
    monkeypatch.setattr(MemoryJobQueue, "claim", nothing)
    minute = timedelta(minutes=1)
    async with running(worker(container, build_services(container), poll_interval=minute)):
        await until(lambda: claims[0])
        await turns()
        seen = looks
        await turns()
        assert looks == seen, "it waits before it looks again"
        assert "due jobs were not claimed" not in caplog.text
        clock.advance(minute)
        await enqueue_removal(container, minute)  # its signal lets it look
        await until(lambda: "due jobs were not claimed" in caplog.text)


async def test_stop_while_waiting_returns_at_once() -> None:
    container = build_memory_container()
    service = worker(container, build_services(container))
    task = asyncio.create_task(service.run())
    await at_rest(container)
    service.stop()
    await turns()
    assert task.done()
    await task


async def test_stop_before_start_returns_at_once() -> None:
    container = build_memory_container()
    service = worker(container, build_services(container))
    service.stop()
    await asyncio.wait_for(service.run(), timeout=2)
