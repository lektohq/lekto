"""Recognising relations (`services.relating`): the sources, how sure each is, both
directions, and what a person decided stays.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from lekto.core.domain.classification import RELATED_DROPPED
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.events import DocumentUpdated
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.first_runs import RELATIONS
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Node, NodeResult, NodeRun, Outcome
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import AddTags, Condition, ConditionField, Operator
from lekto.core.services import pipeline as pipeline_module
from lekto.core.services import relating
from lekto.core.services import relation_sources as relating_sources
from lekto.core.services._jobs import document_payload
from lekto.core.services.classification.signals import FactsSignal
from lekto.core.services.relating import RELATE, RELATE_JOB, queue_relate, relate
from lekto.core.services.relation_sources import base as relation_base
from lekto.core.services.relations import RELATIONS_LOCK, RelationService, find_pair
from tests import builders
from tests.unit.services.rules_support import Classifies, definition, rule_world
from tests.unit.services.support import StoredScene, World

K = IdentifierKind
NOW = builders.NOW


class Scene(StoredScene):
    """A user's documents with contacts, types, dates, fields and facts, stored directly."""

    async def document(
        self,
        *,
        contact: ContactId | None = None,
        kind: DocumentTypeId | None = None,
        dated: date | None = None,
        facts: tuple[tuple[K, str], ...] = (),
        third: tuple[tuple[K, str], ...] = (),
        fields: tuple[tuple[FieldDefinition, object], ...] = (),
    ) -> Document:
        """`third`: facts of a third party (in the bookings of a statement)."""
        document = builders.processed(self.owner, self.space)
        definitions = {item.id: item for item, _ in fields}
        document.apply_changes(
            DocumentChanges(
                contact_id=contact,
                document_type_id=kind,
                document_date=dated,
                fields={item.id: value for item, value in fields},
            ),
            definitions,
            NOW,
        )
        async with self.world.uow() as uow:
            await uow.documents.add(document)
            await uow.document_facts.replace_found(
                document.id,
                [
                    *(_fact(*item) for item in facts),
                    *(replace(_fact(*item), holder=THIRD) for item in third),
                ],
            )
            await uow.commit()
        return document

    async def facts(self, document: Document, facts: tuple[tuple[K, str], ...]) -> None:
        """Replace the document's facts, as reading it again would."""
        async with self.world.uow() as uow:
            await uow.document_facts.replace_found(document.id, [_fact(*item) for item in facts])
            await uow.commit()

    async def relate(self, document: Document) -> list[Relation]:
        async with self.world.uow() as uow:
            await uow.lock(RELATIONS_LOCK)
            related = await relate(uow, document, NOW)
            await uow.commit()
        return list(related.made)

    async def relations(self, document: Document) -> list[Relation]:
        async with self.world.uow() as uow:
            return await uow.document_relations.of_document(document.id)


THIRD = Holder(HolderKind.THIRD_PARTY, HolderSource.RULE)


def _fact(kind: K, value: str) -> DocumentFact:
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.PATTERN}),
        written=value,
        position=0,
    )


def pairs(relations: list[Relation]) -> set[tuple[object, object, RelationState]]:
    return {(item.newer, item.older, item.state) for item in relations}


async def test_a_reminder_refers_to_the_invoice_whose_number_it_names(world: World) -> None:
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    invoice = await s.document(
        contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "VB889911"),)
    )
    reminder = await s.document(
        contact=shop,
        dated=date(2026, 6, 10),
        facts=((K.INVOICE_NUMBER, "VB889911"),),
    )
    made = await s.relate(reminder)
    assert pairs(made) == {(reminder.id, invoice.id, RelationState.SET)}
    assert made[0].origin is RelationOrigin.LEKTO
    assert made[0].evidence == {
        "kind": "fact",
        "fact_kind": "invoice_number",
        "value": "VB889911",
    }
    # Once more: nothing new.
    assert await s.relate(reminder) == []


async def test_the_invoice_coming_later_finds_the_reminder(world: World) -> None:
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    reminder = await s.document(
        contact=shop,
        dated=date(2026, 6, 10),
        facts=((K.INVOICE_NUMBER, "VB889911"),),
    )
    invoice = await s.document(
        contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "VB889911"),)
    )
    assert pairs(await s.relate(invoice)) == {(reminder.id, invoice.id, RelationState.SET)}


async def test_another_contact_s_short_number_is_no_relation_and_its_own_relate_to_the_first(
    world: World,
) -> None:
    """`4711` is another contact's invoice too: no relation; the documents of the contact with
    the number relate to the first of them, the one that starts the matter."""
    s = await Scene.of(world)
    shop, other = await s.contact("Versandhaus"), await s.contact("Stadtwerke")
    await s.document(contact=other, dated=date(2026, 5, 1), facts=((K.INVOICE_NUMBER, "4711"),))
    first = await s.document(
        contact=shop, dated=date(2026, 5, 2), facts=((K.INVOICE_NUMBER, "4711"),)
    )
    await s.document(contact=shop, dated=date(2026, 5, 3), facts=((K.INVOICE_NUMBER, "4711"),))
    reminder = await s.document(
        contact=shop, dated=date(2026, 6, 1), facts=((K.INVOICE_NUMBER, "4711"),)
    )
    assert pairs(await s.relate(reminder)) == {(reminder.id, first.id, RelationState.SET)}


