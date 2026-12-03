"""Training the classifier from confirmed documents, its jobs, its status and its prediction."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakeClassifier
from lekto.adapters.outbound.memory.unit_of_work import MemoryDocumentFactRepository
from lekto.core.domain.classifier import KEPT_MODELS
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    FactRole,
    FactState,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    ClassifierError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from lekto.core.domain.events import ClassifierTrained
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource, Key
from lekto.core.domain.ids import ContactId
from lekto.core.domain.master_data import Assignment, Contact, Tag, TagScope
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import Role, User
from lekto.core.ports.classifier import TrainedModel, TrainingExample
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.classifier import (
    CHECK_JOB,
    TRAIN_JOB,
    ClassifierService,
)
from lekto.core.services.master_data import replace_learned_identifiers
from lekto.core.services.objects import classifier_key, text_key
from tests import builders
from tests.unit.services.support import World

OWN_IBAN = "DE02 1203 0000 0000 2020 51"
THEIR_IBAN = "DE89 3704 0044 0532 0130 00"


def service(world: World, **policy: Any) -> ClassifierService:
    values: dict[str, Any] = {"min_examples": 4, "retrain_after": 2, **policy}
    return ClassifierService(
        world.uow,
        world.object_store,
        world.clock,
        FakeClassifier(),
        replace(builders.CLASSIFIER, **values),
    )


async def confirmed(
    world: World, owner: User, contact: Contact, text: str, space: Space | None = None
) -> Document:
    space = space or await world.personal_space(owner)
    document = builders.processed(owner, space, content=text)
    document.apply_changes(DocumentChanges(contact_id=contact.id), {}, world.clock.now())
    document.mark_confirmed(world.clock.now())
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    await world.object_store.put(text_key(document.id), text.encode(), content_type="text/markdown")
    return document


async def corpus(world: World) -> tuple[User, Contact, Contact]:
    owner = await world.user()
    utility = Contact.create(name="Stadtwerke", now=builders.NOW)
    bank = Contact.create(name="Beispielbank", now=builders.NOW)
    async with world.uow() as uow:
        await uow.contacts.add(utility)
        await uow.contacts.add(bank)
        await uow.commit()
    for number in range(2):
        await confirmed(
            world,
            owner,
            utility,
            f"Stadtwerke Stromrechnung Zählerstand {number} Kundennummer K-4711 "
            f"IBAN {THEIR_IBAN} von {OWN_IBAN}",
        )
        await confirmed(world, owner, bank, f"Beispielbank Kontoauszug Saldo {number} {OWN_IBAN}")
    return owner, utility, bank


async def test_training_learns_from_the_confirmed_documents(world: World) -> None:
    _, utility, bank = await corpus(world)
    classifier = service(world)
    model = await classifier.train()
    assert (model.number, model.examples) == (1, 4)
    assert model.examples_until == world.clock.now()
    trained = [event for event in world.events() if isinstance(event, ClassifierTrained)]
    assert [(event.number, event.examples) for event in trained] == [(1, 4)]
    assert model.summary["learned_identifiers"] == 1
    assert await world.object_store.get(classifier_key(1))
    async with world.uow() as uow:
        learned = (await uow.contacts.get(utility.id)).identifiers
        # The customer number only; IBANs are no contact's identifiers since #215.
        assert [(item.kind, item.source) for item in learned] == [
            (IdentifierKind.CUSTOMER_NUMBER, IdentifierSource.LEARNED)
        ]
        assert (await uow.contacts.get(bank.id)).identifiers == []
    predicted = await classifier.predict("Stadtwerke Zählerstand Stromrechnung")
    assert predicted is not None
    assert predicted[1].contacts[0][0] == utility.id


async def test_from_fifty_examples_a_fifth_held_out_measures_the_model(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    """Every fifth by id is held out; a model of the others names its contact (the same split
    `lekto calibrate` holds out). A model that cannot be measured is stored all the same."""
    owner, utility, bank = await corpus(world)
    for number in range(56):
        contact = utility if number % 2 else bank
        await confirmed(world, owner, contact, f"{contact.name} Schreiben {number}")
    model = await service(world).train()
    assert model.examples == 60
    assert model.summary["accuracy"] == {"tested": 12, "contact": 1.0, "document_type": None}

    class Unmeasurable(FakeClassifier):
        async def train(self, examples: Sequence[TrainingExample]) -> TrainedModel:
            if len(examples) < 60:
                raise ClassifierError("too few")
            return await super().train(examples)

    measured = ClassifierService(
        world.uow, world.object_store, world.clock, Unmeasurable(), builders.CLASSIFIER
    )
    assert (await measured.train()).summary["accuracy"] is None
    assert "the classifier could not be measured" in caplog.text


async def keep_fact(world: World, document: Document, key: Key, holder: Holder) -> None:
    """The document keeps the fact `key` with its `holder`."""
    async with world.uow() as uow:
        await uow.document_facts.replace_found(
            document.id,
            [
                DocumentFact(
                    kind=key[0],
                    value=key[1],
                    role=FactRole.CONTACT,
                    origins=frozenset({FactOrigin.PATTERN}),
                    position=0,
                    holder=holder,
                )
            ],
        )
        await uow.commit()


async def test_a_number_counts_only_where_it_is_its_contact_s(world: World) -> None:
    """The bank's statements list the utility's customer number in their bookings: it is a
    third party's there and does not count for the bank, so training learns it at the utility.
    Without the holder it stood at two contacts and was never learned."""
    owner, utility, bank = await corpus(world)
    customer = (IdentifierKind.CUSTOMER_NUMBER, "K4711")
    payee = Holder(HolderKind.THIRD_PARTY, HolderSource.RULE)
    for number in range(2):
        statement = await confirmed(
            world,
            owner,
            bank,
            f"Beispielbank Kontoauszug {number}\n"
            "01.10.2026   Lastschrift Stadtwerke KdNr K-4711   -45,00 EUR",
        )
        await keep_fact(world, statement, customer, payee)
    await service(world).train()
    async with world.uow() as uow:
        learned = [item.key for item in (await uow.contacts.get(utility.id)).identifiers]
        assert learned == [customer]
        assert (await uow.contacts.get(bank.id)).identifiers == []


async def test_training_follows_a_person_s_decisions_about_facts(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The utility's customer number rejected on its documents is not learned; one a person
    added (the text writes it so no pattern reads it) is. The facts of all documents are read
    at once, not one query each (SA-04)."""

    inside: list[bool] = []
    many, one = MemoryDocumentFactRepository.of_documents, MemoryDocumentFactRepository.of_document

    async def at_once(self: Any, documents: Any) -> Any:
        inside.append(True)  # the memory adapter reads them one by one itself
        try:
            return await many(self, documents)
        finally:
            inside.pop()

    async def alone(self: Any, document: Any) -> Any:
        assert inside, "the facts of one document read alone"
        return await one(self, document)

    _, utility, _ = await corpus(world)
    their = (IdentifierKind.CUSTOMER_NUMBER, "K4711")
    async with world.uow() as uow:
        documents = await uow.documents.query(
            DocumentFilter(contacts=frozenset({utility.id})), limit=9
        )
        for document in documents:
            await uow.document_facts.decide(
                document.id,
                DocumentFact(
                    kind=their[0],
                    value=their[1],
                    role=FactRole.CONTACT,
                    origins=frozenset({FactOrigin.PATTERN, FactOrigin.PERSON}),
                    state=FactState.REJECTED,
                ),
            )
            await uow.document_facts.decide(
                document.id,
                DocumentFact(
                    kind=IdentifierKind.CUSTOMER_NUMBER,
                    value="4711",
                    role=FactRole.CONTACT,
                    origins=frozenset({FactOrigin.PERSON}),
                    state=FactState.ADDED,
                ),
            )
        await uow.commit()
    monkeypatch.setattr(MemoryDocumentFactRepository, "of_documents", at_once)
    monkeypatch.setattr(MemoryDocumentFactRepository, "of_document", alone)
    await service(world).train()
    async with world.uow() as uow:
        learned = [item.key for item in (await uow.contacts.get(utility.id)).identifiers]
    assert learned == [(IdentifierKind.CUSTOMER_NUMBER, "4711")]


