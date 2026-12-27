"""The inbox: what stands in whose inbox, under which tab, and how it left it
(`.knowledge/architecture/inbox.md`).

A document stands in the inbox of every editor of its space, and in the inbox of every user of
an admin who includes all users (`all_users`); someone who only reads its space never has it
there.
It stands open while it is processed (no lane yet), yellow or under a review a rule asked for
(`Document.under_review`; to review), red (to intervene), or new (`Document.new_at`) and not
seen by the viewer since it became new: seen is per viewer. It leaves when a person confirms
it out of yellow, red or a review, for everyone, or when the viewer sees it; for `DONE_PERIOD`
it is done, with how, when and by whom.

`inbox_state` is the rule. The SQL adapter has it in its query language; the core and the
in-memory adapter use this one.

What is open stands in groups by what the person has to do (`InboxGroup`;
`.knowledge/decisions/2026-11-30-inbox-by-question.md`): a yellow document under each question
it leaves open (`questions`), so once per question; the others under their tab's group.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-inbox.md`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from lekto.core.domain.classification import CheckField, field_id_of
from lekto.core.domain.documents import Document
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import UserId
from lekto.core.domain.pipeline import Lane, Outcome


class InboxTab(StrEnum):
    NEW = "new"  # green by itself, and not seen by the viewer since it became new
    REVIEW = "review"  # yellow, or green under a review a rule asked for
    INTERVENE = "intervene"  # red
    PROCESSING = "processing"  # no lane yet
    DONE = "done"  # left the viewer's inbox within `DONE_PERIOD`


OPEN_TABS = (InboxTab.NEW, InboxTab.REVIEW, InboxTab.INTERVENE, InboxTab.PROCESSING)
"""The tabs of what is open: every tab but done."""

type InboxWanted = bool | InboxTab | None
"""What a list keeps by the caller's inbox: what stands open there (true) or does not (false), or
what stands open under one tab; None: everything."""

DONE_PERIOD = timedelta(days=14)
"""How long a document that left the inbox is done; what only that needs goes afterwards."""


class Departure(StrEnum):
    """How a document left the inbox."""

    CONFIRMED = "confirmed"  # a person confirmed it out of yellow, red or a review, for everyone
    SEEN = "seen"  # the viewer saw it


@dataclass(frozen=True)
class Confirmation:
    """A person confirmed the document out of yellow, red or a review: who, when, and through
    which API token."""

    by: UserId
    at: datetime
    via: ViaToken | None = None


@dataclass(frozen=True)
class Done:
    """How, when and by whom a document left the viewer's inbox, and through which API
    token."""

    how: Departure
    at: datetime
    by: UserId
    via: ViaToken | None = None


@dataclass(frozen=True)
class InboxState:
    """Where a document stands in the viewer's inbox; `done` for the tab done."""

    tab: InboxTab
    done: Done | None = None


def is_unseen(document: Document, seen_at: datetime | None) -> bool:
    """Whether the document is new and the viewer, who saw it last at `seen_at` (None: never),
    has not seen it since it became new."""
    new_at = document.new_at
    return new_at is not None and (seen_at is None or seen_at < new_at)


def open_tab(document: Document, seen_at: datetime | None) -> InboxTab | None:
    """The tab the document stands open under in the inbox of a viewer who saw it last at
    `seen_at`; None if it is not open there. Whose inbox it is in the caller decides."""
    match document.lane:
        case None:
            return InboxTab.PROCESSING
        case Lane.YELLOW:
            return InboxTab.REVIEW
        case Lane.RED:
            return InboxTab.INTERVENE
    if document.reviews:
        return InboxTab.REVIEW
    return InboxTab.NEW if is_unseen(document, seen_at) else None


def left_at(
    document: Document, seen_at: datetime | None, confirmation: Confirmation | None
) -> datetime | None:
    """When the document last left the inbox of a viewer who saw it last at `seen_at`, however
    long ago: when they saw it since it became new, or, if it is new for no one, when a person
    confirmed it; None if it did not. A confirmation makes a document new for no one. Done is
    sorted by it, newest first."""
    new_at = document.new_at
    if new_at is not None:
        return seen_at if seen_at is not None and seen_at >= new_at else None
    return None if confirmation is None else confirmation.at


def departure(
    document: Document,
    *,
    viewer: UserId,
    seen_at: datetime | None,
    confirmation: Confirmation | None,
    since: datetime,
    silent: bool = False,
    seen_via: ViaToken | None = None,
) -> Done | None:
    """How the green document left `viewer`'s inbox from `since` on (`left_at`), if it did:
    the viewer saw it since it became new (through the API token `seen_via`), or a person
    confirmed it. A `silent` mark (a move set it for someone who knew the document) keeps it from
    being new but is no seeing: it does not make the document done."""
    at = left_at(document, None if silent else seen_at, confirmation)
    if document.lane is not Lane.GREEN or document.reviews or at is None or at < since:
        return None
    if document.new_at is None and confirmation is not None:
        return Done(Departure.CONFIRMED, at, confirmation.by, confirmation.via)
    return Done(Departure.SEEN, at, viewer, seen_via)


