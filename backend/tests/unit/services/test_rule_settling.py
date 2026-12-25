"""What follows a rule run's plan is the same wherever rules run: when the document arrives,
after a person's change, in a space a rule files the document into, on a date and when a rule
is applied to an existing document."""

from collections.abc import Awaitable
from datetime import timedelta
from typing import Protocol

import pytest

from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import ApiTokenId, new_id
from lekto.core.domain.pipeline import ACTOR, RULES_APPLY, RULES_CHANGE, VIA_TOKEN
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    Action,
    Condition,
    ConditionField,
    Hide,
    MoveToTrash,
    Notify,
    Operator,
    RuleDefinition,
    SendWebhook,
    SetDocumentType,
    SetResubmission,
    SetSpace,
    SetTitle,
)
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.services.rules.running import (
    CHANGES_UNFIT,
    HIDES,
    NOTICES,
    RUN_SPACE,
    SENDS,
    SENDS_REFUSED,
    TRASHES,
)
from tests import builders
from tests.builders import incoming_pdf
from tests.conditions import IS_API, all_, cond, contact_is, definition
from tests.unit.services.rules_support import (
    CHANGE,
    INGEST,
    Classifies,
    RuleWorld,
    add_tags,
    files_into,
    rule_world,
)
from tests.unit.services.support import World
from tests.unit.services.test_rule_webhooks import hook, sent
from tests.unit.services.test_space_rules import household

TOMORROW = builders.NOW.date() + timedelta(days=1)
TOO_LONG = SetTitle("{% for i in (1..501) %}x{% endfor %}")


class Way(Protocol):
    """Runs a rule of the user with this condition and these actions on a document of theirs the
    model classified so (with `text` as its parsed Markdown); the document before the rule ran."""

    def __call__(
        self,
        r: RuleWorld,
        owner: User,
        model: Classifies,
        when: Condition,
        actions: tuple[Action, ...],
        text: str | None = None,
    ) -> Awaitable[Document]: ...


async def _on_arrival(
    r: RuleWorld,
    owner: User,
    model: Classifies,
    when: Condition,
    actions: tuple[Action, ...],
    text: str | None = None,
) -> Document:
    await r.personal_rule(owner, definition("Rule", when, *actions, triggers=INGEST))
    pipeline = r.pipeline(model)
    document = await pipeline.receive(Actor(owner.id), incoming_pdf(), filename="scan.pdf")
    if text is not None:
        await r.world.put_text(document, text)
    await r.world.drain(pipeline)
    return document


async def _on_a_change(
    r: RuleWorld,
    owner: User,
    model: Classifies,
    when: Condition,
    actions: tuple[Action, ...],
    text: str | None = None,
) -> Document:
    dated = cond(ConditionField.DOCUMENT_DATE, Operator.PRESENT)
    await r.personal_rule(owner, definition("Rule", all_(when, dated), *actions, triggers=CHANGE))
    document = await r.arrive(owner, classify=model, text=text)
    await _date(r, owner, document)
    return document


async def _in_the_next_space(
    r: RuleWorld,
    owner: User,
    model: Classifies,
    when: Condition,
    actions: tuple[Action, ...],
    text: str | None = None,
) -> Document:
    entrance = await r.world.spaces.create(Actor(owner.id), "Entrance")
    await r.space_rule(owner, entrance.id, definition("Rule", when, *actions, triggers=INGEST))
    document = await r.arrive(owner, classify=model, text=text)
    await r.apply(owner, await r.personal_rule(owner, files_into(entrance)), document)
    return document


async def _on_a_date(
    r: RuleWorld,
    owner: User,
    model: Classifies,
    when: Condition,
    actions: tuple[Action, ...],
    text: str | None = None,
) -> Document:
    await r.personal_rule(
        owner,
        definition("Rule", when, *actions, date=DateTrigger(base=DateBase.DOCUMENT_DATE)),
    )
    document = await r.arrive(owner, classify=model, text=text)
    await _date(r, owner, document)
    await r.run_on(TOMORROW)
    return document


async def _applied(
    r: RuleWorld,
    owner: User,
    model: Classifies,
    when: Condition,
    actions: tuple[Action, ...],
    text: str | None = None,
) -> Document:
    document = await r.arrive(owner, classify=model, text=text)
    rule = await r.personal_rule(owner, definition("Rule", when, *actions, triggers=INGEST))
    await r.apply(owner, rule, document)
    return document


async def _date(r: RuleWorld, owner: User, document: Document) -> None:
    changes = DocumentChanges(document_date=TOMORROW)
    await r.documents.change_metadata(Actor(owner.id), document.id, changes)


