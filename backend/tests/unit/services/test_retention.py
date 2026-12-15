"""Retention dates in the services (`retention`): computed on a person's change, followed by the
events to the documents they name, and computed anew for a source's documents when its period
changes; a date by hand stays."""

from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest

from lekto.adapters.outbound.memory.unit_of_work import MemoryDocumentRepository
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import UTC_ZONE, End, Shift, Unit
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ConflictError, PermissionDeniedError, ValidationError
from lekto.core.domain.events import DocumentUpdated, LaneChanged
from lekto.core.domain.fields import FieldDefinition, FieldType, FieldValue
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import DocumentTypeId, FieldId, TagId
from lekto.core.domain.master_data import DocumentType, Tag, TagScope
from lekto.core.domain.pipeline import Lane, ProcessingStatus
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.retention_periods import RetentionPeriod
from lekto.core.domain.rights import Actor
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services import retention
from lekto.core.services.retention import (
    COMPUTE_JOB,
    SOURCE_JOB,
    Outlook,
    Retainer,
    queue_source,
)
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
        *,
        day: date | None = DAY,
        fields: dict[FieldId, FieldValue] | None = None,
    ) -> Document:
        """A processed document of `kind` with `tags` dated `day`, stored as it is."""
        document = builders.processed(self.owner, builders.personal_space(self.owner))
        document.space_id = (await self.world.personal_space(self.owner)).id
        document.document_type_id = kind
        document.tag_ids = set(tags)
        document.document_date = day
        document.fields = dict(fields or {})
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


async def test_a_period_set_or_changed_in_the_master_data_reaches_the_documents(
    setup: Setup,
) -> None:
    admin = Actor(setup.admin.id)
    master = setup.world.master_data
    invoice = await master.create_document_type(admin, "Rechnung", retention=years(10))
    document = await setup.document(invoice.id)
    assert await builders.queued_jobs(setup.world.uow, SOURCE_JOB, now=builders.NOW) == []
    await master.change_document_type(admin, invoice.id, retention=years(2))
    await setup.run()
    kept = await setup.kept(document)
    assert kept is not None and kept.until == date(2028, 12, 31)
    # A change that moves no date queues nothing.
    await master.change_document_type(admin, invoice.id, name="Invoice")
    assert await builders.queued_jobs(setup.world.uow, SOURCE_JOB, now=builders.NOW) == []
    tax = await master.create_tag(admin, "Steuer")
    tagged = await setup.document(tags=frozenset({tax.id}))
    await master.change_tag(admin, tax.id, retention=RetentionPeriod.never())
    await setup.run()
    kept = await setup.kept(tagged)
    assert kept is not None and kept.kept_for_good
    with pytest.raises(ValidationError):
        topic = await master.create_tag(admin, "Gesundheit", scope=TagScope.TOPIC)
        await master.change_tag(admin, topic.id, retention=years(1))
    with pytest.raises(PermissionDeniedError):
        await master.change_tag(Actor(setup.owner.id), tax.id, retention=None)


async def test_a_period_counts_from_a_field_that_holds_a_date_and_keeps_it(setup: Setup) -> None:
    admin = Actor(setup.admin.id)
    master = setup.world.master_data
    note = await master.create_field(admin, "Notiz", FieldType.TEXT)
    ends = await master.create_field(admin, "Vertragsende", FieldType.DATE)

    def from_field(field: FieldDefinition) -> RetentionPeriod:
        return RetentionPeriod(DateTrigger(base=DateBase.FIELD, field_id=field.id))

    with pytest.raises(ValidationError, match="retention: field 'Notiz'"):
        await master.create_document_type(admin, "Vertrag", retention=from_field(note))
    contract = await master.create_document_type(admin, "Vertrag", retention=from_field(ends))
    assert contract.retention == from_field(ends)
    with pytest.raises(ConflictError) as refused:
        await master.delete_field(admin, ends.id)
    assert refused.value.reason is not None
    assert refused.value.reason.code is ReasonCode.FIELD_USED_BY_RETENTION


async def test_the_outlook_counts_the_documents_a_period_leaves_expired(setup: Setup) -> None:
    admin = Actor(setup.admin.id)
    invoice = await setup.document_type("Rechnung", years(10))
    done = [await setup.document(invoice.id) for _ in range(2)]
    await setup.document(invoice.id, lane=Lane.YELLOW)
    by_hand = Retention(
        until=date(2040, 1, 1), origin=RetentionOrigin.MANUAL, by=setup.owner.id, at=builders.NOW
    )
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(done[0].id)
        stored.set_retention(by_hand, builders.NOW)
        await uow.documents.update(stored)
        await uow.commit()
    service = setup.world.retention
    # Dated 15.03.2026, today 06.10.2026: by the end of the year 2026 not yet, at once yes.
    assert await service.outlook(admin, years(0), document_type=invoice.id) == Outlook(3, 0)
    at_once = RetentionPeriod(DateTrigger(base=DateBase.DOCUMENT_DATE))
    assert await service.outlook(admin, at_once, document_type=invoice.id) == Outlook(3, 1)
    assert await service.outlook(admin, None, document_type=invoice.id) == Outlook(3, 0)
    tax = await setup.tag("Steuer", None)
    assert await service.outlook(admin, at_once, tag=tax.id) == Outlook(0, 0)
    with pytest.raises(PermissionDeniedError):
        await service.outlook(Actor(setup.owner.id), at_once, document_type=invoice.id)


