"""Retention periods and the date they give a document (`retention_periods`), and a document's
retention date, resubmission and state "hidden" (`Document`)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.date_trigger import Bound, DateBase, DateTrigger, base_name
from lekto.core.domain.dates import End, Shift, Unit
from lekto.core.domain.documents import RETENTION, Document, RuleReview
from lekto.core.domain.errors import InvalidTransitionError, ValidationError
from lekto.core.domain.events import (
    DateReached,
    DocumentHidden,
    DocumentUnhidden,
    DocumentUpdated,
)
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import FieldId, RuleId, new_id
from lekto.core.domain.master_data import DocumentType, Tag, TagScope
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Lane, ProcessingStatus
from lekto.core.domain.reasons import ReasonCode, written
from lekto.core.domain.resubmission import (
    RESUBMISSION,
    RESUBMISSION_NOTE,
    Resubmission,
    on_or_after,
)
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.retention_periods import (
    RetentionPeriod,
    held_by,
    period_from_json,
    period_to_json,
    retained,
    sources,
)
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.templates import EDITORS_ONLY, NAMES
from lekto.core.domain.trash import Trash, TrashReason
from tests import builders

UTC = ZoneInfo("UTC")
ADDED = datetime(2026, 3, 16, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 14)


def years(count: int, *, base: DateBase = DateBase.DOCUMENT_DATE) -> RetentionPeriod:
    """`count` years after the base date, to the end of the year."""
    return RetentionPeriod(DateTrigger(base=base, shift=Shift(count, Unit.YEARS), end_of=End.YEAR))


def kept(period: RetentionPeriod, document_date: date | None = date(2026, 3, 15)) -> date | None:
    return period.until(document_date, {}, ADDED, UTC)


# --- periods ----------------------------------------------------------------------------------


def test_a_period_counts_from_its_base_to_the_end_of_the_year() -> None:
    assert kept(years(10)) == date(2036, 12, 31)
    assert kept(years(2, base=DateBase.ADDED)) == date(2028, 12, 31)
    assert kept(RetentionPeriod.never()) == KEPT_FOR_GOOD


def test_a_document_without_the_base_date_gets_none_from_the_period() -> None:
    assert kept(years(10), None) is None
    field = FieldId(new_id())
    period = RetentionPeriod(DateTrigger(base=DateBase.FIELD, field_id=field, bound=Bound.END))
    assert period.until(None, {}, ADDED, UTC) is None
    span = Period(date(2026, 1, 1), date(2026, 6, 30))
    assert period.until(None, {field: span}, ADDED, UTC) == date(2026, 6, 30)


def test_a_period_beyond_the_calendar_keeps_for_good() -> None:
    far = RetentionPeriod(DateTrigger(base=DateBase.ADDED, shift=Shift(9000, Unit.YEARS)))
    assert kept(far) == KEPT_FOR_GOOD


def test_a_period_counts_from_a_date_of_the_document_only() -> None:
    for base in (DateBase.RESUBMISSION, DateBase.RETENTION, DateBase.RUN_DAY):
        with pytest.raises(ValidationError, match="retention period counts"):
            RetentionPeriod(DateTrigger(base=base))


def test_a_period_goes_to_json_and_back() -> None:
    for period in (years(10), RetentionPeriod.never()):
        assert period_from_json(period_to_json(period)) == period
    assert period_to_json(RetentionPeriod.never()) == {"never": True}
    with pytest.raises(ValidationError, match="'never' stands alone"):
        period_from_json({"never": True, "base": "added"})
    with pytest.raises(ValidationError, match=r"retention.base"):
        period_from_json({"base": "resubmission"})


# --- where a document's period comes from -----------------------------------------------------


def tag(name: str, scope: TagScope = TagScope.DOCUMENT, parent: Tag | None = None) -> Tag:
    return Tag.create(
        name=name, now=builders.NOW, scope=scope, parent_id=None if parent is None else parent.id
    )


def test_the_latest_period_of_type_groups_and_tags_holds() -> None:
    group = tag("Belege", TagScope.DOCUMENT_TYPE)
    group.set_retention(years(6))
    tax = tag("Steuer")
    tax.set_retention(years(8))
    invoice = DocumentType.create(name="Rechnung", now=builders.NOW)
    invoice.set_retention(years(10))
    invoice.set_groups([group.id])
    tree = TagTree.of([group, tax])
    found = sources(invoice, {tax.id}, tree)
    assert [source.origin for source in found] == [
        RetentionOrigin.DOCUMENT_TYPE,
        RetentionOrigin.DOCUMENT_TYPE_GROUP,
        RetentionOrigin.TAG,
    ]
    best = retained(found, date(2015, 12, 15), {}, ADDED, UTC)
    assert best == Retention(
        until=date(2025, 12, 31), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=invoice.id
    )
    assert best.expired(TODAY)
    assert best.expired(date(2025, 12, 31))  # on the day itself
    assert not best.expired(date(2025, 12, 30))


def test_of_equal_dates_the_first_source_holds() -> None:
    """Type, group and tag give the same day: the type's holds, then the group's."""
    group = tag("Belege", TagScope.DOCUMENT_TYPE)
    group.set_retention(years(10))
    tax = tag("Steuer")
    tax.set_retention(years(10))
    invoice = DocumentType.create(name="Rechnung", now=builders.NOW)
    invoice.set_groups([group.id])
    tree = TagTree.of([group, tax])
    day = date(2026, 3, 15)
    with_type = DocumentType.create(name="Vertrag", now=builders.NOW)
    with_type.set_retention(years(10))
    with_type.set_groups([group.id])
    assert retained(sources(with_type, {tax.id}, tree), day, {}, ADDED, UTC) == Retention(
        until=date(2036, 12, 31), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=with_type.id
    )
    assert retained(sources(invoice, {tax.id}, tree), day, {}, ADDED, UTC) == Retention(
        until=date(2036, 12, 31), origin=RetentionOrigin.DOCUMENT_TYPE_GROUP, source_id=group.id
    )


def test_never_beats_every_period_and_a_shorter_tag_shortens_nothing() -> None:
    dispute = tag("Rechtsstreit")
    dispute.set_retention(RetentionPeriod.never())
    short = tag("Kurz")
    short.set_retention(years(2))
    invoice = DocumentType.create(name="Rechnung", now=builders.NOW)
    invoice.set_retention(years(10))
    tree = TagTree.of([dispute, short])
    longest = retained(sources(invoice, {short.id}, tree), date(2026, 3, 15), {}, ADDED, UTC)
    assert longest is not None and longest.until == date(2036, 12, 31)
    never = retained(
        sources(invoice, {short.id, dispute.id}, tree), date(2026, 3, 15), {}, ADDED, UTC
    )
    assert never is not None and never.kept_for_good and never.source_id == dispute.id


def test_a_group_or_tag_without_a_period_takes_the_one_above_it() -> None:
    papers = tag("Unterlagen")
    papers.set_retention(years(3))
    car = tag("Auto", parent=papers)
    group = tag("Belege", TagScope.DOCUMENT_TYPE)
    group.set_retention(years(6))
    below = tag("Quittungen", TagScope.DOCUMENT_TYPE, parent=group)
    receipt = DocumentType.create(name="Quittung", now=builders.NOW)
    receipt.set_groups([below.id])
    tree = TagTree.of([papers, car, group, below])
    assert held_by(tree, car.id) == papers
    assert held_by(tree, papers.id) == papers
    # Of two above with a period, the nearest.
    archive = tag("Archiv")
    archive.set_retention(years(30))
    files = tag("Akten", parent=archive)
    files.set_retention(years(5))
    loose = tag("Lose", parent=files)
    assert held_by(TagTree.of([archive, files, loose]), loose.id) == files
    found = sources(receipt, {car.id}, tree)
    assert {(source.origin, source.id) for source in found} == {
        (RetentionOrigin.DOCUMENT_TYPE_GROUP, group.id),
        (RetentionOrigin.TAG, papers.id),
    }
    assert sources(None, set(), tree) == []


def test_only_document_tags_and_type_groups_hold_a_period() -> None:
    topic = tag("Arbeit", TagScope.TOPIC)
    with pytest.raises(ValidationError, match="document tags and type groups"):
        topic.set_retention(years(1))


# --- a document's retention date --------------------------------------------------------------


def done() -> Document:
    owner = builders.user()
    return builders.processed(owner, builders.personal_space(owner))


def computed(until: date) -> Retention:
    return Retention(until=until, origin=RetentionOrigin.TAG, source_id=new_id())


def test_a_date_by_hand_holds_over_the_periods_until_it_is_reset() -> None:
    document = done()
    assert document.done
    document.keep(computed(date(2030, 12, 31)), builders.NOW)
    assert [type(event) for event in document.pull_events()] == [DocumentUpdated]
    by_hand = Retention(
        until=date(2027, 1, 31),
        origin=RetentionOrigin.MANUAL,
        by=builders.user().id,
        at=builders.NOW,
    )
    document.set_retention(by_hand, builders.NOW)
    document.keep(computed(date(2040, 12, 31)), builders.NOW)
    assert document.retention == by_hand
    document.reset_retention(computed(date(2040, 12, 31)), builders.NOW)
    assert document.retention is not None and document.retention.until == date(2040, 12, 31)
    events = document.pull_events()
    assert all(isinstance(event, DocumentUpdated) for event in events)
    assert {event.fields for event in events if isinstance(event, DocumentUpdated)} == {
        (RETENTION,)
    }
    document.keep(document.retention, builders.NOW)
    assert document.pull_events() == []


def test_a_retention_date_names_its_source_or_who_set_it() -> None:
    with pytest.raises(ValidationError, match="by hand names no source"):
        Retention(until=TODAY, origin=RetentionOrigin.TAG)
    with pytest.raises(ValidationError, match="only a retention date by hand"):
        Retention(until=TODAY, origin=RetentionOrigin.TAG, source_id=new_id(), at=builders.NOW)


def test_a_document_in_processing_is_not_done() -> None:
    owner = builders.user()
    received = builders.document(owner, builders.personal_space(owner))
    assert not received.done
    # Green, but processed again: not done until it is out of processing.
    again = done()
    assert again.done
    again.processing.status = ProcessingStatus.PROCESSING
    assert again.lane is Lane.GREEN and not again.done


# --- resubmission -----------------------------------------------------------------------------


def resubmission(day: date, note: str = "nachfassen") -> Resubmission:
    return Resubmission(day=day, note=note, at=builders.NOW, by=builders.user().id)


def test_a_person_resubmits_for_today_or_later() -> None:
    resubmission(TODAY).require_ahead(TODAY)
    with pytest.raises(ValidationError) as error:
        resubmission(TODAY - timedelta(days=1)).require_ahead(TODAY)
    assert error.value.reason is not None
    assert error.value.reason.code is ReasonCode.RESUBMISSION_IN_PAST
    assert on_or_after(date(2026, 1, 1), TODAY) == TODAY
    with pytest.raises(ValidationError, match="at most 500"):
        resubmission(TODAY, "x" * 501)
    with pytest.raises(ValidationError, match="a person or by a rule"):
        Resubmission(day=TODAY, at=builders.NOW, by=builders.user().id, rule_id=RuleId(new_id()))


def test_the_resubmission_goes_by_one_name_where_only_editors_see_it() -> None:
    assert base_name(DateBase.RESUBMISSION) == RESUBMISSION
    assert EDITORS_ONLY == (RESUBMISSION, RESUBMISSION_NOTE)
    assert set(EDITORS_ONLY) <= set(NAMES)
    document = done()
    reached = DateReached(
        document_id=document.id, occurred_at=builders.NOW, date=RESUBMISSION, day=TODAY
    )
    assert reached.for_editors


def test_confirming_clears_a_due_resubmission_only() -> None:
    document = done()
    document.resubmit(resubmission(TODAY + timedelta(days=7)), builders.NOW)
    document.clear_due_resubmission(TODAY, builders.NOW)
    assert document.resubmission is not None
    document.clear_due_resubmission(TODAY + timedelta(days=7), builders.NOW)
    assert document.resubmission is None
    assert {
        event.fields for event in document.pull_events() if isinstance(event, DocumentUpdated)
    } == {(RESUBMISSION,)}


def test_later_moves_a_due_resubmission_and_ends_only_its_reviews() -> None:
    document = done()
    with pytest.raises(InvalidTransitionError) as error:
        document.later(resubmission(TODAY + timedelta(days=1)), set(), TODAY, builders.NOW)
    assert (
        error.value.reason is not None
        and error.value.reason.code is ReasonCode.RESUBMISSION_NOT_DUE
    )
    document.resubmit(resubmission(TODAY), builders.NOW)
    resubmitting, other = RuleId(new_id()), RuleId(new_id())
    reviews = [
        RuleReview(written("nachfassen").by_rule("Audit"), rule, 1, builders.NOW)
        for rule in (resubmitting, other)
    ]
    document.ask_review(reviews, builders.NOW)
    document.later(resubmission(TODAY + timedelta(days=7)), {resubmitting}, TODAY, builders.NOW)
    assert document.resubmission is not None
    assert document.resubmission.day == TODAY + timedelta(days=7)
    assert [review.rule_id for review in document.reviews] == [other]
    assert document.confirmed_at is None


def test_a_change_of_the_resubmission_leaves_the_time_the_document_changed() -> None:
    """A reader sees `updated_at`; it must not tell them when editors changed a resubmission."""
    document = done()
    updated = document.updated_at
    later = builders.NOW + timedelta(hours=1)
    document.resubmit(resubmission(TODAY), later)
    document.resubmit(resubmission(TODAY, "other"), later)
    document.later(resubmission(TODAY + timedelta(days=7)), set(), TODAY, later)
    document.clear_due_resubmission(TODAY + timedelta(days=7), later)
    document.resubmit(resubmission(TODAY), later)
    document.clear_resubmission(later)
    assert document.resubmission is None
    assert len(document.pull_events()) == 6
    assert document.updated_at == updated


# --- hidden -----------------------------------------------------------------------------------


def test_hiding_and_showing_again_record_their_events_once() -> None:
    document = done()
    hidden = Hidden(at=builders.NOW, rule_id=RuleId(new_id()), rule_version=2)
    document.hide(hidden)
    document.hide(Hidden(at=builders.NOW, by=builders.user().id))
    assert document.hidden == hidden
    document.unhide(builders.NOW)
    document.unhide(builders.NOW)
    events = document.pull_events()
    assert [type(event) for event in events] == [DocumentHidden, DocumentUnhidden]
    assert isinstance(events[0], DocumentHidden) and events[0].by_rule
    with pytest.raises(ValidationError, match="names its version"):
        Hidden(at=builders.NOW, rule_id=RuleId(new_id()))


def test_nothing_changes_on_a_document_in_the_trash() -> None:
    document = done()
    document.put_in_trash(Trash(at=builders.NOW, by=None, reason=TrashReason.DELETED))
    with pytest.raises(InvalidTransitionError):
        document.hide(Hidden(at=builders.NOW))
    with pytest.raises(InvalidTransitionError):
        document.resubmit(resubmission(TODAY), builders.NOW)
    with pytest.raises(InvalidTransitionError):
        document.unhide(builders.NOW)
    by_hand = Retention(
        until=date(2027, 1, 31),
        origin=RetentionOrigin.MANUAL,
        by=builders.user().id,
        at=builders.NOW,
    )
    with pytest.raises(InvalidTransitionError):
        document.set_retention(by_hand, builders.NOW)
    with pytest.raises(InvalidTransitionError):
        document.reset_retention(computed(date(2030, 12, 31)), builders.NOW)
    assert document.retention is None


def test_a_document_is_hidden_by_a_person_or_by_a_rule() -> None:
    with pytest.raises(ValidationError, match="by a person or by a rule"):
        Hidden(at=builders.NOW, by=builders.user().id, rule_id=RuleId(new_id()), rule_version=1)
