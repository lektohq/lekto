"""The rules of the spaces a document enters: on arrival in the pipeline, after a person's
move, after a rule applied to existing documents; each space at most once in a chain.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

from typing import Any

from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.pipeline import RULES, RULES_CHANGE, Lane, Node, Outcome
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    Condition,
    ConditionField,
    Operator,
    SetDocumentType,
    SetSpace,
    Trigger,
)
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Settle, Settlement, User
from lekto.core.services.rules.changes import ChangeRules
from lekto.core.services.rules.running import Prepared
from tests import builders
from tests.builders import TEMPLATES
from tests.unit.services.rules_support import (
    MAX_TEXT,
    ZONE,
    Classifies,
    RuleWorld,
    add_tags,
    channel_api,
    contact_is,
    definition,
    files_into,
    reports,
    rule_world,
)
from tests.unit.services.support import World


async def household(rules: RuleWorld) -> tuple[User, User, Space]:
    """John and Erika edit "Haushalt"."""
    world = rules.world
    john, erika = await world.user("john"), await world.user("erika")
    space = await world.spaces.create(Actor(john.id), "Haushalt")
    space = await world.spaces.set_member(Actor(john.id), space.id, erika.id, SpaceRole.EDIT)
    return john, erika, space


async def test_the_rules_of_the_space_a_rule_files_into_run_next(world: World) -> None:
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushalt")
    home = await world.personal_space(john)
    await rules.personal_rule(john, files_into(shared))
    await rules.space_rule(
        erika,
        shared.id,
        definition("Tag", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )
    document = await rules.arrive(john)
    assert document.space_id == shared.id
    assert tag.id in document.tag_ids
    assert document.lane is Lane.GREEN
    (entry,) = await rules.rule_entries(document, RULES)
    assert entry.result.output["spaces"] == [str(home.id), str(shared.id)]
    assert len(reports(entry.result.output)) == 2


async def test_rules_that_move_it_back_stop_the_chain(world: World) -> None:
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    home = await world.personal_space(john)
    await rules.personal_rule(john, files_into(shared))
    await rules.space_rule(john, shared.id, files_into(home, "Back"))
    document = await rules.arrive(john)
    assert document.space_id == shared.id  # the move back is not applied
    assert document.lane is Lane.YELLOW
    (entry,) = await rules.rule_entries(document, RULES)
    assert "rules move it back and forth: john → Haushalt → john" in (entry.result.reason or "")
    del erika


async def test_a_person_s_move_runs_the_target_s_rules_which_leave_the_space(
    world: World,
) -> None:
    """As change rules: nothing turns yellow, and the space the person chose stays."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushalt")
    erikas = await world.personal_space(erika)
    await rules.space_rule(
        erika,
        shared.id,
        definition(
            "Tag and hand over",
            channel_api(),
            add_tags(tag.id),
            SetSpace(erikas.id),
            triggers=(Trigger.INGEST,),
        ),
    )
    document = await rules.arrive(john)
    assert document.lane is Lane.GREEN
    await rules.documents.move(Actor(john.id), document.id, shared.id)
    moved = await rules.world.reload(document)
    assert moved.space_id == shared.id
    assert tag.id in moved.tag_ids
    assert moved.lane is Lane.GREEN
    assert moved.space_confirmed_at is not None
    (entry,) = await rules.rule_entries(document, RULES_CHANGE)
    assert entry.result.input["trigger"] == Trigger.INGEST.value
    assert entry.result.input["space_id"] == str(shared.id)


