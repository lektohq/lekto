"""The stream of documents (`services.stream`): series lanes with their relation
target at the start and the expected document, branches, chains and the rest."""

import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.ids import ContactId, DocumentTypeId
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.series import SeriesState
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services import stream as module
from lekto.core.services.stream import LaneKind, StreamService
from tests import builders
from tests.unit.services.support import StoredScene, World

NOW = builders.NOW


class Scene(StoredScene):
    """A user's documents with contacts, types and dates, stored directly."""

    async def document(
        self,
        contact: ContactId | None,
        kind: DocumentTypeId | None,
        day: date | None,
        *,
        processing: bool = False,
    ) -> Document:
        # Documents sort by arrival, their ids, which are random within a millisecond
        # (`new_id`): each in a millisecond of its own arrives after the one before.
        time.sleep(0.001)
        if processing:
            document = builders.document(self.owner, self.space)
        else:
            document = builders.processed(self.owner, self.space)
        document.apply_changes(
            DocumentChanges(contact_id=contact, document_type_id=kind, document_date=day), {}, NOW
        )
        async with self.world.uow() as uow:
            await uow.documents.add(document)
            await uow.commit()
        return document

    async def relate(self, newer: Document, older: Document) -> None:
        async with self.world.uow() as uow:
            await uow.document_relations.put(
                Relation(
                    newer=newer.id,
                    older=older.id,
                    origin=RelationOrigin.PERSON,
                    state=RelationState.SET,
                    created_at=NOW,
                )
            )
            await uow.commit()


async def test_a_contact_s_stream(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    contract, bill, complaint = (
        await s.document_type("Vertrag", target=True),
        await s.document_type("Beitragsrechnung"),
        await s.document_type("Reklamation"),
    )
    policy = await s.document(insurer, contract, date(2025, 12, 1))
    bills = [await s.document(insurer, bill, date(2026, month, 1)) for month in (7, 8, 9)]
    for item in bills:
        await s.relate(item, policy)
    letter = await s.document(insurer, complaint, date(2026, 8, 10))
    answer = await s.document(insurer, complaint, date(2026, 8, 20))
    await s.relate(letter, bills[1])
    await s.relate(answer, letter)
    loose = await s.document(insurer, None, date(2026, 5, 5))
    world.clock.set(datetime(2026, 10, 2, 12, tzinfo=NOW.tzinfo))

    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter(contacts=frozenset({insurer}))
    )

    kinds = [lane.kind for lane in stream.lanes]
    assert kinds == [LaneKind.SERIES, LaneKind.BRANCH, LaneKind.SINGLE]
    series, branch, single = stream.lanes
    assert [item.id for item in series.documents] == [item.id for item in bills]
    assert series.target is not None and series.target.id == policy.id
    assert series.state is SeriesState.SOON
    assert [item.id for item in branch.documents] == [letter.id, answer.id]
    assert (branch.parent, branch.joins) == (0, bills[1].id)
    assert [item.id for item in single.documents] == [loose.id]
    assert not any(lane.folded for lane in stream.lanes) and not stream.truncated


async def test_a_series_is_overdue_by_the_day_in_the_zone_of_tz(world: World) -> None:
    """Just after midnight in Berlin it is the next day there, not yet in UTC."""
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    bill = await s.document_type("Beitragsrechnung")
    for month in (7, 8, 9):
        await s.document(insurer, bill, date(2026, month, 1))
    ask = DocumentFilter(contacts=frozenset({insurer}))

    async def state(zone: ZoneInfo) -> SeriesState | None:
        stream = await StreamService(world.uow, world.clock, zone=zone).stream(
            Actor(s.owner.id), ask
        )
        (series, *_) = stream.lanes
        assert series.kind is LaneKind.SERIES
        return series.state

    series = (
        (await StreamService(world.uow, world.clock, zone=UTC_ZONE).stream(Actor(s.owner.id), ask))
        .lanes[0]
        .series
    )
    assert series is not None
    last_day = series.next_date + timedelta(days=series.spread)
    world.clock.set(datetime(last_day.year, last_day.month, last_day.day, 22, 30, tzinfo=UTC))
    assert await state(UTC_ZONE) is SeriesState.SOON
    assert await state(ZoneInfo("Europe/Berlin")) is SeriesState.OVERDUE