async def test_a_learned_number_knows_whose_it_is_and_where_it_was_learned(world: World) -> None:
    """Issue #82: the pay slips in a user's personal space teach the employer her personnel
    number as hers, seen by the members of that space. A customer number in a shared space that
    names nobody surely is nobody's."""
    erika, bob = await world.user(), await world.user()
    employer = Contact.create(name="Arbeitgeber", now=builders.NOW)
    utility = Contact.create(name="Stadtwerke", now=builders.NOW)
    async with world.uow() as uow:
        await uow.contacts.add(employer)
        await uow.contacts.add(utility)
        await uow.commit()
    own = await world.personal_space(erika)
    family = await world.spaces.create(Actor(erika.id), "Familie")
    for number in range(2):
        await confirmed(
            world,
            erika,
            employer,
            f"Arbeitgeber Lohnabrechnung {number} Personalnummer 12345 IBAN {THEIR_IBAN}",
        )
        await confirmed(
            world, bob, utility, f"Stadtwerke Abschlag {number} Kundennummer K-4711", family
        )
    await service(world).train()
    async with world.uow() as uow:
        learned = {
            item.kind: item
            for contact in (await uow.contacts.get(employer.id), await uow.contacts.get(utility.id))
            for item in contact.identifiers
        }
    personnel = learned[IdentifierKind.PERSONNEL_NUMBER]
    assert (personnel.user_id, personnel.learned_in) == (erika.id, frozenset({own.id}))
    contract = learned[IdentifierKind.CUSTOMER_NUMBER]
    assert (contract.user_id, contract.learned_in) == (None, frozenset({family.id}))


