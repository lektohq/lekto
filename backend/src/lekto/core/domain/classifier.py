"""Trained classifiers: one model for everyone, trained anew from the confirmed documents."""

from dataclasses import dataclass, field, fields
from datetime import datetime

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import ClassifierModelId, new_id
from lekto.core.domain.json_value import JsonObject, JsonValue, as_int, as_object
from lekto.core.domain.validation import require_utc

KEPT_MODELS = 3
"""Models whose files are kept; an older one loses its file after a training, its row stays
(what it learned and how well, for the history on the page "System")."""
OWN_SPACE = "own"
"""The classifier's label of a space that is the personal space of the document's uploader:
every user's personal space is one class, the space of whoever uploads the next document."""


MIN_EXAMPLES = 2
"""The documents a class needs to be learned, and a tag needs with it and without it."""
MIN_CLASSES = 2
"""The classes a target needs to be learned."""
CLASSES = "classes"
"""Where a model's summary keeps what it can name (`ClassCounts`)."""


@dataclass(frozen=True, kw_only=True)
class ClassCounts:
    """How many classes of each target a model learned, so can name."""

    contact: int = 0
    document_type: int = 0
    topic: int = 0
    space: int = 0
    tags: int = 0

    @classmethod
    def from_json(cls, data: JsonValue) -> ClassCounts:
        """As `asdict` writes them; a target the model's summary does not name counts none."""
        stored = as_object(data) or {}
        return cls(**{target.name: as_int(stored.get(target.name)) or 0 for target in fields(cls)})


@dataclass(kw_only=True)
class ClassifierModel:
    """The `number`-th model, trained at `trained_at` from `examples` confirmed documents, the
    latest of them confirmed at `examples_until`. The model itself is a file in the object
    store (`object_key`); `summary` says what it learned."""

    id: ClassifierModelId
    number: int
    trained_at: datetime
    examples: int
    examples_until: datetime | None
    object_key: str
    summary: JsonObject = field(default_factory=dict)
    version: int = 1

    def __post_init__(self) -> None:
        self.trained_at = require_utc(self.trained_at, "trained_at")
        if self.examples_until is not None:
            self.examples_until = require_utc(self.examples_until, "examples_until")
        if self.number < 1 or self.examples < 0:
            raise ValidationError("a model's number starts at 1, its examples at 0")

    @property
    def classes(self) -> ClassCounts:
        return ClassCounts.from_json(self.summary.get(CLASSES))

    @classmethod
    def create(
        cls,
        *,
        number: int,
        now: datetime,
        examples: int,
        examples_until: datetime | None,
        object_key: str,
        summary: JsonObject,
    ) -> ClassifierModel:
        return cls(
            id=ClassifierModelId(new_id()),
            number=number,
            trained_at=now,
            examples=examples,
            examples_until=examples_until,
            object_key=object_key,
            summary=summary,
        )