WAYS: dict[str, Way] = {
    "arrival": _on_arrival,
    "change": _on_a_change,
    "next space": _in_the_next_space,
    "date": _on_a_date,
    "applied": _applied,
}
every_way = pytest.mark.parametrize("way", WAYS.values(), ids=WAYS)


async def _now(r: RuleWorld, document: Document) -> Document:
    """The document as it is stored, in the trash too."""
    async with r.world.uow() as uow:
        found = await uow.documents.find_with_trash(document.id)
    assert found is not None
    return found


async def _logged(r: RuleWorld, document: Document) -> set[str]:
    """The keys of the outputs in the document's log."""
    return {key for entry in await r.log(document) for key in entry.result.output}


async def _archive(r: RuleWorld, owner: User, *rules: RuleDefinition) -> Space:
    """A space of the owner alone, with these rules."""
    archive = await r.world.spaces.create(Actor(owner.id), "Archive")
    for rule in rules:
        await r.space_rule(owner, archive.id, rule)
    return archive


@every_way
async def test_what_the_rules_send_and_do_goes_with_their_change(world: World, way: Way) -> None:
    r = await rule_world(world)
    owner = await world.user()
    webhook = await hook(world, owner)
    archive = await _archive(r, owner)

    document = await way(
        r,
        owner,
        Classifies(),
        IS_API,
        (SetSpace(archive.id), SendWebhook(webhook.id), Notify("Filed"), Hide()),
    )

    stored = await _now(r, document)
    assert stored.space_id == archive.id
    assert stored.hidden is not None
    assert [payload["document_id"] for payload in sent(world)] == [str(document.id)]
    assert {SENDS, NOTICES, HIDES} <= await _logged(r, document)


@every_way
async def test_a_change_that_does_not_fit_sends_and_does_nothing(world: World, way: Way) -> None:
    r = await rule_world(world)
    owner = await world.user()
    webhook = await hook(world, owner)
    archive = await _archive(r, owner)

    document = await way(
        r,
        owner,
        Classifies(),
        IS_API,
        (TOO_LONG, SetSpace(archive.id), SendWebhook(webhook.id), Notify("Filed"), Hide()),
    )

    stored = await _now(r, document)
    assert (stored.title, stored.hidden) == (document.title, None)
    assert stored.space_id != archive.id
    assert sent(world) == []
    logged = await _logged(r, document)
    assert not {SENDS, NOTICES, HIDES} & logged
    # Applying a rule says why where it lists the documents it skipped, the others in the log.
    assert bool({"problem_reason", CHANGES_UNFIT} & logged) is (way is not _applied)