async def test_a_debt_collector_s_reminder_suggests_the_invoice_of_another_contact(
    world: World,
) -> None:
    """The number is another contact's invoice, the only contact anywhere with it: a
    suggestion, never set; the invoice coming later finds the first of the collector's letters
    the same way, the collector's later letters relate to its first."""
    s = await Scene.of(world)
    shop, collector = await s.contact("Muster Versand"), await s.contact("Muster Inkasso")
    number = ((K.INVOICE_NUMBER, "VB889911"),)
    invoice = await s.document(contact=shop, dated=date(2026, 5, 12), facts=number)
    reminder = await s.document(contact=collector, dated=date(2026, 8, 3), facts=number)
    made = await s.relate(reminder)
    assert pairs(made) == {(reminder.id, invoice.id, RelationState.SUGGESTED)}
    assert made[0].evidence == {"kind": "fact", "fact_kind": "invoice_number", "value": "VB889911"}
    later = await s.document(contact=collector, dated=date(2026, 9, 1), facts=number)
    assert pairs(await s.relate(later)) == {(later.id, reminder.id, RelationState.SET)}
    other = await s.document(
        contact=shop, dated=date(2026, 7, 1), facts=((K.INVOICE_NUMBER, "VB889922"),)
    )
    assert await s.relate(other) == []
    # The other way round: the reminder had come first.
    async with world.uow() as uow:
        await uow.document_relations.remove(reminder.id, invoice.id)
        await uow.commit()
    assert pairs(await s.relate(invoice)) == {(reminder.id, invoice.id, RelationState.SUGGESTED)}
    # Both ends looked: it stays a suggestion.
    assert await s.relate(reminder) == []
    assert pairs(await s.relations(invoice)) == {(reminder.id, invoice.id, RelationState.SUGGESTED)}


@pytest.mark.parametrize("short", [True, False], ids=["short number", "two owners"])
async def test_across_contacts_only_a_long_number_one_contact_carries(
    world: World, short: bool
) -> None:
    """`10011` is many senders' invoice; a number two other contacts carry tells nothing
    either."""
    s = await Scene.of(world)
    shop, collector = await s.contact("Muster Versand"), await s.contact("Muster Inkasso")
    value = "10011" if short else "VB889911"
    own = ((K.INVOICE_NUMBER, value),)
    first = await s.document(contact=shop, dated=date(2026, 5, 12), facts=own)
    if not short:
        await s.document(
            contact=await s.contact("Muster Energie"), dated=date(2026, 5, 1), facts=own
        )
    reminder = await s.document(contact=collector, dated=date(2026, 8, 3), facts=own)
    assert await s.relate(reminder) == []
    # Nor from the invoice's side, coming later: only the shop's first.
    invoice = await s.document(contact=shop, dated=date(2026, 5, 20), facts=own)
    assert pairs(await s.relate(invoice)) == {(invoice.id, first.id, RelationState.SET)}


async def test_the_letters_of_one_matter_relate_to_its_first(world: World) -> None:
    """A claim number on every letter of a claim: each refers to the first, not to each other;
    another contact's letter with the same long number only suggests the first."""
    s = await Scene.of(world)
    insurer = await s.contact("Muster Versicherung")
    claim = ((K.FILE_REFERENCE, "SCH-2026-12345"),)
    first = await s.document(contact=insurer, dated=date(2026, 3, 2), facts=claim)
    second = await s.document(contact=insurer, dated=date(2026, 4, 1), facts=claim)
    made = await s.relate(second)
    assert pairs(made) == {(second.id, first.id, RelationState.SET)}
    assert made[0].evidence == {
        "kind": "fact",
        "fact_kind": "file_reference",
        "value": "SCH-2026-12345",
    }
    third = await s.document(contact=insurer, dated=date(2026, 5, 4), facts=claim)
    assert pairs(await s.relate(third)) == {(third.id, first.id, RelationState.SET)}
    stranger = await s.document(
        contact=await s.contact("Muster Anwalt"), dated=date(2026, 6, 1), facts=claim
    )
    assert pairs(await s.relate(stranger)) == {(stranger.id, first.id, RelationState.SUGGESTED)}
    # The first finds every other of its contact, and nothing new.
    assert await s.relate(first) == []


async def test_an_older_letter_starts_the_matter_anew(world: World) -> None:
    """The letter that opened the claim comes in last: the others relate to it, their
    relations to the one that had been first go; what a person decided stays."""
    s = await Scene.of(world)
    insurer = await s.contact("Muster Versicherung")
    claim = ((K.FILE_REFERENCE, "SCH-2026-12345"),)
    second = await s.document(contact=insurer, dated=date(2026, 4, 1), facts=claim)
    third = await s.document(contact=insurer, dated=date(2026, 5, 4), facts=claim)
    fourth = await s.document(contact=insurer, dated=date(2026, 6, 8), facts=claim)
    await s.relate(third)
    await s.relate(fourth)
    async with world.uow() as uow:
        known = await find_pair(uow, fourth.id, second.id)
        assert known is not None
        await uow.document_relations.put(replace(known, decided_by=s.owner.id, decided_at=NOW))
        await uow.commit()
    first = await s.document(contact=insurer, dated=date(2026, 3, 2), facts=claim)
    async with world.uow() as uow:
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, first, NOW)
        await uow.commit()
    assert pairs(list(related.made)) == {
        (second.id, first.id, RelationState.SET),
        (third.id, first.id, RelationState.SET),
        (fourth.id, first.id, RelationState.SET),
    }
    assert pairs(list(related.taken_over)) == {(third.id, second.id, RelationState.SET)}
    assert related.dropped == ()
    assert pairs(await s.relations(third)) == {(third.id, first.id, RelationState.SET)}
    assert (fourth.id, second.id, RelationState.SET) in pairs(await s.relations(fourth))


