"""The document aggregate: receiving, its moments, metadata changes, field values and moves.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from lekto.core.domain.documents import (
    UNSET,
    Document,
    DocumentChanges,
    RuleReview,
    Sha256,
    changed_fields,
    checked_fields,
    confirms,
)
from lekto.core.domain.errors import InvalidTransitionError, NotFoundError, ValidationError
from lekto.core.domain.events import (
    DocumentConfirmed,
    DocumentDeleted,
    DocumentFiled,
    DocumentMoved,
    DocumentReceived,
    DocumentUpdated,
    NodeCompleted,
    ReviewRequired,
)
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    RuleId,
    SpaceId,
    TagId,
    new_id,
)
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.reasons import written
from tests import builders
from tests.builders import FAILED, NOW, UNCERTAIN

LATER = NOW + timedelta(minutes=5)


def test_sha256_is_lower_case_hex() -> None:
    assert Sha256.of(b"abc").hex.startswith("ba7816bf")
    assert str(Sha256.of(b"abc")) == Sha256.of(b"abc").hex
    for invalid in ("ABC", "g" * 64, "a" * 63, "A" * 64):
        with pytest.raises(ValidationError):
            Sha256(invalid)


def test_receive_records_received_and_step_completed() -> None:
    owner = builders.user()
    document = Document.receive(
        uploaded_by=owner.id,
        space_id=builders.personal_space(owner).id,
        sha256=builders.sha256(),
        original_filename="2026-10 Invoice.pdf",
        media_type="application/pdf",
        result=UNCERTAIN,
        now=NOW,
    )
    assert document.title == "2026-10 Invoice"
    events = document.pull_events()
    assert [type(event) for event in events] == [DocumentReceived, NodeCompleted]
    assert isinstance(events[1], NodeCompleted)
    assert events[1].node is Node.RECEIVE


def test_receive_cannot_fail() -> None:
    owner = builders.user()
    with pytest.raises(ValidationError):
        Document.receive(
            uploaded_by=owner.id,
            space_id=builders.personal_space(owner).id,
            sha256=builders.sha256(),
            original_filename="a.pdf",
            media_type="application/pdf",
            result=FAILED,
            now=NOW,
        )


def test_receive_takes_over_when_it_came_in_but_never_a_moment_ahead() -> None:
    owner = builders.user()

    def received(at: datetime) -> Document:
        return Document.receive(
            uploaded_by=owner.id,
            space_id=builders.personal_space(owner).id,
            sha256=builders.sha256(),
            original_filename="a.pdf",
            media_type="application/pdf",
            result=UNCERTAIN,
            now=NOW,
            received=at,
        )

    earlier = datetime(2023, 1, 2, 8, 30, tzinfo=UTC)
    document = received(earlier)
    assert (document.created_at, document.updated_at) == (earlier, NOW)
    events = document.pull_events()
    assert isinstance(events[0], DocumentReceived)
    assert events[0].occurred_at == NOW
    for wrong in (LATER, datetime(2023, 1, 2, 8, 30)):  # ahead; no time zone
        with pytest.raises(ValidationError):
            received(wrong)


def test_every_moment_of_a_document_is_utc() -> None:
    """When it was confirmed too, as the other four moments."""
    document = builders.received()
    berlin = timezone(timedelta(hours=2))
    for wrong in (datetime(2026, 9, 30, 18, 0), datetime(2026, 9, 30, 18, 0, tzinfo=berlin)):
        with pytest.raises(ValidationError, match="confirmed_at"):
            replace(document, confirmed_at=wrong)


def test_when_it_came_in_is_set_alone_and_confirms_nothing() -> None:
    document = builders.received()
    document.pull_events()
    berlin = timezone(timedelta(hours=2))
    at = datetime(2026, 9, 30, 18, 0, tzinfo=berlin).astimezone(UTC)
    changes = DocumentChanges(created_at=at)
    assert changes.only_receipt
    assert not DocumentChanges(created_at=at, title="Brief").only_receipt
    assert not DocumentChanges().only_receipt
    changed = document.apply_changes(changes, {}, LATER)
    assert changed == ("created_at",)
    assert not confirms(changed, (), (), ())
    assert (document.created_at, document.updated_at) == (at, LATER)
    [event] = document.pull_events()
    assert isinstance(event, DocumentUpdated)
    assert event.fields == ("created_at",)
    assert document.apply_changes(changes, {}, LATER) == ()
    with pytest.raises(ValidationError):
        document.apply_changes(DocumentChanges(created_at=LATER + timedelta(seconds=1)), {}, LATER)
    assert document.created_at == at


def test_metadata_change_records_changed_fields() -> None:
    document = builders.received()
    contact, tag = ContactId(new_id()), TagId(new_id())
    changed = document.apply_changes(
        DocumentChanges(
            title=" Electricity ",
            contact_id=contact,
            tag_ids=frozenset({tag}),
            document_date=date(2026, 9, 30),
        ),
        {},
        LATER,
    )
    assert changed == ("title", "contact_id", "tag_ids", "document_date")
    assert document.title == "Electricity"
    assert document.contact_id == contact
    assert document.tag_ids == {tag}
    assert document.document_date == date(2026, 9, 30)
    assert document.updated_at == LATER
    (event,) = document.pull_events()
    assert isinstance(event, DocumentUpdated)
    assert event.fields == changed


def test_unchanged_metadata_records_nothing() -> None:
    document = builders.received()
    assert document.apply_changes(DocumentChanges(title="scan", contact_id=None), {}, LATER) == ()
    assert document.pull_events() == []
    assert document.updated_at == NOW
    assert DocumentChanges().title is UNSET


def test_tags_set_by_hand_alone_confirm_nothing() -> None:
    """A status tag says nothing about contact and type; any other confirming change does."""
    paid, due, invoice = TagId(new_id()), TagId(new_id()), TagId(new_id())
    manual = {paid, due}
    assert not confirms(("tag_ids",), {invoice}, {invoice, paid}, manual)
    assert not confirms(("tag_ids",), {paid}, {due}, manual)
    assert not confirms(("tag_ids", "title"), {paid}, set(), manual)
    assert confirms(("tag_ids",), {paid}, {paid, invoice}, manual)
    assert confirms(("tag_ids",), {invoice}, {paid}, manual)
    assert confirms(("tag_ids", "contact_id"), set(), {paid}, manual)
    assert confirms(("document_date",), set(), set(), manual)
    assert not confirms(("title",), set(), set(), manual)


def test_field_values_are_validated_and_scoped() -> None:
    invoice, letter = DocumentTypeId(new_id()), DocumentTypeId(new_id())
    total = FieldDefinition.create(
        name="Total", data_type=FieldType.NUMBER, now=NOW, document_type_ids=[invoice]
    )
    note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
    definitions = {total.id: total, note.id: note}
    document = builders.received()

    with pytest.raises(ValidationError, match="does not apply"):
        document.apply_changes(DocumentChanges(fields={total.id: 10}), definitions, LATER)
    with pytest.raises(NotFoundError):
        document.apply_changes(
            DocumentChanges(
                fields={FieldDefinition.create(name="x", data_type=FieldType.TEXT, now=NOW).id: "x"}
            ),
            definitions,
            LATER,
        )

    document.apply_changes(
        DocumentChanges(document_type_id=invoice, fields={total.id: 10, note.id: "paid"}),
        definitions,
        LATER,
    )
    assert document.fields == {total.id: Decimal(10), note.id: "paid"}

    with pytest.raises(ValidationError, match="does not accept"):
        document.apply_changes(DocumentChanges(fields={note.id: ""}), definitions, LATER)
    assert document.fields[note.id] == "paid"

    changed = document.apply_changes(DocumentChanges(document_type_id=letter), definitions, LATER)
    assert changed == ("document_type_id", "fields")
    assert document.fields == {note.id: "paid"}

    document.apply_changes(DocumentChanges(fields={note.id: None}), definitions, LATER)
    assert document.fields == {}


def test_field_values_are_checked_without_a_document() -> None:
    invoice = DocumentTypeId(new_id())
    total = FieldDefinition.create(
        name="Total", data_type=FieldType.NUMBER, now=NOW, document_type_ids=[invoice]
    )
    note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
    definitions = {total.id: total, note.id: note}
    changes = DocumentChanges(fields={total.id: 10, note.id: None})
    assert checked_fields(changes, definitions, invoice) == {total.id: Decimal(10)}
    with pytest.raises(ValidationError, match="does not apply"):
        checked_fields(changes, definitions, None)
    with pytest.raises(NotFoundError):
        checked_fields(changes, {total.id: total}, invoice)  # removing needs a definition too


def test_failed_validation_changes_nothing() -> None:
    note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
    document = builders.received()
    with pytest.raises(ValidationError):
        document.apply_changes(
            DocumentChanges(title="New", fields={note.id: 5}), {note.id: note}, LATER
        )
    assert document.title == "scan"
    assert document.fields == {}
    assert document.pull_events() == []


def test_move_records_filed_and_moved() -> None:
    owner = builders.user()
    document = builders.document(owner, builders.space(owner))
    target = builders.space(owner)
    document.move_to(target.id, LATER, by_person=True, handed_over=True)
    document.move_to(target.id, LATER)
    filed, moved = document.pull_events()
    assert isinstance(filed, DocumentFiled) and isinstance(moved, DocumentMoved)
    assert filed.space_id == moved.space_id == target.id
    assert moved.by_person and moved.handed_over
    assert document.space_id == target.id


def test_a_person_s_move_decides_the_space_and_the_pipeline_s_does_not() -> None:
    owner = builders.user()
    document = builders.document(owner, builders.space(owner))
    assert document.space_confirmed_at is None
    shared, other = builders.space(owner), builders.space(owner)
    document.move_to(shared.id, LATER, by_person=True)
    assert document.space_confirmed_at == LATER
    document.move_to(shared.id, LATER + timedelta(minutes=1), by_person=True)  # kept: decided
    assert document.space_confirmed_at == LATER + timedelta(minutes=1)
    document.move_to(other.id, LATER + timedelta(minutes=2))  # a rule, the judge
    assert document.space_confirmed_at is None
    document.confirm_space(LATER)
    assert document.space_confirmed_at == LATER


def test_a_space_chosen_on_upload_is_decided() -> None:
    owner = builders.user()
    space = builders.space(owner)
    chosen = Document.receive(
        uploaded_by=owner.id,
        space_id=space.id,
        sha256=Sha256.of(b"x"),
        original_filename="x.pdf",
        media_type="application/pdf",
        result=builders.OK,
        now=NOW,
        space_chosen=True,
    )
    assert chosen.space_confirmed_at == NOW
    assert builders.received().space_confirmed_at is None


def test_delete_records_deleted() -> None:
    document = builders.received()
    document.delete(LATER)
    (event,) = document.pull_events()
    assert isinstance(event, DocumentDeleted)
    assert event.occurred_at == LATER


def test_a_change_names_what_it_set_and_removed_in_one_order() -> None:
    """What REST and MCP report of a change: the fields in their order, the space,
    then the custom fields."""
    owner = builders.user()
    before = builders.document(owner, builders.space(owner))
    amount, note = FieldId(new_id()), FieldId(new_id())
    before.fields = {note: "paid"}
    after = deepcopy(before)
    assert changed_fields(before, after) == []
    after.title = "Strom"
    after.tag_ids = {TagId(new_id())}
    after.space_id = SpaceId(new_id())
    after.fields = {amount: "84,20"}  # one set, one removed
    assert changed_fields(before, after) == [
        "title",
        "tags",
        "space",
        *sorted([f"field:{amount}", f"field:{note}"]),
    ]


def _review(text: str, rule: RuleId | None = None, since: datetime = NOW) -> RuleReview:
    return RuleReview(written(text).by_rule("Audit"), rule or RuleId(new_id()), 1, since)


def _waiting(document: Document) -> list[Lane]:
    return [event.lane for event in document.pull_events() if isinstance(event, ReviewRequired)]


def test_a_green_document_comes_to_wait_once_rules_ask_a_review() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner))
    rule = RuleId(new_id())
    document.ask_review([_review("check", rule)], NOW)
    assert (document.lane, document.under_review, _waiting(document)) == (
        Lane.GREEN,
        True,
        [Lane.GREEN],
    )
    # The rule asks again: its reason anew since its first asking; another rule adds its own.
    document.ask_review([_review("again", rule, LATER), _review("other", since=LATER)], LATER)
    assert [(item.reason.text, item.since) for item in document.reviews] == [
        ("rule 'Audit': again", NOW),
        ("rule 'Audit': other", LATER),
    ]
    assert _waiting(document) == []
    assert [RuleReview.from_json(item.to_json()) for item in document.reviews] == list(
        document.reviews
    )


def test_asking_a_review_that_changes_nothing_does_not_touch_the_document() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner))
    touched = document.updated_at

    document.ask_review([], LATER)
    assert (document.updated_at, document.under_review) == (touched, False)

    rule = RuleId(new_id())
    document.ask_review([_review("check", rule)], LATER)
    assert document.updated_at == LATER
    document.pull_events()

    # The same rule asks the same again: its reason keeps its first asking.
    document.ask_review(
        [_review("check", rule, since=LATER + (LATER - NOW))], LATER + (LATER - NOW)
    )
    assert document.updated_at == LATER
    assert document.pull_events() == []


def test_confirming_a_review_ends_it_for_everyone() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner))
    with pytest.raises(InvalidTransitionError):
        document.confirm_review(LATER)
    document.ask_review([_review("check")], NOW)
    document.pull_events()
    document.confirm_review(LATER)
    assert document.reviews == ()
    assert document.new_at is None
    assert document.confirmed_at == document.space_confirmed_at == LATER
    assert [type(event) for event in document.pull_events()] == [DocumentConfirmed]


def test_the_review_of_a_green_document_is_for_its_editors_only() -> None:
    owner = builders.user()
    space = builders.space(owner)
    green = builders.processed(owner, space)
    green.ask_review([_review("check")], NOW)
    green.reprocess_from(Node.APPLY_RULES, LATER)
    builders.run_pipeline(green, now=LATER)  # green again under the review
    green.confirm_review(LATER)
    yellow = builders.run_pipeline(builders.document(owner, space), {Node.JUDGE: UNCERTAIN})
    yellow.confirm(Node.APPLY_RULES, LATER)

    def waiting(document: Document) -> list[tuple[str, bool]]:
        return [
            (event.type, event.for_editors)
            for event in document.pull_events()
            if isinstance(event, ReviewRequired | DocumentConfirmed)
        ]

    assert waiting(green) == [
        ("document.review_required", True),
        ("document.review_required", True),
        ("document.confirmed", True),
    ]
    assert waiting(yellow) == [("document.review_required", False), ("document.confirmed", False)]
    assert not DocumentUpdated(document_id=green.id, occurred_at=NOW, fields=()).for_editors


def test_a_yellow_document_keeps_the_reasons_until_it_is_confirmed() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner), {Node.JUDGE: UNCERTAIN})
    document.ask_review([_review("check")], NOW)
    assert (len(document.reviews), document.under_review, _waiting(document)) == (1, False, [])
    document.confirm(Node.APPLY_RULES, LATER)
    assert document.reviews == ()


def test_a_run_that_ends_green_under_a_review_waits_again() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner))
    document.ask_review([_review("check")], NOW)
    document.pull_events()
    document.reprocess_from(Node.APPLY_RULES, LATER)
    builders.run_pipeline(document, now=LATER)
    assert (document.lane, _waiting(document)) == (Lane.GREEN, [Lane.GREEN])
