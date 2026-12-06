"""The cleanup job removes old finished jobs, delivered events, ended sessions, stale counts
of failed sign-ins and what only the inbox's done needs, and schedules itself.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
from datetime import datetime, timedelta

import pytest

from lekto.adapters.outbound.memory import MemoryEventBus
from lekto.adapters.outbound.memory.database import SeenMark
from lekto.core.domain.errors import AuthenticationError, ConcurrencyError
from lekto.core.domain.identity import KNOWN_DEVICE_LIFETIME, hash_token
from lekto.core.domain.ids import DocumentId, EventId, new_id
from lekto.core.domain.inbox import DONE_PERIOD, Confirmation
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.mail_intake import KEPT_RECORDS
from lekto.core.domain.rights import Actor
from lekto.core.domain.webhooks import DeliveryOutcome, WebhookDelivery
from lekto.core.services import maintenance
from lekto.core.services.maintenance import CLEANUP_JOB, REMOVE_FILES_JOB
from lekto.core.services.objects import derivative_keys, original_key
from tests import builders
from tests.builders import PASSWORD, incoming
from tests.contracts.mail_records import a_mailbox, a_record
from tests.unit.services.support import MAINTENANCE_INTERVAL, RETENTION, World


def cleanup_jobs(world: World) -> list[JobStatus]:
    return [job.status for job in world.database.jobs.values() if job.kind == CLEANUP_JOB]


async def test_schedule_queues_one_cleanup(world: World) -> None:
    service = world.maintenance()
    await service.schedule()
    await service.schedule()
    assert cleanup_jobs(world) == [JobStatus.QUEUED]


async def test_cleanup_runs_and_schedules_the_next_one(world: World) -> None:
    service = world.maintenance()
    owner = await world.user()
    await world.pipeline().receive(Actor(owner.id), incoming(b"%PDF-1"), filename="a.pdf")
    await world.drain()
    step_jobs = len(world.database.jobs)

    await service.schedule()
    world.clock.advance(RETENTION)  # the node jobs are not older than the retention yet
    assert await service.run_next_job()
    assert len(world.database.jobs) == step_jobs + 2
    assert sorted(cleanup_jobs(world)) == [JobStatus.DONE, JobStatus.QUEUED]
    assert not await service.run_next_job()  # the next one is due in an hour

    world.clock.advance(MAINTENANCE_INTERVAL)
    assert await service.run_next_job()
    assert sorted(cleanup_jobs(world)) == [JobStatus.DONE, JobStatus.QUEUED]  # old run removed
    assert len(world.database.jobs) == 2


async def test_a_concurrent_change_while_the_cleanup_is_held_runs_it_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deadlock fails the attempt like any error: the cleanup runs again, not left running
    until its lease runs out."""
    service = world.maintenance()
    await service.schedule()

    async def deadlock(uow: object, now: datetime) -> int:
        raise ConcurrencyError("deadlock")

    monkeypatch.setattr(maintenance, "_forget_old_mails", deadlock)
    assert await service.run_next_job()
    (job,) = [job for job in world.database.jobs.values() if job.kind == CLEANUP_JOB]
    assert job.status is JobStatus.QUEUED and "deadlock" in (job.last_error or "")


async def test_delivered_events_are_purged(world: World) -> None:
    bus = MemoryEventBus(world.database, clock=world.clock, retry=builders.EVENT_RETRY)
    received: list[object] = []

    async def handler(event: object) -> None:
        received.append(event)

    bus.subscribe("test", handler)
    owner = await world.user()
    await world.pipeline().receive(Actor(owner.id), incoming(b"%PDF-1"), filename="a.pdf")
    await bus.dispatch()
    service = world.maintenance(bus)
    await service.schedule()
    world.clock.set(max(world.database.recorded_at.values()) + RETENTION + timedelta(seconds=1))
    assert await service.run_next_job()
    assert len(world.database.purged) == len(received) == 2


async def test_a_failed_cleanup_is_tried_again_later(world: World) -> None:
    class BrokenBus(MemoryEventBus):
        async def purge(self, *, before: datetime) -> int:
            raise OSError("disk full")

    service = world.maintenance(BrokenBus(world.database, retry=builders.EVENT_RETRY))
    await service.schedule()
    assert await service.run_next_job()
    (job,) = world.database.jobs.values()
    assert (job.status, job.run_at, job.last_error) == (
        JobStatus.QUEUED,
        world.clock.now() + MAINTENANCE_INTERVAL,
        "OSError('disk full')",
    )


