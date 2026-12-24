"""Trained classifiers: one model for everyone, trained anew from the confirmed documents."""

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import StrEnum

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import ClassifierModelId, new_id
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    as_int,
    as_number,
    as_object,
    as_text,
)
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


class Target(StrEnum):
    """What a classifier learns, each on its own."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    SPACE = "space"
    TAGS = "tags"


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
        """As `asdict` writes them; a target `data` does not name counts none."""
        stored = as_object(data) or {}
        return cls(**{target.name: as_int(stored.get(target.name)) or 0 for target in fields(cls)})


@dataclass(frozen=True, kw_only=True)
class Accuracy:
    """How well a model trained without the `tested` examples held out names theirs: the share
    whose contact and whose type it names first, of those that have one (the model always names
    one, so an example without says nothing of it); None where none has one."""

    tested: int
    contact: float | None
    document_type: float | None

    @classmethod
    def from_json(cls, data: JsonValue) -> Accuracy | None:
        """As `asdict` writes it; None for none."""
        if (stored := as_object(data)) is None:
            return None
        return cls(
            tested=as_int(stored.get("tested")) or 0,
            contact=as_number(stored.get("contact")),
            document_type=as_number(stored.get("document_type")),
        )


@dataclass(frozen=True, kw_only=True)
class ModelSummary:
    """What a model learned, by which `method`, with the identifiers learned from the same
    documents. `size`: what more the classifier says of the model."""

    classes: ClassCounts = field(default_factory=ClassCounts)
    method: str | None = None
    learned_identifiers: int = 0
    accuracy: Accuracy | None = None
    size: JsonObject = field(default_factory=dict)

    def to_json(self) -> JsonObject:
        return {
            **self.size,
            "classes": asdict(self.classes),
            "method": self.method,
            "learned_identifiers": self.learned_identifiers,
            "accuracy": None if self.accuracy is None else asdict(self.accuracy),
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> ModelSummary:
        own = {item.name for item in fields(cls)}
        return cls(
            classes=ClassCounts.from_json(data.get("classes")),
            method=as_text(data.get("method")),
            learned_identifiers=as_int(data.get("learned_identifiers")) or 0,
            accuracy=Accuracy.from_json(data.get("accuracy")),
            size={key: value for key, value in data.items() if key not in own},
        )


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
    summary: ModelSummary = field(default_factory=ModelSummary)
    version: int = 1

    def __post_init__(self) -> None:
        self.trained_at = require_utc(self.trained_at, "trained_at")
        if self.examples_until is not None:
            self.examples_until = require_utc(self.examples_until, "examples_until")
        if self.number < 1 or self.examples < 0:
            raise ValidationError("a model's number starts at 1, its examples at 0")

    @classmethod
    def create(
        cls,
        *,
        number: int,
        now: datetime,
        examples: int,
        examples_until: datetime | None,
        object_key: str,
        summary: ModelSummary,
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
