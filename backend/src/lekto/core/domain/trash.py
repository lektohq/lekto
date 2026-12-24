"""The trash: a deleted document stays, marked as deleted, until the trash's time for it is up
(`LEKTO_TRASH_DAYS`), and can be restored until then. Lists, searches, counts, the inbox and
rules leave it out; it is read in the trash only (`.knowledge/plans/trash.md`)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.pipeline import NodeResult, Outcome
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.validation import require_utc

KEPT_AT_ZERO = timedelta(hours=2)
"""How long the trash keeps a document where `LEKTO_TRASH_DAYS` is 0."""

DEFAULT_DAYS = 30


class TrashReason(StrEnum):
    DELETED = "deleted"  # a person deleted it
    # Merged into another document, which took its versions (`detail`: `document`, `title`;
    # `merged_detail`).
    MERGED = "merged"
    # Split into other documents, none of which became it (`detail`: `documents`, each with
    # `id` and `title`).
    SPLIT = "split"
    # A rule's action `trash` put it there (`detail`: `rule_id`, `version`, `name`).
    RULE = "rule"


@dataclass(frozen=True, kw_only=True)
class Trash:
    """Since when and why a document lies in the trash. `by`: who put it there (kept when their
    account is deleted; None if a rule did); `detail`: what became of it (`TrashReason`)."""

    at: datetime
    by: UserId | None
    reason: TrashReason
    detail: JsonObject = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", require_utc(self.at, "trashed_at"))

    def purged_at(self, kept: timedelta) -> datetime:
        """When it goes for good, with a trash that keeps documents for `kept`."""
        return self.at + kept

    def into(self) -> tuple[DocumentId, ...]:
        """The documents it went into, as `detail` names them for its reason: the one it was
        merged into, or the parts it was split into in their order; none if it was deleted."""
        detail = self.detail
        if self.reason is TrashReason.MERGED:
            named: list[JsonValue] = [detail.get("document")]
        elif self.reason is TrashReason.SPLIT:
            parts = detail.get("documents")
            named = [
                part.get("id")
                for part in (parts if isinstance(parts, list) else [])
                if isinstance(part, dict)
            ]
        else:
            return ()
        return tuple(DocumentId(UUID(item)) for item in named if isinstance(item, str))


def merged_detail(into: DocumentId, title: str) -> JsonObject:
    """The detail of a document merged into `into`, which holds its versions (`MERGED`)."""
    return {"document": str(into), "title": title}


def split_detail(parts: Iterable[tuple[DocumentId, str]]) -> JsonObject:
    """The detail of a document split into `parts`, each by its id and title (`SPLIT`)."""
    return {"documents": [{"id": str(id), "title": title} for id, title in parts]}


def kept_for(days: int) -> timedelta:
    """How long the trash keeps a document: `days`, two hours at 0 (the trash is never off)."""
    if days < 0:
        raise ValidationError(f"the trash keeps documents 0 days or more, not {days}")
    return timedelta(days=days) if days > 0 else KEPT_AT_ZERO


HELD = frozenset({ReasonCode.FILE_IN_TRASH, ReasonCode.FILE_IN_TRASH_UNSEEN})
"""The reasons of a receive node that holds a document whose file lies in the trash."""


def holds(result: NodeResult) -> bool:
    """Whether the receive node's `result` holds the new document because its file lies in the
    trash: it is red until a person takes it in, restores the old one or discards it."""
    return result.outcome is Outcome.FAILED and any(r.code in HELD for r in result.reasons)