async def test_cleanup_removes_ended_sessions_and_old_failures(world: World) -> None:
    service = world.maintenance()
    await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!")
    await service.schedule()
    world.clock.advance(timedelta(days=1, minutes=1))  # session idle, failure past its window
    assert await service.run_next_job()
    async with world.uow() as uow:
        assert await uow.sessions.find_by_token(signed_in.session.token_hash) is None
        assert await uow.login_failures.find("account:alice") is None


async def test_cleanup_removes_devices_known_no_longer(world: World) -> None:
    service = world.maintenance()
    await world.account("alice")
    [device] = (await world.auth.login("alice", PASSWORD)).devices
    await service.schedule()
    world.clock.advance(KNOWN_DEVICE_LIFETIME)
    assert await service.run_next_job()
    async with world.uow() as uow:
        assert await uow.known_devices.find_by_token(hash_token(device)) is None


async def test_deleting_a_document_removes_its_files(world: World) -> None:
    """Its derivatives and its original, unless the same file came in again meanwhile (every
    file exists once, but a deleted one may be uploaded anew before its files are gone)."""
    service = world.maintenance()
    alice, bob = await world.user(), await world.user()
    again_file, own_file = b"%PDF-1.7 same", b"%PDF-1.7 alice only"
    first = await world.pipeline().receive(Actor(alice.id), incoming(again_file), filename="a.pdf")
    gone = await world.pipeline().receive(Actor(alice.id), incoming(own_file), filename="b.pdf")
    await world.drain()
    for document in (first, gone):
        for key in derivative_keys(document.id, 2):
            await world.object_store.put(key, b"x", content_type="x")
    async with world.uow() as uow:
        for document in (first, gone):
            stored = await uow.documents.get(document.id)
            stored.set_page_count(2, world.clock.now())
            await uow.documents.update(stored)
        await uow.commit()

    await world.documents.delete(Actor(alice.id), gone.id)
    await world.documents.delete(Actor(alice.id), first.id)
    other = await world.pipeline().receive(Actor(bob.id), incoming(again_file), filename="c.pdf")
    assert await service.run_next_job() and await service.run_next_job()
    assert not await service.run_next_job()

    for document in (first, gone):
        for key in derivative_keys(document.id, 2):
            assert not await world.object_store.exists(key)
    assert not await world.object_store.exists(original_key(gone.sha256))
    assert await world.object_store.exists(original_key(other.sha256))  # Bob's upload has it
    assert [j.status for j in world.database.jobs.values() if j.kind == REMOVE_FILES_JOB] == [
        JobStatus.DONE,
        JobStatus.DONE,
    ]


async def test_removing_files_is_retried(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    service = world.maintenance()
    owner = await world.user()
    document = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 x"), filename="x.pdf"
    )
    await world.drain()
    await world.documents.delete(Actor(owner.id), document.id)

    async def broken(key: str) -> None:
        raise OSError("storage unreachable")

    monkeypatch.setattr(world.object_store, "delete", broken)
    assert await service.run_next_job()
    [job] = [j for j in world.database.jobs.values() if j.kind == REMOVE_FILES_JOB]
    assert job.status is JobStatus.QUEUED and job.last_error is not None
    monkeypatch.undo()
    world.clock.advance(timedelta(minutes=1))
    assert await service.run_next_job()
    assert not await world.object_store.exists(original_key(document.sha256))


async def test_cleanup_removes_old_webhook_deliveries(world: World) -> None:
    service = world.maintenance()
    user = await world.user()
    hook = (
        await world.webhooks.create(
            Actor(user.id), name="x", url="http://x.lan/hook", event_types=["*"]
        )
    ).webhook

    def delivery(at: timedelta) -> WebhookDelivery:
        return WebhookDelivery.record(
            webhook_id=hook.id,
            event_id=EventId(new_id()),
            event_type="document.filed",
            document_id=DocumentId(new_id()),
            attempt=1,
            started_at=world.clock.now() + at,
            duration_ms=5,
            outcome=DeliveryOutcome.DELIVERED,
            status_code=200,
        )

    old, recent = delivery(-RETENTION - timedelta(hours=1)), delivery(-RETENTION / 2)
    async with world.uow() as uow:
        await uow.webhooks.add_delivery(old)
        await uow.webhooks.add_delivery(recent)
        await uow.commit()
    await service.schedule()
    assert await service.run_next_job()
    async with world.uow() as uow:
        assert [d.id for d in await uow.webhooks.deliveries(hook.id)] == [recent.id]


