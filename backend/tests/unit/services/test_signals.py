"""The signals without a language model: facts in the text, the classifier, the neighbours."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from lekto.core import services
from lekto.core.domain.classifier import OWN_SPACE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import EmbeddingsError
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.mail_intake import OriginRole
from lekto.core.domain.mail_message import Address
from lekto.core.domain.master_data import Assignment, Contact
from lekto.core.domain.pipeline import NodeUnavailableError
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.users import User
from lekto.core.ports.classifier import Prediction
from lekto.core.ports.embeddings import EmbeddingResult
from lekto.core.services.classification.signals import (
    ABSTAINED,
    ABSTAINED_REASON,
    ClassifierSignal,
    FactsSignal,
    NeighboursSignal,
    abstained,
    abstained_reason,
    sender_line,
)
from tests import builders
from tests.unit.services.classification_support import (
    output,
    read_facts,
)
from tests.unit.services.search_support import Meanings
from tests.unit.services.support import World

THEIR_IBAN = "DE89 3704 0044 0532 0130 00"
OTHER_IBAN = "DE02 1203 0000 0000 2020 51"
TEXT = f"""\
# Stadtwerke Musterstadt GmbH
Ihr Ansprechpartner: Nord KV
Bitte überweisen Sie auf IBAN {THEIR_IBAN}. Lastschrift von {OTHER_IBAN}.
Kundennummer: 4711-0815
"""


# --- facts ------------------------------------------------------------------------------------


async def test_facts_are_names_and_identifiers_in_the_text(world: World) -> None:
    number = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "4711-0815")
    utility = builders.contact("Stadtwerke Musterstadt", identifiers=[number])
    insurer = builders.contact("Nord Versicherungsgruppe", aliases=["Nord KV"])
    rejected = builders.contact("Bank")
    rejected.set_identifiers(
        [], rejected=[Identifier.parse(IdentifierKind.EMAIL_DOMAIN, "musterstadt.example")]
    )
    await world.add(utility, insurer, rejected)
    document = await world.stored(await world.user(), TEXT)

    result = await read_facts(world, document)
    assert output(result)["named"] == [
        {"contact_id": str(utility.id), "name": "Stadtwerke Musterstadt", "alias": False},
        {"contact_id": str(insurer.id), "name": "Nord KV", "alias": True},
    ]
    assert output(result)["identifiers"] == [
        {"contact_id": str(utility.id), "kind": "customer_number", "value": number.value}
    ]
    # IBANs are no contact's identifiers: neither evidence nor unknown.
    assert output(result)["unknown_identifiers"] == []


async def test_a_payee_s_number_is_no_evidence_of_its_contact(world: World) -> None:
    """A bank statement lists the utility's customer number in a booking: the utility's
    identifier, but a third party's there, so no evidence that the statement is the
    utility's."""
    number = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "4711-0815")
    utility = builders.contact("Stadtwerke Musterstadt", identifiers=[number])
    bank = builders.contact("Beispielbank")
    await world.add(utility, bank)
    text = (
        "Beispielbank   Kontoauszug 10/2026\n"
        "02.10.2026   Lastschrift   Stadtwerke Musterstadt KdNr 4711-0815   -45,00 EUR\n"
    )
    document = await world.stored(await world.user(), text)
    result = await read_facts(world, document)
    assert output(result)["identifiers"] == []
    assert output(result)["foreign_identifiers"] == [
        {"contact_id": str(utility.id), "kind": "customer_number", "value": number.value}
    ]


def test_only_an_attachment_counts_the_sender_of_its_mail() -> None:
    """The mail's own document says itself who sent it; an upload has no sender."""
    sender = (Address("Stadtwerke", "rechnung@stadtwerke.example"),)
    document = DocumentId(new_id())
    attachment = builders.mail_origin(document, role=OriginRole.ATTACHMENT, sender=sender)
    assert "rechnung@stadtwerke.example" in sender_line(attachment)
    assert sender_line(replace(attachment, role=OriginRole.COVER)) == ""
    assert sender_line(replace(attachment, sender=())) == ""
    assert sender_line(None) == ""


async def test_without_text_facts_abstain(world: World) -> None:
    owner = await world.user()
    document = builders.processed(owner, await world.personal_space(owner))
    result = await FactsSignal(world.uow, world.object_store).run(document)
    assert ABSTAINED in output(result)


# --- classifier -------------------------------------------------------------------------------


