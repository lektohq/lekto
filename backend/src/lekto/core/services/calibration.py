"""Calibrating the judge's thresholds (`lekto calibrate`, `.knowledge/plans/calibration.md`,
`.knowledge/decisions/2026-12-03-calibration.md`): at each threshold, how often the classifier and
the similar documents name a value of the confirmed documents, and how often rightly. A
threshold is calibrated where at least `TARGET` of what a signal names from it on is right.

It only reads: the classifier learns in memory from four fifths of the confirmed documents and
predicts the fifth held out, as the training measures its model (`ClassifierService.held_out`);
the similar documents of each held-out one are looked for as a new document's are
(`NeighboursSignal`: one embedding of its start each), and counted as the judge counts them
(`majority`, `most` for a tag) among those that vote at each step (`voting`). Tags count one
by one: each tag a held-out document carries is tested, each tag a signal names is named."""

import logging
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from lekto.core.domain.verdict import Neighbour, majority, most, voting
from lekto.core.ports.classifier import Prediction, TrainingExample
from lekto.core.services.classification.signals import (
    NeighboursSignal,
    abstained_reason,
    neighbours_view,
)
from lekto.core.services.classifier import ClassifierService, HeldOut

log = logging.getLogger(__name__)

TARGET = 0.98
"""The share of named values that must be right (Tobi, 03.12.2026)."""

CLASSIFIER_STEPS = tuple(round(0.5 + step * 0.05, 2) for step in range(10))
"""The classifier thresholds measured: 0.50 to 0.95."""

SIMILARITY_STEPS = (0.0, *(round(0.5 + step * 0.05, 2) for step in range(10)))
"""The least similarity of a neighbour measured: none, then 0.50 to 0.95."""

ENOUGH = 20
"""The fewest values a step must name for its share to count towards a suggestion."""


class Target(StrEnum):
    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    SPACE = "space"
    TAGS = "tags"


@dataclass(frozen=True)
class Step:
    """At `threshold`: how many held-out documents the signal names a value for, how many of
    them rightly."""

    threshold: float
    named: int
    right: int

    @property
    def share(self) -> float | None:
        return None if not self.named else self.right / self.named


@dataclass(frozen=True)
class Curve:
    """One signal's steps for one target over the `tested` held-out documents with a label
    (tags: the tags they carry)."""

    target: Target
    tested: int
    steps: tuple[Step, ...]

    @property
    def measured(self) -> bool:
        """Whether a step names enough to tell; one that does not suggests nothing either way."""
        return any(step.named >= ENOUGH for step in self.steps)

    @property
    def suggested(self) -> float | None:
        """The lowest threshold from which on every step that names enough is right in at least
        `TARGET`; None if none is."""
        found = None
        for step in reversed(self.steps):
            if step.named < ENOUGH:
                continue
            if (step.share or 0.0) < TARGET:
                break
            found = step.threshold
        return found


@dataclass(frozen=True)
class Calibration:
    """What `CalibrationService.measure` found: the held-out documents, the classifier's
    curves, the neighbours' (none without them) and how often a single neighbour carries the
    contact or type of the document, by its similarity (`votes`: a step per 0.05 from 0.50,
    `0.0` for those below; `named` the neighbours, `right` those carrying it)."""

    examples: int  # confirmed documents (all, held out or not)
    held: int
    classifier: tuple[Curve, ...]
    neighbours: tuple[Curve, ...]
    votes: tuple[Curve, ...]
    searched: int  # held-out documents the similar documents were looked for
    unavailable: int  # of them, where the index, the embeddings or anything else failed
    # Of them, where the signal abstained, by the code of its reason (no names): an uploader
    # gone or inactive, no text, no similar document, a vector of another length.
    abstained: tuple[tuple[str, int], ...] = ()


class NeighboursFailingError(Exception):
    """The similar documents could not be looked for `GIVE_UP` times in a row: the index or the
    embeddings are down, and the rest would only wait for them."""


GIVE_UP = 10
"""Failures in a row of looking for similar documents after which the calibration stops."""