async def test_cleanup_drops_previous_webhook_secrets_after_the_grace_period(world: World) -> None:
    service = world.maintenance()
    user = await world.user()
    grace = timedelta(hours=24)
    first = (
        await world.webhooks.create(
            Actor(user.id), name="a", url="http://x.lan/a", event_types=["*"]
        )
    ).webhook
    second = (
        await world.webhooks.create(
            Actor(user.id), name="b", url="http://x.lan/b", event_types=["*"]
        )
    ).webhook
    await world.webhooks.renew_secret(Actor(user.id), first.id)
    world.clock.advance(grace / 2)
    await world.webhooks.renew_secret(Actor(user.id), second.id)
    world.clock.advance(grace / 2)  # the first grace period is over, the second half-way
    await service.schedule()
    assert await service.run_next_job()
    first, second = (
        await world.webhooks.get(Actor(user.id), first.id),
        await world.webhooks.get(Actor(user.id), second.id),
    )
    assert first.previous_secret is None and first.previous_valid_until is None
    assert second.previous_secret is not None
    assert first.updated_at == world.clock.now()


async def test_cleanup_removes_what_only_done_needs_after_its_period(world: World) -> None:
    """Who confirmed a document is kept for the inbox's done, 14 days; a seen mark as long as
    it tells that the document is not new."""
    service = world.maintenance()
    owner = await world.user()
    space = await world.personal_space(owner)
    confirmed, seen = builders.processed(owner, space), builders.processed(owner, space)
    confirmed.new_at = None
    async with world.uow() as uow:
        for document in (confirmed, seen):
            await uow.documents.add(document)
        await uow.inbox.record_confirmation(confirmed.id, Confirmation(owner.id, world.clock.now()))
        await uow.inbox.mark_seen(owner.id, seen.id, world.clock.now())
        await uow.inbox.mark_seen(owner.id, confirmed.id, world.clock.now())  # tells nothing
        await uow.commit()
    world.clock.advance(DONE_PERIOD)
    await service.schedule()
    assert await service.run_next_job()
    assert world.database.confirmations == {confirmed.id: Confirmation(owner.id, builders.NOW)}
    world.clock.advance(MAINTENANCE_INTERVAL)
    assert await service.run_next_job()
    assert world.database.confirmations == {}
    assert world.database.seen == {(owner.id, seen.id): SeenMark(builders.NOW)}


async def test_a_cancelled_cleanup_gives_its_job_back_at_once(world: World) -> None:
    started = asyncio.Event()

    class SlowBus(MemoryEventBus):
        async def purge(self, *, before: datetime) -> int:
            started.set()
            await asyncio.Event().wait()  # until cancelled
            return 0

    service = world.maintenance(SlowBus(world.database, retry=builders.EVENT_RETRY))
    await service.schedule()
    task = asyncio.create_task(service.run_next_job())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    (job,) = world.database.jobs.values()
    assert (job.status, job.tries, job.last_error) == (
        JobStatus.QUEUED,
        0,
        "interrupted: the worker stopped",
    )


async def test_cleanup_lets_old_mail_records_go_of_what_the_mail_said(world: World) -> None:
    mailbox = await a_mailbox(world.uow)
    async with world.uow() as uow:
        for uid in range(1, KEPT_RECORDS + 3):
            await uow.mail_records.add(a_record(mailbox, uid))
        await uow.commit()
    service = world.maintenance()
    await service.schedule()
    assert await service.run_next_job()
    async with world.uow() as uow:
        records = await uow.mail_records.page(mailbox.id, limit=KEPT_RECORDS + 2)
    forgotten = [record for record in records if record.forgotten_at is not None]
    assert [record.uid for record in forgotten] == [2, 1]
    assert all(record.subject == "" for record in forgotten)
    assert all(record.subject == "Rechnung" for record in records[:KEPT_RECORDS])
