"""What a rule's conditions demand of a document before its text is read (`prefilter`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

from datetime import UTC, datetime

from lekto.core.domain.ids import ContactId, DocumentTypeId, FieldId, new_id
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.preset_names import VALUE_KINDS
from lekto.core.domain.presets import TAG_KINDS
from lekto.core.domain.rules import TAG_FIELDS, Condition, ConditionField, Operator
from lekto.core.domain.tag_tree import TagTree
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.rules.prefilter import prefilter
from tests import builders
from tests.conditions import all_, any_, cond

NOW = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
BASE = DocumentFilter()
ACME, BANK = ContactId(new_id()), ContactId(new_id())
INVOICE = DocumentTypeId(new_id())

BILLS = builders.tag("Bills")
POWER = builders.tag("Power", parent=BILLS)
SAVINGS = builders.tag("Savings", scope=TagScope.TOPIC)
INSURERS = builders.tag("Insurers", scope=TagScope.CONTACT)
HEALTH = builders.tag("Health", scope=TagScope.CONTACT, parent=INSURERS)
RECEIPTS = builders.tag("Receipts", scope=TagScope.DOCUMENT_TYPE)
TREE = TagTree.of([BILLS, POWER, SAVINGS, INSURERS, HEALTH, RECEIPTS])


def contact(*ids: ContactId) -> Condition:
    if len(ids) == 1:
        return cond(ConditionField.CONTACT, Operator.IS, str(ids[0]))
    return cond(ConditionField.CONTACT, Operator.IN, [str(id) for id in ids])


TEXT = cond(ConditionField.TEXT, Operator.CONTAINS, "Securities")


def test_contact_type_topic_tags_and_a_field_narrow_the_documents() -> None:
    field = FieldId(new_id())
    wanted = prefilter(
        all_(
            contact(ACME),
            cond(ConditionField.DOCUMENT_TYPE, Operator.IS, str(INVOICE)),
            cond(ConditionField.TAGS, Operator.CONTAINS, str(BILLS.id)),
            cond(ConditionField.TOPIC, Operator.IS, str(SAVINGS.id)),
            cond(ConditionField.CONTACT_GROUP, Operator.CONTAINS, str(INSURERS.id)),
            cond(ConditionField.DOCUMENT_TYPE_GROUP, Operator.IN, [str(RECEIPTS.id)]),
            cond(ConditionField.FIELD, Operator.PRESENT, field_id=field),
            TEXT,
        ),
        TREE,
        BASE,
    )
    assert wanted == DocumentFilter(
        contacts=frozenset({ACME}),
        document_types=frozenset({INVOICE}),
        tags=(frozenset({BILLS.id, POWER.id}),),  # a tag matches the ones below it
        topics=frozenset({SAVINGS.id}),
        contact_groups=(frozenset({INSURERS.id, HEALTH.id}),),  # and a group the ones below it
        document_type_groups=(frozenset({RECEIPTS.id}),),
        field=field,
    )


def test_only_what_must_hold_narrows() -> None:
    for group in (
        all_(contact(ACME), negate=True),
        any_(contact(ACME), TEXT),
        any_(contact(ACME), cond(ConditionField.DOCUMENT_TYPE, Operator.IS, str(INVOICE))),
        all_(cond(ConditionField.CONTACT, Operator.MISSING)),
        all_(cond(ConditionField.TAGS, Operator.PRESENT)),
        all_(TEXT, all_(contact(ACME), negate=True)),
        all_(cond(ConditionField.FIELD, Operator.MISSING, field_id=FieldId(new_id()))),
    ):
        assert prefilter(group, TREE, BASE) == BASE, group


def test_nested_all_groups_and_one_field_in_an_any_group_narrow() -> None:
    assert prefilter(all_(TEXT, all_(contact(ACME))), TREE, BASE) == DocumentFilter(
        contacts=frozenset({ACME})
    )
    assert prefilter(all_(any_(contact(ACME), contact(BANK))), TREE, BASE) == DocumentFilter(
        contacts=frozenset({ACME, BANK})
    )


def test_it_keeps_what_the_base_asks_and_finds_when_nothing_can_hold() -> None:
    base = DocumentFilter(contacts=frozenset({ACME, BANK}))
    assert prefilter(all_(contact(ACME)), TREE, base) == DocumentFilter(contacts=frozenset({ACME}))
    assert prefilter(all_(contact(ACME), contact(BANK)), TREE, BASE) is None


def conditions_on_tags() -> dict[ConditionField, TagScope]:
    """The conditions whose values name tags, read from what a preset names by them (not from
    `TAG_FIELDS`), each with the scope of its tags."""
    scopes = {kind: scope for scope, kind in TAG_KINDS.items()}
    fields = {field.value: field for field in ConditionField}
    return {
        fields[name]: scopes[kind]
        for name, kind in VALUE_KINDS.items()
        if name in fields and kind in scopes
    }


def test_every_condition_on_tags_narrows() -> None:
    """A new condition on tags narrows too, or this fails: each condition whose values name
    tags, one for every scope of tags, stands in `TAG_FIELDS` and narrows."""
    found = conditions_on_tags()
    assert len(found) >= 4
    assert set(found.values()) == set(TagScope)
    assert found == TAG_FIELDS
    for field in found:
        op = Operator.IS if field is ConditionField.TOPIC else Operator.CONTAINS
        assert prefilter(all_(cond(field, op, str(BILLS.id))), TREE, BASE) != BASE, field