async def test_a_first_letter_dated_later_hands_the_matter_on(world: World) -> None:
    """Its date corrected, the letter that started the matter no longer does: the others are
    related again (a job each), to the one that starts it now."""
    s = await Scene.of(world)
    insurer = await s.contact("Muster Versicherung")
    claim = ((K.FILE_REFERENCE, "SCH-2026-12345"),)
    first = await s.document(contact=insurer, dated=date(2026, 3, 2), facts=claim)
    second = await s.document(contact=insurer, dated=date(2026, 4, 1), facts=claim)
    third = await s.document(contact=insurer, dated=date(2026, 5, 4), facts=claim)
    await s.relate(second)
    await s.relate(third)
    first.apply_changes(DocumentChanges(document_date=date(2026, 7, 1)), {}, NOW)
    async with world.uow() as uow:
        await uow.documents.update(first)
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, first, NOW)
        await uow.commit()
    assert pairs(list(related.dropped)) == {(third.id, first.id, RelationState.SET)}
    queued = [job.payload for job in world.database.jobs.values() if job.kind == RELATE_JOB]
    assert queued == [document_payload(third.id)]
    assert pairs(await s.relate(third)) == {(third.id, second.id, RelationState.SET)}


async def test_a_clerk_s_initials_or_a_value_too_common_join_no_matter(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`SD-H/kr` under every letter a clerk signs; a value as many documents show as the limit:
    no evidence of one matter."""
    s = await Scene.of(world)
    bank = await s.contact("Muster Bank")
    initials = ((K.FILE_REFERENCE, "SDHKR"),)
    await s.document(contact=bank, dated=date(2026, 3, 2), facts=initials)
    letter = await s.document(contact=bank, dated=date(2026, 4, 1), facts=initials)
    assert await s.relate(letter) == []
    monkeypatch.setattr(relation_base, "LIMIT", 2)
    ticket = ((K.FILE_REFERENCE, "TK-2026-4711"),)
    await s.document(contact=bank, dated=date(2026, 3, 2), facts=ticket)
    letter = await s.document(contact=bank, dated=date(2026, 4, 1), facts=ticket)
    assert await s.relate(letter) == []


async def test_a_letter_without_a_contact_only_suggests_the_first_of_a_matter(
    world: World,
) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Muster Versicherung")
    claim = ((K.FILE_REFERENCE, "SCH-2026-12345"),)
    first = await s.document(contact=insurer, dated=date(2026, 3, 2), facts=claim)
    letter = await s.document(dated=date(2026, 4, 1), facts=claim)
    assert pairs(await s.relate(letter)) == {(letter.id, first.id, RelationState.SUGGESTED)}


async def test_starting_a_matter_anew_keeps_what_another_source_finds(world: World) -> None:
    """A relation of the matter that a number now also backs stays; the run's log names only
    the document's own relations, not the ones between others that went."""
    s = await Scene.of(world)
    insurer = await s.contact("Muster Versicherung")
    claim = ((K.FILE_REFERENCE, "SCH-2026-12345"),)
    second = await s.document(
        contact=insurer,
        dated=date(2026, 4, 1),
        facts=(*claim, (K.INVOICE_NUMBER, "VB889911")),
    )
    third = await s.document(contact=insurer, dated=date(2026, 5, 4), facts=claim)
    fourth = await s.document(contact=insurer, dated=date(2026, 6, 8), facts=claim)
    await s.relate(third)
    await s.relate(fourth)
    # Read again since, the fourth also names the second's invoice.
    await s.facts(fourth, (*claim, (K.INVOICE_NUMBER, "VB889911")))
    first = await s.document(contact=insurer, dated=date(2026, 3, 2), facts=claim)
    async with world.uow() as uow:
        result = await relating.RelateResult().apply(uow, first, NOW)
        await uow.commit()
    assert pairs(await s.relations(third)) == {(third.id, first.id, RelationState.SET)}
    assert (fourth.id, second.id, RelationState.SET) in pairs(await s.relations(fourth))
    assert RELATED_DROPPED not in (result.output or {})


async def test_a_contract_number_connects_only_with_a_relation_target(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    policy = await s.document_type("Police", target=True)
    bill = await s.document_type("Beitragsrechnung")
    number = ((K.CONTRACT_NUMBER, "KV123456"),)
    first = await s.document(contact=insurer, kind=bill, dated=date(2026, 1, 5), facts=number)
    second = await s.document(contact=insurer, kind=bill, dated=date(2026, 2, 5), facts=number)
    # Two bills with the policy number: no relation between them.
    assert await s.relate(second) == []
    contract = await s.document(contact=insurer, kind=policy, dated=date(2025, 12, 1), facts=number)
    made = await s.relate(contract)
    assert pairs(made) == {
        (first.id, contract.id, RelationState.SET),
        (second.id, contract.id, RelationState.SET),
    }
    assert made[0].evidence["kind"] == "target"


async def test_a_pay_slip_refers_to_the_employment_contract_by_its_personnel_number(
    world: World,
) -> None:
    """A personnel number names a target: the pay slips of an employee refer to their contract,
    not to a colleague's of the same employer."""
    s = await Scene.of(world)
    employer = await s.contact("Muster Maschinenbau")
    contract_type = await s.document_type("Arbeitsvertrag", target=True)
    payslip = await s.document_type("Lohnabrechnung")
    mine = ((K.PERSONNEL_NUMBER, "1234"),)
    theirs = ((K.PERSONNEL_NUMBER, "5678"),)
    contract = await s.document(
        contact=employer, kind=contract_type, dated=date(2025, 12, 1), facts=mine
    )
    await s.document(contact=employer, kind=contract_type, dated=date(2025, 12, 2), facts=theirs)
    slip = await s.document(contact=employer, kind=payslip, dated=date(2026, 1, 31), facts=mine)
    made = await s.relate(slip)
    assert pairs(made) == {(slip.id, contract.id, RelationState.SET)}
    assert made[0].evidence == {"kind": "target", "fact_kind": "personnel_number", "value": "1234"}


async def test_a_pay_slip_refers_to_the_contract_in_force_on_its_date(world: World) -> None:
    """Of an employee's contracts, the youngest up to the slip's date; an amendment coming later
    takes the slips from its date over, the earlier stay with the contract."""
    s = await Scene.of(world)
    employer = await s.contact("Muster Maschinenbau")
    contract_type = await s.document_type("Arbeitsvertrag", target=True)
    payslip = await s.document_type("Lohnabrechnung")
    mine = ((K.PERSONNEL_NUMBER, "004711"),)
    contract = await s.document(
        contact=employer, kind=contract_type, dated=date(2026, 12, 1), facts=mine
    )
    slips = [
        await s.document(contact=employer, kind=payslip, dated=date(year, month, 28), facts=mine)
        for year, month in ((2026, 12), (2027, 2), (2027, 3))
    ]
    for slip in slips:
        assert pairs(await s.relate(slip)) == {(slip.id, contract.id, RelationState.SET)}
    amendment = await s.document(
        contact=employer, kind=contract_type, dated=date(2027, 2, 1), facts=mine
    )
    async with world.uow() as uow:
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, amendment, NOW)
        await uow.commit()
    assert pairs(list(related.made)) == {
        (slips[1].id, amendment.id, RelationState.SET),
        (slips[2].id, amendment.id, RelationState.SET),
        (amendment.id, contract.id, RelationState.SUGGESTED),
    }
    assert pairs(list(related.taken_over)) == {
        (slips[1].id, contract.id, RelationState.SET),
        (slips[2].id, contract.id, RelationState.SET),
    }
    assert pairs(await s.relations(slips[0])) == {(slips[0].id, contract.id, RelationState.SET)}
    assert pairs(await s.relations(slips[2])) == {(slips[2].id, amendment.id, RelationState.SET)}


async def test_without_a_shared_number_the_only_target_is_set_and_one_of_several_suggested(
    world: World,
) -> None:
    s = await Scene.of(world)
    utility = await s.contact("Stadtwerke")
    contract_type = await s.document_type("Vertrag", target=True)
    first = await s.document(contact=utility, kind=contract_type, dated=date(2026, 1, 1))
    bill = await s.document(contact=utility, dated=date(2026, 3, 1))
    made = await s.relate(bill)
    assert pairs(made) == {(bill.id, first.id, RelationState.SET)}
    assert made[0].evidence == {"kind": "target", "date": "2026-01-01"}
    second = await s.document(contact=utility, kind=contract_type, dated=date(2026, 2, 1))
    later = await s.document(contact=utility, dated=date(2026, 4, 1))
    assert pairs(await s.relate(later)) == {(later.id, second.id, RelationState.SUGGESTED)}


async def test_a_third_party_s_number_tells_no_target_without_a_contact(world: World) -> None:
    """Without a contact, a number of a third party (in the bookings of a statement) neither
    finds a target nor is found by one; a document's own number suggests one."""
    s = await Scene.of(world)
    utility = await s.contact("Stadtwerke")
    contract_type = await s.document_type("Liefervertrag", target=True)
    statement_type = await s.document_type("Kontoauszug")
    number = ((K.CUSTOMER_NUMBER, "100200300"),)
    contract = await s.document(
        contact=utility, kind=contract_type, dated=date(2026, 1, 1), facts=number
    )
    statement = await s.document(kind=statement_type, dated=date(2026, 3, 31), third=number)
    assert pairs(await s.relate(statement)) == set()
    bill = await s.document(dated=date(2026, 3, 1), facts=number)
    assert pairs(await s.relate(bill)) == {(bill.id, contract.id, RelationState.SUGGESTED)}
    # A target without a contact finds the bill by its number, not the statement.
    unknown = await s.document(kind=contract_type, dated=date(2026, 2, 1), facts=number)
    assert pairs(await s.relate(unknown)) == {(bill.id, unknown.id, RelationState.SUGGESTED)}


async def test_a_target_with_another_number_of_its_kind_is_not_the_one(world: World) -> None:
    """The electricity contract is in force for the electricity bill, though the gas contract is
    younger."""
    s = await Scene.of(world)
    utility = await s.contact("Stadtwerke")
    contract_type = await s.document_type("Vertrag", target=True)
    power = await s.document(
        contact=utility,
        kind=contract_type,
        dated=date(2026, 1, 1),
        facts=((K.CONTRACT_NUMBER, "STROM-1"),),
    )
    await s.document(
        contact=utility,
        kind=contract_type,
        dated=date(2026, 2, 1),
        facts=((K.CONTRACT_NUMBER, "GAS-1"),),
    )
    bill = await s.document(
        contact=utility, dated=date(2026, 3, 1), facts=((K.CONTRACT_NUMBER, "STROM-1"),)
    )
    assert pairs(await s.relate(bill)) == {(bill.id, power.id, RelationState.SET)}


async def test_a_document_of_another_type_and_the_same_period_is_a_companion(
    world: World,
) -> None:
    """The time sheet of the payslip's month; of two time sheets of the month, both are
    suggested."""
    s = await Scene.of(world)
    employer = await s.contact("Arbeitgeber")
    payslip = await s.document_type("Lohnabrechnung")
    sheet = await s.document_type("Zeitnachweis")
    period = FieldDefinition.create(name="Zeitraum", data_type=FieldType.PERIOD, now=NOW)
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    march = Period(date(2027, 3, 1), date(2027, 3, 31))
    times = await s.document(
        contact=employer, kind=sheet, dated=date(2027, 4, 2), fields=((period, march),)
    )
    slip = await s.document(
        contact=employer, kind=payslip, dated=date(2027, 3, 31), fields=((period, march),)
    )
    made = await s.relate(slip)
    assert pairs(made) == {(times.id, slip.id, RelationState.SET)}
    assert made[0].evidence == {"kind": "period", "field_id": str(period.id), "period": "2027-03"}
    again = await s.document(
        contact=employer, kind=sheet, dated=date(2027, 4, 3), fields=((period, march),)
    )
    found = {(item.other.id, item.state) for item in await _recognise(world, slip)}
    assert found == {
        (times.id, RelationState.SUGGESTED),
        (again.id, RelationState.SUGGESTED),
    }


async def _recognise(world: World, document: Document) -> list[relating_sources.Found]:
    async with world.uow() as uow:
        return await relating.recognise(uow, document)


async def test_a_correction_refers_to_the_original_of_the_same_period(world: World) -> None:
    s = await Scene.of(world)
    employer = await s.contact("Arbeitgeber")
    payslip = await s.document_type("Lohnabrechnung")
    period = FieldDefinition.create(name="Bezugszeitraum", data_type=FieldType.PERIOD, now=NOW)
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    september = Period(date(2026, 9, 1), date(2026, 9, 30))
    original = await s.document(
        contact=employer, kind=payslip, dated=date(2026, 9, 30), fields=((period, september),)
    )
    await s.document(
        contact=employer,
        kind=payslip,
        dated=date(2026, 10, 31),
        fields=((period, Period(date(2026, 10, 1), date(2026, 10, 31))),),
    )
    correction = await s.document(
        contact=employer, kind=payslip, dated=date(2026, 11, 15), fields=((period, september),)
    )
    made = await s.relate(correction)
    assert pairs(made) == {(correction.id, original.id, RelationState.SET)}
    assert made[0].evidence == {"kind": "period", "field_id": str(period.id), "period": "2026-09"}
    # Another person's payslip of the month (another personnel number) is none.
    mine = ((K.PERSONNEL_NUMBER, "4711"),)
    theirs = ((K.PERSONNEL_NUMBER, "4712"),)
    october = Period(date(2026, 10, 1), date(2026, 10, 31))
    await s.document(
        contact=employer,
        kind=payslip,
        dated=date(2026, 10, 30),
        fields=((period, october),),
        facts=mine,
    )
    partner = await s.document(
        contact=employer,
        kind=payslip,
        dated=date(2026, 10, 31),
        fields=((period, october),),
        facts=theirs,
    )
    assert await s.relate(partner) == []


async def test_a_third_party_s_numbers_keep_no_documents_apart(world: World) -> None:
    """The payees' customer numbers in the bookings of two statements of a month are not the
    statements' own: the later is still the correction."""
    s = await Scene.of(world)
    bank = await s.contact("Musterbank")
    statement = await s.document_type("Kontoauszug")
    period = FieldDefinition.create(name="Zeitraum", data_type=FieldType.PERIOD, now=NOW)
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    march = Period(date(2027, 3, 1), date(2027, 3, 31))
    original = await s.document(
        contact=bank,
        kind=statement,
        dated=date(2027, 3, 31),
        fields=((period, march),),
        third=((K.CUSTOMER_NUMBER, "100200300"),),
    )
    correction = await s.document(
        contact=bank,
        kind=statement,
        dated=date(2027, 4, 5),
        fields=((period, march),),
        third=((K.CUSTOMER_NUMBER, "555666777"),),
    )
    assert pairs(await s.relate(correction)) == {(correction.id, original.id, RelationState.SET)}


async def test_a_letter_answering_a_letter_of_a_day(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    letter = await s.document(contact=insurer, dated=date(2026, 5, 18))
    answer = await s.document(
        contact=insurer,
        dated=date(2026, 6, 10),
        facts=((K.LETTER_DATE, "2026-05-18"),),
    )
    assert pairs(await s.relate(answer)) == {(answer.id, letter.id, RelationState.SET)}


async def test_what_a_person_decided_stays(world: World) -> None:
    """A rejected suggestion is not made again; a suggestion becomes set when a source is sure."""
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    invoice = await s.document(
        contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "R1001"),)
    )
    reminder = await s.document(
        contact=shop, dated=date(2026, 6, 10), facts=((K.INVOICE_NUMBER, "R1001"),)
    )
    await s.relate(reminder)
    await RelationService(world.uow, world.clock).unrelate(
        Actor(s.owner.id), reminder.id, invoice.id
    )
    assert await s.relate(reminder) == []
    (kept,) = await s.relations(invoice)
    assert kept.state is RelationState.REJECTED


