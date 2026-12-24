"""The rules with the trigger `date` and the event `document.date_reached`: the daily run.

Why it is built so: `.knowledge/plans/date-trigger.md`."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from lekto.adapters.outbound.memory import FakePushSender
from lekto.adapters.outbound.memory.instance import MemoryInstanceRepository
from lekto.core.domain.classification import CONTACT
from lekto.core.domain.date_trigger import Bound, DateBase, DateMark, DateRun, DateTrigger
from lekto.core.domain.dates import Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ConcurrencyError, ValidationError
from lekto.core.domain.events import DateReached, ReviewRequired
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.first_runs import Decision, Verdict
from lekto.core.domain.ids import DocumentId, FieldId
from lekto.core.domain.inbox import Departure, InboxGroup, InboxTab
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import PERSON, RULES_APPLY, RULES_CHANGE, TRIGGER, Lane
from lekto.core.domain.push import PushKind
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    Action,
    Condition,
    ConditionField,
    ForceReview,
    Notify,
    Operator,
    Rule,
    RuleDefinition,
    SetContact,
    SetDocumentType,
    SetField,
    SetSpace,
    SetTitle,
    StepCondition,
    Trigger,
)
from lekto.core.domain.users import User
from lekto.core.services.rules import dates as dates_module
from lekto.core.services.rules.dates import DATES, DATES_JOB, DateRules, _Due
from tests import builders
from tests.builders import TEMPLATES
from tests.unit.services.rules_support import (
    MAX_TEXT,
    ZONE,
    RuleWorld,
    add_tags,
    all_of,
    channel_api,
    definition,
    files_into,
    has_tag,
    incoming_pdf,
    rule_world,
)
from tests.unit.services.support import World
from tests.unit.services.test_push import push, told, with_device
from tests.unit.services.test_relate_after_rules import waiting_relates

BERLIN = ZONE


def dates_of(r: RuleWorld) -> DateRules:
    return DateRules(
        r.world.uow,
        r.world.clock,
        r.world.object_store,
        r.matcher,
        TEMPLATES,
        zone=BERLIN,
        at=time(7),
        language="en",
        max_text=MAX_TEXT,
        pipeline_version="test",
    )


async def run_on(r: RuleWorld, day: date) -> int:
    """The run of the dates at 07:00 in Berlin on `day`, queued as the worker queues it."""
    dates = dates_of(r)
    await dates.schedule()
    r.world.clock.set(datetime.combine(day, time(7), BERLIN).astimezone(ZoneInfo("UTC")))
    return await builders.drain(dates)


def by_date(
    name: str,
    trigger: DateTrigger,
    *actions: Action,
    triggers: tuple[Trigger, ...] = (Trigger.DATE,),
) -> RuleDefinition:
    return RuleDefinition(
        name=name,
        conditions=all_of(channel_api()),
        actions=actions,
        triggers=frozenset(triggers),
        date=trigger,
    )


def before(field: FieldDefinition, days: int, bound: Bound | None = None) -> DateTrigger:
    return DateTrigger(
        base=DateBase.FIELD, field_id=field.id, bound=bound, shift=Shift(-days, Unit.DAYS)
    )


async def dated(r: RuleWorld, owner: User, field: FieldDefinition, value: object) -> Document:
    """A document of `owner`, processed, whose `field` holds `value`."""
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(fields={field.id: value})
    )
    return await r.stored(document)


async def tagged(r: RuleWorld, *documents: Document) -> list[bool]:
    """Whether each document has a tag now."""
    return [bool((await r.stored(document)).tag_ids) for document in documents]


async def date_entries(r: RuleWorld, document: Document) -> list[dict[str, object]]:
    return [
        dict(entry.result.input)
        for entry in await r.rule_entries(document, RULES_CHANGE)
        if entry.result.input.get(TRIGGER) == Trigger.DATE.value
    ]


async def field(r: RuleWorld, name: str, kind: FieldType = FieldType.DATE) -> FieldDefinition:
    return await r.world.master_data.create_field(Actor(r.admin.id), name, kind)


async def global_by_date(r: RuleWorld, trigger: DateTrigger, *actions: Action) -> Rule:
    return await r.global_rule(by_date("Notice", trigger, *actions))


# --- the window -------------------------------------------------------------------------------


async def test_a_rule_runs_the_morning_its_day_comes_and_not_the_day_after(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    tag = await r.tag("notice")
    # Saved on 6 October (builders.NOW): the window begins that day.
    await global_by_date(r, before(notice, 14), add_tags(tag.id))
    saved_day = await dated(r, owner, notice, date(2026, 10, 20))  # reaches 6 October
    first = await dated(r, owner, notice, date(2026, 10, 21))  # reaches 7 October
    second = await dated(r, owner, notice, date(2026, 10, 22))  # reaches 8 October

    await run_on(r, date(2026, 10, 7))
    assert await tagged(r, saved_day, first, second) == [True, True, False]
    [entry] = await date_entries(r, first)
    assert entry[DATES] == [
        {"rule_id": entry[DATES][0]["rule_id"], "day": "2026-10-21", "reached": "2026-10-07"}  # type: ignore[index]
    ]

    await run_on(r, date(2026, 10, 8))
    assert await tagged(r, second) == [True]
    assert len(await date_entries(r, first)) == 1  # not again the day after
    await run_on(r, date(2026, 10, 9))
    assert [len(await date_entries(r, item)) for item in (saved_day, first, second)] == [1, 1, 1]


async def test_a_date_changed_to_later_runs_again_and_one_before_the_window_never(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    moved = await dated(r, owner, notice, date(2026, 10, 7))
    passed = await dated(r, owner, notice, date(2026, 10, 1))  # before the rule was saved

    await run_on(r, date(2026, 10, 7))
    await r.documents.change_metadata(
        Actor(owner.id), moved.id, DocumentChanges(fields={notice.id: date(2026, 10, 9)})
    )
    await run_on(r, date(2026, 10, 8))
    await run_on(r, date(2026, 10, 9))
    assert [entry["dates"][0]["reached"] for entry in await date_entries(r, moved)] == [  # type: ignore[index]
        "2026-10-07",
        "2026-10-09",
    ]
    assert await date_entries(r, passed) == []


async def test_saving_or_switching_on_a_rule_sets_nothing_off_for_days_passed(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    document = await dated(r, owner, notice, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))  # no rule yet
    await run_on(r, date(2026, 10, 8))
    rule = await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    await run_on(r, date(2026, 10, 9))
    await r.rules.set_enabled(Actor(r.admin.id), rule.id, False)
    await r.rules.set_enabled(Actor(r.admin.id), rule.id, True)
    await run_on(r, date(2026, 10, 10))
    assert await date_entries(r, document) == []


async def test_a_worker_down_for_days_catches_each_day_up_once(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    documents = [
        await dated(r, owner, notice, date(2026, 10, day)) for day in (7, 8, 9, 10, 11, 12)
    ]
    await run_on(r, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 11))  # three days without a run
    await run_on(r, date(2026, 10, 11))  # once more the same day
    assert [len(await date_entries(r, document)) for document in documents] == [1] * 5 + [0]


async def test_the_run_is_due_at_the_time_of_day_in_the_zone_and_counts_its_days(
    world: World,
) -> None:
    r = await rule_world(world)
    dates = dates_of(r)
    await dates.schedule()
    [job] = await builders.queued_jobs(world.uow, DATES_JOB, now=builders.NOW)
    assert job.run_at == datetime(2026, 10, 7, 5, tzinfo=ZoneInfo("UTC"))  # 07:00 in summer
    # Late in the evening by UTC it is the next day in Berlin already.
    world.clock.set(datetime(2026, 10, 6, 23, 30, tzinfo=ZoneInfo("UTC")))
    await dates.schedule()
    assert await builders.drain(dates) == 0  # not due yet
    world.clock.set(datetime(2026, 10, 7, 5, tzinfo=ZoneInfo("UTC")))
    assert await builders.drain(dates) == 1
    async with world.uow() as uow:
        assert await uow.instance.date_run() == DateRun(date(2026, 10, 7), world.clock.now())
    [job] = await builders.queued_jobs(world.uow, DATES_JOB, now=world.clock.now())
    assert job.run_at == datetime(2026, 10, 8, 5, tzinfo=ZoneInfo("UTC"))


async def test_a_run_late_by_utc_takes_the_day_in_the_time_zone(world: World) -> None:
    """The run of 6 October, 07:00, held up until `LATE`: it is the run of the 7th."""
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    urgent = await r.tag("Urgent")
    await r.global_rule(by_date("Due", before(due, 0), add_tags(urgent.id)))
    document = await dated(r, owner, due, date(2026, 10, 7))
    dates = dates_of(r)
    world.clock.set(datetime(2026, 10, 6, 4, tzinfo=ZoneInfo("UTC")))
    await dates.schedule()
    world.clock.set(builders.LATE)

    assert await builders.drain(dates) == 1

    async with world.uow() as uow:
        assert await uow.instance.date_run() == DateRun(date(2026, 10, 7), builders.LATE)
    assert await tagged(r, document) == [True]


async def test_a_time_set_earlier_brings_the_queued_run_forward(world: World) -> None:
    r = await rule_world(world)
    await dates_of(r).schedule()
    earlier = DateRules(
        world.uow,
        world.clock,
        world.object_store,
        r.matcher,
        TEMPLATES,
        zone=BERLIN,
        at=time(6, 15),
        language="en",
        max_text=MAX_TEXT,
        pipeline_version="test",
    )
    await earlier.schedule()
    [job] = await builders.queued_jobs(world.uow, DATES_JOB, now=builders.NOW)
    assert job.run_at == datetime(2026, 10, 7, 4, 15, tzinfo=ZoneInfo("UTC"))


# --- which documents ------------------------------------------------------------------------


async def test_a_rule_whose_day_is_the_calendar_s_end_does_not_stop_the_other_rules(
    world: World,
) -> None:
    """One rule is added, 2026 years later (the first day of the calendar reaches 1 January
    2027), another added, 7972 years before (the last day of the calendar reaches 31 December
    2027)."""
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    odd = (await r.tag("odd")).id
    for years in (2026, -7972):
        trigger = DateTrigger(base=DateBase.ADDED, shift=Shift(years, Unit.YEARS))
        await global_by_date(r, trigger, add_tags(odd))
    document = await dated(r, owner, notice, date(2027, 12, 31))

    await run_on(r, date(2027, 12, 31))

    assert await tagged(r, document) == [True]


async def test_a_document_in_the_trash_never_sets_a_rule_off(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    document = await dated(r, owner, notice, date(2026, 10, 7))
    await r.documents.delete(Actor(owner.id), document.id)
    await run_on(r, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 8))
    await world.trash.restore(Actor(owner.id), document.id)
    await run_on(r, date(2026, 10, 9))  # its day lies before the window now
    assert await date_entries(r, document) == []


async def test_a_document_in_processing_runs_once_it_is_done(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    tag = await r.tag("welcome")
    await global_by_date(
        r,
        DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.DAYS)),
        add_tags(tag.id),
    )
    pipeline = r.pipeline()
    received = await pipeline.receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    await run_on(r, date(2026, 10, 7))
    async with world.uow() as uow:
        rule_id = (await uow.rules.list_for(spaces=None, include_global=True))[0].id
        marks = await uow.rules.date_marks(rule_id, [received.id])
    assert marks == [DateMark(rule_id, received.id, date(2026, 10, 7), pending=True)]
    assert await tagged(r, received) == [False]

    await world.drain(pipeline)
    await run_on(r, date(2026, 10, 8))
    assert await tagged(r, received) == [True]
    [entry] = await date_entries(r, received)
    assert entry[DATES][0]["reached"] == "2026-10-07"  # type: ignore[index]


async def test_a_space_rule_runs_on_the_documents_of_its_space_only(world: World) -> None:
    r = await rule_world(world)
    owner, other = await world.user(), await world.user()
    notice = await field(r, "Cancellable by")
    await r.personal_rule(
        owner, by_date("Mine", before(notice, 0), add_tags((await r.tag("x")).id))
    )
    mine = await dated(r, owner, notice, date(2026, 10, 7))
    theirs = await dated(r, other, notice, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))
    assert await tagged(r, mine, theirs) == [True, False]


async def test_a_pending_mark_does_not_run_a_space_rule_outside_its_space(world: World) -> None:
    r = await rule_world(world)
    alice, bob = await world.user(), await world.user()
    theirs = await world.personal_space(bob)
    tag = await r.tag("alice-only")
    # Alice's rules: on arrival her uploads are handed over to Bob; the day after they came in,
    # her rule by date tags them.
    await r.personal_rule(alice, files_into(theirs))
    await r.personal_rule(
        alice,
        by_date(
            "Mine",
            DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.DAYS)),
            add_tags(tag.id),
        ),
    )
    pipeline = r.pipeline()
    received = await pipeline.receive(Actor(alice.id), incoming_pdf(), filename="a.pdf")
    await run_on(r, date(2026, 10, 7))  # still in processing: a pending mark
    await world.drain(pipeline)  # handed over into Bob's personal space
    assert (await r.stored(received)).space_id == theirs.id

    await run_on(r, date(2026, 10, 8))

    assert await tagged(r, received) == [False]
    async with world.uow() as uow:
        rule_id = next(
            rule.id
            for rule in await uow.rules.list_for(spaces=None, include_global=True)
            if rule.definition.date is not None
        )
        assert await uow.rules.date_marks(rule_id, [received.id]) == []  # forgotten


async def test_a_document_moved_during_the_run_gets_no_rule_of_the_space_it_left(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    archive = await world.spaces.create(Actor(owner.id), "Archive")
    rule = await r.personal_rule(
        owner, by_date("Mine", before(notice, 0), add_tags((await r.tag("mine")).id))
    )
    document = await dated(r, owner, notice, date(2026, 10, 7))
    original = DateRules._document

    async def moved_meanwhile(
        self: DateRules,
        id: DocumentId,
        items: Sequence[_Due],
        definitions: Mapping[FieldId, FieldDefinition],
        following: Sequence[Rule],
    ) -> None:
        # Found in the space of the rule, filed elsewhere before the run reaches it.
        await r.documents.move(Actor(owner.id), id, archive.id)
        await original(self, id, items, definitions, following)

    monkeypatch.setattr(DateRules, "_document", moved_meanwhile)
    await run_on(r, date(2026, 10, 7))

    assert (await r.stored(document)).space_id == archive.id
    assert await tagged(r, document) == [False]
    assert await date_entries(r, document) == []
    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [document.id]) == []


async def test_the_end_of_a_period_and_the_conditions_on_the_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    term = await field(r, "Term", FieldType.PERIOD)
    tag = await r.tag("ends")
    rule = RuleDefinition(
        name="Ends",
        conditions=all_of(channel_api()),
        actions=(add_tags(tag.id),),
        triggers=frozenset({Trigger.DATE}),
        date=before(term, 7, Bound.END),
    )
    await r.global_rule(rule)
    ending = await dated(r, owner, term, Period(date(2025, 10, 1), date(2026, 10, 14)))
    starting = await dated(r, owner, term, Period(date(2026, 10, 14), date(2027, 10, 13)))
    await run_on(r, date(2026, 10, 7))
    assert await tagged(r, ending, starting) == [True, False]


# --- what the templates see -------------------------------------------------------------------


async def test_the_templates_see_the_day_reached(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(
        r,
        before(notice, 14),
        SetTitle("{{ trigger.date }}: {{ trigger.day }} from {{ trigger.reached }}"),
    )
    document = await dated(r, owner, notice, date(2026, 10, 21))
    await run_on(r, date(2026, 10, 7))
    title = (await r.stored(document)).title
    assert title == "Cancellable by: 2026-10-21 from 2026-10-07"


async def test_a_condition_after_a_step_sees_what_it_wrote_of_the_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    note = await field(r, "Note", FieldType.TEXT)
    noted = Condition(
        field=ConditionField.FIELD, op=Operator.CONTAINS, value="2026-10-21", field_id=note.id
    )
    await global_by_date(
        r,
        before(notice, 14),
        SetField(note.id, "until {{ trigger.day }}"),
        StepCondition(all_of(noted)),
        add_tags((await r.tag("notice")).id),
    )
    document = await dated(r, owner, notice, date(2026, 10, 21))
    await run_on(r, date(2026, 10, 7))
    assert await tagged(r, document) == [True]


async def test_a_rule_notifies_the_editors_on_the_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    sender = FakePushSender()
    service = push(world, sender)
    await with_device(world, service, owner)
    notice = await field(r, "Cancellable by")
    await global_by_date(
        r, before(notice, 14), Notify("Cancel by {{ trigger.day | date: '%d.%m.%Y' }}")
    )
    document = await dated(r, owner, notice, date(2026, 10, 21))

    await run_on(r, date(2026, 10, 6))
    assert await told(world, service, sender) == []
    await run_on(r, date(2026, 10, 7))

    (message,) = await told(world, service, sender)
    assert (message.kind, message.params["title"]) == (PushKind.RULE, "Cancel by 21.10.2026")
    assert message.url == f"/ui/documents/{document.id}"


async def test_a_date_set_after_the_run_to_the_day_of_the_run_sets_the_rule_off_the_next_run(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    document = await dated(r, owner, notice, date(2026, 10, 20))
    await run_on(r, date(2026, 10, 7))
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(fields={notice.id: date(2026, 10, 7)})
    )
    assert await date_entries(r, document) == []

    await run_on(r, date(2026, 10, 8))

    assert [entry["dates"][0]["reached"] for entry in await date_entries(r, document)] == [  # type: ignore[index]
        "2026-10-07"
    ]


async def test_a_rule_saved_before_the_run_does_not_reach_back_to_the_days_between_the_runs(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await run_on(r, date(2026, 10, 7))
    world.clock.set(datetime(2026, 10, 9, 6, tzinfo=BERLIN).astimezone(ZoneInfo("UTC")))
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    between = await dated(r, owner, notice, date(2026, 10, 8))  # its day passed before it was saved
    today = await dated(r, owner, notice, date(2026, 10, 9))

    await run_on(r, date(2026, 10, 9))

    assert [len(await date_entries(r, item)) for item in (between, today)] == [0, 1]


async def test_a_rule_saved_after_midnight_counts_from_the_day_in_the_time_zone(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    # 00:30 on 7 October in Berlin is still 6 October in UTC.
    world.clock.set(datetime(2026, 10, 7, 0, 30, tzinfo=BERLIN).astimezone(ZoneInfo("UTC")))
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    yesterday = await dated(r, owner, notice, date(2026, 10, 6))
    today = await dated(r, owner, notice, date(2026, 10, 7))

    await run_on(r, date(2026, 10, 7))

    assert [len(await date_entries(r, item)) for item in (yesterday, today)] == [0, 1]


# --- dates that passed -----------------------------------------------------------------------


async def test_the_dry_run_reaches_the_dates_that_passed_and_applying_marks_them(
    world: World,
) -> None:
    """Saving the rule sets nothing off for days passed; the dry run lists the documents whose
    day has come, today included, and applying runs the rule on them as on their day, once."""
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    world.clock.set(
        datetime(2026, 10, 7, 6, tzinfo=BERLIN).astimezone(ZoneInfo("UTC"))
    )  # before the run
    passed = await dated(r, owner, notice, date(2026, 10, 15))  # its day: October 1
    today = await dated(r, owner, notice, date(2026, 10, 21))  # its day: today
    await dated(r, owner, notice, date(2026, 11, 30))  # its day: November 16
    await r.arrive(owner)  # without the date
    rule = await global_by_date(r, before(notice, 14), SetTitle("Cancel by {{ trigger.day }}"))

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert {(item.document.id, item.reached) for item in preview.items} == {
        (passed.id, date(2026, 10, 1)),
        (today.id, date(2026, 10, 7)),
    }
    await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[passed.id, today.id])
    await builders.drain(r.applications)
    assert (await r.stored(passed)).title == "Cancel by 2026-10-15"
    assert (await r.stored(today)).title == "Cancel by 2026-10-21"
    async with world.uow() as uow:
        marks = await uow.rules.date_marks(rule.id, [passed.id, today.id])
    assert {(mark.document_id, mark.day) for mark in marks} == {
        (passed.id, date(2026, 10, 1)),
        (today.id, date(2026, 10, 7)),
    }
    [entry] = await r.rule_entries(today, RULES_APPLY)
    assert entry.result.input[DATES] == [
        {"rule_id": str(rule.id), "day": "2026-10-21", "reached": "2026-10-07"}
    ]

    await run_on(r, date(2026, 10, 7))
    assert await date_entries(r, today) == []  # applied today already
    assert (await r.applications.preview(Actor(owner.id), rule.id)).items == ()


async def test_applying_leaves_the_day_to_the_run_where_the_change_does_not_fit(
    world: World,
) -> None:
    """A title too long: applying skips the document and marks nothing, so the run of the dates
    runs the rule on it and logs why."""
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    world.clock.set(datetime(2026, 10, 7, 6, tzinfo=BERLIN).astimezone(ZoneInfo("UTC")))
    today = await dated(r, owner, notice, date(2026, 10, 21))  # its day: today
    too_long = SetTitle("{% for i in (1..501) %}x{% endfor %}")
    rule = await global_by_date(r, before(notice, 14), too_long)

    started = await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[today.id])
    await builders.drain(r.applications)

    done = await r.applications.get(Actor(owner.id), started.id)
    assert [id for id, _ in done.skipped] == [today.id]
    async with world.uow() as uow:
        assert not await uow.rules.date_marks(rule.id, [today.id])
    await run_on(r, date(2026, 10, 7))
    assert len(await date_entries(r, today)) == 1


async def test_a_rule_applied_while_the_run_goes_does_not_run_there_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), SetTitle("Due {{ trigger.day }}"))
    document = await dated(r, owner, notice, date(2026, 10, 7))
    original = DateRules._document

    async def applied_meanwhile(
        self: DateRules,
        id: DocumentId,
        items: Sequence[_Due],
        definitions: Mapping[FieldId, FieldDefinition],
        following: Sequence[Rule],
    ) -> None:
        # A person applies the rule from its dry run after the run read the marks and before it
        # reaches the document.
        await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[id])
        await builders.drain(r.applications)
        await original(self, id, items, definitions, following)

    monkeypatch.setattr(DateRules, "_document", applied_meanwhile)
    await run_on(r, date(2026, 10, 7))

    assert len(await r.rule_entries(document, RULES_APPLY)) == 1  # the application ran
    assert await date_entries(r, document) == []  # the run did not run the rule there again


async def test_the_dry_run_takes_the_day_in_the_time_zone_after_midnight(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    # 00:30 on 7 October in Berlin is still 6 October in UTC.
    world.clock.set(datetime(2026, 10, 7, 0, 30, tzinfo=BERLIN).astimezone(ZoneInfo("UTC")))
    rule = await global_by_date(r, before(notice, 0), SetTitle("Due {{ trigger.day }}"))
    today = await dated(r, owner, notice, date(2026, 10, 7))
    await dated(r, owner, notice, date(2026, 10, 8))

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert [(item.document.id, item.reached) for item in preview.items] == [
        (today.id, date(2026, 10, 7))
    ]


async def test_the_dry_run_leaves_out_the_documents_the_rule_ran_on_for_their_day(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), Notify("Due {{ trigger.day }}"))
    ran = await dated(r, owner, notice, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))
    waiting = await dated(r, owner, notice, date(2026, 10, 7))  # its day came after the run
    assert len(await date_entries(r, ran)) == 1

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert [item.document.id for item in preview.items] == [waiting.id]


async def test_the_dry_run_names_a_document_whose_date_moved_to_another_day_that_passed(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), Notify("Due {{ trigger.day }}"))
    document = await dated(r, owner, notice, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))
    assert len(await date_entries(r, document)) == 1
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(fields={notice.id: date(2026, 10, 5)})
    )

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert [(item.document.id, item.reached) for item in preview.items] == [
        (document.id, date(2026, 10, 5))
    ]
    await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[document.id])
    await builders.drain(r.applications)
    async with world.uow() as uow:
        marks = await uow.rules.date_marks(rule.id, [document.id])
    assert {mark.day for mark in marks} == {date(2026, 10, 5), date(2026, 10, 7)}


async def test_the_dry_run_names_a_document_whose_mark_was_pending_and_is_done_now(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), SetTitle("Due {{ trigger.day }}"))
    document = await dated(r, owner, notice, date(2026, 10, 6))
    async with world.uow() as uow:  # the rule asked for it while the document was in processing
        await uow.rules.mark_dates(
            [DateMark(rule.id, document.id, date(2026, 10, 6), pending=True)]
        )
        await uow.commit()

    preview = await r.applications.preview(Actor(owner.id), rule.id)

    assert [item.document.id for item in preview.items] == [document.id]


async def test_applying_does_not_run_the_rule_where_it_ran_for_the_day_meanwhile(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), Notify("Due {{ trigger.day }}"))
    ran = await dated(r, owner, notice, date(2026, 10, 7))
    waiting = await dated(r, owner, notice, date(2026, 10, 7))
    world.clock.set(datetime(2026, 10, 7, 6, tzinfo=BERLIN).astimezone(ZoneInfo("UTC")))
    before_run = await r.applications.preview(Actor(owner.id), rule.id)
    assert {item.document.id for item in before_run.items} == {ran.id, waiting.id}
    await run_on(r, date(2026, 10, 7))  # the run takes `ran` and `waiting` meanwhile
    await r.applications.start(Actor(owner.id), rule.id, version=1, documents=[ran.id, waiting.id])
    await builders.drain(r.applications)

    assert [len(await r.rule_entries(item, RULES_APPLY)) for item in (ran, waiting)] == [0, 0]
    assert [len(await date_entries(r, item)) for item in (ran, waiting)] == [1, 1]


# --- the mechanics of the run -----------------------------------------------------------------


class Ticking:
    """A clock for the budget of a run: every reading is one second later."""

    def __init__(self) -> None:
        self.seconds = 0.0

    def monotonic(self) -> float:
        self.seconds += 1
        return self.seconds


async def test_a_run_over_its_budget_goes_on_in_a_new_job(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    documents = [await dated(r, owner, notice, date(2026, 10, 7)) for _ in range(5)]
    monkeypatch.setattr(dates_module, "monotonic", Ticking())
    monkeypatch.setattr(dates_module, "BUDGET", timedelta(seconds=2.5))

    jobs = await run_on(r, date(2026, 10, 7))

    assert jobs > 1  # each job stopped over its budget and queued the rest
    assert [len(await date_entries(r, document)) for document in documents] == [1] * 5
    assert [reached(world, document) for document in documents] == [
        [("field.cancellable_by", date(2026, 10, 7))]
    ] * 5
    async with world.uow() as uow:
        assert await uow.instance.date_run() is not None


async def test_a_document_changed_meanwhile_is_tried_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    document = await dated(r, owner, notice, date(2026, 10, 7))
    original = DateRules._apply
    attempts = 0

    async def conflicting_once(self: DateRules, *args: object, **kwargs: object) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ConcurrencyError("changed meanwhile")
        await original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(DateRules, "_apply", conflicting_once)
    await run_on(r, date(2026, 10, 7))

    assert attempts == 2
    assert await tagged(r, document) == [True]
    assert len(await date_entries(r, document)) == 1


async def test_the_pending_mark_of_a_deleted_rule_is_forgotten(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    rule = await global_by_date(
        r,
        DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.DAYS)),
        add_tags((await r.tag("welcome")).id),
    )
    received = await r.pipeline().receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    await run_on(r, date(2026, 10, 7))
    async with world.uow() as uow:
        assert len(await uow.rules.date_marks(rule.id, [received.id])) == 1

    await r.rules.delete(Actor(r.admin.id), rule.id)

    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [received.id]) == []


async def test_the_pending_mark_of_a_paused_rule_is_forgotten(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    rule = await global_by_date(
        r,
        DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.DAYS)),
        add_tags((await r.tag("welcome")).id),
    )
    received = await r.pipeline().receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    await run_on(r, date(2026, 10, 7))
    await r.rules.set_enabled(Actor(r.admin.id), rule.id, False)

    await run_on(r, date(2026, 10, 8))

    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [received.id]) == []


async def test_the_pending_mark_of_a_document_in_the_trash_is_forgotten(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    rule = await global_by_date(
        r,
        DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.DAYS)),
        add_tags((await r.tag("welcome")).id),
    )
    pipeline = r.pipeline()
    received = await pipeline.receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    await run_on(r, date(2026, 10, 7))
    await world.drain(pipeline)
    await r.documents.delete(Actor(owner.id), received.id)

    await run_on(r, date(2026, 10, 8))

    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [received.id]) == []


async def test_a_date_changed_in_processing_sets_off_the_new_day_only(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), add_tags((await r.tag("due")).id))
    document = await dated(r, owner, notice, date(2026, 10, 20))
    async with world.uow() as uow:  # marked pending for the day it had when it was in processing
        await uow.rules.mark_dates(
            [DateMark(rule.id, document.id, date(2026, 10, 7), pending=True)]
        )
        await uow.commit()

    await run_on(r, date(2026, 10, 7))

    assert await date_entries(r, document) == []  # its day is October 20 now
    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [document.id]) == []  # the old day is forgotten


async def test_a_condition_that_holds_only_the_day_after_does_not_set_the_rule_off_late(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    tag = await r.tag("confirmed")
    await r.global_rule(
        RuleDefinition(
            name="Confirmed",
            conditions=all_of(has_tag(tag.id)),
            actions=(SetTitle("Due"),),
            triggers=frozenset({Trigger.DATE}),
            date=before(notice, 0),
        )
    )
    document = await dated(r, owner, notice, date(2026, 10, 7))

    await run_on(r, date(2026, 10, 7))  # the document has not the tag on its day
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({tag.id}))
    )
    await run_on(r, date(2026, 10, 8))

    assert await date_entries(r, document) == []
    assert (await r.stored(document)).title != "Due"


async def test_a_value_a_person_set_stays_when_the_day_comes(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 0), SetTitle("Due {{ trigger.day }}"))
    document = await dated(r, owner, notice, date(2026, 10, 7))
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(title="Our own title")
    )

    await run_on(r, date(2026, 10, 7))

    assert (await r.stored(document)).title == "Our own title"


async def test_a_document_a_rule_files_into_a_space_meets_the_rules_of_that_space(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    archive = await world.spaces.create(Actor(owner.id), "Archive")
    tag = await r.tag("archived")
    await r.space_rule(owner, archive.id, definition("Tag", channel_api(), add_tags(tag.id)))
    await r.personal_rule(owner, by_date("Archive", before(notice, 0), SetSpace(archive.id)))
    document = await dated(r, owner, notice, date(2026, 10, 7))

    await run_on(r, date(2026, 10, 7))

    stored = await r.stored(document)
    assert stored.space_id == archive.id
    assert stored.tag_ids == {tag.id}  # the rule of the archive ran on it


async def test_a_rule_that_changes_what_relations_rest_on_queues_the_relating(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    invoice = (await r.document_type("Invoice")).id
    await r.global_rule(
        by_date("Type", DateTrigger(base=DateBase.DOCUMENT_DATE), SetDocumentType(invoice))
    )
    document = await r.arrive(owner)
    async with (
        world.uow() as uow
    ):  # dated without a person's change, which would queue the relating
        stored = await uow.documents.get(document.id)
        stored.apply_changes(
            DocumentChanges(document_date=date(2026, 10, 7)), {}, world.clock.now()
        )
        await uow.documents.update(stored)
        await uow.commit()
    assert waiting_relates(r, document) == 0

    await run_on(r, date(2026, 10, 7))

    assert (await r.stored(document)).document_type_id == invoice
    assert waiting_relates(r, document) == 1


# --- the event --------------------------------------------------------------------------------


def reached(world: World, document: Document) -> list[tuple[str, date]]:
    """The dates and days `document.date_reached` went out for on `document`, in order."""
    return [
        (event.date, event.day)
        for event in world.events()
        if isinstance(event, DateReached) and event.document_id == document.id
    ]


async def test_the_dates_of_today_send_date_reached(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    term = await field(r, "Term", FieldType.PERIOD)
    document = await dated(r, owner, due, date(2026, 10, 7))
    await r.documents.change_metadata(
        Actor(owner.id),
        document.id,
        DocumentChanges(
            document_date=date(2026, 10, 8),
            fields={term.id: Period(date(2026, 10, 8), date(2026, 10, 9))},
        ),
    )

    await run_on(r, date(2026, 10, 7))
    assert reached(world, document) == [("field.due", date(2026, 10, 7))]
    await run_on(r, date(2026, 10, 9))  # 7 to 9 October; the 7th went out already
    await run_on(r, date(2026, 10, 9))  # nothing new the same day
    assert reached(world, document) == [
        ("field.due", date(2026, 10, 7)),
        ("document_date", date(2026, 10, 8)),
        ("field.term.start", date(2026, 10, 8)),
        ("field.term.end", date(2026, 10, 9)),
    ]


async def test_the_resubmission_and_the_retention_date_send_date_reached(world: World) -> None:
    """Both by their name, each on its day."""
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    actor = Actor(owner.id)
    await r.documents.resubmit(actor, document.id, date(2026, 10, 7), "Call the landlord")
    await r.documents.set_retention(actor, document.id, date(2026, 10, 8))

    await run_on(r, date(2026, 10, 7))
    assert reached(world, document) == [("resubmission", date(2026, 10, 7))]
    await run_on(r, date(2026, 10, 8))
    assert reached(world, document) == [
        ("resubmission", date(2026, 10, 7)),
        ("retention", date(2026, 10, 8)),
    ]


async def test_a_date_set_after_the_run_to_its_day_sends_date_reached_with_the_next_run(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    await run_on(r, date(2026, 10, 7))
    document = await dated(r, owner, due, date(2026, 10, 7))  # after the run, its day
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(document_date=date(2026, 10, 7))
    )

    await run_on(r, date(2026, 10, 8))

    assert reached(world, document) == [
        ("document_date", date(2026, 10, 7)),
        ("field.due", date(2026, 10, 7)),
    ]


async def test_a_second_date_of_the_document_on_a_day_sent_sends_date_reached_with_the_next_run(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    document = await r.arrive(owner)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(document_date=date(2026, 10, 7))
    )
    await run_on(r, date(2026, 10, 7))
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(fields={due.id: date(2026, 10, 7)})
    )

    await run_on(r, date(2026, 10, 8))

    assert reached(world, document) == [
        ("document_date", date(2026, 10, 7)),
        ("field.due", date(2026, 10, 7)),
    ]


async def test_a_worker_down_for_days_sends_date_reached_once_for_each_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    documents = [await dated(r, owner, due, date(2026, 10, day)) for day in (6, 7, 8, 9, 10, 11)]
    await run_on(r, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 11))  # three days without a run

    assert [reached(world, document) for document in documents] == [
        [],  # before the first run
        *([("field.due", date(2026, 10, day))] for day in (7, 8, 9, 10, 11)),
    ]
    async with world.uow() as uow:  # no later run looks back before the day of this one
        kept = await uow.date_event_marks.within(date(2026, 10, 1), date(2026, 10, 31))
    assert {mark.day for mark in kept} == {date(2026, 10, 11)}


async def test_a_renamed_field_sends_no_second_date_reached_for_its_day(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    document = await dated(r, owner, due, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))
    await r.world.master_data.change_field(Actor(r.admin.id), due.id, name="Deadline")
    renamed = await dated(r, owner, due, date(2026, 10, 7))  # after the run, its day

    await run_on(r, date(2026, 10, 8))

    assert reached(world, document) == [("field.due", date(2026, 10, 7))]
    assert reached(world, renamed) == [("field.deadline", date(2026, 10, 7))]


async def test_a_run_that_fails_before_it_is_recorded_sends_date_reached_once_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    due = await field(r, "Due")
    document = await dated(r, owner, due, date(2026, 10, 7))
    original = MemoryInstanceRepository.record_date_run
    failures = 0

    async def failing_once(self: MemoryInstanceRepository, run: DateRun) -> None:
        nonlocal failures
        failures += 1
        if failures == 1:
            raise RuntimeError("gone")
        await original(self, run)

    monkeypatch.setattr(MemoryInstanceRepository, "record_date_run", failing_once)
    await run_on(r, date(2026, 10, 7))
    assert reached(world, document) == []  # the events went with the run's transaction
    world.clock.advance(dates_module.RETRY)
    await builders.drain(dates_of(r))
    await run_on(r, date(2026, 10, 8))

    assert failures == 3
    assert reached(world, document) == [("field.due", date(2026, 10, 7))]


async def test_the_marks_stay_and_the_dry_run_leaves_the_document_out_days_later(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    rule = await global_by_date(r, before(notice, 0), Notify("Due {{ trigger.day }}"))
    ran = await dated(r, owner, notice, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 7))
    await run_on(r, date(2026, 10, 12))
    await run_on(r, date(2026, 10, 13))

    cleanup = world.maintenance()
    await cleanup.schedule()
    assert await cleanup.run_next_job()

    assert (await r.applications.preview(Actor(owner.id), rule.id)).items == ()
    async with world.uow() as uow:
        assert await uow.rules.date_marks(rule.id, [ran.id]) == [
            DateMark(rule.id, ran.id, date(2026, 10, 7))
        ]


async def test_only_a_rule_by_date_writes_the_day_reached(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    title = SetTitle("{{ trigger.date }} {{ trigger.day | date: '%Y' }} {{ trigger.reached }}")
    assert await r.personal_rule(owner, by_date("Days", before(notice, 1), title))
    with pytest.raises(ValidationError, match=r"actions\[0\]: unknown value trigger\.date"):
        await r.personal_rule(owner, definition("Change", channel_api(), title))
    with pytest.raises(ValidationError, match=r"unknown value trigger\.when"):
        await r.personal_rule(
            owner, by_date("Typo", before(notice, 1), SetTitle("{{ trigger.when }}"))
        )


# --- a review without yellow ------------------------------------------------------------------


async def test_a_forced_review_on_its_day_holds_the_green_document_for_its_editors(
    world: World,
) -> None:
    """The document stays green and stands under review until a person confirms it as it
    is; the editors learn of it as of a yellow one."""
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 14), ForceReview("cancel in time"))
    document = await dated(r, owner, notice, date(2026, 10, 21))
    seen = len(world.events())

    await run_on(r, date(2026, 10, 7))

    stored = await r.stored(document)
    assert stored.lane is Lane.GREEN
    assert [review.reason.text for review in stored.reviews] == ["rule 'Notice': cancel in time"]
    waiting = [event for event in world.events()[seen:] if isinstance(event, ReviewRequired)]
    assert [event.lane for event in waiting] == [Lane.GREEN]
    items = await world.inbox.items(Actor(owner.id), grouped=True)
    assert [(item.document.id, item.group) for item in items] == [(document.id, InboxGroup.REVIEW)]
    summary = await world.inbox.summary(Actor(owner.id))
    assert summary.counts[InboxTab.REVIEW] == 1

    pipeline = world.pipeline()
    with pytest.raises(ValidationError, match="as the document is"):
        await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges(title="Other"))
    view = await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())

    assert view is not None
    assert (view.document.reviews, view.document.lane) == ((), Lane.GREEN)
    [done] = await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)
    assert done.state.done is not None
    assert (done.document.id, done.state.done.how) == (document.id, Departure.CONFIRMED)
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    [confirmed] = [entry for entry in log if entry.result.model_version == PERSON]
    assert confirmed.result.output["reviews"] == ["rule 'Notice': cancel in time"]


async def test_confirming_a_review_with_a_space_is_refused(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await global_by_date(r, before(notice, 14), ForceReview("cancel in time"))
    document = await dated(r, owner, notice, date(2026, 10, 21))
    await run_on(r, date(2026, 10, 7))
    archive = await world.spaces.create(Actor(owner.id), "Archive")

    with pytest.raises(ValidationError, match="as the document is"):
        await world.pipeline().confirm(
            Actor(owner.id), document.id, DocumentChanges(), space=archive.id
        )

    stored = await r.stored(document)
    assert (stored.under_review, stored.space_id) == (True, document.space_id)


async def test_confirming_a_review_keeps_the_verdicts_on_the_metadata(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    contact = await r.contact("Acme")
    await r.global_rule(definition("Acme", channel_api(), SetContact(contact.id)))
    await r.global_rule(
        by_date("Review", DateTrigger(base=DateBase.DOCUMENT_DATE), ForceReview("cancel in time"))
    )
    document = await r.arrive(owner)
    async with world.uow() as uow:  # dated without a person's change, which would judge it
        stored = await uow.documents.get(document.id)
        stored.apply_changes(
            DocumentChanges(document_date=date(2026, 10, 7)), {}, world.clock.now()
        )
        await uow.documents.update(stored)
        await uow.commit()
    await run_on(r, date(2026, 10, 7))
    stored = await r.stored(document)
    assert (stored.under_review, stored.contact_id) == (True, contact.id)

    await world.pipeline().confirm(Actor(owner.id), document.id, DocumentChanges())

    async with world.uow() as uow:
        found = {item.field: item for item in await uow.processing_facts.verdicts(document.id)}
    assert (found[CONTACT].verdict, found[CONTACT].decision) == (Verdict.TAKEN, Decision.INBOX)
