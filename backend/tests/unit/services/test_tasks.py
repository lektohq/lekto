"""Tasks: a node asks a webhook and waits ("running externally"); the answer, its absence, the
room of a webhook, and the end of a run.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest

from lekto.adapters.inbound.rest.schemas.outgoing import RuleAskBody
from lekto.composition.container import links_of
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import AuthenticationError, ConflictError
from lekto.core.domain.ids import RuleId, TaskId, WebhookId, new_id
from lekto.core.domain.links import TASK_RESULT, Links
from lekto.core.domain.pipeline import Node, NodeResult, NodeStatus, Outcome
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.tasks import MAX_ANSWER_BYTES, Task, TaskKind, TaskStatus, TaskStep
from lekto.core.domain.users import User
from lekto.core.domain.webhooks import BodyFormat, Webhook
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.ports.webhook_sender import WebhookRequest
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.tasks.desk import Ask, TaskDesk, TaskRequest
from lekto.core.services.tasks.settling import Delegation
from tests import builders
from tests.unit.services.flows import (
    answer_task,
    arrive,
    run_due,
    sent_to,
    task_of,
    token_of,
)
from tests.unit.services.support import World

URL = "http://flow.lan:1880/ask"
MINUTE = timedelta(minutes=1)
STEP = TaskStep(RuleId(new_id()), 1, "Invoices", "accounting")


@dataclass
class Asking:
    """The rules node of these tests: asks `webhook` once per run and goes on with the answer,
    uncertain without one."""

    desk: TaskDesk
    webhook: WebhookId

    async def run(self, document: Document) -> AskingResult:
        return AskingResult(self)


@dataclass(frozen=True)
class AskingResult:
    node: Asking

    async def apply(
        self, uow: UnitOfWork, document: Document, now: datetime
    ) -> NodeResult | Delegation:
        run = document.processing.run
        tasks = await uow.tasks.list_for_run(document.id, Node.APPLY_RULES, run)
        task = tasks[0] if tasks else None
        if task is None or task.status is TaskStatus.QUEUED:
            webhook = await uow.webhooks.get(self.node.webhook)
            ask = Ask(
                kind=TaskKind.ASK,
                step=STEP,
                webhook=webhook,
                timeout=5 * MINUTE,
                request=TaskRequest(
                    document={"id": str(document.id), "title": document.title},
                    values={"title": document.title},
                    rule={"id": str(STEP.rule_id), "name": STEP.rule},
                ),
                task=task,
            )
            (task,) = await self.node.desk.place(uow, document, Node.APPLY_RULES, [ask], now)
        if task.status is TaskStatus.ANSWERED:
            return NodeResult(outcome=Outcome.OK, output={"answer": task.answer})
        if task.status.settled:
            assert task.reason is not None
            return NodeResult(outcome=Outcome.UNCERTAIN, reasons=(task.reason,))
        return Delegation(task.deadline)


@dataclass
class Flow:
    """A world whose rules node asks a webhook."""

    world: World
    owner: User
    webhook: Webhook
    pipeline: PipelineService

    async def arrive(self) -> Document:
        return await arrive(self.world, self.pipeline, self.owner.id)

    async def run(self) -> None:
        await run_due(self.world, self.pipeline)

    async def tasks(self, document: Document) -> list[Task]:
        async with self.world.uow() as uow:
            return [
                task
                for run in range(1, (await uow.documents.get(document.id)).processing.run + 1)
                for task in await uow.tasks.list_for_run(document.id, Node.APPLY_RULES, run)
            ]

    def asked(self) -> list[WebhookRequest]:
        return sent_to(self.world, URL)


async def flow(
    world: World,
    *,
    links: Links | None = None,
    max_open_tasks: int = 4,
    body: BodyFormat = BodyFormat.THIN,
    body_template: str | None = None,
) -> Flow:
    owner = await world.user()
    created = await world.webhooks.create(
        Actor(owner.id),
        name="Flow",
        url=URL,
        event_types=[],
        signed=False,
        max_open_tasks=max_open_tasks,
        body=body,
        body_template=body_template,
    )
    asking = Asking(world.desk(links), created.webhook.id)
    pipeline = world.pipeline({Node.APPLY_RULES: asking})
    return Flow(world, owner, created.webhook, pipeline)


def _result_link(world: World, task: object) -> str | None:
    """Where the result of a task goes to (`Lekto-Callback`)."""
    return links_of(world.settings).api(TASK_RESULT.format(id=task))


def body_of(request: WebhookRequest) -> dict[str, object]:
    data = json.loads(request.body)
    assert isinstance(data, dict)
    return data


async def answer(
    f: Flow, request: WebhookRequest, data: object, *, token: str | None = None
) -> None:
    receipt = await answer_task(f.world, request, json.dumps(data).encode(), token=token)
    assert receipt.problem is None


async def test_the_node_waits_running_externally_until_the_answer_comes(world: World) -> None:
    f = await flow(world)
    document = await f.arrive()
    state = document.processing.nodes[Node.APPLY_RULES]
    assert state.status is NodeStatus.DELEGATED
    assert state.deadline == builders.NOW + 5 * MINUTE
    assert "document.node_delegated" in world.event_types()
    (request,) = f.asked()
    RuleAskBody.model_validate(body_of(request))  # as the contract describes it
    task = body_of(request)["task"]
    assert isinstance(task, dict)
    assert request.headers["lekto-task-id"] == task["id"]
    assert request.headers["lekto-callback"] == _result_link(world, task["id"])
    assert request.headers["lekto-deadline"] == task["deadline"] == "2026-10-06T12:05:00Z"
    assert token_of(request) == task["token"] and str(task["token"]).startswith("lkt_")
    assert "webhook-signature" not in request.headers
    (stored,) = await f.tasks(document)
    assert stored.encrypted_request is None  # delivered: the token is forgotten
    assert stored.token_hash is not None and task["token"] not in stored.token_hash

    await answer(f, request, {"status": "ok", "producer": "flow 1", "answer": {"paid": True}})
    await f.run()
    document = await f.world.reload(document)
    assert document.processing.nodes[Node.APPLY_RULES].outcome is Outcome.OK
    assert document.lane is not None
    (stored,) = await f.tasks(document)
    assert (stored.status, stored.answer, stored.producer) == (
        TaskStatus.ANSWERED,
        {"paid": True},
        "flow 1",
    )


async def test_the_token_holds_for_one_answer_until_the_deadline(world: World) -> None:
    f = await flow(world)
    await f.arrive()
    (request,) = f.asked()
    task = task_of(request)
    with pytest.raises(AuthenticationError):
        await world.tasks.answer(task, "lkt_wrong", b"{}")
    with pytest.raises(AuthenticationError):
        await world.tasks.answer(TaskId(new_id()), token_of(request), b"{}")
    await answer(f, request, {"status": "ok", "answer": 1})
    with pytest.raises(ConflictError):
        await world.tasks.answer(task, token_of(request), b'{"status": "ok", "answer": 2}')


async def test_an_answer_nested_deeper_than_the_parser_goes_is_none(world: World) -> None:
    """No answer either; the task is closed."""
    f = await flow(world)
    await f.arrive()
    (request,) = f.asked()
    deep = await world.tasks.answer(task_of(request), token_of(request), b"[" * 500_000)
    assert deep.problem == "the answer is not JSON" and not deep.too_large
    with pytest.raises(ConflictError):  # it counted: the task is closed
        await world.tasks.answer(task_of(request), token_of(request), b'{"status": "ok"}')


async def test_an_answer_with_a_number_that_is_not_finite_is_none(world: World) -> None:
    """`NaN`, as a consumer in Python writes it by default, is refused as JSON."""
    f = await flow(world)
    await f.arrive()
    (request,) = f.asked()
    body = b'{"status": "ok", "answer": {"paid": NaN}}'
    taken = await world.tasks.answer(task_of(request), token_of(request), body)
    assert taken.problem == "the answer is not JSON"


async def test_a_number_in_an_answer_to_a_rule_stays_a_number(world: World) -> None:
    f = await flow(world)
    document = await f.arrive()
    (request,) = f.asked()
    body = b'{"status": "ok", "answer": {"total": 12345678901234567.25}}'
    assert (await answer_task(world, request, body)).problem is None
    (stored,) = await f.tasks(document)
    assert stored.answer == {"total": 1.2345678901234568e16}


async def test_an_answer_that_is_not_taken_counts_as_none(world: World) -> None:
    f = await flow(world)
    first, second, third = await f.arrive(), await f.arrive(), await f.arrive()
    requests = f.asked()
    tasks = [task_of(request) for request in requests]
    invalid = await world.tasks.answer(tasks[0], token_of(requests[0]), b'{"status": "maybe"}')
    assert invalid.problem == "status: 'ok' or 'error'" and not invalid.too_large
    not_json = await world.tasks.answer(tasks[1], token_of(requests[1]), b"<html>")
    assert not_json.problem == "the answer is not JSON"
    error = await world.tasks.answer(
        tasks[2], token_of(requests[2]), b'{"status": "error", "reason": "the books are closed"}'
    )
    assert error.problem is None
    await f.run()
    reasons = []
    for document in (first, second, third):
        stored = await f.world.reload(document)
        assert stored.processing.nodes[Node.APPLY_RULES].outcome is Outcome.UNCERTAIN
        (task,) = await f.tasks(document)
        assert task.status is TaskStatus.FAILED and task.reason is not None
        reasons.append(task.reason.code)
    assert reasons == [ReasonCode.TASK_INVALID, ReasonCode.TASK_INVALID, ReasonCode.TASK_ERROR]


async def test_a_too_large_answer_counts_as_none(world: World) -> None:
    f = await flow(world)
    document = await f.arrive()
    (request,) = f.asked()
    task = task_of(request)
    receipt = await world.tasks.answer(task, token_of(request), None)
    assert receipt.too_large and str(MAX_ANSWER_BYTES) in (receipt.problem or "")
    (stored,) = await f.tasks(document)
    assert stored.reason is not None and stored.reason.code is ReasonCode.TASK_TOO_LARGE


async def test_without_an_answer_the_task_ends_at_its_deadline(world: World) -> None:
    f = await flow(world)
    document = await f.arrive()
    world.clock.advance(4 * MINUTE)
    await f.run()
    assert (await f.world.reload(document)).processing.nodes[Node.APPLY_RULES].status is (
        NodeStatus.DELEGATED
    )
    world.clock.advance(MINUTE)
    await f.run()
    stored = await f.world.reload(document)
    assert stored.processing.nodes[Node.APPLY_RULES].outcome is Outcome.UNCERTAIN
    (task,) = await f.tasks(document)
    assert task.status is TaskStatus.EXPIRED
    (request,) = f.asked()
    with pytest.raises(AuthenticationError):  # too late
        await world.tasks.answer(task.id, token_of(request), b'{"status": "ok", "answer": 1}')


async def test_an_unreachable_consumer_gets_the_request_again_until_the_deadline(
    world: World,
) -> None:
    world.sender.answers = ["connection refused"]
    f = await flow(world)
    document = await f.arrive()
    for _ in range(12):
        world.clock.advance(30 * timedelta(seconds=1))
        await f.run()
    stored = await f.world.reload(document)
    assert stored.processing.nodes[Node.APPLY_RULES].outcome is Outcome.UNCERTAIN
    (task,) = await f.tasks(document)
    assert task.status is TaskStatus.FAILED and task.reason is not None
    assert task.reason.code is ReasonCode.TASK_UNDELIVERED
    tokens = {token_of(request) for request in f.asked()}
    assert len(f.asked()) > 2 and len(tokens) == 1  # the same request each time
    async with world.uow() as uow:
        webhook = await uow.webhooks.get(f.webhook.id)
    assert webhook.active and webhook.failed_streak == 0  # never switched off


async def test_a_refused_request_fails_the_task_at_once(world: World) -> None:
    world.sender.answers = [404]
    f = await flow(world)
    document = await f.arrive()
    (task,) = await f.tasks(document)
    assert task.status is TaskStatus.FAILED
    assert len(f.asked()) == 1


async def test_more_tasks_than_the_webhook_takes_wait_their_turn(world: World) -> None:
    f = await flow(world, max_open_tasks=1)
    first, second = await f.arrive(), await f.arrive()
    (task,) = await f.tasks(second)
    assert (task.status, task.deadline) == (TaskStatus.QUEUED, None)
    assert (await f.world.reload(second)).processing.nodes[Node.APPLY_RULES].deadline is None
    world.clock.advance(2 * MINUTE)
    (request,) = f.asked()
    await answer(f, request, {"status": "ok", "answer": "one"})
    await f.run()
    (task,) = await f.tasks(second)
    assert task.status is TaskStatus.OPEN
    assert task.deadline == builders.NOW + 7 * MINUTE  # its time starts when it is sent
    assert (await f.world.reload(first)).processing.nodes[Node.APPLY_RULES].outcome is Outcome.OK


async def test_more_room_lets_waiting_tasks_go(world: World) -> None:
    f = await flow(world, max_open_tasks=1)
    await f.arrive()
    second = await f.arrive()
    await world.webhooks.update(Actor(f.owner.id), f.webhook.id, max_open_tasks=2)
    await f.run()
    (task,) = await f.tasks(second)
    assert task.status is TaskStatus.OPEN and len(f.asked()) == 2


async def test_deleting_the_document_ends_its_tasks_and_frees_their_room(world: World) -> None:
    f = await flow(world, max_open_tasks=1)
    first, second = await f.arrive(), await f.arrive()
    await world.documents.delete(Actor(f.owner.id), first.id)
    async with world.uow() as uow:
        (cancelled,) = await uow.tasks.list_for_run(first.id, Node.APPLY_RULES, 1)
    assert cancelled.status is TaskStatus.CANCELLED
    with pytest.raises(ConflictError):  # the consumer learns it only now
        await answer(f, f.asked()[0], {"status": "ok", "answer": 1})
    await f.run()
    (task,) = await f.tasks(second)
    assert task.status is TaskStatus.OPEN and len(f.asked()) == 2


async def test_a_deleted_webhook_fails_the_tasks_waiting_for_it(world: World) -> None:
    f = await flow(world, max_open_tasks=1)
    first, second = await f.arrive(), await f.arrive()
    await world.webhooks.delete(Actor(f.owner.id), f.webhook.id)
    await f.run()
    (waiting,) = await f.tasks(second)
    assert waiting.status is TaskStatus.FAILED
    assert (await f.world.reload(second)).processing.nodes[Node.APPLY_RULES].outcome is (
        Outcome.UNCERTAIN
    )
    (open_,) = await f.tasks(first)
    assert open_.status is TaskStatus.OPEN  # runs to its deadline; an answer is still taken
    await answer(f, f.asked()[0], {"status": "ok", "answer": 1})
    await f.run()
    assert (await f.world.reload(first)).processing.nodes[Node.APPLY_RULES].outcome is Outcome.OK


async def test_a_template_body_sees_the_task(world: World) -> None:
    f = await flow(
        world,
        body=BodyFormat.TEMPLATE,
        body_template='{"ask": {{ title | json }}, "reply": {{ task.callback | json }}, '
        '"key": {{ task.token | json }}}',
    )
    document = await f.arrive()
    (request,) = f.asked()
    data = body_of(request)
    assert data["key"] == token_of(request)
    (task,) = await f.tasks(document)
    assert data["reply"] == _result_link(world, task.id)


async def test_a_body_that_cannot_be_made_fails_the_task_at_once(world: World) -> None:
    f = await flow(world, body=BodyFormat.TEMPLATE, body_template='{"x": {{ title }}}')
    document = await f.arrive()
    (task,) = await f.tasks(document)
    assert task.status is TaskStatus.FAILED and f.asked() == []
    stored = await f.world.reload(document)
    assert stored.processing.nodes[Node.APPLY_RULES].outcome is Outcome.UNCERTAIN


async def test_without_a_public_url_no_task_can_be_sent(world: World) -> None:
    f = await flow(world)
    desk = TaskDesk(world.cipher, builders.TEMPLATES, links=builders.NO_LINKS)
    f.pipeline.replace_executor(Node.APPLY_RULES, Asking(desk, f.webhook.id))
    document = await f.arrive()
    (task,) = await f.tasks(document)
    assert task.status is TaskStatus.FAILED and task.reason is not None
    assert task.reason.code is ReasonCode.TASK_NO_PUBLIC_URL
