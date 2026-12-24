"""The documents expected next (`services.expected`)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Self
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import PermissionDeniedError
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import ContactId, DocumentTypeId
from lekto.core.domain.rights import Actor
from lekto.core.domain.series import Cadence, SeriesState
from lekto.core.domain.users import Role
from lekto.core.services.expected import number
from tests import builders
from tests.unit.services.support import StoredScene, World

NOW = builders.NOW
V1 = (IdentifierKind.CONTRACT_NUMBER, "V-1")
V2 = (IdentifierKind.CONTRACT_NUMBER, "V-2")


def fact(kind: IdentifierKind, value: str, holder: Holder | None = None) -> DocumentFact:
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.PATTERN}),
        holder=holder,
    )


@dataclass(frozen=True)
class Bills:
    """What the owner is billed by one contact with one type, in their own space."""

    scene: StoredScene
    contact: ContactId
    kind: DocumentTypeId

    @classmethod
    async def of(cls, world: World) -> Self:
        scene = await StoredScene.of(world)
        return cls(scene, await scene.contact("Stadtwerke"), await scene.document_type("Abschlag"))

    @property
    def owner(self) -> Actor:
        return Actor(self.scene.owner.id)

    async def add(self, day: date, *facts: DocumentFact, hidden: bool = False) -> Document:
        document = builders.processed(self.scene.owner, self.scene.space)
        if hidden:
            document.hide(Hidden(at=NOW, by=self.scene.owner.id))
        changes = DocumentChanges(
            contact_id=self.contact, document_type_id=self.kind, document_date=day
        )
        document.apply_changes(changes, {}, NOW)
        async with self.scene.world.uow() as uow:
            await uow.documents.add(document)
            await uow.document_facts.replace_found(document.id, facts)
            await uow.commit()
        return document


async def test_monthly_bills_expect_the_next_and_keep_two_contracts_apart(world: World) -> None:
    bills = await Bills.of(world)
    for month in (7, 8, 9):
        await bills.add(date(2026, month, 15), fact(*V1))
        await bills.add(date(2026, month, 1), fact(*V2))
    world.clock.set(datetime(2026, 10, 10, 12, tzinfo=NOW.tzinfo))
    found = await world.expected.expected(bills.owner)
    assert [
        (item.series.key.number, item.series.cadence, item.series.next_date, item.state)
        for item in found
    ] == [
        (V2, Cadence.MONTHLY, date(2026, 10, 1), SeriesState.OVERDUE),
        (V1, Cadence.MONTHLY, date(2026, 10, 15), SeriesState.SOON),
    ]
    assert (found[0].contact, found[0].document_type) == ("Stadtwerke", "Abschlag")


async def test_only_the_documents_one_may_read(world: World) -> None:
    stranger = await world.user()
    admin = await world.user(role=Role.ADMIN)
    bills = await Bills.of(world)
    for month in (7, 8, 9):
        await bills.add(date(2026, month, 15))
    service = world.expected
    assert await service.expected(Actor(stranger.id)) == []
    assert len(await service.expected(Actor(admin.id), all_users=True)) == 1
    with pytest.raises(PermissionDeniedError):
        await service.expected(bills.owner, all_users=True)


async def test_a_number_written_two_ways_and_a_missing_one_stay_one_series(world: World) -> None:
    """The value counts, not its kind; a bill whose number was not
    read joins the only numbered series of its contact and type; a person's number names
    none."""
    bills = await Bills.of(world)
    await bills.add(date(2026, 6, 15), fact(IdentifierKind.CONTRACT_NUMBER, "123456"))
    await bills.add(date(2026, 7, 15))
    await bills.add(date(2026, 8, 15), fact(IdentifierKind.CUSTOMER_NUMBER, "123456"))
    await bills.add(date(2026, 9, 15), fact(IdentifierKind.CONTRACT_NUMBER, "123456"))
    world.clock.set(datetime(2026, 9, 20, 12, tzinfo=NOW.tzinfo))
    (found,) = await world.expected.expected(bills.owner)
    assert found.series.key.number == (IdentifierKind.CONTRACT_NUMBER, "123456")
    assert len(found.series.documents) == 4


def test_the_number_of_a_target_names_the_series_before_a_customer_number() -> None:
    """A personnel number keeps two employees' pay slips apart, a contract number goes before
    the customer number however the text orders them, a number in bookings is a third party's,
    and a number that names no target names no series."""
    customer = fact(IdentifierKind.CUSTOMER_NUMBER, "K4711")
    personnel = fact(IdentifierKind.PERSONNEL_NUMBER, "1234")
    contract = fact(IdentifierKind.CONTRACT_NUMBER, "V-1")
    booked = fact(
        IdentifierKind.CUSTOMER_NUMBER,
        "K0815",
        Holder(HolderKind.THIRD_PARTY, HolderSource.RULE),
    )
    assert number([customer, personnel]) == personnel.key
    assert number([customer, contract]) == contract.key
    assert number([booked]) is None
    assert number([booked, customer]) == customer.key
    assert number([fact(IdentifierKind.INVOICE_NUMBER, "R-1")]) is None


async def test_today_is_the_day_in_the_caller_s_time_zone(world: World) -> None:
    bills = await Bills.of(world)
    for month in (7, 8, 9):
        await bills.add(date(2026, month, 5))
    # 7 October, 23:30 in UTC, is 8 October in Berlin: past the spread of the 5th.
    world.clock.set(datetime(2026, 10, 7, 23, 30, tzinfo=UTC))
    service = world.expected
    (utc,) = await service.expected(bills.owner)
    (berlin,) = await service.expected(bills.owner, zone=ZoneInfo("Europe/Berlin"))
    assert (utc.state, berlin.state) == (SeriesState.SOON, SeriesState.OVERDUE)
    newest = berlin.last.id
    for zone, state in ((ZoneInfo("UTC"), utc.state), (ZoneInfo("Europe/Berlin"), berlin.state)):
        place = await service.place(bills.owner, newest, zone=zone)
        assert place is not None and place.state is state


async def test_a_hidden_document_is_no_part_of_a_series(world: World) -> None:
    bills = await Bills.of(world)
    for month in (6, 7, 8):
        await bills.add(date(2026, month, 15))
    await bills.add(date(2026, 9, 15), hidden=True)
    world.clock.set(datetime(2026, 9, 1, 12, tzinfo=NOW.tzinfo))
    service = world.expected
    (found,) = await service.expected(bills.owner)
    assert found.series.next_date == date(2026, 9, 15)  # the hidden one of September is not it
    assert found.last.document_date == date(2026, 8, 15)


async def test_the_place_of_a_document_leaves_out_the_hidden_ones(world: World) -> None:
    bills = await Bills.of(world)
    documents = [await bills.add(date(2026, month, 15)) for month in (6, 7, 8)]
    await bills.add(date(2026, 9, 15), hidden=True)
    world.clock.set(datetime(2026, 9, 1, 12, tzinfo=NOW.tzinfo))
    place = await world.expected.place(bills.owner, documents[-1].id)
    assert place is not None
    assert place.next is None and place.state is not None  # the newest of the visible ones
    assert place.previous == documents[1]


async def test_the_place_between_two_documents_expects_none(world: World) -> None:
    bills = await Bills.of(world)
    first, middle, last = [await bills.add(date(2026, month, 15)) for month in (7, 8, 9)]
    place = await world.expected.place(bills.owner, middle.id)
    assert place is not None
    assert (place.previous, place.next, place.state) == (first, last, None)
    assert len(place.series.documents) == 3