_NOTHING = "nothing"
"""What a confirmed document without a contact or type is: a value a signal names for it is
wrong (the classifier never learns "none", and the judge shows what it names)."""


@dataclass(frozen=True)
class _Truth:
    contact: object
    document_type: object
    topic: object
    tags: frozenset[object] = frozenset()

    def of(self, target: Target) -> object:
        return getattr(self, target.value)


class CalibrationService:
    def __init__(self, classifier: ClassifierService, neighbours: NeighboursSignal | None) -> None:
        self._classifier = classifier
        self._neighbours = neighbours

    async def measure(
        self, progress: Callable[[int, int], None] | None = None
    ) -> Calibration | None:
        """Measure on the confirmed documents; None with too few to hold some out.
        `progress(done, of)` after each held-out document the neighbours were looked for.
        ClassifierError if the classifier cannot learn."""
        held, examples = await self._classifier.held_out()
        if not held:
            return None
        found: list[tuple[_Truth, tuple[Neighbour, ...]]] = []
        unavailable = failing = 0
        abstained: Counter[str] = Counter()
        labelled = [item for item in held if item.example.labelled]
        if self._neighbours is not None:
            for done, item in enumerate(labelled, start=1):
                try:
                    result = await self._neighbours.run(item.document)
                except Exception as error:  # one document's failure costs that document only
                    unavailable += 1
                    failing += 1
                    log.warning(
                        "similar documents not found",
                        extra={"document": str(item.document.id), "error": str(error)},
                    )
                    if failing >= GIVE_UP:
                        raise NeighboursFailingError(
                            f"looking for similar documents failed {failing} times in a row: "
                            f"{error}"
                        ) from error
                else:
                    failing = 0
                    reason = abstained_reason(result.output or {})
                    if reason is not None:
                        abstained[reason.code.value] += 1
                    else:
                        found.append((_truth(item.example), neighbours_view(result.output) or ()))
                if progress is not None:
                    progress(done, len(labelled))
        searched = self._neighbours is not None
        return Calibration(
            examples=examples,
            held=len(held),
            classifier=(
                *(
                    _classifier_curve(held, target)
                    for target in Target
                    if target is not Target.TAGS
                ),
                _classifier_tags(held),
            ),
            neighbours=(
                *(
                    _neighbours_curve(found, target)
                    for target in (Target.CONTACT, Target.DOCUMENT_TYPE, Target.TOPIC)
                ),
                _neighbours_tags(found),
            )
            if searched
            else (),
            votes=tuple(_votes(found, target) for target in (Target.CONTACT, Target.DOCUMENT_TYPE))
            if searched
            else (),
            searched=len(labelled) if searched else 0,
            unavailable=unavailable,
            abstained=tuple(sorted(abstained.items())),
        )


def _truth(example: TrainingExample) -> _Truth:
    """What a person said the document is; one without a contact or type is `_NOTHING` of it
    (a topic is not counted there: the judge names one only under the contact's)."""
    return _Truth(
        _NOTHING if example.contact is None else example.contact,
        _NOTHING if example.document_type is None else example.document_type,
        example.topic,
        frozenset(example.tags),
    )


def _label(example: TrainingExample, target: Target) -> object:
    """What a person said the document is; None where it teaches nothing of `target`."""
    if target is Target.SPACE:
        return example.space
    return _truth(example).of(target) if example.labelled else None


def _best(prediction: Prediction, target: Target) -> tuple[object, float] | None:
    ranking: Sequence[tuple[object, float]] = {
        Target.CONTACT: prediction.contacts,
        Target.DOCUMENT_TYPE: prediction.document_types,
        Target.TOPIC: prediction.topics,
        Target.SPACE: prediction.spaces,
    }[target]
    return (ranking[0][0], ranking[0][1]) if ranking else None