async def test_applying_a_rule_lists_a_document_its_change_does_not_fit(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    rule = await r.personal_rule(owner, definition("Rule", IS_API, TOO_LONG))

    started = await r.applications.start(
        Actor(owner.id), rule.id, version=1, documents=[document.id]
    )
    await builders.drain(r.applications)

    done = await r.applications.get(Actor(owner.id), started.id)
    assert [(id, reason.code) for id, reason in done.skipped] == [
        (document.id, ReasonCode.RULES_CHANGE_UNFIT)
    ]
    assert await r.rule_entries(document, RULES_APPLY) == []


@every_way
async def test_a_request_its_owner_may_not_send_there_is_reported(world: World, way: Way) -> None:
    """The rule hands the document over into a space its author does not read."""
    r = await rule_world(world)
    owner, receiver = await world.user(), await world.user()
    webhook = await hook(world, owner)
    theirs = await world.personal_space(receiver)

    document = await way(
        r, owner, Classifies(), IS_API, (SetSpace(theirs.id), SendWebhook(webhook.id))
    )

    assert (await _now(r, document)).space_id == theirs.id
    assert sent(world) == []
    logged = await _logged(r, document)
    assert SENDS_REFUSED in logged and SENDS not in logged


@every_way
async def test_no_rule_follows_into_the_next_space_from_the_trash(world: World, way: Way) -> None:
    """What the rule that trashes the document sends goes; the space's rule neither changes
    the document nor sends."""
    r = await rule_world(world)
    owner = await world.user()
    webhook = await hook(world, owner)
    tag = await r.tag("Archived")
    archive = await _archive(
        r,
        owner,
        definition(
            "Tag",
            IS_API,
            add_tags(tag.id),
            SetResubmission(DateTrigger(base=DateBase.RUN_DAY, shift=Shift(7, Unit.DAYS))),
            SendWebhook(webhook.id),
            triggers=INGEST,
        ),
    )

    actions = (SetSpace(archive.id), SendWebhook(webhook.id), MoveToTrash())
    document = await way(r, owner, Classifies(), IS_API, actions)

    stored = await _now(r, document)
    assert stored.trash is not None and stored.space_id == archive.id
    assert stored.tag_ids == frozenset() and stored.resubmission is None
    (payload,) = sent(world)
    rule = payload["rule"]
    assert isinstance(rule, dict) and rule["name"] == "Rule"
    assert TRASHES in await _logged(r, document)


@every_way
async def test_the_rules_of_the_next_space_run_and_trust_no_more_than_the_first(
    world: World, way: Way
) -> None:
    """The type rests on the contact the model set and nobody confirmed: the rule of the
    archive tags the document, the one that would show it to Erika by its type does not."""
    r = await rule_world(world)
    john, erika, shared = await household(r)
    utility = await r.contact("Stadtwerke")
    bill = await r.document_type("Rechnung")
    tag = await r.tag("Archived")
    is_bill = cond(ConditionField.DOCUMENT_TYPE, Operator.IS, str(bill.id))
    archive = await _archive(
        r,
        john,
        definition("Tag", IS_API, add_tags(tag.id), triggers=INGEST),
        definition("Share", is_bill, SetSpace(shared.id), triggers=INGEST),
    )

    document = await way(
        r,
        john,
        Classifies(contact=utility.id),
        contact_is(utility.id),
        (SetSpace(archive.id), SetDocumentType(bill.id)),
    )

    stored = await _now(r, document)
    assert (stored.document_type_id, stored.tag_ids) == (bill.id, {tag.id})
    assert stored.space_id == archive.id
    assert erika.id in shared.members


@every_way
async def test_the_rules_of_the_next_space_read_the_text_the_first_were_prepared_with(
    world: World, way: Way
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    tag = await r.tag("Archived")
    securities = cond(ConditionField.TEXT, Operator.CONTAINS, "Securities")
    archive = await _archive(
        r, owner, definition("Tag", securities, add_tags(tag.id), triggers=INGEST)
    )

    document = await way(
        r, owner, Classifies(), IS_API, (SetSpace(archive.id),), "Securities account"
    )

    assert (await _now(r, document)).tag_ids == {tag.id}


async def test_applying_a_rule_names_who_applied_it_in_the_next_space_too(world: World) -> None:
    """Through an API token: the entry of the space the rule files the document into names the
    person and the token as the rule's own entry does."""
    r = await rule_world(world)
    owner = await world.user()
    tag = await r.tag("Archived")
    archive = await _archive(r, owner, definition("Tag", IS_API, add_tags(tag.id), triggers=INGEST))
    document = await r.arrive(owner)
    rule = await r.personal_rule(owner, files_into(archive))
    via = ViaToken(ApiTokenId(new_id()), "Script")

    await r.applications.start(
        Actor(owner.id), rule.id, version=1, documents=[document.id], via=via
    )
    await builders.drain(r.applications)

    (applied,) = await r.rule_entries(document, RULES_APPLY)
    (followed,) = await r.rule_entries(document, RULES_CHANGE)
    who = {ACTOR: str(owner.id), VIA_TOKEN: via.to_json()}
    assert who.items() <= applied.result.input.items()
    assert who.items() <= followed.result.input.items()


async def test_a_change_names_who_made_it_in_the_next_space_too(world: World) -> None:
    """Through an API token: a rule of the change files the document into another space, whose
    entry names the person and the token as that of the change does."""
    r = await rule_world(world)
    owner = await world.user()
    tag = await r.tag("Archived")
    archive = await _archive(r, owner, definition("Tag", IS_API, add_tags(tag.id), triggers=INGEST))
    dated = cond(ConditionField.DOCUMENT_DATE, Operator.PRESENT)
    await r.personal_rule(owner, definition("File", dated, SetSpace(archive.id), triggers=CHANGE))
    document = await r.arrive(owner)
    via = ViaToken(ApiTokenId(new_id()), "Script")

    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(document_date=TOMORROW), via=via
    )

    stored = await _now(r, document)
    assert (stored.space_id, stored.tag_ids) == (archive.id, {tag.id})
    changed, followed = await r.rule_entries(document, RULES_CHANGE)
    assert followed.result.input[RUN_SPACE] == str(archive.id)
    who = {ACTOR: str(owner.id), VIA_TOKEN: via.to_json()}
    assert who.items() <= changed.result.input.items()
    assert who.items() <= followed.result.input.items()


async def test_a_date_names_nobody_in_the_next_space(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    tag = await r.tag("Archived")
    archive = await _archive(r, owner, definition("Tag", IS_API, add_tags(tag.id), triggers=INGEST))

    document = await _on_a_date(r, owner, Classifies(), IS_API, (SetSpace(archive.id),))

    assert (await _now(r, document)).tag_ids == {tag.id}
    (followed,) = [
        entry
        for entry in await r.rule_entries(document, RULES_CHANGE)
        if entry.result.input.get(RUN_SPACE) == str(archive.id)
    ]
    assert ACTOR not in followed.result.input
