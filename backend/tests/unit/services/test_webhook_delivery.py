"""Delivering events to webhooks: who is told, signing, answers, repetition, switching off.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import base64
import hashlib
import hmac
import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from lekto.adapters.inbound.rest.schemas.outgoing import EventBody
from lekto.core.domain.codes import Code, codes_to_json
from lekto.core.domain.documents import Document, RuleReview
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    TooManyAttemptsError,
)
from lekto.core.domain.events import (
    ClassifierTrained,
    DateReached,
    DocumentDeleted,
    DocumentFiled,
    DocumentReceived,
    DocumentUpdated,
    LaneChanged,
    ReviewRequired,
)
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.ids import DocumentId, RuleId, WebhookId, new_id
from lekto.core.domain.jobs import Job, JobStatus
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.locations import Box
from lekto.core.domain.master_data import Contact, DocumentType
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import AskWebhook, Trigger
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.domain.webhooks import (
    RULE_SEND,
    TEST_EVENT,
    BodyFormat,
    DeliveryOutcome,
    ModelCallKind,
    ModelCallRole,
    Webhook,
    WebhookDelivery,
)
from lekto.core.ports.webhook_sender import REFUSED, WebhookRequest
from lekto.core.services import _jobs
from lekto.core.services._push_queue import PUSH_JOB
from lekto.core.services.objects import codes_key
from lekto.core.services.webhooks import DELIVER_JOB, WebhookDeliveryService, delivery
from lekto.core.services.webhooks.delivery import queue_rule_send
from lekto.core.services.webhooks.management import serving_model_call
from tests import builders
from tests.builders import NOW, UNCERTAIN
from tests.unit.services.rules_support import channel_api, definition, rule_world
from tests.unit.services.support import World

URL = "http://n8n.lan:5678/webhook/lekto"


async def hook(world: World, owner: User, *types: str, url: str = URL) -> tuple[Webhook, str]:
    created = await world.webhooks.create(
        Actor(owner.id), name="n8n", url=url, event_types=types or ["*"]
    )
    assert created.secret is not None
    return created.webhook, created.secret


async def seed(
    world: World, owner: User, space: Space | None = None, *, green: bool = True
) -> Document:
    """A document of the owner; green, or still in processing."""
    space = space or await world.personal_space(owner)
    document = builders.processed(owner, space) if green else builders.document(owner, space)
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    return document


def lane_changed(document: Document) -> LaneChanged:
    return LaneChanged(occurred_at=NOW, document_id=document.id, old=None, new=Lane.GREEN)


def deliveries(world: World) -> list[Job]:
    return [j for j in world.database.jobs.values() if j.kind == DELIVER_JOB]


async def log(world: World, webhook: Webhook) -> list[WebhookDelivery]:
    async with world.uow() as uow:
        rows = await uow.webhooks.deliveries(webhook.id)
    # Ids order only to the millisecond.
    return sorted(rows, key=lambda row: (row.started_at, row.attempt))


async def run_all(service: WebhookDeliveryService) -> int:
    return await builders.drain(service)


# --- fan-out ------------------------------------------------------------------------------------


async def test_an_event_is_queued_for_each_webhook_that_wants_its_type(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    await hook(world, user, "document.lane_changed")
    await hook(world, user)  # all types
    await hook(world, user, "document.updated")
    off, _ = await hook(world, user)
    await world.webhooks.update(Actor(user.id), off.id, active=False)
    await world.webhook_delivery().on_event(lane_changed(document))
    assert len(deliveries(world)) == 2


async def test_only_those_who_may_read_the_document_are_told(world: World) -> None:
    owner, friend, stranger = await world.user(), await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(friend.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    in_shared = await seed(world, owner, shared)
    private = await seed(world, owner)
    yellow = await seed(world, owner, shared, green=False)
    service = world.webhook_delivery()
    await hook(world, owner)
    await hook(world, friend)
    await hook(world, stranger)

    await service.on_event(lane_changed(in_shared))  # owner and friend
    assert len(deliveries(world)) == 2
    await service.on_event(lane_changed(private))  # owner only
    assert len(deliveries(world)) == 3
    await service.on_event(lane_changed(yellow))  # not green: owner only
    assert len(deliveries(world)) == 4


async def test_the_review_of_a_green_document_is_told_only_to_its_editors(
    world: World,
) -> None:
    """A friend who reads the shared space keeps its green document under a rule's review, but
    hears neither its `document.review_required` nor its `document.confirmed`; the owner, who
    edits it, hears both. Of a yellow document a reader hears nothing: a reader has green
    documents only within reach. A friend who edits hears no more once only reading when the
    request goes."""
    owner, friend, editor = await world.user(), await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(friend.id, SpaceRole.READ)
    shared.set_member(editor.id, SpaceRole.EDIT)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    green = await seed(world, owner, shared)
    yellow = builders.processed(owner, shared, {Node.JUDGE: UNCERTAIN})
    async with world.uow() as uow:
        await uow.documents.add(yellow)
        await uow.commit()
    green.ask_review([RuleReview(written("check").by_rule("Audit"), RuleId(new_id()), 1, NOW)], NOW)
    green.confirm_review(NOW)
    review_required, confirmed = green.pull_events()
    hooks = {user.id: (await hook(world, user))[0] for user in (owner, friend, editor)}
    service = world.webhook_delivery()

    for event in (
        review_required,
        confirmed,
        ReviewRequired(occurred_at=NOW, document_id=yellow.id, lane=Lane.YELLOW),
    ):
        await service.on_event(event)
    told = sorted((job.payload["webhook_id"], job.payload["type"]) for job in deliveries(world))
    assert told == sorted(
        (str(hooks[user.id].id), event.type)
        for user in (owner, editor)
        for event in (review_required, confirmed, review_required)
    )
    await service.on_event(lane_changed(green))  # other events as before: the friend too
    assert len(deliveries(world)) == 9

    await world.spaces.set_member(Actor(owner.id), shared.id, editor.id, SpaceRole.READ)
    assert await run_all(service) == 9
    dropped = [
        (row.event_type, row.document_id)
        for row in await log(world, hooks[editor.id])
        if row.outcome is DeliveryOutcome.DROPPED
    ]
    assert sorted(dropped) == sorted(
        [
            (review_required.type, green.id),
            (confirmed.type, green.id),
            (review_required.type, yellow.id),
        ]
    )


async def test_a_resubmission_is_told_only_to_its_editors(world: World) -> None:
    """A friend who reads the shared space hears neither `document.updated` of a changed
    resubmission nor `document.date_reached` of its day; the owner, who edits it, hears both.
    Of the retention date's day and of another change both hear."""
    owner, friend = await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(friend.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    green = await seed(world, owner, shared)
    green.resubmit(Resubmission(day=NOW.date(), note="Frist", at=NOW, by=owner.id), NOW)
    (changed,) = green.pull_events()
    day = NOW.date()
    reached = DateReached(occurred_at=NOW, document_id=green.id, date="resubmission", day=day)
    kept = DateReached(occurred_at=NOW, document_id=green.id, date="retention", day=day)
    titled = DocumentUpdated(occurred_at=NOW, document_id=green.id, fields=("title",))
    hooks = {user.id: (await hook(world, user))[0] for user in (owner, friend)}
    service = world.webhook_delivery()

    for event in (changed, reached, kept, titled):
        await service.on_event(event)
    told = sorted((job.payload["webhook_id"], job.payload["event_id"]) for job in deliveries(world))
    assert told == sorted(
        [
            *((str(hooks[owner.id].id), str(event.id)) for event in (changed, reached)),
            *(
                (str(hooks[user.id].id), str(event.id))
                for user in (owner, friend)
                for event in (kept, titled)
            ),
        ]
    )


async def test_a_full_body_carries_no_resubmission(world: World) -> None:
    """Neither for its editor nor for its reader: the full body shows no resubmission."""
    owner, reader = await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(reader.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    document = await seed(world, owner, shared)
    day = NOW.date() + timedelta(days=7)
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.resubmit(Resubmission(day=day, note="Frist", at=NOW, by=owner.id), NOW)
        await uow.documents.update(stored)
        await uow.commit()
    for user in (owner, reader):
        await world.webhooks.create(
            Actor(user.id),
            name="HA",
            url=URL,
            event_types=["*"],
            signed=False,
            body=BodyFormat.FULL,
        )
    service = world.webhook_delivery()
    await queue(world, document, service)
    await run_all(service)
    bodies = [request.body.decode() for request in world.sender.requests]
    assert len(bodies) == 2
    assert not [body for body in bodies if day.isoformat() in body or "Frist" in body]


async def test_a_relation_is_told_only_to_who_reads_both_documents(world: World) -> None:
    """The friend reads the shared invoice, not the owner's private reminder that refers to it:
    neither end's `document.updated` with `relations` reaches the friend's webhook, at the
    fan-out or, after losing access to the other end, at delivery."""
    owner, friend = await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(friend.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    invoice, reminder = await seed(world, owner, shared), await seed(world, owner)
    service = world.webhook_delivery()
    mine, _ = await hook(world, owner)
    await hook(world, friend)

    def related(document: Document, other: Document) -> DocumentUpdated:
        return DocumentUpdated(
            occurred_at=NOW, document_id=document.id, fields=("relations",), related=other.id
        )

    await service.on_event(related(invoice, reminder))
    await service.on_event(related(reminder, invoice))
    assert {str(job.payload["webhook_id"]) for job in deliveries(world)} == {str(mine.id)}
    assert {job.payload["related_id"] for job in deliveries(world)} == {
        str(reminder.id),
        str(invoice.id),
    }

    # A letter in a second shared space refers to the invoice: the friend reads both and is
    # told, until they lose the invoice's space; the letter they still read.
    other = builders.space(owner, "other")
    other.set_member(friend.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(other)
        await uow.commit()
    letter = await seed(world, owner, other)
    await service.on_event(related(letter, invoice))
    assert len(deliveries(world)) == 4
    await world.spaces.remove_member(Actor(owner.id), shared.id, friend.id)
    await run_all(service)
    (row,) = await log_of(world, friend)
    assert (row.outcome, row.document_id) == (DeliveryOutcome.DROPPED, letter.id)


async def log_of(world: World, user: User) -> list[WebhookDelivery]:
    async with world.uow() as uow:
        hooks = [item for item in await uow.webhooks.list_all() if item.owner_id == user.id]
    return [row for item in hooks for row in await log(world, item)]


async def test_an_admins_webhooks_report_their_reach_only(world: World) -> None:
    """Admins read everything, but their webhooks report only what they reach
    as a user: their own documents and green ones in their spaces and shares."""
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    shared = builders.space(user, "shared")
    shared.set_member(admin.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    foreign = await seed(world, user)
    in_share = await seed(world, user, shared)
    unfinished = await seed(world, user, shared, green=False)
    own = await seed(world, admin)
    webhook, _ = await hook(world, admin)
    service = world.webhook_delivery()
    for document in (foreign, in_share, unfinished, own):
        await service.on_event(lane_changed(document))
    queued = {job.payload["document_id"] for job in deliveries(world)}
    assert queued == {str(in_share.id), str(own.id)}

    # A deletion is reported to the readers named in the event only: no admin was named.
    await service.on_event(DocumentDeleted(occurred_at=NOW, document_id=foreign.id, readers=()))
    assert len(deliveries(world)) == 2

    # The rights are checked again when sending: still the reach, although the admin may
    # read the document.
    await world.spaces.remove_member(Actor(user.id), shared.id, admin.id)
    assert await run_all(service) == 2
    rows = await log(world, webhook)
    dropped = [row.document_id for row in rows if row.outcome is DeliveryOutcome.DROPPED]
    assert dropped == [in_share.id]


async def test_a_deactivated_owner_is_not_told(world: World) -> None:
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    document = await seed(world, user)
    await hook(world, user)
    await world.users.update(Actor(admin.id), user.id, active=False)
    await world.webhook_delivery().on_event(lane_changed(document))
    assert deliveries(world) == []


async def test_filed_is_skipped_while_the_document_has_no_lane(world: World) -> None:
    user = await world.user()
    await hook(world, user, "document.filed")
    service = world.webhook_delivery()
    space = await world.personal_space(user)
    early = await seed(world, user, green=False)
    await service.on_event(DocumentFiled(occurred_at=NOW, document_id=early.id, space_id=space.id))
    assert deliveries(world) == []
    done = await seed(world, user)
    await service.on_event(DocumentFiled(occurred_at=NOW, document_id=done.id, space_id=space.id))
    assert len(deliveries(world)) == 1


async def test_a_deleted_document_is_reported_to_the_readers_named_in_the_event(
    world: World,
) -> None:
    owner, friend, stranger = await world.user(), await world.user(), await world.user()
    for user in (owner, friend, stranger):
        await hook(world, user, "document.deleted")
    gone = DocumentId(new_id())
    await world.webhook_delivery().on_event(
        DocumentDeleted(
            occurred_at=NOW,
            document_id=gone,
            readers=(owner.id, friend.id),
        )
    )
    assert len(deliveries(world)) == 2


async def test_an_event_delivered_twice_queues_one_job(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    await hook(world, user)
    service = world.webhook_delivery()
    event = lane_changed(document)
    await service.on_event(event)
    await service.on_event(event)
    assert len(deliveries(world)) == 1


async def test_events_without_a_document_or_for_a_vanished_one_queue_nothing(
    world: World,
) -> None:
    user = await world.user()
    await hook(world, user)
    service = world.webhook_delivery()
    await service.on_event(DocumentReceived(occurred_at=NOW, document_id=DocumentId(new_id())))
    # An event of no document (for the admins' streams) is none for webhooks.
    await service.on_event(ClassifierTrained(occurred_at=NOW, number=1, examples=3))
    assert deliveries(world) == []


# --- delivery -----------------------------------------------------------------------------------


def expected_signature(secret: str, request: WebhookRequest) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    message = request.headers["webhook-id"], request.headers["webhook-timestamp"]
    content = f"{message[0]}.{message[1]}.".encode() + request.body
    return "v1," + base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()


async def queue(world: World, document: Document, service: WebhookDeliveryService) -> LaneChanged:
    event = lane_changed(document)
    await service.on_event(event)
    return event


async def test_a_concurrent_change_while_the_job_is_held_runs_it_again_later(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deadlock fails the attempt like any error: the delivery runs again by the retry, not
    left running until its lease runs out."""
    user = await world.user()
    document = await seed(world, user)
    await hook(world, user)
    service = world.webhook_delivery()
    await queue(world, document, service)

    async def deadlock(*args: object) -> None:
        raise ConcurrencyError("deadlock")

    monkeypatch.setattr(service, "_attempt", deadlock)
    assert await service.run_next_job()
    (job,) = [job for job in world.database.jobs.values() if job.kind == DELIVER_JOB]
    assert job.status is JobStatus.QUEUED and "deadlock" in (job.last_error or "")
    assert job.run_at > world.clock.now()


async def test_a_delivery_is_signed_sent_and_logged(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    webhook, secret = await hook(world, user)
    service = world.webhook_delivery()
    event = await queue(world, document, service)

    assert await service.run_next_job()
    (request,) = world.sender.requests
    assert request.url == URL
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["webhook-id"] == str(event.id)
    assert request.headers["webhook-signature"] == expected_signature(secret, request)
    assert json.loads(request.body) == {
        "id": str(event.id),
        "type": "document.lane_changed",
        "occurred_at": "2026-10-06T12:00:00Z",
        "document_id": str(document.id),
    }
    (row,) = await log(world, webhook)
    assert (row.outcome, row.status_code, row.attempt) == (DeliveryOutcome.DELIVERED, 200, 1)
    assert row.event_id == event.id and row.document_id == document.id
    assert [j.status for j in deliveries(world)] == [JobStatus.DONE]
    assert not await service.run_next_job()


async def test_the_result_is_stored_however_often_the_webhook_changed_meanwhile(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As every job's result (`JobRunner.storing`): read again while the claim holds."""
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery()
    await queue(world, document, service)
    row, conflicts = delivery._row, 4

    def changed_meanwhile(*args: Any) -> WebhookDelivery:
        nonlocal conflicts
        if conflicts:
            conflicts -= 1
            raise ConcurrencyError("the webhook changed meanwhile")
        return row(*args)

    async def at_once(attempt: int) -> None:
        return None

    monkeypatch.setattr(delivery, "_row", changed_meanwhile)
    monkeypatch.setattr(_jobs, "_backoff", at_once)

    assert await service.run_next_job()
    assert len(world.sender.requests) == 1
    (logged,) = await log(world, webhook)
    assert logged.outcome is DeliveryOutcome.DELIVERED
    assert [j.status for j in deliveries(world)] == [JobStatus.DONE]


async def test_a_renewed_secret_signs_next_to_the_new_one_during_the_grace_period(
    world: World,
) -> None:
    user = await world.user()
    document = await seed(world, user)
    webhook, old = await hook(world, user)
    new = (await world.webhooks.renew_secret(Actor(user.id), webhook.id)).secret
    assert new is not None
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    request = world.sender.requests[0]
    assert request.headers["webhook-signature"] == " ".join(
        expected_signature(secret, request) for secret in (new, old)
    )
    # After the grace period only the new one signs.
    world.clock.advance(timedelta(hours=25))
    await queue(world, document, service)
    await service.run_next_job()
    request = world.sender.requests[1]
    assert request.headers["webhook-signature"] == expected_signature(new, request)


@pytest.mark.parametrize("status", [500, 503, 408, 425, 429, "unreachable"])
async def test_temporary_failures_are_repeated_with_a_growing_delay(
    world: World, status: int | str
) -> None:
    world.sender.answers = [status, status, 204]
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery()
    await queue(world, document, service)

    await service.run_next_job()
    assert not await service.run_next_job()  # waits for the retry
    world.clock.advance(timedelta(seconds=30))
    await service.run_next_job()
    world.clock.advance(timedelta(seconds=59))
    assert not await service.run_next_job()
    world.clock.advance(timedelta(seconds=1))  # 60 s after the second failure
    await service.run_next_job()

    rows = await log(world, webhook)
    assert [(r.attempt, r.outcome) for r in rows] == [
        (1, DeliveryOutcome.RETRYING),
        (2, DeliveryOutcome.RETRYING),
        (3, DeliveryOutcome.DELIVERED),
    ]
    assert rows[0].next_attempt_at == NOW + timedelta(seconds=30)
    assert rows[1].next_attempt_at == NOW + timedelta(seconds=30 + 60)
    assert rows[0].status_code == (None if status == "unreachable" else status)
    assert (rows[0].error is not None) == (status == "unreachable")


async def test_it_gives_up_after_the_last_attempt(world: World) -> None:
    world.sender.answers = [500]
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery(webhook_max_attempts=3)
    await queue(world, document, service)
    for _ in range(3):
        await service.run_next_job()
        world.clock.advance(timedelta(hours=2))
    assert not await service.run_next_job()
    assert [r.outcome for r in await log(world, webhook)] == [
        DeliveryOutcome.RETRYING,
        DeliveryOutcome.RETRYING,
        DeliveryOutcome.GAVE_UP,
    ]
    assert len(world.sender.requests) == 3
    assert (await world.webhooks.get(Actor(user.id), webhook.id)).failed_streak == 1


@pytest.mark.parametrize("status", [301, 302, 400, 401, 404, 410, 422])
async def test_redirects_and_client_errors_are_final(world: World, status: int) -> None:
    world.sender.answers = [status]
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    world.clock.advance(timedelta(days=1))
    assert not await service.run_next_job()
    (row,) = await log(world, webhook)
    assert (row.outcome, row.status_code) == (DeliveryOutcome.GAVE_UP, status)
    assert len(world.sender.requests) == 1


async def test_a_webhook_is_switched_off_after_repeated_failures_and_success_resets(
    world: World,
) -> None:
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery(webhook_disable_after=3)

    async def deliver(answer: int) -> None:
        world.sender.answers = [answer]
        await service.on_event(lane_changed(document))
        await service.run_next_job()

    await deliver(404)
    await deliver(404)
    await deliver(200)  # resets the count
    assert (await world.webhooks.get(Actor(user.id), webhook.id)).failed_streak == 0
    await deliver(404)
    await deliver(404)
    assert (await world.webhooks.get(Actor(user.id), webhook.id)).active
    await deliver(404)
    off = await world.webhooks.get(Actor(user.id), webhook.id)
    assert (off.active, off.disabled_reason, off.failed_streak) == (
        False,
        because(ReasonCode.WEBHOOK_FAILING),
        3,
    )
    # Its owner hears of it (web push), once.
    (notice,) = [j for j in world.database.jobs.values() if j.kind == PUSH_JOB]
    assert notice.payload == {
        "user_id": str(user.id),
        "kind": "webhook_disabled",
        "params": {"webhook_id": str(webhook.id), "name": webhook.name},
    }
    # Switched off: nothing is queued any more.
    before = len(deliveries(world))
    await service.on_event(lane_changed(document))
    assert len(deliveries(world)) == before


async def test_a_webhook_that_takes_tasks_is_never_switched_off(world: World) -> None:
    """Its events give up one by one; it goes on serving its model call and the rule that asks
    it."""
    r = await rule_world(world)
    admin = r.admin
    document = await seed(world, admin)
    asked, _ = await hook(world, admin)
    ask = AskWebhook("flow", asked.id)
    await r.personal_rule(
        admin, definition("Fragen", channel_api(), ask, triggers=[Trigger.INGEST])
    )
    role = ModelCallRole(ModelCallKind.PROPOSE, timedelta(minutes=10))
    created = await world.webhooks.create(
        Actor(admin.id), name="agent", url=URL, event_types=["*"], model_call=role
    )
    model = created.webhook
    events_only, _ = await hook(world, admin)
    service = world.webhook_delivery(webhook_disable_after=3)
    world.sender.answers = lambda request: 404
    for _ in range(4):
        await service.on_event(lane_changed(document))
        while await service.run_next_job():
            pass
    async with world.uow() as uow:
        states = {
            item.id: (item.active, item.failed_streak) for item in await uow.webhooks.list_all()
        }
        serving = await serving_model_call(uow, ModelCallKind.PROPOSE)
    assert states[asked.id] == (True, 4)
    assert states[model.id] == (True, 4)
    assert states[events_only.id] == (False, 3)  # switched off as before, then sent nothing
    assert serving is not None and serving.id == model.id


async def test_own_headers_go_with_the_request_and_an_unsigned_one_has_no_signature(
    world: World,
) -> None:
    user = await world.user()
    document = await seed(world, user)
    created = await world.webhooks.create(
        Actor(user.id),
        name="HA",
        url=URL,
        event_types=["*"],
        signed=False,
        headers=[("Authorization", "Bearer t0ken"), ("User-Agent", "Mine")],
    )
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    request = world.sender.requests[0]
    assert request.headers["Authorization"] == "Bearer t0ken"
    assert request.headers["User-Agent"] == "Mine"
    assert request.headers["Content-Type"] == "application/json"
    assert {"webhook-id", "webhook-timestamp"} <= set(request.headers)
    assert "webhook-signature" not in request.headers
    assert [row.outcome for row in await log(world, created.webhook)] == [DeliveryOutcome.DELIVERED]


async def test_header_values_that_cannot_be_decrypted_give_up_without_sending(
    world: World,
) -> None:
    user = await world.user()
    document = await seed(world, user)
    created = await world.webhooks.create(
        Actor(user.id), name="HA", url=URL, event_types=["*"], headers=[("X-Token", "a")]
    )
    async with world.uow() as uow:
        webhook = await uow.webhooks.get(created.webhook.id)
        webhook.encrypted_headers = b"garbage"
        await uow.webhooks.update(webhook)
        await uow.commit()
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    assert world.sender.requests == []
    (row,) = await log(world, created.webhook)
    assert row.outcome is DeliveryOutcome.GAVE_UP and "header values" in (row.error or "")


async def described(world: World, owner: User) -> Document:
    """A green document of the owner with a contact, a type and an amount."""
    contact = Contact.create(name="Stadtwerke", now=NOW)
    kind = DocumentType.create(name="Rechnung", now=NOW)
    amount = FieldDefinition.create(
        name="Betrag", data_type=FieldType.AMOUNT, document_type_ids=[kind.id], now=NOW
    )
    document = builders.processed(owner, await world.personal_space(owner))
    document.title = "Strom März"
    document.contact_id, document.document_type_id = contact.id, kind.id
    document.fields = {amount.id: Money(Decimal("120.50"), "EUR")}
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.document_types.add(kind)
        await uow.fields.add(amount)
        await uow.documents.add(document)
        await uow.commit()
    return document


async def test_a_full_body_carries_the_document_as_it_is(world: World) -> None:
    user = await world.user()
    document = await described(world, user)
    await world.webhooks.create(
        Actor(user.id), name="HA", url=URL, event_types=["*"], signed=False, body=BodyFormat.FULL
    )
    service = world.webhook_delivery()
    event = await queue(world, document, service)
    await service.run_next_job()
    body = json.loads(world.sender.requests[0].body)
    assert body["id"] == str(event.id) and body["document_id"] == str(document.id)
    shown = body["document"]
    assert shown["title"] == "Strom März"
    assert shown["contact"]["name"] == "Stadtwerke"
    assert shown["document_type"]["name"] == "Rechnung"
    assert shown["fields"] == {"betrag": {"amount": "120.50", "currency": "EUR"}}
    assert shown["lane"] == "green"
    assert shown["link"] == f"https://lekto.example.org/ui/documents/{document.id}"
    EventBody.model_validate(body)  # as the contract describes it


async def test_a_template_body_is_what_the_template_makes(world: World) -> None:
    user = await world.user()
    document = await described(world, user)
    template = (
        '{"message": {{ title | json }}, "amount": {{ field.betrag.amount | json }}, '
        '"from": {{ contact | json }}, "event": {{ event.type | json }}, '
        '"topic": {{ topic | default: nil | json }}, "open": {{ link | json }}}'
    )
    await world.webhooks.create(
        Actor(user.id),
        name="HA",
        url=URL,
        event_types=["*"],
        signed=False,
        body=BodyFormat.TEMPLATE,
        body_template=template,
    )
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    assert json.loads(world.sender.requests[0].body) == {
        "message": "Strom März",
        "amount": "120.50",
        "from": "Stadtwerke",
        "event": "document.lane_changed",
        "topic": None,
        "open": f"https://lekto.example.org/ui/documents/{document.id}",
    }


async def test_a_template_body_shows_the_resubmission_only_to_an_editor(world: World) -> None:
    owner, reader = await world.user(), await world.user()
    document = await described(world, owner)
    shared = builders.space(owner, "shared")
    shared.set_member(reader.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        stored = await uow.documents.get(document.id)
        stored.space_id = shared.id
        stored.resubmit(Resubmission(day=NOW.date(), note="Frist", at=NOW, by=owner.id), NOW)
        await uow.documents.update(stored)
        await uow.commit()
    template = (
        '{"day": {{ resubmission | default: nil | json }}, '
        '"note": {{ resubmission_note | default: nil | json }}}'
    )
    for user in (owner, reader):
        await world.webhooks.create(
            Actor(user.id),
            name="HA",
            url=URL,
            event_types=["*"],
            signed=False,
            body=BodyFormat.TEMPLATE,
            body_template=template,
        )
    service = world.webhook_delivery()
    await queue(world, document, service)
    while await service.run_next_job():
        pass
    bodies = sorted(
        (json.loads(request.body) for request in world.sender.requests),
        key=lambda body: body["day"] or "",
    )
    assert bodies == [{"day": None, "note": None}, {"day": NOW.date().isoformat(), "note": "Frist"}]


async def test_a_template_body_writes_the_codes_on_the_pages(world: World) -> None:
    """`facts.girocode` in a webhook's template, read from the store before the delivery's
    transaction, not within it."""
    user = await world.user()
    document = await described(world, user)
    giro = Code(
        page=1,
        format="QR Code",
        text="BCD\n002\n1\nSCT\n\nStadtwerke\nDE89370400440532013000\nEUR84.20\n\n\nStrom",
        box=Box(0.1, 0.1, 0.1, 0.1),
    )
    await world.object_store.put(
        codes_key(document.id),
        json.dumps(codes_to_json([giro])).encode(),
        content_type="application/json",
    )
    await world.webhooks.create(
        Actor(user.id),
        name="HA",
        url=URL,
        event_types=["*"],
        signed=False,
        body=BodyFormat.TEMPLATE,
        body_template='{"iban": {{ facts.girocode.iban | json }}}',
    )
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    assert json.loads(world.sender.requests[0].body) == {"iban": "DE89370400440532013000"}


async def test_a_field_renamed_is_renamed_in_the_template_and_not_deleted_while_used(
    world: World,
) -> None:
    """As in title patterns and rules: renaming a field rewrites a webhook's template that
    uses it; deleting it is refused while one does."""
    user, admin = await world.user(), await world.user(role=Role.ADMIN)
    document = await described(world, user)
    async with world.uow() as uow:
        (amount,) = await uow.fields.list_all()
    template = '{"amount": {{ field.betrag.amount | json }}, "betrag": {{ title | json }}}'
    created = await world.webhooks.create(
        Actor(user.id),
        name="HA",
        url=URL,
        event_types=["*"],
        signed=False,
        body=BodyFormat.TEMPLATE,
        body_template=template,
    )
    other = await world.webhooks.create(
        Actor(user.id),
        name="Andere",
        url=URL,
        event_types=["*"],
        body=BodyFormat.TEMPLATE,
        body_template='{"title": {{ title | json }}}',
    )
    await world.master_data.change_field(Actor(admin.id), amount.id, name="Summe")
    async with world.uow() as uow:
        renamed = await uow.webhooks.get(created.webhook.id)
        untouched = await uow.webhooks.get(other.webhook.id)
    assert renamed.body_template == (
        '{"amount": {{ field.summe.amount | json }}, "betrag": {{ title | json }}}'
    )
    assert untouched.body_template == '{"title": {{ title | json }}}'
    service = world.webhook_delivery()
    await queue(world, document, service)
    while await service.run_next_job():
        pass
    bodies = [json.loads(request.body) for request in world.sender.requests]
    assert {"amount": "120.50", "betrag": "Strom März"} in bodies
    async with world.uow() as uow:  # no document has a value of it any more
        stored = await uow.documents.get(document.id)
        stored.fields = {}
        await uow.documents.update(stored)
        await uow.commit()
    with pytest.raises(
        ConflictError, match=r"field\.summe is used by the templates of the webhooks 'HA'"
    ):
        await world.master_data.delete_field(Actor(admin.id), amount.id)


@pytest.mark.parametrize(
    ("template", "error"),
    [
        ('{"t": {{ topic | json }}}', "the template writes a missing value: topic"),
        ('{"t": {{ title }}}', "the template does not make JSON"),
    ],
)
async def test_a_template_that_makes_no_json_gives_up_without_sending(
    world: World, template: str, error: str
) -> None:
    user = await world.user()
    document = await described(world, user)
    created = await world.webhooks.create(
        Actor(user.id),
        name="HA",
        url=URL,
        event_types=["*"],
        body=BodyFormat.TEMPLATE,
        body_template=template,
    )
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    assert world.sender.requests == []
    (row,) = await log(world, created.webhook)
    assert row.outcome is DeliveryOutcome.GAVE_UP
    assert (row.error or "").startswith(error)


async def test_a_rule_s_request_names_the_rule(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    thin = (
        await world.webhooks.create(Actor(user.id), name="thin", url=URL, event_types=[])
    ).webhook
    templated = (
        await world.webhooks.create(
            Actor(user.id),
            name="template",
            url=URL,
            event_types=[],
            body=BodyFormat.TEMPLATE,
            body_template='{"by": {{ rule.name | json }}, "type": {{ event.type | json }}}',
        )
    ).webhook
    rule: JsonObject = {"id": "r1", "name": "Notify"}
    async with world.uow() as uow:
        for webhook in (thin, templated):
            await queue_rule_send(
                uow, webhook_id=webhook.id, document_id=document.id, rule=rule, now=NOW
            )
        await uow.commit()
    service = world.webhook_delivery()
    await run_all(service)
    bodies = sorted(
        (json.loads(request.body) for request in world.sender.requests), key=lambda body: len(body)
    )
    assert bodies[0] == {"by": "Notify", "type": RULE_SEND}
    assert bodies[1]["rule"] == rule and bodies[1]["type"] == RULE_SEND
    assert bodies[1]["document_id"] == str(document.id)


# --- rights at the time of the attempt ----------------------------------------------------------


async def test_a_lost_right_drops_the_delivery_without_sending(world: World) -> None:
    owner, friend = await world.user(), await world.user()
    shared = builders.space(owner, "shared")
    shared.set_member(friend.id, SpaceRole.READ)
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        await uow.commit()
    document = await seed(world, owner, shared)
    webhook, _ = await hook(world, friend)
    service = world.webhook_delivery()
    await queue(world, document, service)
    await world.spaces.remove_member(Actor(owner.id), shared.id, friend.id)

    assert await service.run_next_job()
    assert world.sender.requests == []
    (row,) = await log(world, webhook)
    assert (row.outcome, row.status_code) == (DeliveryOutcome.DROPPED, None)
    assert row.error == "the document is not available to the owner"
    assert (await world.webhooks.get(Actor(friend.id), webhook.id)).failed_streak == 0
    assert not await service.run_next_job()


async def test_a_switched_off_webhook_or_deactivated_owner_or_vanished_document_is_dropped(
    world: World,
) -> None:
    admin = await world.user(role=Role.ADMIN)
    a, b, c = await world.user(), await world.user(), await world.user()
    service = world.webhook_delivery()
    docs, hooks = [], []
    for owner in (a, b, c):
        document = await seed(world, owner)
        docs.append(document)
        hooks.append((await hook(world, owner))[0])
        await queue(world, document, service)
    await world.webhooks.update(Actor(a.id), hooks[0].id, active=False)
    await world.users.update(Actor(admin.id), b.id, active=False)
    async with world.uow() as uow:
        await uow.documents.remove(docs[2].id)
        await uow.commit()

    assert await run_all(service) == 3
    assert world.sender.requests == []
    rows = [(await log(world, h))[0] for h in hooks]
    assert [row.error for row in rows] == [
        "the webhook is switched off",
        "the owner's account is not active",
        "the document is not available to the owner",
    ]
    # With their codes, for clients that say them in their language.
    assert [row.reason for row in rows] == [
        because(ReasonCode.DELIVERY_WEBHOOK_OFF),
        because(ReasonCode.DELIVERY_OWNER_INACTIVE),
        because(ReasonCode.DELIVERY_DOCUMENT_UNAVAILABLE),
    ]


async def test_a_deleted_webhook_ends_its_queued_deliveries(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    service = world.webhook_delivery()
    await queue(world, document, service)
    await world.webhooks.delete(Actor(user.id), webhook.id)
    assert await service.run_next_job()
    assert world.sender.requests == []
    assert [j.status for j in deliveries(world)] == [JobStatus.DONE]


async def test_a_deleted_document_is_delivered_without_checking_the_rights_again(
    world: World,
) -> None:
    user = await world.user()
    webhook, _ = await hook(world, user, "document.deleted")
    service = world.webhook_delivery()
    document_id = DocumentId(new_id())
    await service.on_event(
        DocumentDeleted(occurred_at=NOW, document_id=document_id, readers=(user.id,))
    )
    await service.run_next_job()
    (row,) = await log(world, webhook)
    assert row.outcome is DeliveryOutcome.DELIVERED and row.document_id == document_id


async def test_an_unusable_secret_gives_up(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    webhook, _ = await hook(world, user)
    async with world.uow() as uow:
        stored = await uow.webhooks.get(webhook.id)
        stored.encrypted_secret = b"garbage" * 8
        await uow.webhooks.update(stored)
        await uow.commit()
    service = world.webhook_delivery()
    await queue(world, document, service)
    await service.run_next_job()
    (row,) = await log(world, webhook)
    assert row.outcome is DeliveryOutcome.GAVE_UP and "secret" in (row.error or "")
    assert world.sender.requests == []


# --- the own network ----------------------------------------------------------------------------


async def demote(world: World, user: User) -> None:
    async with world.uow() as uow:
        await uow.users.update(replace(await uow.users.get(user.id), role=Role.USER))
        await uow.commit()


async def test_only_an_admins_webhook_may_reach_the_own_network(world: World) -> None:
    user, admin = await world.user(), await world.user(role=Role.ADMIN)
    document = await seed(world, admin)
    shared = await seed(world, user)
    await hook(world, admin, url="http://192.168.178.20/hook")
    await hook(world, user)
    service = world.webhook_delivery()
    await service.on_event(lane_changed(document))
    await service.on_event(lane_changed(shared))
    await run_all(service)
    sent = {request.url: request.private for request in world.sender.requests}
    assert sent == {"http://192.168.178.20/hook": True, URL: False}


async def test_a_target_in_the_own_network_is_dropped_once_its_owner_is_no_admin(
    world: World,
) -> None:
    owner = await world.user(role=Role.ADMIN)
    document = await seed(world, owner)
    webhook, _ = await hook(world, owner, url="http://192.168.178.20/hook")
    await demote(world, owner)
    service = world.webhook_delivery()
    await service.on_event(lane_changed(document))
    await run_all(service)
    (row,) = await log(world, webhook)
    assert (row.outcome, row.status_code, row.next_attempt_at) == (
        DeliveryOutcome.DROPPED,
        None,
        None,
    )
    assert row.error == REFUSED
    assert world.sender.requests == []
    assert all(job.status is JobStatus.DONE for job in deliveries(world))
    # Not a failure of the receiver: it does not count towards switching the webhook off.
    assert (await world.webhooks.get(Actor(owner.id), webhook.id)).failed_streak == 0
    test = await service.send_test(Actor(owner.id), webhook.id)
    assert test.outcome is DeliveryOutcome.DROPPED


# --- test request -------------------------------------------------------------------------------


async def test_the_test_request_is_sent_once_and_logged(world: World) -> None:
    user = await world.user()
    webhook, secret = await hook(world, user, "document.filed")
    service = world.webhook_delivery()
    row = await service.send_test(Actor(user.id), webhook.id)
    (request,) = world.sender.requests
    assert json.loads(request.body)["type"] == TEST_EVENT
    assert json.loads(request.body)["document_id"] is None
    assert request.headers["webhook-signature"] == expected_signature(secret, request)
    assert (row.outcome, row.event_type, row.document_id) == (
        DeliveryOutcome.DELIVERED,
        TEST_EVENT,
        None,
    )
    assert await log(world, webhook) == [row]

    world.sender.answers = [500]
    failed = await service.send_test(Actor(user.id), webhook.id)
    assert (failed.outcome, failed.status_code, failed.next_attempt_at) == (
        DeliveryOutcome.GAVE_UP,
        500,
        None,
    )
    assert len(world.sender.requests) == 2  # no repetition
    assert (await world.webhooks.get(Actor(user.id), webhook.id)).failed_streak == 0


async def test_a_test_request_with_an_unusable_secret_is_logged_as_given_up(world: World) -> None:
    """Like a delivery, not a 500."""
    user = await world.user()
    webhook, _ = await hook(world, user)
    async with world.uow() as uow:
        stored = await uow.webhooks.get(webhook.id)
        stored.encrypted_secret = b"garbage" * 8
        await uow.webhooks.update(stored)
        await uow.commit()
    row = await world.webhook_delivery().send_test(Actor(user.id), webhook.id)
    assert row.outcome is DeliveryOutcome.GAVE_UP and "secret" in (row.error or "")
    assert world.sender.requests == []
    assert await log(world, webhook) == [row]


async def test_the_owner_and_admins_test_a_webhook(world: World) -> None:
    admin, owner, other = await world.user(role=Role.ADMIN), await world.user(), await world.user()
    webhook, _ = await hook(world, owner)
    service = world.webhook_delivery()
    with pytest.raises(NotFoundError):
        await service.send_test(Actor(other.id), webhook.id)
    with pytest.raises(NotFoundError):
        await service.send_test(Actor(owner.id), WebhookId(new_id()))
    assert world.sender.requests == []
    await service.send_test(Actor(admin.id), webhook.id)
    assert len(world.sender.requests) == 1


async def test_test_requests_are_limited_per_user_and_window(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, admin = await world.user(), await world.user(role=Role.ADMIN)
    webhook, _ = await hook(world, owner)
    policy = replace(builders.WEBHOOKS, test_requests=2, test_window=timedelta(minutes=1))
    service = world.webhook_delivery()
    monkeypatch.setattr(service, "_policy", policy)
    await service.send_test(Actor(owner.id), webhook.id)
    world.clock.advance(timedelta(seconds=20))
    await service.send_test(Actor(owner.id), webhook.id)
    with pytest.raises(TooManyAttemptsError) as refused:
        await service.send_test(Actor(owner.id), webhook.id)
    assert refused.value.retry_after == timedelta(seconds=40)
    assert len(world.sender.requests) == 2
    # Another user has a window of their own; an unknown webhook does not count.
    await service.send_test(Actor(admin.id), webhook.id)
    with pytest.raises(NotFoundError):
        await service.send_test(Actor(owner.id), WebhookId(new_id()))
    world.clock.advance(timedelta(seconds=40))
    await service.send_test(Actor(owner.id), webhook.id)
    assert len(world.sender.requests) == 4


async def test_a_date_reached_says_which_date_and_the_day(world: World) -> None:
    user = await world.user()
    document = await seed(world, user)
    await world.webhooks.create(
        Actor(user.id), name="HA", url=URL, event_types=["document.date_reached"], signed=False
    )
    await world.webhooks.create(
        Actor(user.id),
        name="Template",
        url=URL,
        event_types=["document.date_reached"],
        signed=False,
        body=BodyFormat.TEMPLATE,
        body_template='{"what": {{ event.date | json }}, "when": {{ event.day | json }}}',
    )
    service = world.webhook_delivery()
    event = DateReached(
        occurred_at=NOW, document_id=document.id, date="field.due", day=date(2026, 10, 7)
    )
    await service.on_event(event)
    await run_all(service)
    bodies = sorted((json.loads(request.body) for request in world.sender.requests), key=len)
    assert bodies[0] == {"what": "field.due", "when": "2026-10-07"}
    assert bodies[1] == {
        "id": str(event.id),
        "type": "document.date_reached",
        "occurred_at": bodies[1]["occurred_at"],
        "document_id": str(document.id),
        "date": "field.due",
        "day": "2026-10-07",
    }
    EventBody.model_validate(bodies[1])