async def test_what_a_person_decided_stays_when_they_are_gone(world: World) -> None:
    """Removing a user leaves their decisions without a decider (`decided_by` NULL): a
    relation they set stays when no source finds it any more."""
    s = await Scene.of(world)
    shop, other = await s.contact("Versandhaus"), await s.contact("Stadtwerke")
    await s.document(contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "R1001"),))
    reminder = await s.document(
        contact=shop, dated=date(2026, 6, 10), facts=((K.INVOICE_NUMBER, "R1001"),)
    )
    (made,) = await s.relate(reminder)
    leaving = builders.user()
    accepted = replace(made, decided_by=leaving.id, decided_at=NOW)
    async with world.uow() as uow:
        await uow.users.add(leaving)
        await uow.document_relations.put(accepted)
        await uow.commit()
    async with world.uow() as uow:
        await uow.users.remove(leaving.id)
        await uow.commit()
    reminder.apply_changes(DocumentChanges(contact_id=other), {}, NOW)
    async with world.uow() as uow:
        await uow.documents.update(reminder)
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, reminder, NOW)
        await uow.commit()
    assert related.dropped == ()
    assert await s.relations(reminder) == [replace(accepted, decided_by=None)]


async def test_the_node_relates_a_reminder_on_arrival(world: World) -> None:
    """In processing, after the fields and before the rules; again by `lekto relate`."""
    r = await rule_world(world)
    owner = await world.user()
    facts = FactsSignal(world.uow, world.object_store)
    invoice = await r.arrive(owner, text="Rechnungsnummer: VB-889911", facts=facts)
    reminder = await r.arrive(owner, text="Ihre Rechnung Nr. VB-889911 ist offen.", facts=facts)
    async with world.uow() as uow:
        (relation,) = await uow.document_relations.of_document(invoice.id)
    # Neither has a contact: only a suggestion.
    assert (relation.newer, relation.older) == (reminder.id, invoice.id)
    assert relation.state is RelationState.SUGGESTED
    (entry,) = [item for item in await r.log(reminder) if item.node is Node.RELATE]
    assert entry.result.model_version == RELATE
    assert entry.result.output["relations"] == [
        {
            "document_id": str(invoice.id),
            "direction": "refers_to",
            "state": "suggested",
            "evidence": {"kind": "fact", "fact_kind": "invoice_number", "value": "VB-889911"},
        }
    ]
    # The node tells both documents.
    assert told(world) == {(reminder.id, invoice.id), (invoice.id, reminder.id)}
    pipeline = r.pipeline(facts=facts)
    assert await pipeline.request_relations() == 2
    assert await world.drain(pipeline) == 2


