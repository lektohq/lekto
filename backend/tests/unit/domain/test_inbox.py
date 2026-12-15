"""The inbox in the domain: when processing makes a document new, and where a document stands
in whose inbox."""

from datetime import datetime, timedelta

import pytest

from lekto.core.domain.classification import CONTACT as CONTACT_CHECK
from lekto.core.domain.classification import (
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    REVIEW,
    SPACE,
    TAGS,
    TOPIC,
    CheckField,
    FieldCheck,
    checks_of,
    checks_to_json,
    field_key,
    open_checks,
    open_fields,
)
from lekto.core.domain.documents import Document, DocumentChanges, RuleReview, metadata_digest
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import ContactId, FieldId, RuleId, TagId, UserId, new_id
from lekto.core.domain.inbox import (
    DONE_PERIOD,
    QUESTIONS,
    Confirmation,
    Departure,
    Done,
    InboxGroup,
    InboxState,
    InboxTab,
    departure,
    groups,
    inbox_state,
    open_tab,
    question_of,
    questions,
    worst_lane,
)
from lekto.core.domain.pipeline import (
    Lane,
    Node,
    NodeResult,
    NodeState,
    NodeStatus,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.reasons import written
from tests import builders
from tests.builders import FAILED, NOW, UNCERTAIN

LATER = NOW + timedelta(hours=1)
LAST = NOW + timedelta(hours=2)
CONTACT = ContactId(new_id())


def finish(
    document: Document,
    now: datetime,
    results: dict[Node, NodeResult] | None = None,
    *,
    change: DocumentChanges | None = None,
) -> Document:
    """Process the document at `now`; the judge applies `change` (the metadata it decides)."""

    def judge(node: Node) -> None:
        if node is Node.JUDGE and change is not None:
            document.apply_changes(change, {}, now)

    return builders.run_pipeline(document, results, now=now, before=judge)


def green() -> Document:
    """A document its first run made green and new at `NOW`."""
    return finish(builders.received(), NOW, change=DocumentChanges(contact_id=CONTACT))


def test_the_first_run_ending_green_makes_a_document_new() -> None:
    document = green()
    assert document.lane is Lane.GREEN
    assert document.new_at == NOW


def test_a_first_run_ending_yellow_or_red_makes_nothing_new() -> None:
    for result in (UNCERTAIN, FAILED):
        document = finish(builders.received(), NOW, {Node.JUDGE: result})
        assert document.lane is not Lane.GREEN
        assert document.new_at is None


def test_reprocessing_a_green_document_makes_it_new_only_if_the_metadata_changed() -> None:
    document = green()
    document.reprocess_from(Node.JUDGE, LATER)
    finish(document, LATER, change=DocumentChanges(contact_id=CONTACT))
    assert document.new_at == NOW  # the same contact: unchanged
    for change in (
        DocumentChanges(tag_ids=frozenset({TagId(new_id())})),
        DocumentChanges(contact_id=None),
    ):
        document.reprocess_from(Node.JUDGE, LAST)
        finish(document, LAST, change=change)
        assert document.new_at == LAST


def test_a_document_that_was_not_green_is_new_whatever_changed() -> None:
    """A retry from red, a reprocessing of a yellow document: ending green
    by itself, it is new, also with its metadata unchanged."""
    red = finish(builders.received(), NOW, {Node.FILE: FAILED}, change=DocumentChanges())
    assert (red.lane, red.new_at) == (Lane.RED, None)
    red.retry(LATER)
    finish(red, LATER)
    assert (red.lane, red.new_at) == (Lane.GREEN, LATER)

    yellow = finish(builders.received(), NOW, {Node.JUDGE: UNCERTAIN})
    yellow.reprocess_from(Node.JUDGE, LATER)
    finish(yellow, LATER)
    assert (yellow.lane, yellow.new_at) == (Lane.GREEN, LATER)

    once_green = green()  # new since its first run, then yellow after a reprocessing
    once_green.reprocess_from(Node.JUDGE, LATER)
    finish(once_green, LATER, {Node.JUDGE: UNCERTAIN})
    once_green.reprocess_from(Node.JUDGE, LAST)
    finish(once_green, LAST, change=DocumentChanges(contact_id=CONTACT))  # unchanged
    assert (once_green.lane, once_green.new_at) == (Lane.GREEN, LAST)


def test_a_hidden_document_becomes_new_for_no_one() -> None:
    """Not by its first run, not by a reprocessing that changes it, not by a move into a
    space whose editors could not read it (`mark_new`)."""
    first = builders.received()
    first.hide(Hidden(at=NOW, by=first.uploaded_by))
    finish(first, NOW, change=DocumentChanges(contact_id=CONTACT))
    assert (first.lane, first.new_at) == (Lane.GREEN, None)

    document = green()
    document.hide(Hidden(at=LATER, by=document.uploaded_by))
    document.reprocess_from(Node.JUDGE, LATER)
    assert document.new_at is None  # hiding takes away what was new
    finish(document, LATER, change=DocumentChanges(contact_id=None))
    assert document.new_at is None

    document.mark_new(LAST)
    assert document.new_at is None
    document.unhide(LAST)
    document.mark_new(LAST)
    assert document.new_at == LAST


def test_a_confirmed_document_is_new_for_no_one() -> None:
    """Confirming out of yellow or red, by the owner or an admin, takes away what is new, and
    the run it starts makes nothing new, whatever the rules change in it."""
    document = green()
    document.reprocess_from(Node.JUDGE, LATER)
    finish(document, LATER, {Node.JUDGE: UNCERTAIN})
    assert (document.lane, document.new_at) == (Lane.YELLOW, NOW)
    document.confirm(Node.APPLY_RULES, LAST)
    assert document.new_at is None
    assert document.processing.decided
    document.apply_changes(DocumentChanges(contact_id=None), {}, LAST)  # as the rules may
    finish(document, LAST)
    assert (document.lane, document.new_at) == (Lane.GREEN, None)


def test_metadata_a_person_sets_during_a_run_is_a_decision_in_it() -> None:
    """Metadata taken over from the source system, or set by a person while processing runs:
    the run ends green without making the document new."""
    document = builders.received()
    document.mark_confirmed(NOW)
    assert document.processing.decided
    finish(document, NOW, change=DocumentChanges(contact_id=CONTACT))
    assert (document.lane, document.new_at) == (Lane.GREEN, None)
    document.reprocess_from(Node.JUDGE, LATER)
    assert not document.processing.decided  # a new run
    finish(document, LATER, change=DocumentChanges(contact_id=None))
    assert document.new_at == LATER


def test_outside_a_run_confirming_metadata_decides_nothing_for_the_next() -> None:
    document = green()
    document.mark_confirmed(LATER)
    assert document.processing.status is ProcessingStatus.COMPLETED
    assert not document.processing.decided


def test_the_digest_covers_what_a_person_confirms() -> None:
    document = green()
    digest = metadata_digest(document)
    assert digest == metadata_digest(green())  # the same values
    document.apply_changes(DocumentChanges(title="Another title"), {}, NOW)
    assert metadata_digest(document) == digest  # the title is not confirmed by itself
    for change in (
        DocumentChanges(contact_id=None),
        DocumentChanges(tag_ids=frozenset({TagId(new_id())})),
        DocumentChanges(document_date=NOW.date()),
    ):
        changed = green()
        changed.apply_changes(change, {}, NOW)
        assert metadata_digest(changed) != digest


# --- where a document stands ---------------------------------------------------------------------

VIEWER = UserId(new_id())
ADMIN = UserId(new_id())
SINCE = LAST - DONE_PERIOD


def state(
    document: Document, seen_at: datetime | None = None, confirmation: Confirmation | None = None
) -> InboxState | None:
    return inbox_state(
        document, viewer=VIEWER, seen_at=seen_at, confirmation=confirmation, since=SINCE
    )


def test_processing_yellow_and_red_stand_open_whatever_was_seen() -> None:
    cases = {
        InboxTab.PROCESSING: builders.received(),
        InboxTab.REVIEW: finish(builders.received(), NOW, {Node.JUDGE: UNCERTAIN}),
        InboxTab.INTERVENE: finish(builders.received(), NOW, {Node.OCR: FAILED}),
    }
    for tab, document in cases.items():
        for seen_at in (None, LATER):
            assert open_tab(document, seen_at) is tab
            assert state(document, seen_at, Confirmation(ADMIN, LATER)) == InboxState(tab)


def test_a_new_document_stands_until_the_viewer_sees_it() -> None:
    document = green()
    assert state(document) == InboxState(InboxTab.NEW)
    assert state(document, NOW - timedelta(minutes=1)) == InboxState(InboxTab.NEW)
    assert state(document, LATER) == InboxState(InboxTab.DONE, Done(Departure.SEEN, LATER, VIEWER))
    document.new_at = LAST  # new again since
    assert state(document, LATER) == InboxState(InboxTab.NEW)


def test_done_lasts_the_period() -> None:
    document = green()
    seen_long_ago = SINCE - timedelta(seconds=1)
    document.new_at = seen_long_ago - timedelta(days=1)
    assert state(document, seen_long_ago) is None  # seen, but long ago
    assert state(document, SINCE) == InboxState(InboxTab.DONE, Done(Departure.SEEN, SINCE, VIEWER))


def test_a_confirmed_document_is_done_for_everyone_with_who_confirmed_it() -> None:
    document = green()
    document.new_at = None  # confirming takes it away
    confirmed = Confirmation(ADMIN, LATER)
    assert state(document, None, confirmed) == InboxState(
        InboxTab.DONE, Done(Departure.CONFIRMED, LATER, ADMIN)
    )
    assert state(document, LAST, confirmed) == InboxState(
        InboxTab.DONE, Done(Departure.CONFIRMED, LATER, ADMIN)
    )  # seen counts while it is new only
    assert state(document, None, Confirmation(ADMIN, SINCE - timedelta(seconds=1))) is None
    assert state(document) is None  # never in the inbox


def test_a_document_confirmed_before_it_became_new_counts_as_new() -> None:
    document = green()
    earlier = Confirmation(ADMIN, NOW - timedelta(minutes=5))
    assert state(document, None, earlier) == InboxState(InboxTab.NEW)
    assert state(document, LATER, earlier) == InboxState(
        InboxTab.DONE, Done(Departure.SEEN, LATER, VIEWER)
    )


@pytest.mark.parametrize(
    ("counts", "lane"),
    [
        ({InboxTab.INTERVENE: 1, InboxTab.REVIEW: 2, InboxTab.NEW: 3}, Lane.RED),
        ({InboxTab.REVIEW: 2, InboxTab.NEW: 3, InboxTab.PROCESSING: 1}, Lane.YELLOW),
        ({InboxTab.NEW: 3, InboxTab.PROCESSING: 1, InboxTab.DONE: 4}, Lane.GREEN),
        ({InboxTab.PROCESSING: 1, InboxTab.DONE: 4}, None),
        ({tab: 0 for tab in InboxTab}, None),
        ({}, None),
    ],
)
def test_the_worst_lane_among_the_open_cases(counts: dict[InboxTab, int], lane: Lane) -> None:
    assert worst_lane(counts) is lane


# --- groups -----------------------------------------------------------------------------------


def asking(*fields: str, outcome: Outcome = Outcome.UNCERTAIN) -> NodeResult:
    """A result whose checks leave `fields` open, the date OK."""
    checks = [
        FieldCheck(field=field, outcome=Outcome.UNCERTAIN, confidence=0.3, reasons=(UNSURE,))
        for field in fields
    ]
    checks.append(FieldCheck(field=DOCUMENT_DATE, outcome=Outcome.OK, confidence=1.0))
    reasons = (UNSURE,) if outcome is not Outcome.OK else ()
    return NodeResult(outcome=outcome, reasons=reasons, output={"fields": checks_to_json(checks)})


UNSURE = written("unsure")


def test_an_uncertain_result_leaves_its_checks_that_are_not_ok_open() -> None:
    field = field_key(FieldId(new_id()))
    assert open_fields(asking(field, TOPIC, field)) == (field, TOPIC)
    assert open_fields(asking(TOPIC, outcome=Outcome.OK)) == ()
    assert open_fields(NodeResult(outcome=Outcome.UNCERTAIN, reasons=(UNSURE,))) == ()
    broken = NodeResult(outcome=Outcome.UNCERTAIN, reasons=(UNSURE,), output={"fields": [1]})
    assert (checks_of(broken), open_checks(broken), open_fields(broken)) == ([], [], ())
    # The open checks are the checks themselves, each as often as the result names it.
    assert [check.field for check in open_checks(asking(field, TOPIC, field))] == [
        field,
        TOPIC,
        field,
    ]


def test_only_an_uncertain_node_leaves_fields_open() -> None:
    with pytest.raises(ValidationError, match="only an uncertain node"):
        NodeState(
            status=NodeStatus.DONE,
            outcome=Outcome.OK,
            started_at=NOW,
            finished_at=NOW,
            open_fields=(TOPIC,),
        )


def test_a_check_asks_its_question() -> None:
    assert question_of(CONTACT_CHECK) is InboxGroup.CONTACT
    assert question_of(field_key(FieldId(new_id()))) is InboxGroup.FIELDS
    assert question_of(REVIEW) is InboxGroup.REVIEW
    assert question_of(TAGS) is InboxGroup.OTHER
    assert question_of("field:not-an-id") is InboxGroup.OTHER


def test_the_groups_stand_in_the_order_of_the_details() -> None:
    """Red, then the questions as the details list them (date, contact, topic, type, fields,
    space), then title, a rule's review and the rest, then processing and new."""
    assert [group.value for group in InboxGroup] == [
        "intervene",
        "document_date",
        "contact",
        "topic",
        "document_type",
        "fields",
        "space",
        "title",
        "review",
        "other",
        "processing",
        "new",
    ]
    assert [group.rank for group in InboxGroup] == list(range(len(InboxGroup)))
    # The questions are the groups of a yellow document: all but those of the other open tabs.
    assert tuple(InboxGroup)[1:-2] == QUESTIONS
    assert {question_of(check) for check in CheckField} | {InboxGroup.FIELDS} == set(QUESTIONS)


def test_a_yellow_document_asks_each_open_question_once() -> None:
    owner = builders.user()
    space = builders.space(owner)
    field = field_key(FieldId(new_id()))
    document = builders.processed(
        owner,
        space,
        {
            Node.OCR: UNCERTAIN,  # no field: other
            Node.JUDGE: asking(DOCUMENT_TYPE, CONTACT_CHECK),
            Node.FIELDS: asking(field, field),
        },
    )
    assert document.lane is Lane.YELLOW
    assert document.processing.nodes[Node.JUDGE].open_fields == (DOCUMENT_TYPE, CONTACT_CHECK)
    assert questions(document) == (
        InboxGroup.CONTACT,
        InboxGroup.DOCUMENT_TYPE,
        InboxGroup.FIELDS,
        InboxGroup.OTHER,
    )
    assert groups(document, InboxTab.REVIEW) == questions(document)
    assert groups(document, InboxTab.DONE) == ()


def test_only_a_yellow_document_has_questions() -> None:
    owner = builders.user()
    space = builders.space(owner)
    assert questions(builders.processed(owner, space)) == ()
    red = builders.processed(owner, space, {Node.OCR: FAILED})
    assert questions(red) == ()
    assert groups(red, InboxTab.INTERVENE) == (InboxGroup.INTERVENE,)
    assert groups(builders.document(owner, space), InboxTab.PROCESSING) == (InboxGroup.PROCESSING,)
    assert groups(builders.processed(owner, space), InboxTab.NEW) == (InboxGroup.NEW,)


def test_a_settled_question_goes() -> None:
    """A later node answered what the judge left open (the rules filed the document): the
    judge counts as OK and leaves nothing open."""
    owner = builders.user()
    space = builders.space(owner)
    document = builders.processed(owner, space, {Node.JUDGE: asking(SPACE)})
    document.settle(Node.JUDGE, LATER)
    assert document.processing.nodes[Node.JUDGE].open_fields == ()


def asked(text: str) -> RuleReview:
    return RuleReview(written(text).by_rule("Audit"), RuleId(new_id()), 1, NOW)


def test_a_review_of_rules_holds_a_green_document_under_review() -> None:
    """Seen or not, it stands under review in the group review, never new or done, until a
    person confirms it: then it is done for everyone."""
    owner = builders.user()
    document = green()
    document.ask_review([asked("check")], LATER)
    assert document.under_review
    assert questions(document) == (InboxGroup.REVIEW,)
    for seen in (None, LAST):
        assert open_tab(document, seen) is InboxTab.REVIEW
        assert groups(document, InboxTab.REVIEW) == (InboxGroup.REVIEW,)
        state = inbox_state(document, viewer=owner.id, seen_at=seen, confirmation=None, since=NOW)
        assert state == InboxState(InboxTab.REVIEW)
    document.confirm_review(LAST)
    confirmation = Confirmation(owner.id, LAST)
    assert inbox_state(
        document, viewer=owner.id, seen_at=None, confirmation=confirmation, since=NOW
    ) == InboxState(InboxTab.DONE, Done(Departure.CONFIRMED, LAST, owner.id))


def test_a_seen_document_under_review_has_not_left_the_inbox() -> None:
    owner = builders.user()
    document = green()
    document.ask_review([asked("check")], LATER)

    for seen in (None, LAST):
        left = departure(document, viewer=owner.id, seen_at=seen, confirmation=None, since=SINCE)
        assert left is None
    confirmation = Confirmation(owner.id, LAST)
    assert (
        departure(document, viewer=owner.id, seen_at=LAST, confirmation=confirmation, since=SINCE)
        is None
    )
    document.confirm_review(LAST)
    done = departure(
        document, viewer=owner.id, seen_at=None, confirmation=confirmation, since=SINCE
    )
    assert done == Done(Departure.CONFIRMED, LAST, owner.id)


def test_a_yellow_document_under_a_review_of_rules_asks_it_too() -> None:
    owner = builders.user()
    document = builders.processed(owner, builders.space(owner), {Node.OCR: UNCERTAIN})
    document.ask_review([asked("check")], LATER)
    assert not document.under_review
    assert open_tab(document, None) is InboxTab.REVIEW
    assert questions(document) == (InboxGroup.REVIEW, InboxGroup.OTHER)
    red = builders.processed(owner, builders.space(owner), {Node.OCR: FAILED})
    red.ask_review([asked("check")], LATER)
    assert (open_tab(red, None), questions(red)) == (InboxTab.INTERVENE, ())
