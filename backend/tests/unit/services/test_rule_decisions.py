"""The person wins: what a person decided earlier (a space chosen on upload or by moving, tags,
a confirmed review) is not undone by rules later in the processing run; whose value a field has
(`values_of_person`)."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

import pytest

from lekto.core.domain.classification import FieldCheck, checks_to_json, field_key
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import DocumentId, SpaceId, new_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import (
    PERSON,
    PERSON_SPACE,
    RULES,
    RULES_CHANGE,
    Lane,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
)
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.rights import Actor
from lekto.core.domain.rule_planner import Note, NoteKind
from lekto.core.domain.rules import ForceReview, RemoveTags, SetSpace, Trigger
from lekto.core.domain.spaces import SpaceRole
from lekto.core.services.pipeline import MetadataResult
from lekto.core.services.rules.running import values_of_person
from tests.builders import FAILED, NOW, document
from tests.unit.services.rules_support import (
    channel_api,
    contact_is,
    definition,
    incoming_pdf,
    notes,
    rule_world,
)
from tests.unit.services.support import World

CHANGE = (Trigger.CHANGE,)
INGEST = (Trigger.INGEST,)


class UnsureOfTheContact:
    """Classification that leaves the contact open: the document waits in the inbox."""

    async def run(self, document: Document) -> MetadataResult:
        check = FieldCheck(
            field="contact", outcome=Outcome.UNCERTAIN, confidence=0.2, reasons=(written("unsure"),)
        )
        result = NodeResult(
            outcome=Outcome.UNCERTAIN,
            reasons=(written("contact: unsure"),),
            model_version="fake-llm 1",
            output={"fields": checks_to_json([check])},
        )
        return MetadataResult(result, DocumentChanges())


async def test_a_space_chosen_on_upload_stays(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    chosen = await world.spaces.create(Actor(owner.id), "Chosen")
    other = await world.spaces.create(Actor(owner.id), "Other")
    await r.space_rule(
        owner, chosen.id, definition("Other", channel_api(), SetSpace(other.id), triggers=INGEST)
    )

    document = await r.arrive(owner, space=chosen.id)

    assert (document.lane, document.space_id) == (Lane.GREEN, chosen.id)
    (entry,) = await r.rule_entries(document, RULES)
    assert notes(entry.result.output) == [("space", "overruled")]
    (choice,) = [e for e in await r.log(document) if e.result.model_version == PERSON_SPACE]
    assert choice.result.output["changed"] == ["space"]


async def test_a_change_rule_leaves_the_space_the_owner_moved_the_document_into(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    mine = await world.spaces.create(Actor(owner.id), "Mine")
    rules = await world.spaces.create(Actor(owner.id), "Rules")
    await r.space_rule(
        owner,
        mine.id,
        definition("ACME", contact_is(acme.id), SetSpace(rules.id), triggers=CHANGE),
    )
    document = await r.arrive(owner)
    await r.documents.move(Actor(owner.id), document.id, mine.id)

    change = await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )

    assert change.rules is not None
    assert [note for report in change.rules.plan.reports for note in report.notes] == [
        Note("space", NoteKind.OVERRULED, because(ReasonCode.PERSON_DECIDED_FIELD))
    ]
    assert (await r.stored(document)).space_id == mine.id


async def test_a_change_rule_keeps_a_tag_the_person_added_earlier(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    keep = await r.tag("keep")
    await r.personal_rule(
        owner,
        definition("ACME", contact_is(acme.id), RemoveTags(frozenset({keep.id})), triggers=CHANGE),
    )
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({keep.id}))
    )

    change = await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )

    assert change.rules is not None
    kinds = [(n.field, n.kind) for report in change.rules.plan.reports for n in report.notes]
    assert kinds == [("tags", "overruled")]
    assert (await r.stored(document)).tag_ids == {keep.id}


async def test_a_review_the_confirmation_sets_off_still_holds_the_document(
    world: World,
) -> None:
    """Confirming answers the reviews the owner saw, not one that a value they entered sets
    off."""
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(owner, definition("ACME", contact_is(acme.id), ForceReview("check")))
    pipeline = r.pipeline(UnsureOfTheContact())
    received = await pipeline.receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    await world.drain(pipeline)
    assert (await r.stored(received)).lane is Lane.YELLOW

    await pipeline.confirm(Actor(owner.id), received.id, DocumentChanges(contact_id=acme.id))
    await world.drain(pipeline)

    document = await r.stored(received)
    assert document.lane is Lane.YELLOW
    assert notes((await r.rule_entries(document, RULES))[-1].result.output) == [
        ("review", "review")
    ]

    await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())
    await world.drain(pipeline)
    document = await r.stored(document)
    assert document.lane is Lane.GREEN
    assert notes((await r.rule_entries(document, RULES))[-1].result.output) == [
        ("review", "overruled")
    ]


async def test_a_change_rule_into_a_space_no_longer_shared_is_only_reported(
    world: World,
) -> None:
    r = await rule_world(world)
    owner, colleague = await world.user(), await world.user()
    acme = await r.contact("ACME")
    office = await world.spaces.create(Actor(colleague.id), "Office")
    await world.spaces.set_member(Actor(colleague.id), office.id, owner.id, SpaceRole.EDIT)
    await r.personal_rule(
        owner, definition("Office", contact_is(acme.id), SetSpace(office.id), triggers=CHANGE)
    )
    await world.spaces.set_member(Actor(colleague.id), office.id, owner.id, SpaceRole.READ)
    document = await r.arrive(owner)

    change = await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )

    assert change.rules is not None
    kinds = [(n.field, n.kind) for report in change.rules.plan.reports for n in report.notes]
    assert kinds == [("space", "refused")]
    stored = await r.stored(document)
    assert (stored.lane, stored.space_id) == (Lane.GREEN, document.space_id)


# --- whose value a field has ------------------------------------------------------------------

NUMBER = FieldDefinition.create(name="Number", data_type=FieldType.TEXT, now=NOW)
KEY = field_key(NUMBER.id)


def person(version: str = RULES_CHANGE, *, run: int = 1, rule: str | None = None) -> NodeRun:
    """A person decided the number; a rule set another value as it followed."""
    return entry(Node.APPLY_RULES, version, run, {"changed": [KEY], **rules_set(rule)})


def model(value: str, *, ok: bool = True, run: int = 2, failed: bool = False) -> NodeRun:
    check = FieldCheck(
        field=KEY,
        outcome=Outcome.OK if ok else Outcome.UNCERTAIN,
        confidence=1.0,
        value=value if ok else None,
        suggestion=None if ok else value,
        reasons=() if ok else (written("unsure"),),
    )
    made = entry(Node.FIELDS, "fake-llm 1", run, {"fields": checks_to_json([check])})
    return replace(made, result=FAILED) if failed else made


def rules(value: str | None, *, run: int = 2) -> NodeRun:
    return entry(Node.APPLY_RULES, RULES, run, rules_set(value))


def rules_set(value: str | None) -> JsonObject:
    effect: JsonObject = {"field": KEY, "old": None, "new": value}
    return {"rules": [{"applied": [] if value is None else [effect]}]}


def entry(node: Node, version: str, run: int, output: JsonObject) -> NodeRun:
    result = NodeResult(outcome=Outcome.OK, model_version=version, output=output)
    return NodeRun(
        document_id=DocumentId(new_id()),
        node=node,
        run=run,
        result=result,
        pipeline_version="1",
        started_at=NOW,
        duration=timedelta(0),
    )


@pytest.mark.parametrize(
    ("log", "theirs"),
    [
        pytest.param([model("7")], False, id="read"),
        pytest.param([person()], True, id="entered"),
        pytest.param([person(PERSON)], True, id="confirmed"),
        pytest.param([model("5", run=1), person()], True, id="corrected"),
        pytest.param([model("7", run=1), person()], True, id="confirmed as read"),
        pytest.param([person(), model("5", ok=False)], True, id="left open since"),
        pytest.param([person(), model("7", ok=False)], True, id="suggested since"),
        pytest.param([person(), model("7", failed=True)], True, id="the reading failed since"),
        pytest.param([person(), model("5")], True, id="read since, not applied"),
        pytest.param([person(), model("7")], False, id="read since"),
        pytest.param([person(), model("7"), person(run=2)], True, id="entered again"),
        pytest.param([person(PERSON, run=2), model("7")], True, id="given before the reading"),
        pytest.param([person(), rules("7")], False, id="set by a rule since"),
        pytest.param([person(), rules("5")], True, id="set by a rule since, not applied"),
        pytest.param([person(), rules(None)], True, id="left alone by the rules"),
        pytest.param([rules("7", run=1), person()], True, id="corrected after a rule"),
        pytest.param([model("7"), person(rule="5")], True, id="a rule beside, not applied"),
    ],
)
def test_whose_value_a_field_has(log: Sequence[NodeRun], theirs: bool) -> None:
    """The document has 7: a person's, unless the model or a rule set that value after them."""
    held = document(None, SpaceId(new_id()))
    held.fields[NUMBER.id] = "7"
    assert values_of_person(log, held) == (frozenset({KEY}) if theirs else frozenset())