async def test_the_run_over_the_stock_tells_nobody(world: World) -> None:
    """`lekto relate` finds relations quietly; the job after a change tells."""
    r = await rule_world(world)
    owner = await world.user()
    facts = FactsSignal(world.uow, world.object_store)
    invoice = await r.arrive(owner, text="Rechnungsnummer: VB-889911", facts=facts)
    reminder = await r.arrive(owner, text="Ihre Rechnung Nr. VB-889911 ist offen.", facts=facts)
    pipeline = r.pipeline(facts=facts)

    async def forget() -> int:
        async with world.uow() as uow:
            await uow.document_relations.remove(reminder.id, invoice.id)
            await uow.commit()
        return len(world.events())

    before = await forget()
    assert await pipeline.request_relations() == 2
    await world.drain(pipeline)
    assert len(await stored_relations(world, reminder)) == 1
    assert told(world, since=before) == set()

    before = await forget()
    async with world.uow() as uow:
        await queue_relate(uow, reminder.id, NOW)
        await uow.commit()
    await world.drain(pipeline)
    assert told(world, since=before) == {(reminder.id, invoice.id), (invoice.id, reminder.id)}


def told(world: World, since: int = 0) -> set[tuple[DocumentId, DocumentId | None]]:
    """The documents told of a relation since the `since`-th event, each with the other."""
    return {
        (event.document_id, event.related)
        for event in world.events()[since:]
        if isinstance(event, DocumentUpdated) and event.fields == (RELATIONS,)
    }