async def test_a_move_by_rules_outside_processing_chains_and_stops_going_back(
    world: World,
) -> None:
    """After a rule applied to existing documents: the target's rules, then those of the next
    space, and a move back is reported, not applied."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    erikas = await world.personal_space(erika)
    home = await world.personal_space(john)
    await rules.space_rule(erika, shared.id, files_into(erikas, "To Erika"))
    await rules.space_rule(erika, erikas.id, files_into(shared, "Back"))
    document = await rules.arrive(john)
    change = ChangeRules(
        world.object_store,
        rules.matcher,
        TEMPLATES,
        max_text=MAX_TEXT,
        pipeline_version="test",
        zone=ZONE,
    )
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.move_to(shared.id, builders.NOW)  # as a rule applied to it would
        await change.after_arrival(
            uow,
            document=stored,
            source=home,
            prepared=Prepared(),
            definitions={},
            now=builders.NOW,
            by_person=False,
        )
        await uow.documents.update(stored)
        await uow.commit()
    moved = await rules.world.reload(document)
    assert moved.space_id == erikas.id
    first, second = await rules.rule_entries(document, RULES_CHANGE)
    assert first.result.input["space_id"] == str(shared.id)
    assert second.result.input["space_id"] == str(erikas.id)
    assert second.result.output["problem"] == (
        "rules move it back and forth: john → Haushalt → erika → Haushalt"
    )
    assert all(entry.node is Node.APPLY_RULES for entry in (first, second))


async def test_a_chain_keeps_values_set_on_unconfirmed_values_unconfirmed(world: World) -> None:
    """John's rule sets the type on the model's unconfirmed contact and files into his archive
    (no one new sees it there); the archive's rule files on that type into Haushalt. The type
    rests on the unconfirmed contact, so the move that shows it to Erika waits for a click."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    archive = await world.spaces.create(Actor(john.id), "Archiv")
    utility = await rules.contact("Stadtwerke")
    bill = await world.master_data.create_document_type(Actor(rules.admin.id), "Rechnung")
    await rules.personal_rule(
        john,
        definition(
            "Utility to archive",
            contact_is(utility.id),
            SetSpace(archive.id),
            SetDocumentType(bill.id),
            triggers=(Trigger.INGEST,),
        ),
    )
    is_bill = Condition(field=ConditionField.DOCUMENT_TYPE, op=Operator.IS, value=str(bill.id))
    await rules.space_rule(
        john,
        archive.id,
        definition("Bills to household", is_bill, SetSpace(shared.id), triggers=(Trigger.INGEST,)),
    )
    document = await rules.arrive(john, classify=Classifies(contact=utility.id))
    assert document.space_id == archive.id
    assert document.lane is Lane.YELLOW
    assert document.document_type_id == bill.id
    del erika