async def test_only_the_tags_the_classification_sets_are_learned(world: World) -> None:
    owner, utility, _ = await corpus(world)
    electricity = Tag.create(name="Strom", now=builders.NOW)
    paid = Tag.create(name="Bezahlt", now=builders.NOW, assignment=Assignment.MANUAL)
    async with world.uow() as uow:
        await uow.tags.add(electricity)
        await uow.tags.add(paid)
        for document in await uow.documents.list_all():
            if document.contact_id == utility.id:
                tags = frozenset({electricity.id, paid.id})
                document.apply_changes(DocumentChanges(tag_ids=tags), {}, world.clock.now())
                await uow.documents.update(document)
        await uow.commit()
    classifier = service(world)
    await classifier.train()
    predicted = await classifier.predict("Stadtwerke Zählerstand Stromrechnung")
    assert predicted is not None
    assert set(predicted[1].tags) == {electricity.id}
    del owner


async def test_topics_are_learned_and_given_to_the_identifiers_of_one_topic(
    world: World,
) -> None:
    """The utility's documents carry "Strom", the bank's "Girokonto" (set by hand: not
    learned as a class). The utility's customer number stands only in documents of "Strom": it
    points to it."""
    _, utility, bank = await corpus(world)
    power = Tag.create(name="Strom", now=builders.NOW, scope=TagScope.TOPIC)
    account = Tag.create(
        name="Girokonto", now=builders.NOW, scope=TagScope.TOPIC, assignment=Assignment.MANUAL
    )
    async with world.uow() as uow:
        await uow.tags.add(power)
        await uow.tags.add(account)
        for contact, topic in ((utility, power), (bank, account)):
            stored = await uow.contacts.get(contact.id)
            stored.set_topics([topic.id])
            await uow.contacts.update(stored)
        for document in await uow.documents.list_all():
            topic = power if document.contact_id == utility.id else account
            document.apply_changes(DocumentChanges(topic_id=topic.id), {}, world.clock.now())
            await uow.documents.update(document)
        await uow.commit()
    classifier = service(world)
    await classifier.train()
    async with world.uow() as uow:
        (learned,) = (await uow.contacts.get(utility.id)).identifiers
        assert (learned.kind, learned.topic_id) == (IdentifierKind.CUSTOMER_NUMBER, power.id)
    predicted = await classifier.predict("Stadtwerke Zählerstand Stromrechnung")
    assert predicted is not None
    # One topic the classification sets is no target to tell apart.
    assert predicted[1].topics == []


