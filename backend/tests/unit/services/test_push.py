"""Notifications (web push): a document that comes to wait is told after a
quiet, many in one; what a person switched off is not told; a job given up reaches the admins.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import itertools
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakePushSender
from lekto.adapters.outbound.memory.push import FAKE_PUBLIC_KEY
from lekto.core.domain.documents import Document, DocumentChanges, RuleReview
from lekto.core.domain.events import ReviewRequired
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import RuleId, new_id
from lekto.core.domain.jobs import Job, JobStatus
from lekto.core.domain.pipeline import Node
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.push import PushDevice, PushKind, PushMessage
from lekto.core.domain.reasons import written
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from lekto.core.ports.push import PushOutcome
from lekto.core.services import _jobs
from lekto.core.services import push as push_module
from lekto.core.services._jobs import JobRunner
from lekto.core.services._push_queue import PUSH_DELAY, PUSH_JOB, queue_push
from lekto.core.services.inbox import in_inbox
from lekto.core.services.push import PushService
from tests import builders
from tests.builders import UNCERTAIN, Returns, incoming
from tests.contracts.push import AUTH
from tests.unit.services.support import World

_numbers = itertools.count()


def push(world: World, sender: FakePushSender) -> PushService:
    return PushService(world.uow, world.clock, sender, world.inbox, links=builders.LINKS)


async def with_device(world: World, service: PushService, user: User, number: int = 0) -> None:
    await service.register(
        Actor(user.id),
        endpoint=f"https://web.push.apple.com/device-{user.username}-{number}",
        p256dh=FAKE_PUBLIC_KEY,
        auth=AUTH,
        name="iPhone",
        locale="de",
    )


async def waiting(world: World, service: PushService, owner: User) -> Document:
    """A document of `owner` that comes to wait (yellow); the push service hears of it."""
    pipeline = world.pipeline({Node.JUDGE: Returns(UNCERTAIN)})
    content = f"%PDF-1.7 {next(_numbers)}".encode()
    received = await pipeline.receive(Actor(owner.id), incoming(content), filename="a.pdf")
    await world.drain(pipeline)
    for event in world.events():
        if isinstance(event, ReviewRequired) and event.document_id == received.id:
            await service.on_event(event)
    return await world.documents.get(Actor(owner.id), received.id)


async def told(world: World, service: PushService, sender: FakePushSender) -> list[PushMessage]:
    """Run what is due after the quiet; the messages sent meanwhile."""
    before = len(sender.sent)
    world.clock.advance(PUSH_DELAY)
    while await service.run_next_job():
        pass
    return [message for _, message in sender.sent[before:]]


async def test_a_document_that_comes_to_wait_is_told_after_the_quiet(world: World) -> None:
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    document = await waiting(world, service, owner)
    assert not await service.run_next_job()  # the quiet first
    (message,) = await told(world, service, sender)
    assert message.kind is PushKind.WAITING
    assert message.params == {"count": 1, "new": 1, "titles": [document.title]}
    assert message.url == f"/ui/documents/{document.id}"
    assert message.badge == 1
    assert await told(world, service, sender) == []  # nothing new since


async def test_a_green_document_a_rule_puts_up_for_review_is_told_as_waiting(
    world: World,
) -> None:
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    received = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 green"), filename="a.pdf"
    )
    await world.drain()
    async with world.uow() as uow:
        document = await uow.documents.get(received.id)
        review = RuleReview(written("check").by_rule("Audit"), RuleId(new_id()), 1, builders.NOW)
        document.ask_review([review], builders.NOW)
        (event,) = [e for e in document.pull_events() if isinstance(e, ReviewRequired)]
        await uow.documents.update(document)
        await uow.commit()
    await service.on_event(event)
    (message,) = await told(world, service, sender)
    assert (message.kind, message.params["new"]) == (PushKind.WAITING, 1)
    assert message.url == f"/ui/documents/{document.id}"


async def test_many_go_into_one_and_titles_can_stay_off_the_screen(world: World) -> None:
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    await service.set_preferences(
        Actor(owner.id), kinds=frozenset({PushKind.WAITING}), titles=False
    )
    for _ in range(4):
        await waiting(world, service, owner)
    (message,) = await told(world, service, sender)
    assert message.params == {"count": 4, "new": 4, "titles": []}
    assert message.url == "/ui/inbox"


async def test_nobody_is_told_who_switched_it_off_or_has_no_device(world: World) -> None:
    sender = FakePushSender()
    service = push(world, sender)
    quiet, deviceless = await world.user(), await world.user()
    await with_device(world, service, quiet)
    await service.set_preferences(Actor(quiet.id), kinds=frozenset(), titles=True)
    await waiting(world, service, quiet)
    await waiting(world, service, deviceless)
    assert await told(world, service, sender) == []
    assert [j for j in world.database.jobs.values() if j.kind == PUSH_JOB] == []


async def test_a_document_seen_and_deleted_meanwhile_is_not_told(world: World) -> None:
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    document = await waiting(world, service, owner)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    await world.documents.delete(Actor(owner.id), document.id)
    assert await told(world, service, sender) == []


async def test_a_document_confirmed_meanwhile_is_not_told(world: World) -> None:
    """Confirmed before the quiet ends, it no longer waits in the inbox."""
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    document = await waiting(world, service, owner)
    await world.pipeline().confirm(Actor(owner.id), document.id, DocumentChanges())
    assert await told(world, service, sender) == []


async def test_a_document_noted_while_the_notification_is_made_is_told_with_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Noting it changes the preferences the notification empties: read again, both are told."""
    sender = FakePushSender()
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    await waiting(world, service, owner)
    pipeline = world.pipeline({Node.JUDGE: Returns(UNCERTAIN)})
    late = await pipeline.receive(Actor(owner.id), incoming(b"%PDF-1.7 late"), filename="b.pdf")
    await world.drain(pipeline)
    (event,) = [
        item
        for item in world.events()
        if isinstance(item, ReviewRequired) and item.document_id == late.id
    ]
    pending = [event]
    real = in_inbox

    async def meanwhile(*args: Any, **kwargs: Any) -> Any:
        while pending:
            await service.on_event(pending.pop())
        return await real(*args, **kwargs)

    async def at_once(attempt: int) -> None:
        return None

    monkeypatch.setattr(push_module, "in_inbox", meanwhile)
    monkeypatch.setattr(_jobs, "_backoff", at_once)
    messages = await told(world, service, sender)
    assert messages[0].params["new"] == 2