async def test_documents_related_among_themselves_make_a_chain(world: World) -> None:
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    invoice = await s.document(shop, None, date(2026, 5, 12))
    reminder = await s.document(shop, None, date(2026, 6, 10))
    await s.relate(reminder, invoice)
    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter()
    )
    (chain,) = stream.lanes
    assert chain.kind is LaneKind.CHAIN
    assert [item.id for item in chain.documents] == [invoice.id, reminder.id]


async def test_a_document_that_refers_to_the_target_branches_off_the_series(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    contract, bill, notice = (
        await s.document_type("Vertrag", target=True),
        await s.document_type("Beitragsrechnung"),
        await s.document_type("Kündigung"),
    )
    policy = await s.document(insurer, contract, date(2025, 12, 1))
    bills = [await s.document(insurer, bill, date(2026, month, 1)) for month in (7, 8, 9)]
    for item in bills:
        await s.relate(item, policy)
    cancellation = await s.document(insurer, notice, date(2026, 9, 15))
    await s.relate(cancellation, policy)
    # A newer document of the target's type that refers to a bill is no target: a branch.
    renewal = await s.document(insurer, contract, date(2026, 9, 20))
    await s.relate(renewal, bills[2])

    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter()
    )

    assert [lane.kind for lane in stream.lanes] == [
        LaneKind.SERIES,
        LaneKind.BRANCH,
        LaneKind.BRANCH,
    ]
    series, off_target, off_bill = stream.lanes
    assert series.target is not None and series.target.id == policy.id
    assert [item.id for item in off_target.documents] == [cancellation.id]
    assert (off_target.parent, off_target.joins) == (0, policy.id)
    assert [item.id for item in off_bill.documents] == [renewal.id]
    assert (off_bill.parent, off_bill.joins) == (0, bills[2].id)


async def test_one_target_stands_at_the_start_of_several_series(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    contract, bill, statement = (
        await s.document_type("Vertrag", target=True),
        await s.document_type("Beitragsrechnung"),
        await s.document_type("Auszug"),
    )
    policy = await s.document(insurer, contract, date(2023, 12, 1))
    for kind, days in (
        (bill, [date(2026, month, 1) for month in (7, 8, 9)]),
        (statement, [date(year, 1, 15) for year in (2024, 2025, 2026)]),
    ):
        for day in days:
            await s.relate(await s.document(insurer, kind, day), policy)

    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter()
    )

    assert [lane.kind for lane in stream.lanes] == [LaneKind.SERIES, LaneKind.SERIES]
    assert [lane.target.id for lane in stream.lanes if lane.target] == [policy.id, policy.id]


async def test_lanes_beyond_the_limit_come_folded_with_their_branches(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_LANES", 2)
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    for n in range(3):
        kind = await s.document_type(f"Typ {n}")
        docs = [
            await s.document(shop, kind, date(2026, month, 1)) for month in (4 + n, 5 + n, 6 + n)
        ]
        # A letter without a type: no series of its own.
        await s.relate(await s.document(shop, None, date(2026, 5 + n, 10)), docs[1])
    loose = await s.document(shop, None, date(2026, 1, 1))
    world.clock.set(datetime(2026, 9, 2, 12, tzinfo=NOW.tzinfo))

    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter()
    )

    assert [(lane.kind, lane.folded) for lane in stream.lanes] == [
        (LaneKind.SERIES, False),
        (LaneKind.BRANCH, False),
        (LaneKind.SERIES, False),
        (LaneKind.BRANCH, False),
        (LaneKind.SERIES, True),
        (LaneKind.BRANCH, True),
        (LaneKind.SINGLE, False),
    ]
    assert [item.id for item in stream.lanes[-1].documents] == [loose.id]
    assert not stream.truncated


async def test_the_newest_documents_within_the_limit_and_those_in_processing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "LIMIT", 2)
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    await s.document(shop, None, date(2026, 1, 1))
    newer = await s.document(shop, None, date(2026, 2, 1))
    arriving = await s.document(shop, None, None, processing=True)

    stream = await StreamService(world.uow, world.clock, zone=world.zone).stream(
        Actor(s.owner.id), DocumentFilter()
    )

    (single,) = stream.lanes
    assert {item.id for item in single.documents} == {newer.id, arriving.id}
    assert stream.truncated
