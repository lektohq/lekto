"""The actions `set_resubmission`, `hide` and `trash`, and the conditions and bases on the
resubmission, the retention date and the state hidden.

Why it is built so: `.knowledge/plans/resubmission.md`, `.knowledge/plans/retention.md`."""

from datetime import date, timedelta
from typing import Any

import pytest

from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.events import DocumentHidden
from lekto.core.domain.ids import RuleId, new_id
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.pipeline import RULES_CHANGE, Lane, Node
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.rights import Actor
from lekto.core.domain.rule_conditions import Facts, holds
from lekto.core.domain.rule_planner import HIDDEN, TRASH, NoteKind, RuleAct
from lekto.core.domain.rules import (
    AddTags,
    Condition,
    ConditionField,
    ForceReview,
    Hide,
    MoveToTrash,
    Operator,
    RuleDefinition,
    SetResubmission,
    SetSpace,
    SetTitle,
    Trigger,
)
from lekto.core.domain.rules_json import action_from_json, action_to_json
from lekto.core.domain.spaces import Space
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import User
from lekto.core.services.rules.running import HIDES, TRASHES, act
from tests import builders
from tests.unit.services.rules_support import (
    RuleWorld,
    all_of,
    channel_api,
    contact_is,
    definition,
    rule_world,
)
from tests.unit.services.support import World
from tests.unit.services.test_rule_dates import by_date, run_on

CHANGE = (Trigger.CHANGE,)
TODAY = builders.NOW.date()


def in_days(days: int, base: DateBase = DateBase.RUN_DAY) -> DateTrigger:
    return DateTrigger(base=base, shift=Shift(days, Unit.DAYS))


async def changed(r: RuleWorld, owner: User, document: Document, **changes: Any) -> Document:
    await r.documents.change_metadata(Actor(owner.id), document.id, DocumentChanges(**changes))
    return await r.stored(document)


async def change_notes(r: RuleWorld, document: Document) -> list[tuple[str, str]]:
    """The notes of the rules in the last run on a change: field and kind."""
    entry = (await r.rule_entries(document, RULES_CHANGE))[-1]
    rules = entry.result.output["rules"]
    assert isinstance(rules, list)
    return [
        (str(note["field"]), str(note["kind"]))
        for report in rules
        if isinstance(report, dict) and isinstance(report["notes"], list)
        for note in report["notes"]
        if isinstance(note, dict)
    ]


# --- the definition -----------------------------------------------------------------------------


def test_the_actions_go_to_json_and_back() -> None:
    for action in (
        SetResubmission(in_days(14), "Zahlung prüfen"),
        SetResubmission(in_days(-3, DateBase.RETENTION)),
        Hide(),
        MoveToTrash(),
    ):
        assert action_from_json(action_to_json(action)) == action
    with pytest.raises(ValidationError, match="unknown key 'reason'"):
        action_from_json({"type": "trash", "reason": "x"})


def test_no_step_follows_the_trash_and_no_trigger_counts_from_the_run() -> None:
    with pytest.raises(ValidationError, match=r"actions\[1\]: no step comes after 'trash'"):
        definition("Weg", channel_api(), MoveToTrash(), Hide())
    definition("Weg", channel_api(), Hide(), MoveToTrash())
    with pytest.raises(ValidationError, match="counts from a date of the document"):
        RuleDefinition(
            name="Lauf",
            conditions=all_of(channel_api()),
            actions=(Hide(),),
            triggers=frozenset({Trigger.DATE}),
            date=in_days(0),
        )


def test_the_conditions_compare_the_dates_and_the_state() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.personal_space(owner))
    document.retention = Retention(until=date.max, origin=RetentionOrigin.TAG, source_id=new_id())

    def check(field: ConditionField, op: Operator, value: JsonValue = None) -> bool:
        condition = Condition(field=field, op=op, value=value)
        return holds(condition, Facts.of(document), {})

    # Kept for good: set and after every day, before none.
    assert check(ConditionField.RETENTION, Operator.PRESENT)
    assert check(ConditionField.RETENTION, Operator.GT, "2099-12-31")
    assert not check(ConditionField.RETENTION, Operator.LT, "2099-12-31")
    assert check(ConditionField.RESUBMISSION, Operator.MISSING)
    assert check(ConditionField.HIDDEN, Operator.IS, False)
    assert not check(ConditionField.HIDDEN, Operator.IS, True)
    with pytest.raises(ValidationError, match="true or false"):
        Condition(field=ConditionField.HIDDEN, op=Operator.IS, value="yes")
    with pytest.raises(ValidationError, match="operator 'present'"):
        Condition(field=ConditionField.HIDDEN, op=Operator.PRESENT)


# --- the resubmission ---------------------------------------------------------------------------