async def test_a_notification_that_fails_runs_again_later(world: World) -> None:
    """Not in the worker's loop, running until its lease ends."""

    def broken(device: object, message: object) -> PushOutcome:
        raise RuntimeError("broken")

    sender = FakePushSender(broken)
    service = push(world, sender)
    owner = await world.user()
    await with_device(world, service, owner)
    await waiting(world, service, owner)
    assert await told(world, service, sender) != []
    (job,) = [
        job
        for job in world.database.jobs.values()
        if job.kind == PUSH_JOB and job.payload.get("kind") == PushKind.WAITING.value
    ]
    assert job.status is JobStatus.QUEUED
    assert job.last_error == "RuntimeError: broken"


async def test_a_given_up_job_reaches_who_manages_the_system_but_not_a_notifications_own(
    world: World,
) -> None:
    """The admins and the users whose role gives `manage:system`."""
    admin = await world.user(role=Role.ADMIN)
    await world.user()
    system, intake = await world.user(), await world.user()
    await world.roles.create(Actor(admin.id), "System", [TokenRight.MANAGE_SYSTEM], [system.id])
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE], [intake.id])
    runner = JobRunner(world.uow, world.clock)

    async def give_up(kind: str) -> None:
        async with world.uow() as uow:
            await uow.jobs.enqueue(kind, {}, run_at=world.clock.now())
            await uow.commit()

        async def fail(job: Job) -> None:
            await runner.again(job, "broken", None)

        assert await runner.run_next([kind], PUSH_DELAY, fail)

    await give_up("logo")
    await give_up(PUSH_JOB)
    notices = [
        (j.payload["user_id"], j.payload["kind"], j.payload["params"])
        for j in world.database.jobs.values()
        if j.kind == PUSH_JOB and j.payload.get("kind") == "job_failed"
    ]
    assert sorted(notices) == sorted(
        (str(user.id), "job_failed", {"kind": "logo"}) for user in (admin, system)
    )


async def test_a_notice_names_what_it_is_about_to_who_holds_its_right(world: World) -> None:
    """An admin, or whose role gives the right when it is told; not who holds another."""
    sender = FakePushSender()
    service = push(world, sender)
    admin = await world.user("admin", role=Role.ADMIN)
    intake, system = await world.user("intake"), await world.user("system")
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE], [intake.id])
    await world.roles.create(Actor(admin.id), "System", [TokenRight.MANAGE_SYSTEM], [system.id])
    for number, user in enumerate((admin, intake, system)):
        await with_device(world, service, user, number)
    async with world.uow() as uow:
        await queue_push(
            uow,
            world.clock.now(),
            [admin.id, intake.id, system.id],
            PushKind.MAILBOX_FAILED,
            {"mailbox_id": "m-1", "name": "Rechnungen"},
        )
        await uow.commit()
    messages = await told(world, service, sender)
    assert [(message.kind, message.params, message.url) for message in messages] == [
        (
            PushKind.MAILBOX_FAILED,
            {"mailbox_id": "m-1", "name": "Rechnungen"},
            "/ui/system/mailboxes/m-1",
        )
    ] * 2
    assert {device.user_id for device, _ in sender.sent} == {admin.id, intake.id}


