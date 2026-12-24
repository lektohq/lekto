"""The open tabs of an inbox as conditions on the documents table (`domain.inbox.open_tab`), for
the inbox and for the filter that asks whether a document stands open in one."""

from sqlalchemy import ColumnElement, and_, or_

from lekto.adapters.outbound.sql import tables as t
from lekto.core.domain.inbox import InboxTab
from lekto.core.domain.pipeline import Lane

_documents = t.documents


def reviewed() -> ColumnElement[bool]:
    """Green under a review a rule asked for (`Document.under_review`)."""
    return and_(_documents.c.lane == Lane.GREEN.value, _documents.c.reviews.is_not(None))


def under_review() -> ColumnElement[bool]:
    """The tab review: yellow, or green under a review a rule asked for."""
    return or_(_documents.c.lane == Lane.YELLOW.value, reviewed())


def open_tabs(unseen: ColumnElement[bool]) -> dict[InboxTab, ColumnElement[bool]]:
    """Each open tab as a condition; `unseen`: whether the viewer has not seen the document since
    it became new (`domain.inbox.is_unseen`), asked of one that is new only."""
    lane = _documents.c.lane
    new = and_(
        lane == Lane.GREEN.value,
        _documents.c.reviews.is_(None),
        _documents.c.new_at.is_not(None),
        unseen,
    )
    return {
        InboxTab.NEW: new,
        InboxTab.REVIEW: under_review(),
        InboxTab.INTERVENE: lane == Lane.RED.value,
        InboxTab.PROCESSING: lane.is_(None),
    }