async def stored_relations(world: World, document: Document) -> list[Relation]:
    async with world.uow() as uow:
        return list(await uow.document_relations.of_document(document.id))


async def test_the_rules_of_the_run_see_the_relation(world: World) -> None:
    """`relate` runs before the rules: a rule on a relation to an invoice tags the reminder."""
    r = await rule_world(world)
    owner = await world.user()
    shop = await r.contact("Versandhaus")
    invoice_type = await world.master_data.create_document_type(Actor(r.admin.id), "Rechnung")
    reminder_tag = await r.tag("Mahnung")
    refers = Condition(field=ConditionField.RELATION, op=Operator.IS, value=str(invoice_type.id))
    await r.personal_rule(
        owner, definition("Mahnungen", refers, AddTags(frozenset({reminder_tag.id})))
    )
    facts = FactsSignal(world.uow, world.object_store)
    await r.arrive(
        owner,
        text="Rechnungsnummer: VB-889911",
        facts=facts,
        classify=Classifies(contact=shop.id, document_type=invoice_type.id),
    )
    reminder = await r.arrive(
        owner,
        text="Ihre Rechnung Nr. VB-889911 ist offen.",
        facts=facts,
        classify=Classifies(contact=shop.id),
    )
    assert reminder_tag.id in reminder.tag_ids


