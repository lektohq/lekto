"""The document a trigger `date` reaches next, for the rule editor (`RuleService.date_sample`).
Today is 6 October 2026 (`builders.NOW`), in Berlin as in UTC."""

import uuid
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.date_trigger import Bound, DateBase, DateTrigger
from lekto.core.domain.dates import End, Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import DocumentId, FieldId, SpaceId
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
from lekto.core.services.rules import RuleService
from tests.builders import TEMPLATES
from tests.unit.services.rules_support import ZONE, RuleWorld, rule_world
from tests.unit.services.support import World


def rules_in(r: RuleWorld, zone: ZoneInfo) -> RuleService:
    return RuleService(r.world.uow, r.world.clock, TEMPLATES, r.matcher, zone=zone, language="en")


async def field(r: RuleWorld, name: str, kind: FieldType = FieldType.DATE) -> FieldDefinition:
    return await r.world.master_data.create_field(Actor(r.admin.id), name, kind)


def on(field: FieldDefinition, bound: Bound | None = None, days: int = 0) -> DateTrigger:
    """The day of `field` (of a period its `bound`), shifted by `days` (before: negative)."""
    return DateTrigger(
        base=DateBase.FIELD,
        field_id=field.id,
        bound=bound,
        shift=Shift(days, Unit.DAYS) if days else None,
    )


async def holding(
    r: RuleWorld, owner: User, field: FieldDefinition, value: object, space: SpaceId | None = None
) -> Document:
    """A document of `owner` (in `space`, else their personal one) whose `field` holds `value`."""
    document = await r.arrive(owner, space=space)
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(fields={field.id: value})
    )
    return await r.stored(document)


async def sample(
    r: RuleWorld, user: User, trigger: DateTrigger, space: SpaceId | None = None
) -> tuple[DocumentId, date, date, bool] | None:
    """The document shown, its date, the day it reaches and whether that passed."""
    found = await r.rules.date_sample(Actor(user.id), trigger, space=space)
    if found is None:
        return None
    return found.document.id, found.base, found.reached, found.passed


async def shown(
    r: RuleWorld, user: User, trigger: DateTrigger, space: SpaceId | None = None
) -> DocumentId | None:
    """The document shown."""
    found = await sample(r, user, trigger, space)
    return None if found is None else found[0]