def inbox_state(
    document: Document,
    *,
    viewer: UserId,
    seen_at: datetime | None,
    confirmation: Confirmation | None,
    since: datetime,
    silent: bool = False,
    seen_via: ViaToken | None = None,
) -> InboxState | None:
    """Where the document stands in `viewer`'s inbox, who saw it last at `seen_at` (None:
    never; `silent`: the mark is a move's, see `departure`); done counts from `since`. None if
    it stands nowhere there."""
    tab = open_tab(document, seen_at)
    if tab is not None:
        return InboxState(tab)
    done = departure(
        document,
        viewer=viewer,
        seen_at=seen_at,
        confirmation=confirmation,
        since=since,
        silent=silent,
        seen_via=seen_via,
    )
    return None if done is None else InboxState(InboxTab.DONE, done)


class InboxGroup(StrEnum):
    """What an open document waits for, the groups of the inbox in their order: red first, the
    questions of a yellow document in the order of the document's details (date, contact, topic,
    type, fields, space; then the title, a review a rule asks for, and what no field names: a
    reading without PDF/A, a document changed meanwhile), then processing, then new."""

    INTERVENE = "intervene"
    DOCUMENT_DATE = "document_date"
    CONTACT = "contact"
    TOPIC = "topic"
    DOCUMENT_TYPE = "document_type"
    FIELDS = "fields"
    SPACE = "space"
    TITLE = "title"
    REVIEW = "review"
    OTHER = "other"
    PROCESSING = "processing"
    NEW = "new"

    @property
    def rank(self) -> int:
        """Its place in the order of the groups, from 0."""
        return _RANKS[self]

    @property
    def tab(self) -> InboxTab:
        """The open tab its documents stand under: review for every question."""
        return _TABS.get(self, InboxTab.REVIEW)


_RANKS = {group: rank for rank, group in enumerate(InboxGroup)}

_BY_TAB = {
    InboxTab.INTERVENE: InboxGroup.INTERVENE,
    InboxTab.PROCESSING: InboxGroup.PROCESSING,
    InboxTab.NEW: InboxGroup.NEW,
}
"""The group of each open tab that is one group; under review stand the questions."""

_TABS = {group: tab for tab, group in _BY_TAB.items()}

QUESTIONS = tuple(group for group in InboxGroup if group not in _BY_TAB.values())
"""The groups of a document under review: its questions, in their order."""

_BY_CHECK: dict[str, InboxGroup] = {
    CheckField.DOCUMENT_DATE: InboxGroup.DOCUMENT_DATE,
    CheckField.CONTACT: InboxGroup.CONTACT,
    CheckField.TOPIC: InboxGroup.TOPIC,
    CheckField.DOCUMENT_TYPE: InboxGroup.DOCUMENT_TYPE,
    CheckField.SPACE: InboxGroup.SPACE,
    CheckField.TITLE: InboxGroup.TITLE,
    CheckField.REVIEW: InboxGroup.REVIEW,
}


def question_of(check: str) -> InboxGroup:
    """The question a check left open asks (a custom field: the fields; one no group names,
    the tags of an import: other)."""
    if field_id_of(check) is not None:
        return InboxGroup.FIELDS
    return _BY_CHECK.get(check, InboxGroup.OTHER)


def questions(document: Document) -> tuple[InboxGroup, ...]:
    """The questions a document under review leaves open, in their order: of a yellow one, one
    for each field its uncertain nodes left open (`NodeState.open_fields`), and other for an
    uncertain node that left none; review for the reviews rules asked for outside processing
    (`Document.reviews`), green or yellow; none for a document that is neither."""
    if document.lane is Lane.GREEN and document.reviews:
        return (InboxGroup.REVIEW,)
    if document.lane is not Lane.YELLOW:
        return ()
    found: set[InboxGroup] = {InboxGroup.REVIEW} if document.reviews else set()
    for state in document.processing.nodes.values():
        if state.outcome is not Outcome.UNCERTAIN:
            continue
        found.update(question_of(check) for check in state.open_fields)
        if not state.open_fields:
            found.add(InboxGroup.OTHER)
    return tuple(sorted(found or {InboxGroup.OTHER}, key=lambda group: group.rank))


def groups(document: Document, tab: InboxTab) -> tuple[InboxGroup, ...]:
    """The groups the document stands in under `tab`: one under review under each of its
    questions, the others under their tab's group; none under done, which is not grouped."""
    if tab is InboxTab.REVIEW:
        return questions(document)
    group = _BY_TAB.get(tab)
    return () if group is None else (group,)


def worst_lane(counts: Mapping[InboxTab, int]) -> Lane | None:
    """The worst lane among the open cases, red before yellow before green; None with nothing
    open but documents in processing, or nothing at all."""
    for tab, lane in (
        (InboxTab.INTERVENE, Lane.RED),
        (InboxTab.REVIEW, Lane.YELLOW),
        (InboxTab.NEW, Lane.GREEN),
    ):
        if counts.get(tab, 0) > 0:
            return lane
    return None
