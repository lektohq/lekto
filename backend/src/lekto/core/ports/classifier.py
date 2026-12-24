"""Classifier: learns contact, document type, topic, tags and the space from confirmed
documents (their texts and metadata) and predicts them for a new text. A trained model is
bytes: the caller keeps it (in the object store) and hands it back to predict.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from lekto.core.domain.classifier import ClassCounts, Target
from lekto.core.domain.ids import ContactId, DocumentTypeId, TagId
from lekto.core.domain.json_value import JsonObject


@dataclass(frozen=True)
class TrainingExample:
    """A confirmed document: its text and what a person said it is (None: no contact, type or
    topic). `labelled`: a person confirmed the metadata; a document of which a person decided
    only the space teaches only `space` (a label: a space id, or `OWN_SPACE` for its uploader's
    personal space)."""

    text: str
    contact: ContactId | None
    document_type: DocumentTypeId | None
    tags: frozenset[TagId] = frozenset()
    topic: TagId | None = None
    space: str | None = None
    labelled: bool = True

    def label(self, target: Target) -> ContactId | DocumentTypeId | TagId | str | None:
        """What a person said the document is of `target` (not the tags, which are many); None
        if they said nothing of it, or that it has none."""
        if target is Target.SPACE:
            return self.space
        if not self.labelled:
            return None
        match target:
            case Target.CONTACT:
                return self.contact
            case Target.DOCUMENT_TYPE:
                return self.document_type
            case Target.TOPIC:
                return self.topic
        raise ValueError(f"no single label: {target}")


@dataclass(frozen=True)
class TrainedModel:
    data: bytes
    classes: ClassCounts
    size: JsonObject = field(default_factory=dict)  # `ModelSummary.size`


@dataclass(frozen=True)
class Prediction:
    """Probabilities by class: for contact, type and topic of all classes the model knows
    (summing to 1), best first; for every tag it knows, its own. A class the model does not
    know (too few examples) is not in `known_*`: the model cannot name it."""

    contacts: Sequence[tuple[ContactId, float]] = ()
    document_types: Sequence[tuple[DocumentTypeId, float]] = ()
    tags: Mapping[TagId, float] = field(default_factory=dict)
    topics: Sequence[tuple[TagId, float]] = ()
    spaces: Sequence[tuple[str, float]] = ()  # by label, as `TrainingExample.space`

    def best(self, target: Target) -> tuple[ContactId | DocumentTypeId | TagId | str, float] | None:
        """The class of `target` it names first, with its probability; None if it knows none.
        Not the tags, of which it names each on its own."""
        match target:
            case Target.CONTACT:
                return next(iter(self.contacts), None)
            case Target.DOCUMENT_TYPE:
                return next(iter(self.document_types), None)
            case Target.TOPIC:
                return next(iter(self.topics), None)
            case Target.SPACE:
                return next(iter(self.spaces), None)
        raise ValueError(f"no single class: {target}")

    @property
    def known_contacts(self) -> frozenset[ContactId]:
        return frozenset(contact for contact, _ in self.contacts)

    @property
    def known_types(self) -> frozenset[DocumentTypeId]:
        return frozenset(kind for kind, _ in self.document_types)

    @property
    def known_topics(self) -> frozenset[TagId]:
        return frozenset(topic for topic, _ in self.topics)

    @property
    def known_spaces(self) -> frozenset[str]:
        return frozenset(space for space, _ in self.spaces)


class Classifier(Protocol):
    """Errors: ClassifierError (see there). Adapters run training and predicting off the event
    loop."""

    @property
    def name(self) -> str:
        """The method and its version, for the log."""
        ...

    async def train(self, examples: Sequence[TrainingExample]) -> TrainedModel:
        """A model of the examples. A class needs at least `MIN_EXAMPLES` (and a tag as many
        documents without it); a target with fewer than `MIN_CLASSES` classes is not
        learned."""
        ...

    async def predict(self, model: bytes, text: str) -> Prediction: ...
