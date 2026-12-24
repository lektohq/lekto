"""Contract suite for `TaskRepository` in the unit of work: tasks, through which nodes ask
webhooks and wait for their answers."""

from datetime import timedelta

import pytest

from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.ids import DocumentId, WebhookId, new_id
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.tasks import Task, TaskKind, TaskStatus
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import HOUR, NOW

MINUTE = timedelta(minutes=1)


async def store(uow_factory: UnitOfWorkFactory, *tasks: Task) -> None:
    async with uow_factory() as uow:
        for task in tasks:
            await uow.tasks.add(task)
        await uow.commit()


class TaskRepositoryContract:
    async def test_a_task_round_trips_in_every_state(self, uow_factory: UnitOfWorkFactory) -> None:
        queued = builders.task()
        sent = builders.task()
        sent.open("hash", b"\x01request", NOW)
        answered = builders.task()
        answered.open("hash2", b"\x01request", NOW)
        answered.answered({"paid": True, "amount": 1.5, "items": [1, None]}, "flow 1", NOW + MINUTE)
        failed = builders.task()
        failed.open("hash3", b"\x01request", NOW)
        failed.fail(because(ReasonCode.TASK_ERROR, webhook="HA", reason="down"), NOW, producer="x")
        null = builders.task()
        null.open("hash4", b"\x01request", NOW)
        null.answered(None, None, NOW)
        proposed = builders.task(
            kind=TaskKind.PROPOSE,
            node=Node.SIGNAL_LLM,
            run=2,
            step=None,
            timeout=10 * MINUTE,
        )
        proposed.open("hash5", b"\x01request", NOW, context={"fields": {"a1": "id"}})
        await store(uow_factory, queued, sent, answered, failed, null, proposed)
        async with uow_factory() as uow:
            for task in (queued, sent, answered, failed, null, proposed):
                assert await uow.tasks.find(task.id) == task

    async def test_a_missing_task_is_not_found(self, uow_factory: UnitOfWorkFactory) -> None:
        async with uow_factory() as uow:
            assert await uow.tasks.find(builders.task().id) is None

    async def test_update_checks_the_version(self, uow_factory: UnitOfWorkFactory) -> None:
        task = builders.task()
        await store(uow_factory, task)
        async with uow_factory() as first, uow_factory() as second:
            one, other = await first.tasks.find(task.id), await second.tasks.find(task.id)
            assert one is not None and other is not None
            one.open("hash", b"\x01request", NOW)
            await first.tasks.update(one)
            await first.commit()
            other.cancel(because(ReasonCode.TASK_RUN_OVER), NOW)
            with pytest.raises(ConcurrencyError):
                await second.tasks.update(other)
                await second.commit()
        async with uow_factory() as uow:
            stored = await uow.tasks.find(task.id)
        assert stored is not None
        assert (stored.status, stored.version) == (TaskStatus.OPEN, 2)

    async def test_the_tasks_of_a_run_oldest_first(self, uow_factory: UnitOfWorkFactory) -> None:
        document = DocumentId(new_id())
        second = builders.task(document_id=document, now=NOW + MINUTE)
        first = builders.task(document_id=document)
        earlier_run = builders.task(document_id=document, run=2, now=NOW + HOUR)
        other = builders.task()
        await store(uow_factory, second, first, earlier_run, other)
        async with uow_factory() as uow:
            run = await uow.tasks.list_for_run(document, Node.APPLY_RULES, 1)
            assert [task.id for task in run] == [first.id, second.id]
            assert await uow.tasks.list_for_run(document, Node.FIELDS, 1) == []

    async def test_unsettled_tasks_of_a_document(self, uow_factory: UnitOfWorkFactory) -> None:
        document = DocumentId(new_id())
        queued = builders.task(document_id=document, now=NOW + MINUTE)
        sent = builders.task(document_id=document)
        sent.open("hash", b"\x01request", NOW)
        done = builders.task(document_id=document, run=2)
        done.cancel(because(ReasonCode.TASK_RUN_OVER), NOW)
        await store(uow_factory, queued, sent, done, builders.task())
        async with uow_factory() as uow:
            found = await uow.tasks.list_unsettled_for(document)
        assert [task.id for task in found] == [sent.id, queued.id]

    async def test_open_and_queued_tasks_of_a_webhook(self, uow_factory: UnitOfWorkFactory) -> None:
        webhook = WebhookId(new_id())
        sent = builders.task(webhook_id=webhook)
        sent.open("hash", b"\x01request", NOW)
        later = builders.task(webhook_id=webhook, now=NOW + 2 * MINUTE)
        sooner = builders.task(webhook_id=webhook, now=NOW + MINUTE)
        answered = builders.task(webhook_id=webhook)
        answered.open("hash2", b"\x01request", NOW)
        answered.answered({}, None, NOW)
        await store(uow_factory, sent, later, sooner, answered, builders.task())
        async with uow_factory() as uow:
            assert await uow.tasks.count_open(webhook) == 1
            assert [t.id for t in await uow.tasks.queued(webhook, limit=5)] == [
                sooner.id,
                later.id,
            ]
            assert [t.id for t in await uow.tasks.queued(webhook, limit=1)] == [sooner.id]
            assert await uow.tasks.queued(WebhookId(new_id()), limit=5) == []

    async def test_purge_removes_tasks_that_ended_before(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        old, recent, open_ = builders.task(), builders.task(), builders.task()
        old.cancel(because(ReasonCode.TASK_RUN_OVER), NOW)
        recent.cancel(because(ReasonCode.TASK_RUN_OVER), NOW + 2 * HOUR)
        await store(uow_factory, old, recent, open_)
        async with uow_factory() as uow:
            assert await uow.tasks.purge(before=NOW + HOUR) == 1
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.tasks.find(old.id) is None
            assert await uow.tasks.find(recent.id) is not None
            assert await uow.tasks.find(open_.id) is not None