async def test_a_shift_before_shows_the_document_whose_day_comes_not_one_already_passed(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await holding(r, owner, notice, date(2026, 10, 15))  # reached 1 October: passed
    later = await holding(r, owner, notice, date(2026, 11, 10))  # reaches 27 October
    await holding(r, owner, notice, date(2027, 1, 10))

    found = await sample(r, owner, on(notice, days=-14))

    assert found == (later.id, date(2026, 11, 10), date(2026, 10, 27), False)


async def test_a_period_shows_the_next_start_or_the_next_end(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    term = await field(r, "Term", FieldType.PERIOD)
    running = await holding(r, owner, term, Period(date(2025, 1, 1), date(2027, 6, 30)))
    starting = await holding(r, owner, term, Period(date(2026, 12, 1), date(2027, 1, 31)))
    ending = await holding(r, owner, term, Period(date(2026, 1, 1), date(2026, 11, 30)))

    # The next start, not the one running since long ago.
    assert await sample(r, owner, on(term, Bound.START)) == (
        starting.id,
        date(2026, 12, 1),
        date(2026, 12, 1),
        False,
    )
    # The next end, not the end of the one that starts first.
    assert await sample(r, owner, on(term, Bound.END)) == (
        ending.id,
        date(2026, 11, 30),
        date(2026, 11, 30),
        False,
    )
    assert await shown(r, owner, on(term, Bound.END, days=-60)) == starting.id
    assert await shown(r, owner, on(term, Bound.START, days=700)) == running.id


async def test_the_day_a_document_came_in_is_the_day_in_the_zone_of_tz(world: World) -> None:
    """At 00:30 on 6 October in Berlin it is still 5 October in UTC."""
    r = await rule_world(world)
    owner = await world.user()
    world.clock.set(datetime.combine(date(2026, 10, 6), time(0, 30), ZONE).astimezone(UTC))
    late = await r.arrive(owner)
    world.clock.set(datetime.combine(date(2026, 10, 6), time(10), ZONE).astimezone(UTC))
    week = DateTrigger(base=DateBase.ADDED, shift=Shift(7, Unit.DAYS))

    berlin = await rules_in(r, ZONE).date_sample(Actor(owner.id), week, space=None)
    utc = await rules_in(r, ZoneInfo("UTC")).date_sample(Actor(owner.id), week, space=None)

    assert berlin is not None and utc is not None
    assert (berlin.document.id, berlin.base, berlin.reached) == (
        late.id,
        date(2026, 10, 6),
        date(2026, 10, 13),
    )
    assert (utc.base, utc.reached) == (date(2026, 10, 5), date(2026, 10, 12))
    # Nothing comes in later: on the day itself, the last one came in today.
    same = DateTrigger(base=DateBase.ADDED)
    found = await rules_in(r, ZONE).date_sample(Actor(owner.id), same, space=None)
    assert found is not None and (found.reached, found.passed) == (date(2026, 10, 6), False)


async def test_today_is_the_day_in_the_zone_of_tz(world: World) -> None:
    """At 23:30 on 6 October in UTC it is 7 October in Berlin: a day of the 6th has passed."""
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    today = await holding(r, owner, notice, date(2026, 10, 6))
    world.clock.set(datetime(2026, 10, 6, 23, 30, tzinfo=UTC))

    berlin = await rules_in(r, ZONE).date_sample(Actor(owner.id), on(notice), space=None)
    utc = await rules_in(r, ZoneInfo("UTC")).date_sample(Actor(owner.id), on(notice), space=None)

    assert berlin is not None and utc is not None
    assert (berlin.document.id, berlin.passed, utc.passed) == (today.id, True, False)


async def test_without_a_day_to_come_the_one_passed_last_and_without_any_none(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice, empty = await field(r, "Cancellable by"), await field(r, "Never set")
    await holding(r, owner, notice, date(2026, 9, 25))  # reached 11 September
    last = await holding(r, owner, notice, date(2026, 10, 10))  # reached 26 September
    await holding(r, owner, notice, date(2026, 9, 1))

    assert await sample(r, owner, on(notice, days=-14)) == (
        last.id,
        date(2026, 10, 10),
        date(2026, 9, 26),
        True,
    )
    assert await sample(r, owner, on(empty)) is None


async def test_it_looks_a_hundred_years_ahead_and_back(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    notice = await field(r, "Cancellable by")
    await holding(r, owner, notice, date(2127, 1, 1))
    await holding(r, owner, notice, date(1926, 10, 1))
    assert await sample(r, owner, on(notice)) is None
    # Base dates beyond the calendar's end reach days within it: nothing came in after today.
    ages = DateTrigger(base=DateBase.ADDED, shift=Shift(-7900, Unit.YEARS))
    assert await sample(r, owner, ages) is None

    far = await holding(r, owner, notice, date(2061, 3, 15))
    assert await sample(r, owner, on(notice)) == (
        far.id,
        date(2061, 3, 15),
        date(2061, 3, 15),
        False,
    )
    await r.documents.change_metadata(
        Actor(owner.id), far.id, DocumentChanges(document_date=date(1960, 3, 15))
    )
    # A day at the end of a year: the windows before it reach none.
    retention = DateTrigger(
        base=DateBase.DOCUMENT_DATE, shift=Shift(10, Unit.YEARS), end_of=End.YEAR
    )
    assert await sample(r, owner, retention) == (
        far.id,
        date(1960, 3, 15),
        date(1970, 12, 31),
        True,
    )


async def test_only_documents_within_the_caller_s_reach_and_of_the_rule_s_space(
    world: World,
) -> None:
    r = await rule_world(world)
    owner, reader, stranger = await world.user(), await world.user(), await world.user()
    notice = await field(r, "Cancellable by")
    shared = await world.spaces.create(Actor(owner.id), "Haushalt")
    await world.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    await holding(r, stranger, notice, date(2026, 10, 10))
    waiting = await holding(r, owner, notice, date(2026, 10, 12), shared.id)
    async with world.uow() as uow:
        stored = await uow.documents.get(waiting.id)
        stored.lane = Lane.YELLOW
        await uow.documents.update(stored)
        await uow.commit()
    green = await holding(r, owner, notice, date(2026, 10, 14), shared.id)
    own = await holding(r, reader, notice, date(2026, 10, 16))
    personal = (await world.personal_space(owner)).id

    # A reader: the green documents of the space only, never another user's.
    assert await shown(r, reader, on(notice)) == green.id
    # Its editor: every one of the space. A space rule's: those of its space only.
    assert await shown(r, owner, on(notice), shared.id) == waiting.id
    reader_s = (await world.personal_space(reader)).id
    assert await shown(r, reader, on(notice), reader_s) == own.id
    assert await shown(r, owner, on(notice), personal) is None
    with pytest.raises(NotFoundError):
        await sample(r, reader, on(notice), personal)
    with pytest.raises(NotFoundError):
        await sample(r, stranger, on(notice), shared.id)


async def test_the_field_must_exist_and_hold_a_date(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    note = await field(r, "Note", FieldType.TEXT)
    term = await field(r, "Term", FieldType.PERIOD)

    with pytest.raises(ValidationError, match="holds no date"):
        await sample(r, owner, on(note))
    with pytest.raises(ValidationError, match="give bound start or end"):
        await sample(r, owner, on(term))
    with pytest.raises(NotFoundError):
        await sample(r, owner, DateTrigger(base=DateBase.FIELD, field_id=FieldId(uuid.uuid4())))


async def test_the_base_added_reaches_a_day_ahead_from_the_first_day_of_the_calendar(
    world: World,
) -> None:
    """1 January of the year 1, 2030 years later, is a day of the windows ahead; nothing came
    in then."""
    r = await rule_world(world)
    owner = await world.user()
    await r.arrive(owner)
    trigger = DateTrigger(base=DateBase.ADDED, shift=Shift(2030, Unit.YEARS))

    assert await rules_in(r, ZONE).date_sample(Actor(owner.id), trigger, space=None) is None
