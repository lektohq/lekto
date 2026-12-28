"""Tests of services that depend on how the persistence handles concurrent units and stored
references: run on the in-memory adapters, SQLite and Postgres alike (each needs the fixture
`uow_factory`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import asyncio
from dataclasses import replace
from datetime import date

import pytest

from lekto.adapters.inbound.services import Services
from lekto.adapters.outbound.memory import ManualClock
from lekto.composition.container import build_memory_container, build_services
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ConcurrencyError, DuplicateDocumentError, ValidationError
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.proposals import Proposal, ProposalKind
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._trash import purge_document
from lekto.core.services.master_data import ValuedDocuments
from lekto.core.services.profiles import ContactNumber, ProfileChanges
from tests import builders
from tests.builders import NOW, incoming
from tests.contracts.unit_of_work import owner_with_space, seed


def services_on(uow: UnitOfWorkFactory) -> Services:
    """The services as the composition wires them, on the persistence of `uow` and in-memory
    adapters for the rest, with the shipped settings; the clock stands at `NOW`."""
    return build_services(replace(build_memory_container(ManualClock(NOW)), unit_of_work=uow))


async def _admin(uow_factory: UnitOfWorkFactory) -> User:
    admin = builders.admin()
    await seed(uow_factory, admin)
    return admin


class ServicesOverPersistence:
    async def test_concurrent_uploads_of_the_same_file_create_one_document(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Three uploads of the same file at once: one document, the others refused as
        duplicates."""
        owner, _ = await owner_with_space(uow_factory)
        pipeline = services_on(uow_factory).pipeline

        async def upload() -> Document:
            return await pipeline.receive(
                Actor(owner.id), incoming(b"%PDF-1.7 same"), filename="a.pdf"
            )

        results = await asyncio.gather(*(upload() for _ in range(3)), return_exceptions=True)
        assert len([r for r in results if isinstance(r, Document)]) == 1, results
        assert all(isinstance(r, Document | DuplicateDocumentError) for r in results), results
        async with uow_factory() as uow:
            found = await uow.documents.query_visible(owner.id, DocumentFilter(), limit=10)
            assert len(found) == 1

    async def test_concurrent_tag_moves_make_no_cycle(self, uow_factory: UnitOfWorkFactory) -> None:
        """Moving A under B and B under A at once: one move waits for the other and sees it."""
        admin = await _admin(uow_factory)
        service = services_on(uow_factory).master_data
        a = await service.create_tag(Actor(admin.id), "A")
        b = await service.create_tag(Actor(admin.id), "B")
        results = await asyncio.gather(
            service.change_tag(Actor(admin.id), a.id, parent_id=b.id),
            service.change_tag(Actor(admin.id), b.id, parent_id=a.id),
            return_exceptions=True,
        )
        assert sorted(type(result).__name__ for result in results) == ["Tag", "ValidationError"]
        async with uow_factory() as uow:
            tags = {tag.id: tag for tag in await uow.tags.list_all()}
        assert None in {tags[a.id].parent_id, tags[b.id].parent_id}

    async def test_a_moved_tag_leaves_documents_and_groups_the_tag_below(
        self, uow_factory: UnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The job after a move, a page of documents at a time (each step queueing the next):
        what carries a tag and one now above it keeps the one below, as if set anew; the lane,
        the confirmation, other tags and other documents stay."""
        owner, space = await owner_with_space(uow_factory)
        admin = await _admin(uow_factory)
        service = services_on(uow_factory).master_data
        monkeypatch.setattr(service, "_normalise_batch", 2)
        insurance = await service.create_tag(Actor(admin.id), "Insurance")
        health = await service.create_tag(Actor(admin.id), "Health")
        dental = await service.create_tag(Actor(admin.id), "Dental", parent_id=health.id)
        other = await service.create_tag(Actor(admin.id), "Other")
        insurer = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
        kassen = await service.create_tag(Actor(admin.id), "Kassen", scope=TagScope.CONTACT)
        bills = await service.create_tag(Actor(admin.id), "Bills", scope=TagScope.DOCUMENT_TYPE)
        medical = await service.create_tag(Actor(admin.id), "Medical", scope=TagScope.DOCUMENT_TYPE)
        nord = await service.create_contact(
            Actor(admin.id), "Nord", group_ids=[insurer.id, kassen.id]
        )
        invoice = await service.create_document_type(
            Actor(admin.id), "Invoice", group_ids=[bills.id, medical.id]
        )
        carried = [
            {insurance.id, health.id},
            {insurance.id, dental.id, other.id},
            {insurance.id},
            {health.id},
            {insurance.id, health.id},
        ]
        documents: list[Document] = []
        async with uow_factory() as uow:
            for number, tags in enumerate(carried):
                document = builders.run_pipeline(
                    builders.document(owner, space, content=str(number))
                )
                document.tag_ids = set(tags)
                if number == 0:
                    document.mark_confirmed(NOW)
                await uow.documents.add(document)
                documents.append(document)
            await uow.commit()
        await service.change_tag(Actor(admin.id), health.id, parent_id=insurance.id)
        await service.change_tag(Actor(admin.id), kassen.id, parent_id=insurer.id)
        await service.change_tag(Actor(admin.id), medical.id, parent_id=bills.id)
        # Health: four documents carry it or Dental, two per step, and a last step finds none.
        assert [await service.run_next_job() for _ in range(6)] == [True] * 5 + [False]
        async with uow_factory() as uow:
            stored = [await uow.documents.get(document.id) for document in documents]
            assert (await uow.contacts.get(nord.id)).group_ids == {kassen.id}
            assert (await uow.document_types.get(invoice.id)).group_ids == {medical.id}
        assert [document.tag_ids for document in stored] == [
            {health.id},
            {dental.id, other.id},
            {insurance.id},
            {health.id},
            {health.id},
        ]
        assert [document.version for document in stored] == [2, 2, 1, 1, 2]
        assert {document.lane for document in stored} == {Lane.GREEN}
        assert [document.confirmed_at for document in stored[:2]] == [NOW, None]

    async def test_groups_and_topics_count_their_contacts_and_types(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Each contact (type) once at its group or topic and at those above it, from the
        stored groups and topics of contacts and types."""
        admin = await _admin(uow_factory)
        service = services_on(uow_factory).master_data
        insurer = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
        health = await service.create_tag(
            Actor(admin.id), "Health insurer", scope=TagScope.CONTACT, parent_id=insurer.id
        )
        bank = await service.create_tag(Actor(admin.id), "Bank", scope=TagScope.CONTACT)
        insurance = await service.create_tag(Actor(admin.id), "Insurance", scope=TagScope.TOPIC)
        dental = await service.create_tag(
            Actor(admin.id), "Dental", scope=TagScope.TOPIC, parent_id=insurance.id
        )
        bills = await service.create_tag(Actor(admin.id), "Bills", scope=TagScope.DOCUMENT_TYPE)
        medical = await service.create_tag(
            Actor(admin.id), "Medical", scope=TagScope.DOCUMENT_TYPE, parent_id=bills.id
        )
        await service.create_contact(
            Actor(admin.id),
            "Nord",
            group_ids=[insurer.id, health.id],
            topic_ids=[insurance.id, dental.id],
        )
        await service.create_contact(
            Actor(admin.id), "Süd", group_ids=[health.id], topic_ids=[dental.id]
        )
        await service.create_contact(Actor(admin.id), "Plain")
        await service.create_document_type(Actor(admin.id), "Invoice", group_ids=[medical.id])
        await service.create_document_type(Actor(admin.id), "Receipt", group_ids=[bills.id])
        members = await service.tag_members(Actor(admin.id))
        assert members.contacts == {insurer.id: 2, health.id: 2, insurance.id: 2, dental.id: 2}
        assert bank.id not in members.contacts
        assert members.document_types == {bills.id: 2, medical.id: 1}

    async def test_a_type_changes_with_its_fields_or_not_at_all(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """One unit of work: a field refused leaves the type and its other fields as they
        were."""
        admin = await _admin(uow_factory)
        service, me = services_on(uow_factory).master_data, Actor(admin.id)
        letter = await service.create_document_type(me, "Letter")
        invoice = await service.create_document_type(me, "Invoice")
        amount = await service.create_field(
            me, "Amount", FieldType.TEXT, document_type_ids=[letter.id]
        )
        number = await service.create_field(
            me, "Number", FieldType.TEXT, document_type_ids=[invoice.id]
        )

        async def stored() -> tuple[str, dict[str, bool]]:
            async with uow_factory() as uow:
                kind = await uow.document_types.get(invoice.id)
                return kind.name, {
                    item.name: item.is_required_for(invoice.id)
                    for item in await uow.fields.list_all()
                    if item.applies_to(invoice.id)
                }

        # No other type has Number, so it cannot be taken off.
        with pytest.raises(ValidationError):
            await service.change_document_type(
                me, invoice.id, name="Bill", fields={amount.id: True}
            )
        assert await stored() == ("Invoice", {"Number": False})
        # Told is changed twice: it comes to the type, and its template follows the new name.
        told = await service.create_field(
            me,
            "Told",
            FieldType.TEXT,
            document_type_ids=[letter.id],
            assignment=Assignment.TEMPLATE,
            template="{{ related.invoice.title }}",
        )
        fields = {amount.id: True, number.id: True, told.id: False}
        await service.change_document_type(me, invoice.id, name="Bill", fields=fields)
        assert await stored() == ("Bill", {"Amount": True, "Number": True, "Told": False})
        assert (await service.get_field(me, told.id)).template == "{{ related.bill.title }}"

    async def test_a_field_counts_every_document_with_a_value(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Whoever may read them, here an admin who reads none, and those in the trash, told
        apart; one without a value is left out."""
        owner, space = await owner_with_space(uow_factory)
        admin = await _admin(uow_factory)
        services = services_on(uow_factory)
        note = await services.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
        count = services.master_data.documents_with_value
        assert await count(Actor(admin.id), note.id) == ValuedDocuments(total=0, trashed=0)
        documents: list[Document] = []
        async with uow_factory() as uow:
            for number, value in enumerate(("a", "b", None, "c")):
                document = builders.run_pipeline(
                    builders.document(owner, space, content=str(number))
                )
                if value is not None:
                    changes = DocumentChanges(fields={note.id: value})
                    document.apply_changes(changes, {note.id: note}, NOW)
                await uow.documents.add(document)
                documents.append(document)
            await uow.commit()
        for gone in documents[2:]:
            await services.documents.delete(Actor(owner.id), gone.id)
        seen = await services.documents.count(Actor(admin.id), DocumentFilter(field=note.id))
        assert seen == 0
        assert await count(Actor(admin.id), note.id) == ValuedDocuments(total=3, trashed=1)

    async def test_a_topic_is_not_given_while_its_contact_gives_it_up(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Taking a topic away from a contact and giving it to one of its documents at once:
        one waits for the other (`contact_topics_lock`) and sees it, so no document keeps a
        topic its contact does not enable."""
        owner, space = await owner_with_space(uow_factory)
        admin = await _admin(uow_factory)
        services = services_on(uow_factory)
        master, documents = services.master_data, services.documents
        work = await master.create_tag(Actor(admin.id), "Work", scope=TagScope.TOPIC)
        nord = await master.create_contact(Actor(admin.id), "Nord", topic_ids=[work.id])
        document = builders.document(owner, space)
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.commit()
        await documents.change_metadata(
            Actor(owner.id), document.id, DocumentChanges(contact_id=nord.id)
        )

        async def with_topic() -> Document:
            changes = DocumentChanges(topic_id=work.id)
            return (await documents.change_metadata(Actor(owner.id), document.id, changes)).document

        results = await asyncio.gather(
            master.change_contact(Actor(admin.id), nord.id, topic_ids=[]),
            with_topic(),
            return_exceptions=True,
        )
        assert sorted(type(result).__name__ for result in results) in (
            ["Contact", "ValidationError"],
            ["ConflictError", "Document"],
        ), results
        async with uow_factory() as uow:
            stored = await uow.documents.get(document.id)
            contact = await uow.contacts.get(nord.id)
        assert stored.topic_id is None or stored.topic_id in contact.topic_ids

    async def test_a_user_moves_a_number_to_another_contact(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """In one change a number leaves one contact and comes to another, a learned one of
        hers gives way at a third: what is given up is stored first."""
        owner, _ = await owner_with_space(uow_factory)
        admin = await _admin(uow_factory)
        services = services_on(uow_factory)
        master = services.master_data
        hers = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=owner.id)
        # Stored first, the one that gets the number is listed and changed first.
        second = await master.create_contact(Actor(admin.id), "Alpha")
        first = await master.create_contact(Actor(admin.id), "Zulu", identifiers=[hers])
        third = await master.create_contact(Actor(admin.id), "Yankee")
        async with uow_factory() as uow:
            contact = await uow.contacts.get(third.id)
            contact.set_learned(
                [Identifier(IdentifierKind.CUSTOMER_NUMBER, "K0815", user_id=owner.id)]
            )
            await uow.contacts.update(contact)
            await uow.commit()
        numbers = [
            ContactNumber(second.id, Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, value))
            for value in ("K4711", "K0815")
        ]
        changed = await services.profiles.update(
            Actor(owner.id), owner.id, ProfileChanges(numbers=numbers)
        )
        assert [(item.contact_id, item.identifier.value) for item in changed.numbers] == [
            (second.id, "K0815"),
            (second.id, "K4711"),
        ]
        async with uow_factory() as uow:
            assert (await uow.contacts.get(first.id)).identifiers == []
            assert (await uow.contacts.get(third.id)).identifiers == []

    async def test_a_restored_user_starts_without_the_profile_of_before(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Deleted, restored and activated, a user's new profile has none of the old aliases
        and identifiers, and an old alias may be given again."""
        admin = await builders.seed_user(uow_factory, role=Role.ADMIN)
        erika = await builders.seed_user(uow_factory)
        services = services_on(uow_factory)
        profiles, users = services.profiles, services.users
        iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
        await profiles.update(
            Actor(admin.id),
            erika.id,
            ProfileChanges(aliases=["Erika M."], identifiers=[iban]),
        )
        async with uow_factory() as uow:
            profile = await uow.profiles.get(erika.id)
            profile.declined = [Identifier(IdentifierKind.IBAN, "DE02120300000000202051")]
            await uow.profiles.update(profile)
            await uow.commit()
        await users.delete_user(Actor(admin.id), erika.id)
        await users.restore(Actor(admin.id), erika.id)
        await users.update(Actor(admin.id), erika.id, active=True)
        await profiles.update(
            Actor(admin.id), erika.id, ProfileChanges(birth_date=date(1980, 6, 15))
        )
        shown = (await profiles.get(Actor(admin.id), erika.id)).profile
        assert (shown.aliases, shown.identifiers, shown.declined) == ([], [], [])
        await profiles.update(Actor(admin.id), erika.id, ProfileChanges(aliases=["Erika M."]))
        assert (await profiles.get(Actor(admin.id), erika.id)).profile.aliases == ["Erika M."]

    async def test_a_purged_document_leaves_its_proposals_as_a_change_of_them(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Deleting a document for good takes it out of its proposals: one read before cannot
        be stored with it any more; an open one it leaves without documents goes, a rejected
        one stays."""
        owner, space = await owner_with_space(uow_factory)
        gone, kept = builders.processed(owner, space), builders.processed(owner, space)

        def proposal(kind: ProposalKind, name: str) -> Proposal:
            return Proposal.create(kind=kind, name=name, document=gone.id, user=owner.id, now=NOW)

        shared, alone = (
            proposal(ProposalKind.CONTACT, "Muster"),
            proposal(ProposalKind.TAG, "Reise"),
        )
        rejected = proposal(ProposalKind.DOCUMENT_TYPE, "Fahrkarte")
        shared.propose(kept.id, owner.id, NOW)
        rejected.reject(owner.id, "", NOW)
        async with uow_factory() as uow:
            for document in (gone, kept):
                await uow.documents.add(document)
            for item in (shared, alone, rejected):
                await uow.proposals.add(item)
            await uow.commit()
        async with uow_factory() as uow:
            stale = await uow.proposals.get(shared.id)
        async with uow_factory() as uow:
            await purge_document(uow, await uow.documents.get(gone.id), NOW)
            await uow.commit()
        async with uow_factory() as uow:
            after = await uow.proposals.get(shared.id)
            assert [item.document_id for item in after.documents] == [kept.id]
            assert await uow.proposals.find(alone.id) is None
            assert (await uow.proposals.get(rejected.id)).documents == ()
        stale.reject(owner.id, "", NOW)
        with pytest.raises(ConcurrencyError):
            async with uow_factory() as uow:
                await uow.proposals.update(stale)
                await uow.commit()
