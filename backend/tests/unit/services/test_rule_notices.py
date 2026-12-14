"""The action `notify`: the notifications of rules, to the editors of the document's space or to
persons by name who may read it, one per rule and person after the quiet; on arrival once the
document is filed.

Why it is built so: `.knowledge/plans/date-trigger.md`."""

from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakePushSender
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.ids import DocumentId, RuleId, UserId, new_id
from lekto.core.domain.json_value import JsonObject, as_list
from lekto.core.domain.pipeline import RULES_APPLY, RULES_CHANGE, Lane, Node
from lekto.core.domain.push import NOTICES_LIMIT, PendingNotice, PushKind, PushPreferences
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import ForceReview, Notify, Recipients, RuleDefinition, Trigger
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
from lekto.core.services._push_queue import PUSH_JOB
from lekto.core.services.push import LINKED, PushService
from lekto.core.services.rules.running import NOTICES
from tests import builders
from tests.unit.services.rules_support import (
    RuleWorld,
    channel_api,
    contact_is,
    definition,
    notes,
    rule_world,
)
from tests.unit.services.support import World
from tests.unit.services.test_push import push, told, with_device

CHANGE = (Trigger.CHANGE,)


async def listening(r: RuleWorld, *users: User) -> tuple[PushService, FakePushSender]:
    """The push service, with a device for each of `users`."""
    sender = FakePushSender()
    service = push(r.world, sender)
    for user in users:
        await with_device(r.world, service, user)
    return service, sender


async def changed(r: RuleWorld, owner: User, document: Document, **changes: Any) -> None:
    await r.documents.change_metadata(Actor(owner.id), document.id, DocumentChanges(**changes))


async def told_in_log(r: RuleWorld, document: Document, node: Node) -> list[JsonObject]:
    """What the last entry of `node` (the rules outside processing, filing on arrival) says
    the rules notified."""
    entries = [
        entry
        for entry in await r.log(document)
        if entry.node is node and (node is Node.FILE or entry.result.model_version == RULES_CHANGE)
    ]
    return [item for item in as_list(entries[-1].result.output[NOTICES]) if isinstance(item, dict)]


async def test_a_change_rule_notifies_the_editors_with_its_words(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    rule = await r.personal_rule(
        owner,
        definition(
            "Bills",
            contact_is(acme.id),
            Notify("Bill from {{ contact }}", "Pay {{ title }}"),
            triggers=CHANGE,
        ),
    )
    service, sender = await listening(r, owner)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id, title="Rent")

    (message,) = await told(world, service, sender)
    assert message.kind is PushKind.RULE
    assert message.params == {
        "count": 1,
        "rule": "Bills",
        "title": "Bill from ACME",
        "text": "Pay Rent",
    }
    assert message.url == f"/ui/documents/{document.id}"
    assert message.tag == f"lekto-rule-{rule.id}"
    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert (notice["to"], notice["skipped"]) == ([str(owner.id)], [])
    assert await told(world, service, sender) == []  # nothing new since