async def test_a_relation_lekto_made_goes_when_no_source_finds_it_any_more(world: World) -> None:
    """Undecided relations of Lekto's follow the evidence: the reminder's contact corrected,
    the invoice of another contact is no relation of it any more."""
    s = await Scene.of(world)
    shop, other = await s.contact("Versandhaus"), await s.contact("Stadtwerke")
    await s.document(contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "R1001"),))
    reminder = await s.document(
        contact=shop, dated=date(2026, 6, 10), facts=((K.INVOICE_NUMBER, "R1001"),)
    )
    assert len(await s.relate(reminder)) == 1
    reminder.apply_changes(DocumentChanges(contact_id=other), {}, NOW)
    async with world.uow() as uow:
        await uow.documents.update(reminder)
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, reminder, NOW)
        await uow.commit()
    assert (related.made, len(related.dropped)) == ((), 1)
    assert await s.relations(reminder) == []


async def test_a_relation_with_a_document_in_the_trash_stays(world: World) -> None:
    """The sources see no document in the trash: relating another end again, also as the first
    of a matter now, leaves Lekto's relations with it as they are, for when it is restored."""
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    number = ((K.INVOICE_NUMBER, "VB889911"),)
    invoice = await s.document(contact=shop, dated=date(2026, 5, 12), facts=number)
    reminder = await s.document(contact=shop, dated=date(2026, 6, 10), facts=number)
    last = await s.document(contact=shop, dated=date(2026, 7, 10), facts=number)
    await s.relate(reminder)
    await s.relate(last)
    expected = {
        (reminder.id, invoice.id, RelationState.SET),
        (last.id, invoice.id, RelationState.SET),
    }
    assert pairs(await s.relations(invoice)) == expected

    await world.documents.delete(Actor(s.owner.id), invoice.id)
    await s.relate(reminder)  # the first of the matter now: it takes the last one over
    await s.relate(last)
    assert pairs(await s.relations(invoice)) == expected  # shown dimmed, "in the trash"
    await world.trash.restore(Actor(s.owner.id), invoice.id)

    assert pairs(await s.relations(invoice)) == expected


async def test_a_suggestion_without_a_contact_stays_when_the_other_end_looks_again(
    world: World,
) -> None:
    """The invoice of a contact does not find the reminder without one (`_with_fact`), which
    found the invoice: the suggestion stays when the invoice looks again."""
    s = await Scene.of(world)
    shop = await s.contact("Versandhaus")
    invoice = await s.document(
        contact=shop, dated=date(2026, 5, 12), facts=((K.INVOICE_NUMBER, "R1001"),)
    )
    reminder = await s.document(dated=date(2026, 6, 10), facts=((K.INVOICE_NUMBER, "R1001"),))
    suggested = {(reminder.id, invoice.id, RelationState.SUGGESTED)}
    assert pairs(await s.relate(reminder)) == suggested
    async with world.uow() as uow:
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, invoice, NOW)
        await uow.commit()
    assert (related.made, related.dropped) == ((), ())
    assert pairs(await s.relations(invoice)) == suggested


async def test_two_relation_targets_are_not_related_by_a_customer_number(world: World) -> None:
    s = await Scene.of(world)
    insurer = await s.contact("Nord Versicherung")
    policy = await s.document_type("Police", target=True)
    customer = (K.CUSTOMER_NUMBER, "KD7")
    await s.document(
        contact=insurer,
        kind=policy,
        dated=date(2025, 1, 1),
        facts=(customer, (K.CONTRACT_NUMBER, "KFZ1")),
    )
    house = await s.document(
        contact=insurer,
        kind=policy,
        dated=date(2025, 6, 1),
        facts=(customer, (K.CONTRACT_NUMBER, "HAUS1")),
    )
    assert await s.relate(house) == []


