"""What an event says to who hears of it."""

import dataclasses
from datetime import UTC, datetime

from lekto.core.domain.events import (
    EVENT_TYPES,
    DocumentDeleted,
    DomainEvent,
    SearchMeaningReady,
)
from lekto.core.domain.ids import DocumentId, UserId, new_id

NOW = datetime(2026, 10, 6, 12, tzinfo=UTC)


def _internal(kind: type[DomainEvent]) -> set[str]:
    return {item.name for item in dataclasses.fields(kind) if item.metadata.get("internal")}


def test_an_event_names_no_user_to_who_hears_of_it() -> None:
    """A field with a user's id says who hears of the event, so it is internal."""
    kinds: list[type[DomainEvent]] = [*EVENT_TYPES.values(), SearchMeaningReady]
    for kind in kinds:
        users = {item.name for item in dataclasses.fields(kind) if "UserId" in str(item.type)}
        assert users <= _internal(kind), kind.type


def test_an_event_keeps_its_internal_fields_to_itself() -> None:
    deleted = DocumentDeleted(
        document_id=DocumentId(new_id()), occurred_at=NOW, readers=(UserId(new_id()),)
    )
    assert deleted.told() == {
        "id": deleted.id,
        "occurred_at": NOW,
        "document_id": deleted.document_id,
    }