def _classifier_curve(held: Sequence[HeldOut], target: Target) -> Curve:
    """The classifier names its best class from the threshold on (`verdict._top`)."""
    answers = [
        (wanted, _best(item.prediction, target))
        for item in held
        if (wanted := _label(item.example, target)) is not None
    ]
    steps = tuple(
        Step(
            threshold,
            named=sum(1 for _, best in answers if best is not None and best[1] >= threshold),
            right=sum(
                1
                for wanted, best in answers
                if best is not None and best[1] >= threshold and best[0] == wanted
            ),
        )
        for threshold in CLASSIFIER_STEPS
    )
    return Curve(target, len(answers), steps)


def _classifier_tags(held: Sequence[HeldOut]) -> Curve:
    """The classifier names each tag from the threshold on, by its own probability."""
    answers = [(item.example.tags, item.prediction.tags) for item in held if item.example.labelled]
    steps = tuple(
        Step(
            threshold,
            named=sum(1 for _, found in answers for p in found.values() if p >= threshold),
            right=sum(
                1
                for carried, found in answers
                for tag, p in found.items()
                if p >= threshold and tag in carried
            ),
        )
        for threshold in CLASSIFIER_STEPS
    )
    return Curve(Target.TAGS, sum(len(carried) for carried, _ in answers), steps)


def _carried(neighbour: Neighbour, target: Target) -> object:
    """The value a similar document carries; None if it carries none (no vote)."""
    return {
        Target.CONTACT: neighbour.contact,
        Target.DOCUMENT_TYPE: neighbour.document_type,
        Target.TOPIC: neighbour.topic,
    }[target]


def _neighbours_curve(
    found: Sequence[tuple[_Truth, tuple[Neighbour, ...]]], target: Target
) -> Curve:
    """The neighbours at least as similar as each step name the value a majority of them
    carries (two at least, more than half; for a contact, no other carried by two)."""
    answers = [(truth.of(target), near) for truth, near in found if truth.of(target) is not None]
    steps = []
    for least in SIMILARITY_STEPS:
        named = right = 0
        for wanted, near in answers:
            kept = voting(near, least)
            votes = Counter(value for item in kept if (value := _carried(item, target)) is not None)
            value = majority(votes, len(kept), undivided=target is Target.CONTACT)
            if value is not None:
                named += 1
                right += value == wanted
        steps.append(Step(least, named, right))
    return Curve(target, len(answers), tuple(steps))


def _neighbours_tags(found: Sequence[tuple[_Truth, tuple[Neighbour, ...]]]) -> Curve:
    """The neighbours that vote at each step name every tag most of them carry (`most`)."""
    steps = []
    for least in SIMILARITY_STEPS:
        named = right = 0
        for truth, near in found:
            kept = voting(near, least)
            votes = Counter(tag for item in kept for tag in item.tags)
            for tag, count in votes.items():
                if most(count, len(kept)):
                    named += 1
                    right += tag in truth.tags
        steps.append(Step(least, named, right))
    return Curve(Target.TAGS, sum(len(truth.tags) for truth, _ in found), tuple(steps))


def _votes(found: Sequence[tuple[_Truth, tuple[Neighbour, ...]]], target: Target) -> Curve:
    """How often one neighbour carries the held-out document's value of `target`, by its
    similarity: a step per 0.05 from 0.50 up, and one (`0.0`) for those below."""
    counted: Counter[float] = Counter()
    carrying: Counter[float] = Counter()
    tested = 0
    for truth, near in found:
        wanted = truth.of(target)
        if wanted is None:
            continue
        tested += 1
        for item in near:
            step = _step(item.similarity or 0.0)
            counted[step] += 1
            carried = _carried(item, target)
            # Of a document without a contact, one without one carries it too.
            carrying[step] += (_NOTHING if carried is None else carried) == wanted
    return Curve(
        target,
        tested,
        tuple(Step(step, counted[step], carrying[step]) for step in sorted(counted)),
    )


def _step(similarity: float) -> float:
    """The step of 0.05 a similarity falls in, from 0.50 up to 0.95; `0.0` below 0.50."""
    if similarity < 0.5:
        return 0.0
    return min(0.95, int(similarity * 100 + 1e-9) // 5 * 5 / 100)