async def test_applying_a_rule_keeps_values_set_on_unconfirmed_values_unconfirmed(
    world: World,
) -> None:
    """Applying to an existing document and its preview carry the chain as an arrival does:
    the type rests on the unconfirmed contact, so the archive's rule does not file it into
    Haushalt."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    archive = await world.spaces.create(Actor(john.id), "Archiv")
    utility = await rules.contact("Stadtwerke")
    bill = await world.master_data.create_document_type(Actor(rules.admin.id), "Rechnung")
    is_bill = Condition(field=ConditionField.DOCUMENT_TYPE, op=Operator.IS, value=str(bill.id))
    await rules.space_rule(
        john,
        archive.id,
        definition("Bills to household", is_bill, SetSpace(shared.id), triggers=(Trigger.INGEST,)),
    )
    document = await rules.arrive(john, classify=Classifies(contact=utility.id))
    assert document.lane is Lane.GREEN
    rule = await rules.personal_rule(
        john,
        definition(
            "Utility to archive",
            contact_is(utility.id),
            SetSpace(archive.id),
            SetDocumentType(bill.id),
            triggers=(Trigger.INGEST,),
        ),
    )

    (item,) = (await rules.applications.preview(Actor(john.id), rule.id)).items
    assert item.outcome.space_id == archive.id
    await rules.applications.start(Actor(john.id), rule.id, version=1, documents=[document.id])
    await builders.drain(rules.applications)

    stored = await rules.world.reload(document)
    assert stored.space_id == archive.id
    assert erika.id in shared.members


async def test_the_loop_guard_remembers_the_chain_across_a_click(world: World) -> None:
    """Personal → Archiv by itself, Archiv → Haushalt waits for a click (an unconfirmed
    contact), Haushalt → Personal: after the click the chain still stops at going back, and,
    the person having decided, that is only reported: the document stays and turns green."""
    rules = await rule_world(world)
    john, _, shared = await household(rules)
    archive = await world.spaces.create(Actor(john.id), "Archiv")
    home = await world.personal_space(john)
    utility = await rules.contact("Stadtwerke")
    await rules.personal_rule(john, files_into(archive, "To archive"))
    await rules.space_rule(
        john,
        archive.id,
        definition(
            "To household", contact_is(utility.id), SetSpace(shared.id), triggers=(Trigger.INGEST,)
        ),
    )
    await rules.space_rule(john, shared.id, files_into(home, "Back home"))
    document = await rules.arrive(john, classify=Classifies(contact=utility.id))
    assert document.space_id == archive.id
    assert document.lane is Lane.YELLOW

    pipeline = rules.pipeline()
    await pipeline.confirm(Actor(john.id), document.id, DocumentChanges())
    await world.drain(pipeline)
    after = await rules.world.reload(document)
    assert after.space_id == shared.id  # not back home: it was there in this chain
    entries = await rules.rule_entries(document, RULES)
    assert entries[-1].result.input["chain"] == [str(home.id)]  # before the archive
    assert entries[-1].result.outcome is Outcome.OK
    loops: Any = entries[-1].result.output["back_and_forth"]
    assert [loop["code"] for loop in loops] == ["rules_back_and_forth"]
    assert after.lane is Lane.GREEN


async def test_a_chain_back_and_forth_ends_when_the_person_confirms(world: World) -> None:
    rules = await rule_world(world)
    john, _, shared = await household(rules)
    home = await world.personal_space(john)
    await rules.personal_rule(john, files_into(shared))
    await rules.space_rule(john, shared.id, files_into(home, "Back"))
    document = await rules.arrive(john)
    assert (document.space_id, document.lane) == (shared.id, Lane.YELLOW)

    pipeline = rules.pipeline()
    await pipeline.confirm(Actor(john.id), document.id, DocumentChanges())
    await world.drain(pipeline)
    after = await rules.world.reload(document)
    assert (after.space_id, after.lane) == (shared.id, Lane.GREEN)  # the space John saw
    entry = (await rules.rule_entries(document, RULES))[-1]
    loops: Any = entry.result.output["back_and_forth"]
    assert [loop["code"] for loop in loops] == ["rules_back_and_forth"]


async def test_change_rules_that_file_it_run_the_target_s_rules(world: World) -> None:
    """A person sets the contact; a change rule files the document into Haushalt, whose own
    rules run on it there."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushalt")
    utility = await rules.contact("Stadtwerke")
    await rules.personal_rule(
        john,
        definition(
            "Utility to household",
            contact_is(utility.id),
            SetSpace(shared.id),
            triggers=(Trigger.CHANGE,),
        ),
    )
    await rules.space_rule(
        erika,
        shared.id,
        definition("Tag", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )
    document = await rules.arrive(john)
    assert document.lane is Lane.GREEN
    await rules.documents.change_metadata(
        Actor(john.id), document.id, DocumentChanges(contact_id=utility.id)
    )
    changed = await rules.world.reload(document)
    assert changed.space_id == shared.id
    assert tag.id in changed.tag_ids
    first, second = await rules.rule_entries(document, RULES_CHANGE)
    assert first.result.input["trigger"] == Trigger.CHANGE.value
    assert second.result.input["space_id"] == str(shared.id)


async def test_deleting_a_user_runs_the_rules_of_the_space_their_documents_move_into(
    world: World,
) -> None:
    """The admin's move when deleting a user is a person's move: the rules
    of the space the documents go into run, and the space is decided."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushalt")
    await rules.space_rule(
        john,
        shared.id,
        definition("Tag", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )
    document = await rules.arrive(erika)
    erikas = await world.personal_space(erika)
    await rules.users.delete_user(
        Actor(rules.admin.id), erika.id, {erikas.id: Settlement(Settle.MOVE_TO, move_to=shared.id)}
    )
    moved = await rules.world.reload(document)
    assert (moved.space_id, moved.lane) == (shared.id, Lane.GREEN)
    assert tag.id in moved.tag_ids
    assert moved.space_confirmed_at is not None


async def test_the_preview_of_applying_a_rule_shows_the_chain_and_stores_nothing(
    world: World,
) -> None:
    """The preview plays the rule as applying does: the rules of the space it files into run
    next, and the item shows their steps and where the document ends up."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushaltskosten")
    home = await world.personal_space(john)
    document = await rules.arrive(john)
    rule = await rules.personal_rule(john, files_into(shared, "Versorger"))
    tagging = await rules.space_rule(
        erika,
        shared.id,
        definition("Rechnungen", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )

    (item,) = (await rules.applications.preview(Actor(john.id), rule.id)).items

    assert [effect.field for effect in item.effects] == ["space"]
    assert item.outcome.space_id == shared.id
    (step,) = item.outcome.chain
    assert (step.space_id, step.moved_to, step.looped_to, step.problem) == (
        shared.id,
        None,
        None,
        None,
    )
    (report,) = step.reports
    assert report.rule_id == tagging.id
    assert [(effect.field, effect.new) for effect in report.applied] == [("tags", str(tag.id))]
    assert item.accepted is None
    stored = await rules.world.reload(document)  # the preview stores nothing
    assert (stored.space_id, stored.tag_ids) == (home.id, set())
    assert await rules.rule_entries(document, RULES_CHANGE) == []


async def test_the_preview_shows_where_a_chain_stops_going_back(world: World) -> None:
    rules = await rule_world(world)
    _, erika, shared = await household(rules)
    office = await world.spaces.create(Actor(erika.id), "Büro")
    await rules.arrive(erika)
    rule = await rules.personal_rule(erika, files_into(shared))
    await rules.space_rule(erika, shared.id, files_into(office, "To the office"))
    await rules.space_rule(erika, office.id, files_into(shared, "Back"))

    (item,) = (await rules.applications.preview(Actor(erika.id), rule.id)).items

    first, second = item.outcome.chain
    assert (first.space_id, first.moved_to) == (shared.id, office.id)
    assert (second.space_id, second.moved_to, second.looped_to) == (office.id, None, shared.id)
    assert second.problem is not None
    assert second.problem.text == "rules move it back and forth: erika → Haushalt → Büro → Haushalt"
    assert item.outcome.space_id == office.id


async def test_the_preview_ends_where_the_caller_hands_the_document_over(world: World) -> None:
    """Whoever does not edit a space does not learn that its rules exist: john's preview shows
    that the document goes into erika's space, not what her rules do there."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    erikas = await world.personal_space(erika)
    await rules.arrive(john)
    rule = await rules.personal_rule(john, files_into(shared))
    await rules.space_rule(erika, shared.id, files_into(erikas, "To Erika"))
    await rules.space_rule(erika, erikas.id, files_into(shared, "Back"))

    (item,) = (await rules.applications.preview(Actor(john.id), rule.id)).items

    first, second = item.outcome.chain
    assert (first.space_id, first.moved_to) == (shared.id, erikas.id)
    assert (second.space_id, second.reports, second.moved_to, second.looped_to) == (
        erikas.id,
        (),
        None,
        None,
    )
    assert second.problem is None
    assert item.outcome.space_id == erikas.id


async def test_the_preview_shows_the_chain_of_an_accepted_conflict(world: World) -> None:
    """Filing on the model's unconfirmed contact is a conflict: applied as it is, the document
    stays; accepted, it goes into Haushalt, whose rules run next."""
    rules = await rule_world(world)
    john, erika, shared = await household(rules)
    tag = await rules.tag("Haushaltskosten")
    acme = await rules.contact("ACME")
    home = await world.personal_space(john)
    await rules.arrive(john, classify=Classifies(contact=acme.id))
    rule = await rules.personal_rule(
        john, definition("ACME", contact_is(acme.id), SetSpace(shared.id))
    )
    await rules.space_rule(
        erika,
        shared.id,
        definition("Rechnungen", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )

    (item,) = (await rules.applications.preview(Actor(john.id), rule.id)).items

    assert [(note.field, note.kind) for note in item.conflicts] == [("space", "conflict")]
    assert (item.outcome.space_id, item.outcome.chain) == (home.id, ())
    assert item.accepted is not None
    assert item.accepted.space_id == shared.id
    (step,) = item.accepted.chain
    assert step.space_id == shared.id
    assert [effect.field for report in step.reports for effect in report.applied] == ["tags"]