async def test_the_classifier_proposes_with_its_probabilities(world: World) -> None:
    owner = await world.user()
    utility = builders.contact("Stadtwerke")
    bank = builders.contact("Beispielbank")
    await world.add(utility, bank)
    service = world.classifier
    assert service is not None
    signal = ClassifierSignal(world.object_store, service, world.uow)
    document = await world.stored(owner, "Stadtwerke Stromrechnung Zählerstand")
    assert output(await signal.run(document))[ABSTAINED] == "no model is trained yet"

    for number in range(2):
        for contact, text in ((utility, "Stadtwerke Stromrechnung"), (bank, "Beispielbank Saldo")):
            await world.stored(owner, f"{text} {number}", contact=contact, confirmed=True)
    await service.train()
    result = await signal.run(document)
    assert result.model_version == "classifier 1"
    (best, probability), _ = output(result)["contacts"]
    assert best == str(utility.id) and probability > 0.5
    assert sorted(output(result)["known"]["contacts"]) == sorted([str(utility.id), str(bank.id)])
    assert output(await ClassifierSignal(world.object_store, None, world.uow).run(document))[
        ABSTAINED
    ]


async def test_the_classifier_names_spaces_among_the_uploader_s_candidates(world: World) -> None:
    """Learned from documents whose space a person decided: the uploader's own personal space
    is one class for everyone; a space the uploader cannot file into is none of theirs."""
    owner, stranger = await world.user(), await world.user()
    shared = builders.space(owner, "Haushalt")
    await world.add(shared)
    service = world.classifier
    assert service is not None
    for number in range(2):
        for text, space in (("Stadtwerke Stromrechnung", None), ("Beispielbank Saldo", shared)):
            document = await world.stored(owner, f"{text} {number}")
            async with world.uow() as uow:
                current = await uow.documents.get(document.id)
                if space is None:
                    current.confirm_space(builders.NOW)
                else:
                    current.move_to(space.id, builders.NOW, by_person=True)
                await uow.documents.update(current)
                await uow.commit()
    await service.train()
    signal = ClassifierSignal(world.object_store, service, world.uow)
    home = str((await world.personal_space(owner)).id)

    mine = output(await signal.run(await world.stored(owner, "Stadtwerke Stromrechnung")))
    (best, probability), _ = mine["spaces"]
    assert best == home and probability > 0.5
    assert sorted(mine["known"]["spaces"]) == sorted([home, str(shared.id)])
    assert mine["contacts"] == []  # the space alone teaches no contact

    theirs = output(await signal.run(await world.stored(stranger, "Beispielbank Saldo")))
    assert [space for space, _ in theirs["spaces"]] == [
        str((await world.personal_space(stranger)).id)
    ]


class Predicts:
    """A classifier whose model always names these spaces."""

    def __init__(self, *spaces: tuple[str, float]) -> None:
        self.prediction = Prediction(spaces=spaces)

    async def predict(self, text: str) -> tuple[object, Prediction]:
        return SimpleNamespace(number=1), self.prediction


async def test_own_and_the_id_of_the_uploader_s_personal_space_add_up(world: World) -> None:
    """Documents handed over to Erika are labelled with her space's id, her own uploads "own":
    for her, both are her personal space."""
    erika = await world.user("erika")
    home, house = await world.personal_space(erika), await world.shared_space(erika)
    classifier: Any = Predicts((OWN_SPACE, 0.4), (str(house.id), 0.35), (str(home.id), 0.25))
    signal = ClassifierSignal(world.object_store, classifier, world.uow)
    found = output(await signal.run(await world.stored(erika, "Stadtwerke Stromrechnung")))
    assert found["spaces"] == [
        [str(home.id), pytest.approx(0.65)],
        [str(house.id), pytest.approx(0.35)],
    ]
    assert set(found["known"]["spaces"]) == {str(home.id), str(house.id)}


# --- neighbours -------------------------------------------------------------------------------


class Broken:
    model = "broken"

    async def embed(self, texts: object) -> EmbeddingResult:
        raise EmbeddingsError("down")


TEXT_OF_THE_UTILITY = "Stadtwerke Musterstadt Stromrechnung Zählerstand Kilowattstunden"


@dataclass(frozen=True)
class Neighbourhood:
    """A document without metadata and a confirmed one like it, both of `owner` and indexed;
    `near` is of `utility`."""

    world: World
    meanings: Meanings
    owner: User
    utility: Contact
    near: Document
    document: Document

    async def change(self, change: Callable[[Document], object]) -> None:
        """Change `near` as stored."""
        async with self.world.uow() as uow:
            current = await uow.documents.get(self.near.id)
            change(current)
            await uow.documents.update(current)
            await uow.commit()

    async def found(self) -> Any:
        return output(await self.meanings.signal().run(self.document))