async def test_the_documents_of_a_rule_go_into_one_notification(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    documents = [await r.arrive(owner) for _ in range(4)]

    for number, document in enumerate(documents):
        await changed(r, owner, document, contact_id=acme.id, title=f"Bill {number}")

    (message,) = await told(world, service, sender)
    assert message.params == {"count": 4, "rule": "Bills", "titles": ["Bill 3", "Bill 2", "Bill 1"]}
    assert message.url == "/ui/documents?" + "&".join(f"ids={d.id}" for d in documents)


async def test_a_notification_links_its_newest_documents_only(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A push message carries 4 KB at most: the count stays, the link takes the newest."""
    monkeypatch.setattr("lekto.core.services.push.LINKED", 2)
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    documents = [await r.arrive(owner) for _ in range(3)]
    for document in documents:
        await changed(r, owner, document, contact_id=acme.id)

    (message,) = await told(world, service, sender)
    assert message.params["count"] == 3
    assert message.url == "/ui/documents?" + "&".join(f"ids={d.id}" for d in documents[1:])
    assert LINKED == 40


async def test_the_limit_of_kept_notifications_holds_for_each_rule(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One rule's many give way to its own newest, not to another rule's notification; the
    count keeps those that gave way."""
    monkeypatch.setattr("lekto.core.domain.push.NOTICES_LIMIT", 3)
    r = await rule_world(world)
    owner = await world.user()
    acme, bank = await r.contact("ACME"), await r.contact("Bank")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    await r.personal_rule(
        owner, definition("Bank", contact_is(bank.id), Notify("Bank"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    documents = [await r.arrive(owner) for _ in range(6)]

    await changed(r, owner, documents[0], contact_id=acme.id)
    for number, document in enumerate(documents[1:]):
        await changed(r, owner, document, contact_id=bank.id, title=f"Bank {number}")

    messages = {message.params["rule"]: message for message in await told(world, service, sender)}
    assert set(messages) == {"Bills", "Bank"}
    assert messages["Bills"].params["count"] == 1
    assert messages["Bank"].params["count"] == 5
    assert messages["Bank"].url == "/ui/documents?" + "&".join(f"ids={d.id}" for d in documents[3:])


async def test_a_rule_with_more_documents_than_the_limit_in_a_quiet_minute_counts_them_all(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    documents = [await r.arrive(owner) for _ in range(NOTICES_LIMIT + 1)]

    for document in documents:
        await changed(r, owner, document, contact_id=acme.id)

    (message,) = await told(world, service, sender)
    assert message.params["count"] == NOTICES_LIMIT + 1
    assert await told(world, service, sender) == []


async def test_one_document_left_among_those_that_gave_way_is_counted_not_told(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lekto.core.domain.push.NOTICES_LIMIT", 1)
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    one, two = await r.arrive(owner), await r.arrive(owner)

    await changed(r, owner, one, contact_id=acme.id)
    await changed(r, owner, two, contact_id=acme.id)

    (message,) = await told(world, service, sender)
    assert message.params == {"count": 2, "rule": "Bills", "titles": ["scan"]}
    assert message.url == f"/ui/documents?ids={two.id}"


async def test_notifications_kept_while_the_kind_is_off_are_dropped(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    old, new = await r.arrive(owner), await r.arrive(owner)
    await changed(r, owner, old, contact_id=acme.id)
    everything = frozenset(PushKind)
    await service.set_preferences(Actor(owner.id), kinds=frozenset({PushKind.WAITING}), titles=True)

    assert await told(world, service, sender) == []  # the job runs with the kind off
    await service.set_preferences(Actor(owner.id), kinds=everything, titles=True)
    await changed(r, owner, new, contact_id=acme.id)

    (message,) = await told(world, service, sender)
    assert message.params["count"] == 1
    assert message.url == f"/ui/documents/{new.id}"


async def test_notifications_kept_for_a_person_deactivated_meanwhile_are_dropped(
    world: World,
) -> None:
    r = await rule_world(world)
    owner, bob = await world.user("alice"), await world.user("bob")
    space = await world.spaces.create(Actor(owner.id), "Shared")
    await world.spaces.set_member(Actor(owner.id), space.id, bob.id, SpaceRole.READ)
    acme = await r.contact("ACME")
    await r.global_rule(
        definition(
            "Bills",
            contact_is(acme.id),
            Notify("Bill", recipients=Recipients.USERS, user_ids=frozenset({bob.id})),
            triggers=CHANGE,
        )
    )
    service, sender = await listening(r, bob)
    document = await r.arrive(owner, space=space.id)
    await changed(r, owner, document, contact_id=acme.id)
    async with world.uow() as uow:
        kept = await uow.push_preferences.find(bob.id)
    assert kept is not None
    assert len(kept.notices) == 1
    await r.deactivate(bob)

    assert await told(world, service, sender) == []

    async with world.uow() as uow:
        left = await uow.push_preferences.find(bob.id)
    assert left is not None
    assert left.notices == ()


async def test_the_titles_a_notification_names_belong_to_the_documents_it_links(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lekto.core.services.push.LINKED", 4)
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    documents = [await r.arrive(owner) for _ in range(6)]
    for number, document in enumerate(documents):
        await changed(r, owner, document, contact_id=acme.id, title=f"Bill {number}")

    (message,) = await told(world, service, sender)

    assert message.params["count"] == 6
    assert message.params["titles"] == ["Bill 5", "Bill 4", "Bill 3"]
    assert message.url == "/ui/documents?" + "&".join(f"ids={d.id}" for d in documents[2:])


async def test_without_titles_neither_the_rule_nor_its_words_show(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill", "Pay"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    await service.set_preferences(Actor(owner.id), kinds=frozenset({PushKind.RULE}), titles=False)
    one, two = await r.arrive(owner), await r.arrive(owner)

    await changed(r, owner, one, contact_id=acme.id)
    (alone,) = await told(world, service, sender)
    await changed(r, owner, one, contact_id=None)
    await changed(r, owner, one, contact_id=acme.id)
    await changed(r, owner, two, contact_id=acme.id)
    (both,) = await told(world, service, sender)

    assert alone.params == {"count": 1}
    assert both.params == {"count": 2}


async def test_who_switched_rules_off_or_has_no_device_gets_none(world: World) -> None:
    """They are not skipped: the rule could have reached them."""
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    await service.set_preferences(Actor(owner.id), kinds=frozenset({PushKind.WAITING}), titles=True)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id)

    assert await told(world, service, sender) == []
    assert [job for job in world.database.jobs.values() if job.kind == PUSH_JOB] == []
    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert (notice["to"], notice["skipped"]) == ([], [])


async def test_a_person_by_name_who_may_not_read_the_document_is_skipped(world: World) -> None:
    r = await rule_world(world)
    owner, stranger, gone = await world.user(), await world.user(), await world.user()
    acme = await r.contact("ACME")
    named = frozenset({owner.id, stranger.id, gone.id})
    await r.global_rule(
        definition(
            "Bills",
            contact_is(acme.id),
            Notify("Bill", recipients=Recipients.USERS, user_ids=named),
            triggers=CHANGE,
        )
    )
    service, sender = await listening(r, owner, stranger, gone)
    await r.deactivate(gone)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id)

    before = len(sender.sent)
    (message,) = await told(world, service, sender)
    assert message.kind is PushKind.RULE
    assert [device.user_id for device, _ in sender.sent[before:]] == [owner.id]
    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert notice["to"] == [str(owner.id)]
    assert notice["skipped"] == sorted([str(stranger.id), str(gone.id)])


async def test_on_arrival_a_rule_notifies_once_the_document_is_filed(world: World) -> None:
    """Green at once; yellow once a person confirmed it."""
    r = await rule_world(world)
    owner = await world.user()
    await r.personal_rule(
        owner,
        definition("New", channel_api(), Notify("New: {{ filename }}"), triggers=(Trigger.INGEST,)),
    )
    service, sender = await listening(r, owner)

    green = await r.arrive(owner)
    (message,) = await told(world, service, sender)
    assert message.params["title"] == "New: scan"
    assert message.url == f"/ui/documents/{green.id}"
    [notice] = await told_in_log(r, green, Node.FILE)
    assert notice["to"] == [str(owner.id)]

    await r.personal_rule(
        owner, definition("Look", channel_api(), ForceReview("look"), triggers=(Trigger.INGEST,))
    )
    yellow = await r.arrive(owner)
    assert yellow.lane is Lane.YELLOW
    assert [m for m in await told(world, service, sender) if m.kind is PushKind.RULE] == []
    pipeline = r.pipeline()
    await pipeline.confirm(Actor(owner.id), yellow.id, DocumentChanges(), accept_suggestions=True)
    await world.drain(pipeline)
    (message,) = [m for m in await told(world, service, sender) if m.kind is PushKind.RULE]
    assert message.url == f"/ui/documents/{yellow.id}"


# --- the persons a rule names -----------------------------------------------------------------


async def test_a_space_s_rule_notifies_its_members_by_name_only(world: World) -> None:
    r = await rule_world(world)
    john, erika, stranger = await world.user("john"), await world.user("erika"), await world.user()
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.READ)

    def naming(*users: UserId) -> RuleDefinition:
        return definition(
            "Tell",
            channel_api(),
            Notify("Look", recipients=Recipients.USERS, user_ids=frozenset(users)),
        )

    await r.space_rule(john, space.id, naming(john.id, erika.id))
    with pytest.raises(ValidationError) as refused:
        await r.space_rule(john, space.id, naming(stranger.id))
    assert refused.value.reason == because(
        ReasonCode.RULE_NOTIFIES_NON_MEMBER, space="Haushalt", user=stranger.username
    )
    with pytest.raises(NotFoundError):
        await r.space_rule(john, space.id, naming(UserId(new_id())))
    # A global rule names anyone; whether they may read a document is checked when it goes.
    await r.global_rule(naming(stranger.id))


@pytest.mark.parametrize("state", ["deleted", "deactivated"])
async def test_a_rule_notifies_no_deleted_or_deactivated_user(world: World, state: str) -> None:
    r = await rule_world(world)
    gone = await world.user()
    if state == "deleted":
        await world.users.delete_user(Actor(r.admin.id), gone.id)
    else:
        await r.deactivate(gone)
    notify = Notify("Due", recipients=Recipients.USERS, user_ids=frozenset({gone.id}))

    with pytest.raises(NotFoundError):
        await r.global_rule(definition("Tell", channel_api(), notify))


async def test_a_rule_naming_a_user_who_left_is_saved_or_switched_on_without_them(
    world: World,
) -> None:
    r = await rule_world(world)
    alice, bob = await world.user("alice"), await world.user("bob")

    def naming(*users: User) -> RuleDefinition:
        notify = Notify(
            "Due", recipients=Recipients.USERS, user_ids=frozenset(user.id for user in users)
        )
        return definition("Tell", channel_api(), notify)

    rule = await r.global_rule(naming(alice, bob))
    await r.rules.set_enabled(Actor(r.admin.id), rule.id, False)
    await r.deactivate(bob)

    with pytest.raises(NotFoundError):
        await r.rules.set_enabled(Actor(r.admin.id), rule.id, True)
    with pytest.raises(NotFoundError):
        await r.rules.change(Actor(r.admin.id), rule.id, naming(alice, bob))
    await r.rules.change(Actor(r.admin.id), rule.id, naming(alice), enabled=True)


async def test_the_editors_of_a_space_are_notified_and_its_readers_are_not(world: World) -> None:
    r = await rule_world(world)
    acme = await r.contact("ACME")
    john, erika = await world.user("john"), await world.user("erika")
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.READ)
    await r.space_rule(
        john, space.id, definition("Look", contact_is(acme.id), Notify("Look"), triggers=CHANGE)
    )
    service, sender = await listening(r, john, erika)
    document = await r.arrive(john, space=space.id)

    await changed(r, john, document, contact_id=acme.id)

    before = len(sender.sent)
    (message,) = await told(world, service, sender)
    assert message.kind is PushKind.RULE
    assert [device.user_id for device, _ in sender.sent[before:]] == [john.id]
    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert (notice["to"], notice["skipped"]) == ([str(john.id)], [])


async def test_who_lost_the_space_before_the_notification_goes_gets_none(world: World) -> None:
    r = await rule_world(world)
    acme = await r.contact("ACME")
    john, erika = await world.user("john"), await world.user("erika")
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.READ)
    await r.global_rule(
        definition(
            "Look",
            contact_is(acme.id),
            Notify("Look", recipients=Recipients.USERS, user_ids=frozenset({erika.id})),
            triggers=CHANGE,
        )
    )
    service, sender = await listening(r, erika)
    document = await r.arrive(john, space=space.id)
    await changed(r, john, document, contact_id=acme.id)
    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert notice["to"] == [str(erika.id)]

    await world.spaces.remove_member(Actor(john.id), space.id, erika.id)

    assert await told(world, service, sender) == []


async def test_a_space_s_rule_changed_or_switched_on_names_members_only(world: World) -> None:
    r = await rule_world(world)
    john, erika, stranger = await world.user("john"), await world.user("erika"), await world.user()
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.READ)

    def naming(*users: User) -> RuleDefinition:
        notify = Notify(
            "Look", recipients=Recipients.USERS, user_ids=frozenset(user.id for user in users)
        )
        return definition("Tell", channel_api(), notify)

    rule = await r.space_rule(john, space.id, naming(john, erika))
    with pytest.raises(ValidationError) as changing:
        await r.rules.change(Actor(john.id), rule.id, naming(john, stranger))
    assert changing.value.reason == because(
        ReasonCode.RULE_NOTIFIES_NON_MEMBER, space="Haushalt", user=stranger.username
    )
    await r.rules.set_enabled(Actor(john.id), rule.id, False)
    await world.spaces.remove_member(Actor(john.id), space.id, erika.id)
    with pytest.raises(ValidationError) as enabling:
        await r.rules.set_enabled(Actor(john.id), rule.id, True)
    assert enabling.value.reason == because(
        ReasonCode.RULE_NOTIFIES_NON_MEMBER, space="Haushalt", user=erika.username
    )
    await r.rules.change(Actor(john.id), rule.id, naming(john), enabled=True)


async def test_two_rules_notifying_one_person_in_a_minute_send_two_notifications(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    first = await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    second = await r.personal_rule(
        owner, definition("Look", contact_is(acme.id), Notify("Look"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id)

    jobs = [job for job in world.database.jobs.values() if job.kind == PUSH_JOB]
    assert len(jobs) == 2
    messages = await told(world, service, sender)
    assert {message.params["rule"]: message.tag for message in messages} == {
        "Bills": f"lekto-rule-{first.id}",
        "Look": f"lekto-rule-{second.id}",
    }


async def test_who_has_no_device_is_not_told_and_not_named(world: World) -> None:
    r = await rule_world(world)
    acme = await r.contact("ACME")
    john, erika = await world.user("john"), await world.user("erika")
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.EDIT)
    await r.space_rule(
        john, space.id, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, john)
    document = await r.arrive(john, space=space.id)

    await changed(r, john, document, contact_id=acme.id)

    [notice] = await told_in_log(r, document, Node.APPLY_RULES)
    assert (notice["to"], notice["skipped"]) == ([str(john.id)], [])
    pushes = [
        job.payload["user_id"] for job in world.database.jobs.values() if job.kind == PUSH_JOB
    ]
    assert pushes == [str(john.id)]
    assert len(await told(world, service, sender)) == 1


async def test_one_document_a_rule_notifies_twice_in_a_minute_counts_once(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill {{ title }}"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id, title="First")
    await changed(r, owner, document, contact_id=None)
    await changed(r, owner, document, contact_id=acme.id, title="Second")

    (message,) = await told(world, service, sender)
    assert message.params == {"count": 1, "rule": "Bills", "title": "Bill Second", "text": ""}


async def test_a_long_title_and_text_are_cut_where_the_rule_wrote_them(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner,
        definition(
            "Bills",
            contact_is(acme.id),
            Notify("{{ title }}", "{{ title }} {{ title }} {{ title }}"),
            triggers=CHANGE,
        ),
    )
    service, sender = await listening(r, owner)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id, title="x" * 150)

    (message,) = await told(world, service, sender)
    assert message.params["title"] == "x" * 99 + "…"
    assert message.params["text"] == " ".join(["x" * 150] * 3)[:299] + "…"


async def test_the_titles_of_several_documents_are_cut_at_their_limit(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner, definition("Bills", contact_is(acme.id), Notify("Bill"), triggers=CHANGE)
    )
    service, sender = await listening(r, owner)
    for _ in range(2):
        await changed(r, owner, await r.arrive(owner), contact_id=acme.id, title="y" * 150)

    (message,) = await told(world, service, sender)
    assert message.params["titles"] == ["y" * 99 + "…"] * 2


async def test_a_notification_whose_text_lacks_a_value_goes_nowhere_and_the_log_says_why(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner,
        definition(
            "Bills",
            contact_is(acme.id),
            Notify("Bill", "Type {{ document_type }}"),
            triggers=CHANGE,
        ),
    )
    service, sender = await listening(r, owner)
    document = await r.arrive(owner)

    await changed(r, owner, document, contact_id=acme.id)

    assert await told(world, service, sender) == []
    assert [job for job in world.database.jobs.values() if job.kind == PUSH_JOB] == []
    (entry,) = [e for e in await r.rule_entries(document, RULES_CHANGE)]
    assert NOTICES not in entry.result.output
    assert notes(entry.result.output) == [("notify", "skipped")]


async def test_applying_a_rule_to_documents_that_are_there_notifies(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    service, sender = await listening(r, owner)
    first, second = await r.arrive(owner), await r.arrive(owner)
    rule = await r.personal_rule(
        owner, definition("Look", channel_api(), Notify("Look at {{ filename }}"))
    )

    await r.applications.start(
        Actor(owner.id), rule.id, version=1, documents=[first.id, second.id], accept_conflicts=[]
    )
    assert await builders.drain(r.applications) == 1

    (message,) = await told(world, service, sender)
    assert message.params["count"] == 2 and message.params["rule"] == "Look"
    [entry] = await r.rule_entries(first, RULES_APPLY)
    assert entry.result.output[NOTICES]


@pytest.mark.parametrize("action", [Notify("Look"), ForceReview("look")], ids=["notify", "review"])
async def test_the_dry_run_of_a_rule_that_only_notifies_or_only_asks_a_review_lists_documents(
    world: World, action: Notify | ForceReview
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    rule = await r.personal_rule(owner, definition("Look", channel_api(), action))

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert [item.document.id for item in preview.items] == [document.id]


def test_kept_notifications_beyond_the_limit_are_cut_for_each_rule_when_loaded() -> None:
    rule, other = RuleId(new_id()), RuleId(new_id())
    documents = [DocumentId(new_id()) for _ in range(NOTICES_LIMIT + 3)]
    many = tuple(PendingNotice(rule, "Bills", document, "t", "") for document in documents)
    one = PendingNotice(other, "Bank", documents[0], "t", "")

    preferences = PushPreferences(id=UserId(new_id()), notices=(*many, one))

    assert preferences.take_notices(other) == (one,)
    kept = preferences.take_notices(rule)
    assert [notice.document_id for notice in kept] == documents[3:]
    assert [notice.more for notice in kept] == [3] + [0] * (NOTICES_LIMIT - 1)


def test_a_notification_about_the_same_document_gives_way_and_keeps_what_it_counted() -> None:
    rule = RuleId(new_id())
    document, other = DocumentId(new_id()), DocumentId(new_id())
    preferences = PushPreferences(id=UserId(new_id()))

    preferences.note_notice(PendingNotice(rule, "Bills", document, "one", "", more=2))
    preferences.note_notice(PendingNotice(rule, "Bills", other, "other", ""))
    preferences.note_notice(PendingNotice(rule, "Bills", document, "again", ""))

    assert [(n.document_id, n.title, n.more) for n in preferences.notices] == [
        (other, "other", 0),
        (document, "again", 2),
    ]
