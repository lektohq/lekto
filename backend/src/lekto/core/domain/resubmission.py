"""A document's resubmission: a day its editors want to look at it again, with a note
(`.knowledge/plans/resubmission.md`). Lekto keeps the day; what happens on it, a rule decides
(the base `resubmission` of the trigger `date`, for one asking for a review). One per document;
only its editors see and set it.

- A person sets it for today or later (`resubmission_in_past` otherwise); a rule's day before
  today becomes today (`on_or_after`). A rule leaves one a person set.
- Confirming the document clears a due one (its day today or before), a later one stays.
- "Later" in the inbox sets a new day for a due one and ends only the reviews it asked for.
"""

from dataclasses import dataclass
from datetime import date, datetime

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import RuleId, UserId
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.validation import require_utc

MAX_NOTE = 500
"""The most characters a note holds."""

RESUBMISSION = "resubmission"
"""The resubmission by name, wherever only the document's editors see it: the template value of
its day, the date `document.date_reached` names (`date_trigger.DateBase.RESUBMISSION`), and
what of the document changed in `document.updated` (`Document.resubmit`)."""
RESUBMISSION_NOTE = "resubmission_note"
"""The template value of its note."""


@dataclass(frozen=True, kw_only=True)
class Resubmission:
    """The day `day` with the note `note` (empty: none), set at `at` by the person `by` (kept
    when their account is deleted; None if a rule did) or by the rule `rule_id`."""

    day: date
    note: str = ""
    at: datetime
    by: UserId | None = None
    rule_id: RuleId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", require_utc(self.at, "at"))
        note = self.note.strip() if isinstance(self.note, str) else ""
        if len(note) > MAX_NOTE:
            raise ValidationError(f"note: at most {MAX_NOTE} characters")
        object.__setattr__(self, "note", note)
        if self.by is not None and self.rule_id is not None:
            raise ValidationError("a resubmission is set by a person or by a rule")

    @property
    def by_person(self) -> bool:
        """Set by a person (also one whose account is gone since), not by a rule."""
        return self.rule_id is None

    def due(self, today: date) -> bool:
        """Whether its day has come: `today` or before."""
        return self.day <= today

    def require_ahead(self, today: date) -> None:
        """ValidationError (`resubmission_in_past`) for a day before `today`."""
        if self.day < today:
            raise ValidationError(
                because(ReasonCode.RESUBMISSION_IN_PAST, day=self.day.isoformat())
            )


def on_or_after(day: date, today: date) -> date:
    """The day a rule sets: `day`, or `today` for one before it."""
    return max(day, today)
