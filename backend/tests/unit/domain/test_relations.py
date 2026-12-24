"""The relation between two documents: which one refers to the other."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState, ordered
from tests.builders import NOW


def test_the_newer_refers_to_the_older() -> None:
    a, b = DocumentId(new_id()), DocumentId(new_id())
    early, late = datetime(2026, 1, 1, tzinfo=NOW.tzinfo), datetime(2026, 6, 1, tzinfo=NOW.tzinfo)
    # By the document date first, else when they came in.
    assert ordered((a, date(2026, 6, 20), early), (b, date(2026, 1, 31), late), UTC) == (a, b)
    assert ordered((a, None, early), (b, None, late), UTC) == (b, a)
    # The day it came in counts in the zone: half past midnight in Berlin is the day before in UTC.
    berlin = ZoneInfo("Europe/Berlin")
    night = (a, None, datetime(2026, 10, 14, 22, 30, tzinfo=UTC))
    letter = (b, date(2026, 10, 14), datetime(2026, 10, 16, 8, tzinfo=UTC))
    assert ordered(night, letter, berlin) == (a, b)
    assert ordered(night, letter, UTC) == (b, a)


def test_a_document_does_not_refer_to_itself() -> None:
    document = DocumentId(new_id())
    with pytest.raises(ValidationError, match="refer to itself"):
        Relation(
            newer=document,
            older=document,
            origin=RelationOrigin.PERSON,
            state=RelationState.SET,
            created_at=NOW,
        )