async def test_a_proposal_is_told_to_who_may_still_create_its_kind(world: World) -> None:
    """Each proposal its own notification, with the page of the proposals; who lost the right
    to create the kind meanwhile is not told."""
    sender = FakePushSender()
    service = push(world, sender)
    admin, clerk, kim = await world.user(role=Role.ADMIN), await world.user(), await world.user()
    role = await world.roles.create(
        Actor(admin.id), "Types", [TokenRight.MANAGE_DOCUMENT_TYPES_CREATE], [clerk.id]
    )
    for user in (admin, clerk):
        await with_device(world, service, user)
    space = await world.personal_space(kim)
    document = builders.run_pipeline(builders.document(kim, space))
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    other = builders.run_pipeline(builders.document(kim, space))
    async with world.uow() as uow:
        await uow.documents.add(other)
        await uow.commit()
    ticket = ProposalKind.DOCUMENT_TYPE, "Ticket"
    await world.proposals.propose(Actor(kim.id), document.id, *ticket)
    await world.proposals.propose(Actor(kim.id), other.id, *ticket)
    fare = await world.proposals.propose(Actor(kim.id), document.id, ProposalKind.TAG, "Fare")
    gone = await world.proposals.propose(Actor(kim.id), document.id, ProposalKind.TAG, "Gone")
    await world.proposals.reject(Actor(admin.id), gone.proposal.id, "")
    await world.roles.change(Actor(admin.id), role.role.id, members=[])
    messages = await told(world, service, sender)
    # Counted when it is sent; one decided meanwhile is not told.
    assert sorted((str(item.params["name"]), item.params["documents"]) for item in messages) == [
        ("Fare", 1),
        ("Ticket", 2),
    ]
    assert fare.proposal.status.value == "open"
    assert {message.url for message in messages} == {"/ui/admin/master-data?tab=proposals"}
    assert {message.params["by"] for message in messages} == {kim.label}
    # Neither replaces the other, on the device or at the push service.
    assert {message.tag for message in messages} == {
        f"lekto-proposal-{message.params['proposal_id']}" for message in messages
    }
    assert len({message.tag for message in messages}) == 2
    assert {message.topic for message in messages} == {None}
    assert len(sender.sent) == 2  # the admin's alone


async def test_a_proposal_without_titles_names_neither_the_name_nor_its_proposer(
    world: World,
) -> None:
    """On a locked screen without the documents' titles: the kind and how many documents."""
    sender = FakePushSender()
    service = push(world, sender)
    admin, kim = await world.user(role=Role.ADMIN), await world.user()
    await with_device(world, service, admin)
    await service.set_preferences(
        Actor(admin.id), kinds=frozenset({PushKind.PROPOSALS}), titles=False
    )
    space = await world.personal_space(kim)
    document = builders.run_pipeline(builders.document(kim, space))
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    proposed = await world.proposals.propose(
        Actor(kim.id), document.id, ProposalKind.CONTACT, "Praxis Muster"
    )
    (message,) = await told(world, service, sender)
    assert message.params == {
        "proposal_kind": "contact",
        "proposal_id": str(proposed.proposal.id),
        "documents": 1,
    }


async def test_a_device_registered_through_a_token_goes_with_the_token(world: World) -> None:
    """Revoking the token deletes it, as its webhooks; the others stay."""
    owner = await world.user()
    service = push(world, FakePushSender())
    token, _ = await world.auth.create_api_token(
        Actor(owner.id), "Home Assistant", frozenset({TokenRight.DOCUMENTS_READ})
    )

    async def register(endpoint: str, via: ViaToken | None = None) -> PushDevice:
        return await service.register(
            Actor(owner.id),
            endpoint=endpoint,
            p256dh=FAKE_PUBLIC_KEY,
            auth=AUTH,
            name="iPhone",
            locale="de",
            via=via,
        )

    script = await register("https://web.push.apple.com/script", ViaToken.of(token))
    phone = await register("https://web.push.apple.com/phone")
    await world.auth.revoke_api_token(Actor(owner.id), token.id)
    async with world.uow() as uow:
        assert [device.id for device in await uow.push_devices.list_for(owner.id)] == [phone.id]
    assert script.api_token_id == token.id