async def test_a_rule_sets_the_resubmission_from_the_day_of_its_run(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    rule = await r.personal_rule(
        owner,
        definition(
            "Wiedervorlage",
            contact_is(acme.id),
            SetResubmission(in_days(14), "Zahlung von {{ contact }} prüfen"),
            triggers=CHANGE,
        ),
    )
    document = await changed(r, owner, await r.arrive(owner), contact_id=acme.id)
    resubmission = document.resubmission
    assert resubmission is not None
    assert (resubmission.day, resubmission.note) == (
        TODAY + timedelta(days=14),
        "Zahlung von ACME prüfen",
    )
    assert (resubmission.rule_id, resubmission.by) == (rule.id, None)


async def test_a_day_before_today_becomes_today_and_a_persons_day_stays(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner,
        definition(
            "Nachfassen",
            contact_is(acme.id),
            SetResubmission(in_days(10, DateBase.DOCUMENT_DATE)),
            triggers=CHANGE,
        ),
    )
    document = await r.arrive(owner)
    document = await changed(
        r, owner, document, contact_id=acme.id, document_date=date(2026, 1, 15)
    )
    assert document.resubmission is not None and document.resubmission.day == TODAY
    later = TODAY + timedelta(days=30)
    await r.documents.resubmit(Actor(owner.id), document.id, later, "selbst")
    await changed(r, owner, document, contact_id=None)
    document = await changed(r, owner, document, contact_id=acme.id)
    assert document.resubmission is not None
    assert (document.resubmission.day, document.resubmission.by) == (later, owner.id)
    assert ("resubmission", NoteKind.OVERRULED) in await change_notes(r, document)


async def test_rules_that_set_other_days_set_none(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    for days in (7, 14):
        await r.personal_rule(
            owner,
            definition(
                f"In {days}", contact_is(acme.id), SetResubmission(in_days(days)), triggers=CHANGE
            ),
        )
    document = await changed(r, owner, await r.arrive(owner), contact_id=acme.id)
    assert document.resubmission is None
    assert await change_notes(r, document) == [("resubmission", NoteKind.CONFLICT)] * 2


async def test_a_rule_without_its_base_sets_no_resubmission(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    await r.personal_rule(
        owner,
        definition(
            "Ablauf",
            contact_is(acme.id),
            SetResubmission(in_days(-30, DateBase.RETENTION)),
            triggers=CHANGE,
        ),
    )
    document = await changed(r, owner, await r.arrive(owner), contact_id=acme.id)
    assert document.resubmission is None
    entry = (await r.rule_entries(document, RULES_CHANGE))[-1]
    assert ReasonCode.RESUBMISSION_WITHOUT_BASE.value in str(entry.result.output)


# --- hiding and the trash -----------------------------------------------------------------------


async def test_a_change_rule_hides_the_document(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    rule = await r.personal_rule(
        owner, definition("Weg damit", contact_is(acme.id), Hide(), triggers=CHANGE)
    )
    document = await changed(r, owner, await r.arrive(owner), contact_id=acme.id)
    assert document.hidden is not None
    assert (document.hidden.rule_id, document.hidden.rule_version) == (rule.id, 1)
    hidden = [event for event in world.events() if isinstance(event, DocumentHidden)]
    assert [(event.document_id, event.by_rule) for event in hidden] == [(document.id, True)]
    entry = (await r.rule_entries(document, RULES_CHANGE))[-1]
    assert entry.result.output[HIDES] == {
        "rule_id": str(rule.id),
        "version": 1,
        "name": "Weg damit",
    }
    rules = entry.result.output["rules"]
    assert isinstance(rules, list) and isinstance(rules[0], dict)
    assert rules[0]["applied"] == [{"field": HIDDEN, "old": False, "new": True}]


async def test_a_change_rule_lays_the_document_in_the_trash_after_its_other_actions(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    tag = await r.tag("Erledigt")
    rule = await r.personal_rule(
        owner,
        definition(
            "Wegwerfen",
            contact_is(acme.id),
            AddTags(frozenset({tag.id})),
            MoveToTrash(),
            triggers=CHANGE,
        ),
    )
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )
    async with world.uow() as uow:
        assert await uow.documents.find(document.id) is None
        trashed = await uow.documents.find_with_trash(document.id)
    assert trashed is not None and trashed.trash is not None
    assert trashed.trash.reason is TrashReason.RULE
    assert trashed.trash.detail == {"rule_id": str(rule.id), "version": 1, "name": "Wegwerfen"}
    assert tag.id in trashed.tag_ids
    entry = (await r.rule_entries(trashed, RULES_CHANGE))[-1]
    assert TRASHES in entry.result.output
    assert {effect["field"] for effect in _applied(entry.result.output)} == {"tags", TRASH}


async def _office_with_a_rule(r: RuleWorld, owner: User) -> Space:
    """A space whose rule would change a document that arrives and set a resubmission."""
    office = await r.world.spaces.create(Actor(owner.id), "Office")
    await r.space_rule(
        owner,
        office.id,
        definition(
            "Office",
            channel_api(),
            SetTitle("touched in the trash"),
            SetResubmission(in_days(7)),
            triggers=(Trigger.INGEST,),
        ),
    )
    return office


async def _assert_trashed_untouched(world: World, document: Document) -> None:
    async with world.uow() as uow:
        trashed = await uow.documents.find_with_trash(document.id)
    assert trashed is not None and trashed.trash is not None
    assert trashed.title != "touched in the trash"
    assert trashed.resubmission is None


async def test_a_change_rule_that_trashes_the_document_in_another_space_runs_no_rule_there(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    office = await _office_with_a_rule(r, owner)
    await r.personal_rule(
        owner,
        definition("Weg", contact_is(acme.id), SetSpace(office.id), MoveToTrash(), triggers=CHANGE),
    )
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )
    await _assert_trashed_untouched(world, document)


async def test_rules_of_the_spaces_in_a_chain_stop_at_the_one_that_trashes(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    acme = await r.contact("ACME")
    office = await _office_with_a_rule(r, owner)
    archive = await world.spaces.create(Actor(owner.id), "Archive")
    await r.space_rule(
        owner,
        archive.id,
        definition(
            "Weg",
            channel_api(),
            SetSpace(office.id),
            MoveToTrash(),
            triggers=(Trigger.INGEST,),
        ),
    )
    await r.personal_rule(
        owner,
        definition("Ablage", contact_is(acme.id), SetSpace(archive.id), triggers=CHANGE),
    )
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(contact_id=acme.id)
    )
    await _assert_trashed_untouched(world, document)


async def test_a_rule_by_date_that_trashes_the_document_in_another_space_runs_no_rule_there(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    office = await _office_with_a_rule(r, owner)
    await r.global_rule(
        by_date(
            "Weg",
            DateTrigger(base=DateBase.DOCUMENT_DATE),
            SetSpace(office.id),
            MoveToTrash(),
        )
    )
    document = await r.arrive(owner)
    await changed(r, owner, document, document_date=TODAY + timedelta(days=1))
    await run_on(r, TODAY + timedelta(days=1))
    await _assert_trashed_untouched(world, document)


async def test_applying_a_rule_that_trashes_the_document_in_another_space_runs_no_rule_there(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    office = await _office_with_a_rule(r, owner)
    document = await r.arrive(owner)
    rule = await r.personal_rule(
        owner,
        definition("Weg", channel_api(), SetSpace(office.id), MoveToTrash(), triggers=CHANGE),
    )
    await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[document.id])
    await builders.drain(r.applications)
    await _assert_trashed_untouched(world, document)


async def test_the_dry_run_of_a_rule_that_trashes_the_document_in_another_space_answers(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    office = await _office_with_a_rule(r, owner)
    document = await r.arrive(owner)
    rule = await r.personal_rule(
        owner,
        definition("Weg", channel_api(), SetSpace(office.id), MoveToTrash(), triggers=CHANGE),
    )
    preview = await r.applications.preview(Actor(owner.id), rule.id)
    assert [item.document.id for item in preview.items] == [document.id]
    assert (await r.stored(document)).title != "touched in the trash"


async def test_a_document_in_the_trash_is_not_hidden_by_a_rule(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    await r.documents.delete(Actor(owner.id), document.id)
    async with world.uow() as uow:
        trashed = await uow.documents.find_with_trash(document.id)
        assert trashed is not None
        output = await act(
            uow, trashed, world.clock.now(), hides=RuleAct(RuleId(new_id()), 1, "Weg")
        )
    assert output == {}
    assert trashed.hidden is None


def _applied(output: dict[str, Any]) -> list[dict[str, Any]]:
    return [effect for report in output["rules"] for effect in report["applied"]]


async def test_on_arrival_hiding_waits_until_the_document_is_filed(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    await r.personal_rule(
        owner, definition("Weg", channel_api(), Hide(), triggers=(Trigger.INGEST,))
    )
    green = await r.arrive(owner)
    assert green.lane is Lane.GREEN and green.hidden is not None
    (filed,) = [entry for entry in await r.log(green) if entry.node is Node.FILE]
    assert HIDES in filed.result.output

    await r.personal_rule(
        owner,
        definition(
            "Prüfen", channel_api(), ForceReview("erst ansehen"), triggers=(Trigger.INGEST,)
        ),
    )
    yellow = await r.arrive(owner)
    assert yellow.lane is Lane.YELLOW and yellow.hidden is None
    pipeline = r.pipeline()
    await pipeline.confirm(Actor(owner.id), yellow.id, DocumentChanges(), accept_suggestions=True)
    await world.drain(pipeline)
    assert (await r.stored(yellow)).hidden is not None


async def test_a_rule_by_the_retention_date_hides_on_the_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    await r.global_rule(by_date("Abgelaufen", DateTrigger(base=DateBase.RETENTION), Hide()))
    document = await r.arrive(owner)
    until = TODAY + timedelta(days=3)
    await r.documents.set_retention(Actor(owner.id), document.id, until)
    await run_on(r, until - timedelta(days=1))
    assert (await r.stored(document)).hidden is None
    await run_on(r, until)
    stored = await r.stored(document)
    assert stored.hidden is not None and stored.retention is not None
    assert stored.retention.manual
