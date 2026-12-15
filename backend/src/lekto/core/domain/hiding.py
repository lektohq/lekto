"""The state "hidden" of a document (`.knowledge/plans/retention.md`): it stays where it is,
but is missing wherever people browse or count (lists, search, lenses unless they choose it,
facets, sums, the overview, the stream, what is expected, the inbox's new documents, MCP, the
REST list and counts). It stays in processing, rules, references (dimmed), the classifier and
its signals, duplicates, the view by link and the review tab. A person hides and shows it again,
or a rule hides it (the action `hide`); no rule shows it again."""

from dataclasses import dataclass
from datetime import datetime

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import RuleId, UserId
from lekto.core.domain.validation import require_utc


@dataclass(frozen=True, kw_only=True)
class Hidden:
    """Hidden since `at`, by the person `by` (kept when their account is deleted; None for a
    rule) or by the rule `rule_id` in its version `rule_version`."""

    at: datetime
    by: UserId | None = None
    rule_id: RuleId | None = None
    rule_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", require_utc(self.at, "hidden_at"))
        if self.by is not None and self.rule_id is not None:
            raise ValidationError("a document is hidden by a person or by a rule")
        if (self.rule_id is None) != (self.rule_version is None):
            raise ValidationError("a rule that hides names its version")
