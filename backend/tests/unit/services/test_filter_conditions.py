"""A filter's conditions: texts compared as the rules compare them, lenses as conditions, and
what a filter refuses; the list, the count and the search find the same."""

from dataclasses import dataclass, replace
from typing import Any

import pytest

from lekto.core.domain.condition_tree import MAX_CONDITIONS, Group
from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import NotFoundError, PermissionDeniedError, ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.filters import FILTER_FIELDS, FilterCondition, FilterOp, LensCondition
from lekto.core.domain.folder_intake import FolderOrigin
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    DocumentId,
    FolderRecordId,
    IntakeFolderId,
    MailboxId,
    MailRecordId,
    UserId,
    new_id,
)
from lekto.core.domain.lenses import Lens, LensChanges, LensFilter
from lekto.core.domain.mail_intake import MailOrigin, OriginRole
from lekto.core.domain.mail_message import Address
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import FOLDER_FIELDS, MAIL_FIELDS, Condition, ConditionField, Operator
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import Check, DocumentFilter, InboxCriterion
from lekto.core.services._filters import lens_filter
from lekto.core.services.search import SearchService
from tests import builders
from tests.unit.services.search_support import Setup
from tests.unit.services.support import World


@dataclass
class Scene:
    setup: Setup
    owner: User
    note: FieldDefinition
    mailed: Document  # from rechnung@Stadtwerke.example, "Ihre Rechnung", note "Z-3"
    filed: Document  # from the folder, post/Brief-2026.pdf, note "Z-3141"
    plain: Document

    @property
    def actor(self) -> Actor:
        return Actor(self.owner.id)

    async def listed(self, *items: Any, mode: Any = "all") -> set[DocumentId]:
        """What the list finds by the conditions; the count and the search find the same."""
        filter = DocumentFilter(conditions=tree(*items, mode=mode))
        world = self.setup.world
        views = await world.documents.query(self.actor, filter)
        found = {view.document.id for view in views}
        assert await world.documents.count(self.actor, filter) == len(found)
        search = SearchService(
            world.uow, world.clock, self.setup.index, builders.SEARCH, zone=world.zone
        )
        page = await search.search(self.actor, "Schreiben", filter)
        assert {item.document.id for item in page.items} == found
        return found

    async def lens(self, name: str, *items: Any, query: str | None = None) -> Lens:
        conditions = tree(*items) if items else None
        changes = LensChanges(filter=LensFilter(conditions=conditions), query=query)
        return await self.setup.world.lenses.create(self.actor, name, changes)


def tree(*items: Any, mode: Any = "all", negate: bool = False) -> Group[FilterCondition]:
    return Group(mode=mode, items=items, negate=negate)


def text(field: ConditionField, op: Operator, value: str) -> Condition:
    return Condition(field=field, op=op, value=value)


def within(lens: Lens, inside: bool = True) -> LensCondition:
    return LensCondition(lens_id=lens.id, inside=inside)


@pytest.fixture
async def scene(world: World) -> Scene:
    setup = Setup(world, embeddings=None)
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    note = await setup.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
    documents = []
    for words, value in (("Schreiben a", "Z-3"), ("Schreiben b", "Z-3141"), ("Schreiben c", None)):
        document = await setup.document(owner, words)
        fields = {} if value is None else {note.id: value}
        await world.documents.change_metadata(
            Actor(owner.id), document.id, DocumentChanges(fields=fields)
        )
        documents.append(document)
    mailed, filed, plain = documents
    async with world.uow() as uow:
        await uow.mail_origins.add(
            MailOrigin(
                document_id=mailed.id,
                record_id=MailRecordId(new_id()),
                mailbox_id=MailboxId(new_id()),
                mailbox="Post",
                rule=None,
                role=OriginRole.COVER,
                letter=0,
                message_id=None,
                sender=(Address("Stadtwerke Nord", "rechnung@Stadtwerke.example"),),
                to=(Address("", "erika@example.test"),),
                cc=(),
                subject="Ihre Rechnung",
                sent_at=None,
                arrived_at=builders.NOW,
            )
        )
        await uow.folder_origins.add(
            FolderOrigin(
                document_id=filed.id,
                record_id=FolderRecordId(new_id()),
                folder_id=IntakeFolderId(new_id()),
                folder="Scanner",
                rule=None,
                path="post/Brief-2026.pdf",
                read_at=builders.NOW,
            )
        )
        await uow.commit()
    await setup.settle()
    return Scene(setup, owner, note, mailed, filed, plain)