@pytest.fixture
async def neighbourhood(world: World) -> Neighbourhood:
    owner = await world.user()
    utility = builders.contact("Stadtwerke")
    await world.add(utility)
    meanings = Meanings(world)
    near = await world.stored(owner, TEXT_OF_THE_UTILITY, contact=utility, confirmed=True)
    document = await world.stored(owner, TEXT_OF_THE_UTILITY)
    for item in (near, document):
        await meanings.add(item, TEXT_OF_THE_UTILITY)
    return Neighbourhood(world, meanings, owner, utility, near, document)


async def test_neighbours_are_the_confirmed_documents_the_owner_may_read(
    neighbourhood: Neighbourhood,
) -> None:
    n, world = neighbourhood, neighbourhood.world
    unconfirmed = await world.stored(n.owner, TEXT_OF_THE_UTILITY, contact=n.utility)
    foreign = await world.stored(
        await world.user(), TEXT_OF_THE_UTILITY, contact=n.utility, confirmed=True
    )
    for item in (unconfirmed, foreign):
        await n.meanings.add(item, TEXT_OF_THE_UTILITY)

    found = await n.found()
    (neighbour,) = found["neighbours"]
    assert neighbour["document_id"] == str(n.near.id)
    assert neighbour["contact_id"] == str(n.utility.id)
    # What the confirmed documents carry, of every owner: what similar documents could name.
    assert found["known"] == {
        "contacts": [str(n.utility.id)],
        "document_types": [],
        "tags": [],
        "topics": [],
        "spaces": [],
    }


async def test_neighbours_vote_on_the_tags_the_classification_sets(
    neighbourhood: Neighbourhood,
) -> None:
    """Not on those set by hand."""
    electricity = builders.tag("Strom")
    paid = builders.tag("Bezahlt", assignment=Assignment.MANUAL)
    await neighbourhood.world.add(electricity, paid)
    changes = DocumentChanges(tag_ids=frozenset({electricity.id, paid.id}))
    await neighbourhood.change(lambda near: near.apply_changes(changes, {}, builders.NOW))
    found = await neighbourhood.found()
    assert found["neighbours"][0]["tag_ids"] == [str(electricity.id)]
    assert found["known"]["tags"] == [str(electricity.id)]


async def test_a_neighbour_votes_for_a_space_a_person_decided(
    neighbourhood: Neighbourhood,
) -> None:
    """One in its uploader's personal space votes for this uploader's personal space."""
    assert (await neighbourhood.found())["neighbours"][0]["space_id"] is None
    await neighbourhood.change(lambda near: near.confirm_space(builders.NOW))
    found = await neighbourhood.found()
    home = str((await neighbourhood.world.personal_space(neighbourhood.owner)).id)
    assert found["neighbours"][0]["space_id"] == home
    assert found["known"]["spaces"] == [home]


async def test_without_an_index_or_its_model_the_neighbours_abstain(
    neighbourhood: Neighbourhood,
) -> None:
    n, world = neighbourhood, neighbourhood.world
    # One that does not answer: the attempt runs again, abstaining is the fallback.
    broken = NeighboursSignal(
        world.uow, world.object_store, n.meanings.index, Broken(), builders.NEIGHBOURS
    )
    with pytest.raises(NodeUnavailableError) as raised:
        await broken.run(n.document)
    assert ABSTAINED in raised.value.fallback.output

    no_index = NeighboursSignal(
        world.uow, world.object_store, None, n.meanings.embeddings, builders.NEIGHBOURS
    )
    for unavailable in (no_index, n.meanings.signal(count=0)):
        assert ABSTAINED in (await unavailable.run(n.document)).output


# --- why a signal abstained -------------------------------------------------------------------


def test_a_signal_that_abstained_for_a_newer_reason_says_it_as_written() -> None:
    reason = because(ReasonCode.MAIL_RULE_UNREADABLE, detail="x")
    stored = abstained(reason).output
    newer = {**stored, ABSTAINED_REASON: {**reason.to_json(), "code": "code_of_a_newer_version"}}
    assert abstained_reason(stored) == reason
    assert abstained_reason(newer) == written(reason.text)
    assert abstained_reason({}) is None


def test_the_services_read_a_reason_of_the_log_with_what_a_newer_version_wrote() -> None:
    files = sorted(Path(services.__file__).parent.rglob("*.py"))
    assert len(files) > 50
    assert not [
        path.name for path in files if "Reason.from_json" in path.read_text(encoding="utf-8")
    ]
