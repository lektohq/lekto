"""The states of a document in the documents list: hidden, expired, with a resubmission."""

from datetime import date, timedelta

import pytest

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.filters import FilterCondition
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import Condition, ConditionField, Operator
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role
from lekto.core.ports.repository import DocumentFilter
from tests import builders
from tests.unit.services.support import World


async def test_the_list_finds_the_expired_and_resubmitted_documents_as_the_caller_sees_them(
    world: World,
) -> None:
    owner, reader = await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    space = await world.personal_space(owner)
    await world.spaces.set_member(Actor(owner.id), space.id, reader.id, SpaceRole.READ)
    now = world.clock.now()
    today = world.documents.today()
    expired, later, resubmitted, hidden = (builders.processed(owner, space) for _ in range(4))
    expired.set_retention(
        Retention(until=today, origin=RetentionOrigin.MANUAL, by=owner.id, at=now), now
    )
    later.set_retention(
        Retention(
            until=today + timedelta(days=1), origin=RetentionOrigin.MANUAL, by=owner.id, at=now
        ),
        now,
    )
    resubmitted.resubmit(Resubmission(day=today, at=now, by=owner.id), now)
    hidden.hide(Hidden(at=now, by=owner.id))
    async with world.uow() as uow:
        for document in (expired, later, resubmitted, hidden):
            await uow.documents.add(document)
        await uow.commit()

    async def found(user: Actor, filter: DocumentFilter, everyone: bool = False) -> set[object]:
        listed = await world.documents.query(user, filter, all_users=everyone)
        return {item.document.id for item in listed}

    mine, theirs = Actor(owner.id), Actor(reader.id)
    assert await found(mine, DocumentFilter(expired=True)) == {expired.id}
    assert await found(mine, DocumentFilter(expired=False, hidden=False)) == {
        later.id,
        resubmitted.id,
    }
    assert await found(mine, DocumentFilter(resubmitted=True)) == {resubmitted.id}
    # A reader sees no resubmission: for them the document has none.
    assert await found(theirs, DocumentFilter(resubmitted=True)) == set()
    assert resubmitted.id in await found(theirs, DocumentFilter(resubmitted=False))
    # An admin edits every space.
    assert await found(Actor(admin.id), DocumentFilter(resubmitted=True), True) == {resubmitted.id}
    # A condition on the resubmission sees it as the row "Status" does.
    present: Group[FilterCondition] = Group(
        mode="all", items=(Condition(field=ConditionField.RESUBMISSION, op=Operator.PRESENT),)
    )
    assert await found(mine, DocumentFilter(conditions=present)) == {resubmitted.id}
    assert await found(theirs, DocumentFilter(conditions=present)) == set()
    everyone = DocumentFilter(conditions=present)
    assert await found(Actor(admin.id), everyone, True) == {resubmitted.id}
    assert await found(mine, DocumentFilter(hidden=True)) == {hidden.id}
    # Hidden, it is new for no one.
    assert hidden.new_at is None


async def test_today_is_the_day_in_the_zone_of_tz(world: World) -> None:
    """At `LATE` the 6th has passed: no resubmission is for it, and what is kept until the 7th
    has expired."""
    owner = await world.user()
    space = await world.personal_space(owner)
    document = builders.processed(owner, space)
    until = Retention(
        until=date(2026, 10, 7), origin=RetentionOrigin.MANUAL, by=owner.id, at=builders.NOW
    )
    document.set_retention(until, builders.NOW)
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    actor, expired = Actor(owner.id), DocumentFilter(expired=True)
    assert await world.documents.count(actor, expired) == 0

    world.clock.set(builders.LATE)

    assert world.documents.today() == date(2026, 10, 7)
    assert await world.documents.count(actor, expired) == 1
    with pytest.raises(ValidationError) as past:
        await world.documents.resubmit(actor, document.id, date(2026, 10, 6))
    assert past.value.reason is not None
    assert past.value.reason.code is ReasonCode.RESUBMISSION_IN_PAST
    resubmitted = await world.documents.resubmit(actor, document.id, date(2026, 10, 7))
    assert resubmitted.resubmission is not None