async def test_two_trainings_at_once_take_two_numbers(world: World) -> None:
    """The worker's job and the command at the same time: one stores after the other."""
    await corpus(world)
    first, second = await asyncio.gather(service(world).train(), service(world).train())
    assert {first.number, second.number} == {1, 2}


async def test_a_contact_changed_meanwhile_stores_the_model_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An admin saves a contact while the learned identifiers are written: the version
    conflict repeats the step on the new state instead of losing the training."""
    _, utility, _ = await corpus(world)
    admin = await world.user(role=Role.ADMIN)
    calls = 0

    async def meanwhile(
        uow: UnitOfWork, learned: Mapping[ContactId, list[Identifier]], **options: Any
    ) -> int:
        """The learned identifiers are staged; then the admin's change commits first."""
        nonlocal calls
        calls += 1
        staged = await replace_learned_identifiers(uow, learned, **options)
        if calls == 1:
            await world.master_data.change_contact(Actor(admin.id), utility.id, aliases=["SWM"])
        return staged

    monkeypatch.setattr("lekto.core.services.classifier.replace_learned_identifiers", meanwhile)
    model = await service(world).train()
    assert (model.number, calls) == (1, 2)
    async with world.uow() as uow:
        contact = await uow.contacts.get(utility.id)
    assert contact.aliases == ["SWM"]
    assert [item.source for item in contact.identifiers] == [IdentifierSource.LEARNED]


async def test_old_models_lose_their_files_and_keep_their_rows(world: World) -> None:
    await corpus(world)
    classifier = service(world)
    for _ in range(KEPT_MODELS + 2):
        latest = await classifier.train()
    assert latest.number == KEPT_MODELS + 2
    async with world.uow() as uow:
        numbers = [model.number for model in await uow.classifier_models.list_all()]
    assert numbers == list(range(KEPT_MODELS + 2, 0, -1))
    for number in (1, 2):
        with pytest.raises(NotFoundError):
            await world.object_store.get(classifier_key(number))
    assert await world.object_store.get(classifier_key(3))


async def test_the_check_queues_a_training_when_enough_was_confirmed(world: World) -> None:
    owner, utility, _ = await corpus(world)
    classifier = service(world, min_examples=5)
    assert not await classifier.check()
    await confirmed(world, owner, utility, "Stadtwerke Abschlag")
    assert await classifier.check()
    await classifier.schedule()
    assert await classifier.run_next_job()  # the check, which queues the next one
    queued = [job.kind for job in world.database.jobs.values() if job.status.is_active]
    assert TRAIN_JOB in queued and CHECK_JOB in queued
    assert await classifier.run_next_job()  # the training
    async with world.uow() as uow:
        assert (await uow.classifier_models.latest()) is not None
    # One confirmation since: not enough for another.
    world.clock.advance(timedelta(minutes=1))
    await confirmed(world, owner, utility, "Stadtwerke Jahresabrechnung")
    assert not await classifier.check()


async def test_every_user_sees_the_status_admins_train_on_request(world: World) -> None:
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    classifier = service(world)
    assert (await classifier.status(Actor(user.id))).confirmed == 0
    with pytest.raises(PermissionDeniedError):
        await classifier.request_training(Actor(user.id))
    with pytest.raises(ConflictError):  # too few confirmed documents
        await classifier.request_training(Actor(admin.id))
    await corpus(world)
    await classifier.request_training(Actor(admin.id))
    await classifier.request_training(Actor(admin.id))  # queued once
    status = await classifier.status(Actor(user.id))
    assert (status.model, status.confirmed, status.since) == (None, 4, 4)