async def outlook_of_the_documents(
    setup: Setup,
    period: RetentionPeriod | None,
    *,
    document_type: DocumentTypeId | None = None,
    tag: TagId | None = None,
) -> Outlook:
    """The outlook as the documents themselves, loaded whole, give it: those the period holds
    for, and of those done without a date by hand, those its date leaves expired today."""
    async with setup.world.uow() as uow:
        retainer = (await Retainer.load(uow, UTC_ZONE)).with_period(
            period, document_type=document_type, tag=tag
        )
        if tag is None:
            filter = DocumentFilter(document_types=frozenset({_given(document_type)}))
        else:
            tree = TagTree.of(await uow.tags.list_all())
            below = (tree.with_descendants([tag]),)
            if tree.get(tag).scope is TagScope.DOCUMENT_TYPE:
                filter = DocumentFilter(document_type_groups=below)
            else:
                filter = DocumentFilter(tags=below)
        documents = await uow.documents.query(filter, limit=1000)
    today = setup.world.clock.now().date()
    expired = 0
    for document in documents:
        own = document.retention
        if not document.done or (own is not None and own.manual):
            continue
        kept = retainer.retention(document)
        expired += kept is not None and kept.expired(today)
    return Outlook(len(documents), expired)


def _given[T](value: T | None) -> T:
    assert value is not None
    return value


async def test_the_outlook_reads_only_what_it_computes_and_counts_as_the_documents_do(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The outlook reads the documents' values its computation needs (`retention_bases`), a
    page at a time, never a whole document; for every period and source it counts what the
    documents themselves give."""
    admin = Actor(setup.admin.id)
    master = setup.world.master_data
    ends = await master.create_field(admin, "Vertragsende", FieldType.DATE)
    group = await setup.tag("Belege", years(2), TagScope.DOCUMENT_TYPE)
    invoice = await master.create_document_type(admin, "Rechnung", group_ids=[group.id])
    tax = await setup.tag("Steuer", years(1))
    wages = await master.create_tag(admin, "Lohnsteuer", parent_id=tax.id)
    old = date(2015, 3, 15)
    await setup.document(invoice.id, day=old)
    await setup.document(invoice.id, frozenset({tax.id}), fields={ends.id: date(2026, 1, 31)})
    await setup.document(invoice.id, frozenset({wages.id}), day=None, fields={ends.id: DAY})
    await setup.document(invoice.id, fields={ends.id: date(2030, 1, 1)})
    await setup.document(invoice.id, lane=Lane.YELLOW, day=old)
    processing = await setup.document(invoice.id, frozenset({wages.id}), day=old)
    by_hand = await setup.document(invoice.id, frozenset({tax.id}), day=old)
    trashed = await setup.document(invoice.id, frozenset({tax.id}), day=old)
    hidden = await setup.document(invoice.id, frozenset({wages.id}), day=old)
    await setup.document(tags=frozenset({wages.id}), day=date(2024, 5, 1))
    async with setup.world.uow() as uow:
        for document in (processing, by_hand, trashed, hidden):
            stored = await uow.documents.get(document.id)
            if document is processing:
                stored.processing.status = ProcessingStatus.PROCESSING
            elif document is by_hand:
                stored.set_retention(
                    Retention(
                        until=date(2020, 1, 1),
                        origin=RetentionOrigin.MANUAL,
                        by=setup.owner.id,
                        at=builders.NOW,
                    ),
                    builders.NOW,
                )
            elif document is trashed:
                stored.put_in_trash(
                    Trash(at=builders.NOW, by=setup.owner.id, reason=TrashReason.DELETED)
                )
            else:
                stored.hide(Hidden(at=builders.NOW, by=setup.owner.id))
            await uow.documents.update(stored)
        await uow.commit()
    at_once = RetentionPeriod(DateTrigger(base=DateBase.DOCUMENT_DATE))
    periods = [
        None,
        RetentionPeriod.never(),
        years(0),
        years(10),
        at_once,
        RetentionPeriod(DateTrigger(base=DateBase.ADDED)),
        RetentionPeriod(DateTrigger(base=DateBase.FIELD, field_id=ends.id)),
    ]
    sources: list[dict[str, Any]] = [
        {"document_type": invoice.id},
        {"tag": tax.id},
        {"tag": wages.id},
        {"tag": group.id},
    ]
    expected = [
        await outlook_of_the_documents(setup, period, **source)
        for source in sources
        for period in periods
    ]
    # The trash aside, the hidden too; of them only the done ones without a date by hand
    # expire: by the group's two years the two of 2015.
    assert expected[periods.index(at_once)] == Outlook(8, 2)

    def whole(*args: object, **kwargs: object) -> None:
        raise AssertionError("the outlook loads no whole document")

    for name in ("find", "find_many", "query", "query_visible", "list_all"):
        monkeypatch.setattr(MemoryDocumentRepository, name, whole)
    monkeypatch.setattr(retention, "PAGE", 2)
    service = setup.world.retention
    assert [
        await service.outlook(admin, period, **source) for source in sources for period in periods
    ] == expected


async def test_a_tag_nested_under_a_period_takes_it(setup: Setup) -> None:
    admin = Actor(setup.admin.id)
    master = setup.world.master_data
    tax = await setup.tag("Steuer", years(10))
    receipts = await master.create_tag(admin, "Belege")
    document = await setup.document(tags=frozenset({receipts.id}))
    await master.change_tag(admin, receipts.id, parent_id=tax.id)
    await setup.run()
    kept = await setup.kept(document)
    assert kept is not None and kept.source_id == tax.id
    # Moved where no other period holds: nothing to compute.
    other = await master.create_tag(admin, "Sonstiges")
    await master.change_tag(admin, other.id, parent_id=None)
    assert await builders.queued_jobs(setup.world.uow, SOURCE_JOB, now=builders.NOW) == []
