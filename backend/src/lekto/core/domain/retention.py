"""A document's retention date (`Retention`): how long Lekto keeps it, from the periods at its
type, the type's groups and its tags (`retention_periods`), or set by hand
(`.knowledge/plans/retention.md`). What happens when it is reached, a rule decides (the base
`retention` of the trigger `date`); without one the document only counts as expired."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import UserId
from lekto.core.domain.validation import require_utc

KEPT_FOR_GOOD = date.max
"""The retention date of a document kept for good ("never"): later than every other, so the
latest holds and it never expires."""


class RetentionOrigin(StrEnum):
    """Where a document's retention date comes from."""

    MANUAL = "manual"  # a person set it
    DOCUMENT_TYPE = "document_type"
    DOCUMENT_TYPE_GROUP = "document_type_group"  # a group of its type, or one above it
    TAG = "tag"  # one of its tags, or one above it


@dataclass(frozen=True, kw_only=True)
class Retention:
    """A document's retention date: kept until `until` (`KEPT_FOR_GOOD`: for good), from
    `origin`, the type, group or tag `source_id` (None by hand). By hand also who (`by`, kept
    when their account is deleted) and when (`at`)."""

    until: date
    origin: RetentionOrigin
    source_id: UUID | None = None
    by: UserId | None = None
    at: datetime | None = None

    def __post_init__(self) -> None:
        manual = self.origin is RetentionOrigin.MANUAL
        if manual != (self.source_id is None):
            raise ValidationError("a retention date by hand names no source, any other one does")
        if not manual and (self.by is not None or self.at is not None):
            raise ValidationError("only a retention date by hand names who set it and when")
        if self.at is not None:
            object.__setattr__(self, "at", require_utc(self.at, "at"))

    @property
    def kept_for_good(self) -> bool:
        return self.until == KEPT_FOR_GOOD

    @property
    def manual(self) -> bool:
        return self.origin is RetentionOrigin.MANUAL

    def expired(self, today: date) -> bool:
        """Whether its day has come: it is `today` or before (never for good)."""
        return self.until <= today