async def test_a_number_of_the_contact_is_found_beyond_the_limit(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documents of other contacts do not push the contract out of the limit."""
    monkeypatch.setattr(relation_base, "LIMIT", 2)
    s = await Scene.of(world)
    insurer, other = await s.contact("Nord Versicherung"), await s.contact("Andere")
    contract_type = await s.document_type("Vertrag", target=True)
    number = ((K.CUSTOMER_NUMBER, "K1"),)
    contract = await s.document(
        contact=insurer, kind=contract_type, dated=date(2025, 1, 1), facts=number
    )
    for month in (1, 2, 3):
        await s.document(contact=other, dated=date(2026, month, 1), facts=number)
    bill = await s.document(contact=insurer, dated=date(2026, 4, 1), facts=number)
    assert pairs(await s.relate(bill)) == {(bill.id, contract.id, RelationState.SET)}


async def test_two_people_s_payslips_by_their_tax_ids(world: World) -> None:
    s = await Scene.of(world)
    employer = await s.contact("Arbeitgeber")
    payslip = await s.document_type("Lohnabrechnung")
    period = FieldDefinition.create(name="Bezugszeitraum", data_type=FieldType.PERIOD, now=NOW)
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    may = Period(date(2026, 5, 1), date(2026, 5, 31))
    await s.document(
        contact=employer,
        kind=payslip,
        dated=date(2026, 5, 29),
        fields=((period, may),),
        facts=((K.TAX_ID, "86095742001"),),
    )
    partner = await s.document(
        contact=employer,
        kind=payslip,
        dated=date(2026, 5, 31),
        fields=((period, may),),
        facts=((K.TAX_ID, "47036892816"),),
    )
    assert await s.relate(partner) == []


async def test_a_rule_sees_only_relations_its_author_may_read(world: World) -> None:
    """A personal rule tells nothing of another user's document."""
    r = await rule_world(world)
    owner, other = await world.user(), await world.user()
    invoice_type = await world.master_data.create_document_type(Actor(r.admin.id), "Rechnung")
    tag = await r.tag("Mahnung")
    refers = Condition(field=ConditionField.RELATION, op=Operator.IS, value=str(invoice_type.id))
    await r.personal_rule(owner, definition("Mahnungen", refers, AddTags(frozenset({tag.id}))))
    shop = await r.contact("Versandhaus")
    facts = FactsSignal(world.uow, world.object_store)
    await r.arrive(
        other,
        text="Rechnungsnummer: VB-889911",
        facts=facts,
        classify=Classifies(contact=shop.id, document_type=invoice_type.id),
    )
    reminder = await r.arrive(
        owner,
        text="Ihre Rechnung Nr. VB-889911 ist offen.",
        facts=facts,
        classify=Classifies(contact=shop.id),
    )
    async with world.uow() as uow:
        assert len(await uow.document_relations.of_document(reminder.id)) == 1
    assert tag.id not in reminder.tag_ids
    # Nor does the log of `relate` name the other user's invoice.
    log = await world.documents.processing_log(Actor(owner.id), reminder.id)
    (entry,) = [item for item in log if item.node is Node.RELATE]
    assert entry.result.output["relations"] == []


async def test_the_log_names_no_removed_relation_to_a_document_the_reader_does_not_read(
    world: World,
) -> None:
    """Made or removed, a relation to a document the reader may not read is none of theirs."""
    owner, other = await world.user(), await world.user()
    space = await world.personal_space(owner)
    reminder = builders.processed(owner, space)
    visible = builders.processed(owner, space)
    hidden = builders.processed(other, await world.personal_space(other))

    def removed(document: Document) -> dict[str, Any]:
        return {"document_id": str(document.id), "direction": "refers_to", "state": "suggested"}

    async with world.uow() as uow:
        for document in (reminder, visible, hidden):
            await uow.documents.add(document)
        await uow.processing_log.append(
            NodeRun(
                document_id=reminder.id,
                node=Node.RELATE,
                run=1,
                result=NodeResult(
                    outcome=Outcome.OK,
                    output={"relations": [], "dropped": [removed(visible), removed(hidden)]},
                ),
                pipeline_version="1",
                started_at=NOW,
                duration=timedelta(seconds=1),
            )
        )
        await uow.commit()
    log = await world.documents.processing_log(Actor(owner.id), reminder.id)
    (entry,) = [item for item in log if item.node is Node.RELATE]
    assert entry.result.output["dropped"] == [removed(visible)]


async def test_a_conflict_while_relating_aside_is_tried_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deadlock or a row changed meanwhile is no lost claim while the job is still this
    worker's: it is tried again."""
    r = await rule_world(world)
    owner = await world.user()
    facts = FactsSignal(world.uow, world.object_store)
    invoice = await r.arrive(owner, text="Rechnungsnummer: VB-889911", facts=facts)
    reminder = await r.arrive(owner, text="Ihre Rechnung Nr. VB-889911 ist offen.", facts=facts)
    pipeline = r.pipeline(facts=facts)
    async with world.uow() as uow:
        await uow.document_relations.remove(reminder.id, invoice.id)
        await queue_relate(uow, reminder.id, NOW)
        await uow.commit()
    conflicts = [ConcurrencyError("could not serialize access")]

    async def relating(*args: Any) -> Any:
        if conflicts:
            raise conflicts.pop()
        return await relate(*args)

    monkeypatch.setattr(pipeline_module, "relate", relating)
    await world.drain(pipeline)
    assert not conflicts
    assert len(await stored_relations(world, reminder)) == 1
    relate_jobs = [job for job in world.database.jobs.values() if job.kind == RELATE_JOB]
    assert relate_jobs and all(job.status is JobStatus.DONE for job in relate_jobs)