async def test_texts_compare_as_the_rules_compare_them(scene: Scene) -> None:
    mailed, filed = {scene.mailed.id}, {scene.filed.id}
    sender = ConditionField.MAIL_SENDER
    assert await scene.listed(text(sender, Operator.ENDS_WITH, "@stadtwerke.EXAMPLE")) == mailed
    assert await scene.listed(text(sender, Operator.IS, "stadtwerke nord")) == mailed
    assert await scene.listed(text(sender, Operator.IS, "Stadtwerke")) == set()
    subject = text(ConditionField.MAIL_SUBJECT, Operator.CONTAINS, "rechnung")
    assert await scene.listed(subject) == mailed
    name = ConditionField.FOLDER_FILENAME
    assert await scene.listed(text(name, Operator.STARTS_WITH, "brief")) == filed
    assert await scene.listed(text(ConditionField.FOLDER_SUBFOLDER, Operator.IS, "Post")) == filed
    # As whole words: `Z-3` is not in `Z-3141`.
    note = Condition(
        field=ConditionField.FIELD, op=Operator.CONTAINS, value="z-3", field_id=scene.note.id
    )
    assert await scene.listed(note) == mailed
    assert await scene.listed(subject, note, mode="any") == mailed
    everyone = {scene.mailed.id, scene.filed.id, scene.plain.id}
    assert await scene.listed(tree(subject, negate=True)) == everyone - mailed


async def test_a_lens_is_a_condition(scene: Scene) -> None:
    subject = text(ConditionField.MAIL_SUBJECT, Operator.CONTAINS, "rechnung")
    bills = await scene.lens("Bills", subject)
    others = {scene.filed.id, scene.plain.id}
    assert await scene.listed(within(bills)) == {scene.mailed.id}
    assert await scene.listed(within(bills, inside=False)) == others
    filed = text(ConditionField.FOLDER_FILENAME, Operator.STARTS_WITH, "brief")
    rest = await scene.lens("Rest", within(bills, inside=False), tree(filed, negate=True))
    assert await scene.listed(within(rest)) == {scene.plain.id}
    world = scene.setup.world
    found = await world.documents.query(scene.actor, world.lenses.documents_of(rest))
    assert {view.document.id for view in found} == {scene.plain.id}

    # A lens that is gone holds no document.
    await world.lenses.delete(scene.actor, bills.id)
    assert await scene.listed(within(bills)) == set()
    assert await scene.listed(within(bills, inside=False)) == others | {scene.mailed.id}


async def test_lenses_may_not_go_round_nor_deeper_than_three(scene: Scene) -> None:
    world = scene.setup.world
    first = await scene.lens("First")
    second = await scene.lens("Second", within(first))
    for lens in (first, second):
        changes = LensChanges(filter=LensFilter(conditions=tree(within(second))))
        with pytest.raises(ValidationError) as refused:
            await world.lenses.update(scene.actor, lens.id, changes)
        assert refused.value.reason is not None
        assert refused.value.reason.code is ReasonCode.LENS_CONDITION_CYCLE
    third = await scene.lens("Third", within(second))
    everyone = {scene.mailed.id, scene.filed.id, scene.plain.id}
    # Three lenses below the filter: as deep as they go.
    assert await scene.listed(within(third)) == everyone
    # A lens saves as deep as it lists: three lenses below its conditions.
    fourth = await scene.lens("Fourth", within(third))
    found = await world.documents.query(scene.actor, world.lenses.documents_of(fourth))
    assert {view.document.id for view in found} == everyone
    with pytest.raises(ValidationError) as deep:
        await scene.lens("Fifth", within(fourth))
    assert deep.value.reason.code is ReasonCode.LENS_CONDITION_DEPTH


async def test_a_lens_saved_breaks_no_lens_that_contains_it(scene: Scene) -> None:
    world = scene.setup.world
    everyone = {scene.mailed.id, scene.filed.id, scene.plain.id}

    async def change(lens: Lens, *items: Any) -> None:
        changes = LensChanges(filter=LensFilter(conditions=tree(*items)))
        await world.lenses.update(scene.actor, lens.id, changes)

    async def lists(lens: Lens) -> set[DocumentId]:
        found = await world.documents.query(scene.actor, world.lenses.documents_of(lens))
        return {view.document.id for view in found}

    a, b, c, d = [await scene.lens(name) for name in "ABCD"]
    top = await scene.lens("Top", within(a))
    await change(a, within(b))
    await change(b, within(c))
    # Top, A, B, C and D below: four lenses below the conditions of Top.
    with pytest.raises(ValidationError) as deep:
        await change(c, within(d))
    assert deep.value.reason.code is ReasonCode.LENS_CONDITION_BREAKS
    assert deep.value.reason.params["name"] == "Top"
    assert deep.value.reason.params["problem"] == {
        "code": "lens_condition_depth",
        "params": {"max": 3},
    }
    assert await lists(top) == everyone

    channel = Condition(field=ConditionField.CHANNEL, op=Operator.IS, value="web")
    below = await scene.lens("Below")
    wide = await scene.lens("Wide", within(below), *([channel] * 40))
    with pytest.raises(ValidationError) as many:
        await change(below, *([channel] * 40))
    assert many.value.reason.code is ReasonCode.LENS_CONDITION_BREAKS
    assert many.value.reason.params["name"] == "Wide"
    assert many.value.reason.params["problem"] == {
        "code": "conditions_limit",
        "params": {"max": MAX_CONDITIONS},
    }
    await change(below, *([channel] * 9))  # 1 + 40 + 9: as many as a filter takes
    await lists(wide)

    # A lens that did not work before stops no change below it: its own save says why.
    async with world.uow() as uow:
        stored = await uow.lenses.get(wide.id)
        stored.change(
            LensChanges(filter=LensFilter(conditions=tree(within(below), *([channel] * 49)))),
            now=builders.NOW,
        )
        await uow.lenses.update(stored)
        await uow.commit()
    await change(below, channel)


