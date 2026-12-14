"""Retention dates in the services (`retention`): computed on a person's change, followed by the
events to the documents they name, and computed anew for a source's documents when its period
changes; a date by hand stays."""

from dataclasses import dataclass
from datetime import date

import pytest

from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import End, Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.events import DocumentUpdated, LaneChanged
from lekto.core.domain.ids import DocumentTypeId, TagId
from lekto.core.domain.master_data import DocumentType, Tag, TagScope
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.retention_periods import RetentionPeriod
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.services import retention
from lekto.core.services.retention import COMPUTE_JOB, queue_source
from tests import builders
from tests.unit.services.support import World

DAY = date(2026, 3, 15)


def years(count: int) -> RetentionPeriod:
    trigger = DateTrigger(
        base=DateBase.DOCUMENT_DATE, shift=Shift(count, Unit.YEARS), end_of=End.YEAR
    )
    return RetentionPeriod(trigger)


@dataclass
class Setup:
    world: World
    admin: User
    owner: User

    async def document_type(self, name: str, period: RetentionPeriod | None) -> DocumentType:
        created = await self.world.master_data.create_document_type(Actor(self.admin.id), name)
        return await self.held(created.id, period)

    async def held(self, id: DocumentTypeId, period: RetentionPeriod | None) -> DocumentType:
        async with self.world.uow() as uow:
            found = await uow.document_types.get(id)
            found.set_retention(period)
            await uow.document_types.update(found)
            await uow.commit()
        return found

    async def tag(
        self, name: str, period: RetentionPeriod | None, scope: TagScope = TagScope.DOCUMENT
    ) -> Tag:
        created = await self.world.master_data.create_tag(Actor(self.admin.id), name, scope=scope)
        return await self.tagged(created.id, period)

    async def tagged(self, id: TagId, period: RetentionPeriod | None) -> Tag:
        async with self.world.uow() as uow:
            found = await uow.tags.get(id)
            found.set_retention(period)
            await uow.tags.update(found)
            await uow.commit()
        return found

    async def document(
        self,
        kind: DocumentTypeId | None = None,
        tags: frozenset[TagId] = frozenset(),
        lane: Lane = Lane.GREEN,
    ) -> Document:
        """A processed document of `kind` with `tags` dated `DAY`, stored as it is."""
        document = builders.processed(self.owner, builders.personal_space(self.owner))
        document.space_id = (await self.world.personal_space(self.owner)).id
        document.document_type_id = kind
        document.tag_ids = set(tags)
        document.document_date = DAY
        document.lane = lane
        async with self.world.uow() as uow:
            await uow.documents.add(document)
            await uow.commit()
        return document

    async def kept(self, document: Document) -> Retention | None:
        async with self.world.uow() as uow:
            stored = await uow.documents.get(document.id)
        return stored.retention

    async def run(self) -> int:
        return await builders.drain(self.world.retention)


@pytest.fixture
async def setup(world: World) -> Setup:
    return Setup(world, await world.user(role=Role.ADMIN), await world.user())


async def test_a_persons_change_gives_the_date_in_the_same_go(setup: Setup) -> None:
    invoice = await setup.document_type("Rechnung", years(10))
    document = await setup.document()
    await setup.world.documents.change_metadata(
        Actor(setup.owner.id), document.id, DocumentChanges(document_type_id=invoice.id)
    )
    assert await setup.kept(document) == Retention(
        until=date(2036, 12, 31), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=invoice.id
    )
    updated = [event for event in setup.world.events() if isinstance(event, DocumentUpdated)]
    assert any("retention" in event.fields for event in updated)


async def test_a_document_that_ends_green_gets_its_date_by_a_job(setup: Setup) -> None:
    invoice = await setup.document_type("Rechnung", years(10))
    document = await setup.document(invoice.id)
    service = setup.world.retention
    await service.on_event(
        DocumentUpdated(document_id=document.id, occurred_at=builders.NOW, fields=("title",))
    )
    assert await builders.queued_jobs(setup.world.uow, COMPUTE_JOB, now=builders.NOW) == []
    for _ in range(2):
        await service.on_event(
            LaneChanged(document_id=document.id, occurred_at=builders.NOW, old=None, new=Lane.GREEN)
        )
    assert await setup.run() == 1
    kept = await setup.kept(document)
    assert kept is not None and kept.until == date(2036, 12, 31)


async def test_a_document_in_the_inbox_gets_no_date(setup: Setup) -> None:
    invoice = await setup.document_type("Rechnung", years(10))
    document = await setup.document(invoice.id, lane=Lane.YELLOW)
    await setup.world.retention.on_event(
        LaneChanged(document_id=document.id, occurred_at=builders.NOW, old=None, new=Lane.GREEN)
    )
    await setup.run()
    assert await setup.kept(document) is None


async def test_a_changed_period_reaches_its_documents_page_by_page(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(retention, "PAGE", 2)
    tax = await setup.tag("Steuer", years(8))
    tagged = [await setup.document(tags=frozenset({tax.id})) for _ in range(5)]
    other = await setup.document()
    await setup.tagged(tax.id, years(3))
    async with setup.world.uow() as uow:
        await queue_source(uow, builders.NOW, tag=tax.id)
        await uow.commit()
    assert await setup.run() == 1
    for document in tagged:
        kept = await setup.kept(document)
        assert kept is not None and kept.until == date(2029, 12, 31)
        assert kept.origin is RetentionOrigin.TAG and kept.source_id == tax.id
    assert await setup.kept(other) is None


async def test_a_type_out_of_its_group_loses_the_groups_date(setup: Setup) -> None:
    group = await setup.tag("Belege", years(6), TagScope.DOCUMENT_TYPE)
    receipt = await setup.document_type("Quittung", None)
    async with setup.world.uow() as uow:
        found = await uow.document_types.get(receipt.id)
        found.set_groups([group.id])
        await uow.document_types.update(found)
        await uow.commit()
    document = await setup.document(receipt.id)
    async with setup.world.uow() as uow:
        await queue_source(uow, builders.NOW, tag=group.id)
        await uow.commit()
    await setup.run()
    kept = await setup.kept(document)
    assert kept is not None and kept.origin is RetentionOrigin.DOCUMENT_TYPE_GROUP
    async with setup.world.uow() as uow:
        found = await uow.document_types.get(receipt.id)
        found.set_groups([])
        await uow.document_types.update(found)
        await queue_source(uow, builders.NOW, tag=group.id)
        await uow.commit()
    await setup.run()
    assert await setup.kept(document) is None


async def test_a_date_by_hand_stays_when_the_periods_change(setup: Setup) -> None:
    invoice = await setup.document_type("Rechnung", years(10))
    document = await setup.document(invoice.id)
    by_hand = Retention(
        until=date(2027, 6, 30), origin=RetentionOrigin.MANUAL, by=setup.owner.id, at=builders.NOW
    )
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.set_retention(by_hand, builders.NOW)
        await uow.documents.update(stored)
        await queue_source(uow, builders.NOW, document_type=invoice.id)
        await uow.commit()
    await setup.run()
    assert await setup.kept(document) == by_hand
