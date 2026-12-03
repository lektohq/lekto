"""A completed document whose contact, type, date or fields change looks for its relations
again (a relate job), whether a person or rules changed them: change rules after a person's
change, the rules of a space it is moved into, a rule applied to existing documents
(`.knowledge/closed/relate-after-rules.md`)."""

from copy import deepcopy
from datetime import date

import pytest

from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.ids import ContactId, DocumentTypeId, FieldId, TagId, new_id
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.master_data import DocumentType
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import SetDocumentType, SetTitle, Trigger
from lekto.core.services.relating import RELATE_JOB, relates_between
from tests import builders
from tests.builders import NOW
from tests.unit.services.rules_support import (
    RuleWorld,
    add_tags,
    channel_api,
    definition,
    has_tag,
    rule_world,
)
from tests.unit.services.support import World


async def document_type(r: RuleWorld, name: str) -> DocumentTypeId:
    kind = DocumentType.create(name=name, now=NOW)
    async with r.world.uow() as uow:
        await uow.document_types.add(kind)
        await uow.commit()
    return kind.id


def waiting_relates(r: RuleWorld, document: Document) -> int:
    """The relate jobs of `document` that wait to run."""
    return sum(
        1
        for job in r.world.database.jobs.values()
        if job.kind == RELATE_JOB
        and job.payload == {"document_id": str(document.id)}
        and job.status is JobStatus.QUEUED
    )


async def test_a_rule_applied_to_existing_documents(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    invoice = await document_type(r, "Invoice")
    typed, titled = await r.arrive(owner, filename="A.pdf"), await r.arrive(owner, filename="B.pdf")
    sets_type = await r.personal_rule(
        owner, definition("Type", channel_api(), SetDocumentType(invoice))
    )
    sets_title = await r.personal_rule(owner, definition("Title", channel_api(), SetTitle("New")))

    await r.applications.start(Actor(owner.id), sets_type.id, version=1, documents=[typed.id])
    await r.applications.start(Actor(owner.id), sets_title.id, version=1, documents=[titled.id])
    await builders.drain(r.applications)

    assert (await r.stored(typed)).document_type_id == invoice
    assert waiting_relates(r, typed) == 1
    assert (await r.stored(titled)).title == "New"
    assert waiting_relates(r, titled) == 0  # a title is nothing a relation rests on


async def test_a_change_rule_after_a_person_s_change(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    invoice = await document_type(r, "Invoice")
    tag = await r.tag("bill")
    await r.personal_rule(
        owner,
        definition("Bill", has_tag(tag.id), SetDocumentType(invoice), triggers=(Trigger.CHANGE,)),
    )
    document = await r.arrive(owner)
    before = waiting_relates(r, document)

    # The person sets a tag alone; the rule sets the type.
    await r.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({tag.id}))
    )

    assert (await r.stored(document)).document_type_id == invoice
    assert waiting_relates(r, document) == before + 1


async def test_the_rules_of_a_space_a_document_is_moved_into(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    invoice = await document_type(r, "Invoice")
    office = await world.spaces.create(Actor(owner.id), "Office")
    await r.space_rule(
        owner,
        office.id,
        definition("Office", channel_api(), SetDocumentType(invoice), triggers=(Trigger.INGEST,)),
    )
    tag = await r.tag("plain")
    plain = await world.spaces.create(Actor(owner.id), "Plain")
    await r.space_rule(
        owner,
        plain.id,
        definition("Plain", channel_api(), add_tags(tag.id), triggers=(Trigger.INGEST,)),
    )
    typed, tagged = await r.arrive(owner, filename="A.pdf"), await r.arrive(owner, filename="B.pdf")

    await r.documents.move(Actor(owner.id), typed.id, office.id)
    await r.documents.move(Actor(owner.id), tagged.id, plain.id)

    assert (await r.stored(typed)).document_type_id == invoice
    assert waiting_relates(r, typed) == 1
    assert (await r.stored(tagged)).tag_ids == {tag.id}
    assert waiting_relates(r, tagged) == 0  # tags are nothing a relation rests on


@pytest.mark.parametrize(
    ("attribute", "value", "relates"),
    [
        ("contact_id", ContactId(new_id()), True),
        ("document_type_id", DocumentTypeId(new_id()), True),
        ("document_date", date(2026, 1, 15), True),
        ("fields", {FieldId(new_id()): "12345"}, True),
        ("title", "Muster Rechnung", False),
        ("tag_ids", {TagId(new_id())}, False),
    ],
)
def test_what_a_relation_rests_on(attribute: str, value: object, relates: bool) -> None:
    """Its contact, type, date and fields; not its title or tags."""
    before = builders.received()
    after = deepcopy(before)
    assert not relates_between(before, after)
    setattr(after, attribute, value)
    assert relates_between(before, after) is relates