async def test_what_a_filter_of_conditions_refuses(scene: Scene, world: World) -> None:
    stranger = await world.user()
    theirs = await world.lenses.create(Actor(stranger.id), "Theirs", LensChanges())
    with pytest.raises(NotFoundError):
        await world.documents.check_conditions(scene.actor, tree(within(theirs)))
    with pytest.raises(NotFoundError):
        await scene.lens("Mine", within(theirs))
    # Someone else's lens holds no document of the caller's filter.
    assert await scene.listed(within(theirs)) == set()

    searching = await scene.lens("Searching", query="Strom")
    with pytest.raises(ValidationError) as words:
        await world.documents.check_conditions(scene.actor, tree(within(searching)))
    assert words.value.reason is not None
    assert words.value.reason.code is ReasonCode.LENS_CONDITION_WORDS
    plain = await scene.lens("Plain")
    await scene.lens("Holding", within(plain))
    with pytest.raises(ValidationError):
        await world.lenses.update(scene.actor, plain.id, LensChanges(query="Strom"))

    tax_id = Condition(
        field=ConditionField.FACT, op=Operator.PRESENT, fact_kind=IdentifierKind.TAX_ID
    )
    with pytest.raises(PermissionDeniedError):
        await world.documents.check_conditions(scene.actor, tree(tax_id))
    with pytest.raises(PermissionDeniedError):
        await scene.listed(tax_id)

    amount = Condition(field=ConditionField.FIELD, op=Operator.GT, value=3, field_id=scene.note.id)
    with pytest.raises(ValidationError):  # a text field compares no numbers
        await world.documents.check_conditions(scene.actor, tree(amount))

    many = [text(ConditionField.MAIL_SUBJECT, Operator.CONTAINS, str(n)) for n in range(30)]
    wide = await scene.lens("Wide", *many)
    with pytest.raises(ValidationError):
        await world.documents.check_conditions(scene.actor, tree(within(wide), *many[:20]))
    assert MAX_CONDITIONS == 50


def test_a_filter_takes_no_pattern_and_no_text() -> None:
    for condition in (
        Condition(field=ConditionField.TEXT, op=Operator.CONTAINS, value="Strom"),
        Condition(field=ConditionField.CONTACT, op=Operator.PRESENT),
        Condition(field=ConditionField.FOLDER_FILENAME, op=Operator.MATCHES, value="*.pdf"),
    ):
        with pytest.raises(ValidationError):
            LensFilter(conditions=tree(condition))
    assert replace(LensFilter(), conditions=None).conditions is None


def test_a_filter_names_every_field_of_the_mail_and_the_folder() -> None:
    rows = {ConditionField.FIELD, ConditionField.FACT, ConditionField.RELATION}
    days = {ConditionField.RESUBMISSION, ConditionField.RETENTION}
    assert {ConditionField.CHANNEL, *rows, *days, *MAIL_FIELDS, *FOLDER_FIELDS} == FILTER_FIELDS
    operators = {op.value for op in Operator} - {Operator.MATCHES.value}
    assert {op.value for op in FilterOp} == operators | {"is_not"}


def test_a_lens_asks_its_owners_inbox() -> None:
    owner = UserId(new_id())
    lens = Lens.create(owner_id=owner, name="Open", position=0, now=builders.NOW)
    assert lens_filter(lens, builders.NOW.date()).inbox is None
    for open in (True, False):
        lens.filter = LensFilter(in_inbox=open)
        assert lens_filter(lens, builders.NOW.date()).inbox == InboxCriterion(
            owner, everyone=False, open=open
        )


def test_a_lens_asks_the_states_it_names_and_leaves_the_hidden_out_unless_told_otherwise() -> None:
    lens = Lens.create(owner_id=UserId(new_id()), name="States", position=0, now=builders.NOW)
    asked = lens_filter(lens, builders.NOW.date())
    assert (asked.hidden, asked.expired, asked.resubmitted) == (False, None, None)
    for state in (True, False, None):
        lens.filter = LensFilter(hidden=state, expired=state, resubmitted=state)
        asked = lens_filter(lens, builders.NOW.date())
        assert (asked.hidden, asked.expired, asked.resubmitted) == (state, state, state)
    lens.filter = LensFilter(hidden=True, expired=False, resubmitted=None)
    asked = lens_filter(lens, builders.NOW.date())
    assert (asked.hidden, asked.expired, asked.resubmitted) == (True, False, None)


def test_a_condition_on_relations_and_no_other_has_a_zone() -> None:
    relation = Condition(field=ConditionField.RELATION, op=Operator.PRESENT)
    channel = Condition(field=ConditionField.CHANNEL, op=Operator.IS, value="mail")
    for condition, zone in ((relation, None), (channel, UTC_ZONE)):
        with pytest.raises(ValueError, match="zone"):
            Check(condition=condition, zone=zone)
