"""Calibrating the thresholds (`lekto calibrate`): how often the classifier and the similar
documents name a value of the held-out confirmed documents, and how often rightly, at each
threshold; the report names numbers only."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from lekto.adapters.inbound.evaluation.calibration_report import (
    NONE,
    CalibrationInfo,
    render_calibration,
    suggested_similarity,
)
from lekto.adapters.outbound.memory import (
    BagOfWordsEmbeddings,
    FakeClassifier,
    MemorySearchIndex,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.ids import ContactId, DocumentTypeId, TagId, new_id
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.master_data import Contact
from lekto.core.domain.pipeline import NodeResult, NodeUnavailableError, Outcome
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.search import EmbeddingStamp, IndexDocument
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.domain.verdict import ClassifierThresholds
from lekto.core.ports.classifier import Prediction, TrainingExample
from lekto.core.services.calibration import (
    ENOUGH,
    GIVE_UP,
    Calibration,
    CalibrationService,
    Curve,
    NeighboursFailingError,
    Step,
    Target,
    _step,
)
from lekto.core.services.classification.signals import NeighboursSignal, abstained
from lekto.core.services.classifier import ClassifierService, HeldOut
from lekto.core.services.objects import text_key
from tests import builders
from tests.unit.services.support import World

DIMENSIONS = 256
A, B = ContactId(new_id()), ContactId(new_id())
INVOICE = DocumentTypeId(new_id())
PAID, TAX = TagId(new_id()), TagId(new_id())
NOW = ClassifierThresholds(contact=0.65, document_type=0.7, topic=0.75, space=0.8, tags=0.85)


def held(
    contact: ContactId,
    probability: float,
    wanted: ContactId = A,
    *,
    tags: frozenset[TagId] = frozenset(),
    predicted: Mapping[TagId, float] | None = None,
) -> HeldOut:
    """A held-out document of `wanted` (carrying `tags`) the classifier gives `contact` with
    `probability` (and each tag of `predicted` with its own)."""
    owner = builders.user()
    return HeldOut(
        builders.processed(owner, builders.space(owner)),
        TrainingExample(text="x", contact=wanted, document_type=INVOICE, tags=tags),
        Prediction(
            contacts=((contact, probability),),
            document_types=((INVOICE, 0.99),),
            tags=predicted or {},
        ),
    )


class Held:
    """`ClassifierService.held_out` as given."""

    def __init__(self, items: list[HeldOut], examples: int = 100) -> None:
        self.items, self.examples = items, examples

    async def held_out(self) -> tuple[list[HeldOut], int]:
        return self.items, self.examples


class Near:
    """`NeighboursSignal.run`: the similar documents of each document, in turn; `None` for an
    index that does not answer, `{}` for an abstention."""

    def __init__(
        self,
        answers: Sequence[Sequence[tuple[ContactId | None, float]] | JsonObject | None],
        tags: Sequence[TagId] = (),
    ) -> None:
        self.answers = list(answers)
        self.tags: list[JsonValue] = [str(tag) for tag in tags]  # every similar one carries them

    async def run(self, document: Document) -> NodeResult:
        answer = self.answers.pop(0)
        if answer is None:
            raise NodeUnavailableError(NodeResult(outcome=Outcome.OK, output={}))
        if isinstance(answer, Mapping):
            return NodeResult(outcome=Outcome.OK, output=answer)
        return NodeResult(
            outcome=Outcome.OK,
            output={
                "neighbours": [
                    {
                        "document_id": str(new_id()),
                        "score": score,
                        "contact_id": None if contact is None else str(contact),
                        "document_type_id": str(INVOICE),
                        "tag_ids": self.tags,
                    }
                    for contact, score in answer
                ]
            },
        )


async def measure(items: list[HeldOut], near: Near | None = None) -> Calibration:
    service = CalibrationService(Held(items), near)  # type: ignore[arg-type]
    found = await service.measure()
    assert found is not None
    return found


def curve(found: tuple[Curve, ...], target: Target) -> Curve:
    return next(item for item in found if item.target is target)


def step(found: Curve, threshold: float) -> tuple[int, int]:
    item = next(item for item in found.steps if item.threshold == threshold)
    return item.named, item.right


async def test_the_classifier_names_its_best_class_from_each_threshold() -> None:
    found = await measure([held(A, 0.55), held(B, 0.65), held(A, 0.9), held(A, 0.95, wanted=B)])
    contact = curve(found.classifier, Target.CONTACT)
    assert contact.tested == 4
    assert step(contact, 0.5) == (4, 2)
    assert step(contact, 0.6) == (3, 1)
    assert step(contact, 0.7) == (2, 1)
    assert step(contact, 0.95) == (1, 0)
    # Without a topic or a space, nothing is tested of them.
    assert curve(found.classifier, Target.TOPIC).tested == 0
    assert found.neighbours == () and found.votes == () and found.searched == 0


async def test_a_document_of_which_only_the_space_was_decided_teaches_only_the_space() -> None:
    item = held(A, 0.9)
    only_space = replace(
        item,
        example=replace(item.example, labelled=False, space="own"),
        prediction=replace(item.prediction, spaces=(("own", 0.9),)),
    )
    found = await measure([only_space])
    assert curve(found.classifier, Target.CONTACT).tested == 0
    assert step(curve(found.classifier, Target.SPACE), 0.8) == (1, 1)


async def test_the_neighbours_name_by_majority_among_those_similar_enough() -> None:
    """Three of five carry the contact: a majority; from 0.80 on two of the three left, still
    one; from 0.90 on one alone names nothing."""
    near = Near(
        [
            [(A, 0.92), (A, 0.85), (B, 0.81), (A, 0.6), (None, 0.4)],
            # Two contacts carried by two each: the neighbours name no contact.
            [(A, 0.9), (A, 0.9), (B, 0.9), (B, 0.9), (None, 0.9)],
            None,  # the index did not answer
            abstained(because(ReasonCode.NO_SIMILAR)).output,
        ]
    )
    found = await measure([held(A, 0.9) for _ in range(4)], near)
    contact = curve(found.neighbours, Target.CONTACT)
    assert contact.tested == 2
    assert step(contact, 0.0) == (1, 1)
    assert step(contact, 0.8) == (1, 1)
    assert step(contact, 0.9) == (0, 0)
    # The type, carried by all: named while two are left, rightly.
    kind = curve(found.neighbours, Target.DOCUMENT_TYPE)
    assert step(kind, 0.85) == (2, 2)
    assert step(kind, 0.9) == (1, 1)
    assert step(kind, 0.95) == (0, 0)
    assert (found.searched, found.unavailable) == (4, 1)
    assert found.abstained == (("no_similar", 1),)
    votes = {item.threshold: (item.named, item.right) for item in found.votes[0].steps}
    assert votes == {0.0: (1, 0), 0.6: (1, 1), 0.8: (1, 0), 0.85: (1, 1), 0.9: (6, 3)}


async def test_what_a_signal_names_for_a_document_without_a_contact_is_wrong() -> None:
    """The classifier never learns "none": what it names for a letter without a contact is
    wrong, and so is the similar documents' majority; one of them without a contact agrees."""
    item = held(A, 0.9)
    without = replace(item, example=replace(item.example, contact=None))
    near = Near([[(A, 0.9), (A, 0.9), (None, 0.9)]])
    found = await measure([without], near)
    assert step(curve(found.classifier, Target.CONTACT), 0.9) == (1, 0)
    assert step(curve(found.neighbours, Target.CONTACT), 0.0) == (1, 0)
    votes = {item.threshold: (item.named, item.right) for item in found.votes[0].steps}
    assert votes == {0.9: (3, 1)}


async def test_the_search_stops_when_it_keeps_failing() -> None:
    """One failure costs one document; ten in a row stop the calibration, the index or the
    embeddings being down."""
    near = Near([None, [(A, 0.9), (A, 0.9)], *[None] * GIVE_UP])
    with pytest.raises(NeighboursFailingError, match="10 times in a row"):
        await measure([held(A, 0.9) for _ in range(GIVE_UP + 2)], near)


@pytest.mark.parametrize(
    ("similarity", "expected"),
    [(0.0, 0.0), (0.4999, 0.0), (0.5, 0.5), (0.549, 0.5), (0.55, 0.55), (0.8499, 0.8), (1.0, 0.95)],
)
def test_a_similarity_falls_in_its_step(similarity: float, expected: float) -> None:
    assert _step(similarity) == expected


async def test_the_classifier_names_each_tag_from_each_threshold() -> None:
    """Tags count one by one: three carried, four named at 0.60 (one wrongly), from 0.90 on
    only the one most sure."""
    found = await measure(
        [
            held(A, 0.9, tags=frozenset({PAID, TAX}), predicted={PAID: 0.95, TAX: 0.6}),
            held(A, 0.9, tags=frozenset({PAID}), predicted={PAID: 0.7, TAX: 0.65}),
        ]
    )
    tags = curve(found.classifier, Target.TAGS)
    assert tags.tested == 3
    assert step(tags, 0.6) == (4, 3)
    assert step(tags, 0.65) == (3, 2)
    assert step(tags, 0.7) == (2, 2)
    assert step(tags, 0.9) == (1, 1)


async def test_the_neighbours_name_each_tag_most_of_them_carry() -> None:
    """All similar documents carry both tags: the first letter carries one of them; the second,
    whose neighbours are less similar, both. From 0.90 on one neighbour alone names nothing."""
    near = Near([[(A, 0.95), (A, 0.9)], [(A, 0.85), (A, 0.85)]], tags=(PAID, TAX))
    found = await measure(
        [held(A, 0.9, tags=frozenset({PAID})), held(A, 0.9, tags=frozenset({PAID, TAX}))], near
    )
    tags = curve(found.neighbours, Target.TAGS)
    assert tags.tested == 3
    assert step(tags, 0.0) == (4, 3)
    assert step(tags, 0.9) == (2, 1)
    assert step(tags, 0.95) == (0, 0)


def test_the_lowest_threshold_from_which_on_enough_is_right() -> None:
    """Steps naming too few do not count; a step below the target ends the search."""
    many = ENOUGH * 10
    steps = (
        Step(0.5, many, many - 20),  # 90 %
        Step(0.6, many, many - 3),  # 98.5 %
        Step(0.7, many - 50, many - 51),  # 99.3 %
        Step(0.8, ENOUGH - 1, 0),  # too few to tell
    )
    assert Curve(Target.CONTACT, many, steps).suggested == 0.6
    worse = (*steps[:2], Step(0.7, many, many - 10), steps[3])
    assert Curve(Target.CONTACT, many, worse).suggested is None
    assert Curve(Target.CONTACT, 0, ()).suggested is None


def test_one_least_similarity_serves_all_the_neighbours_name() -> None:
    """The highest of the lowest calibrated ones of contact, topic and tags; the type, which
    they do not name, counts for nothing, nor does what they name too seldom to tell."""
    many = ENOUGH * 10
    right = (Step(0.6, many, many - 10), Step(0.7, many, many))
    contact = Curve(Target.CONTACT, many, (Step(0.6, many, many),))
    topic = Curve(Target.TOPIC, many, right)
    tags = Curve(Target.TAGS, many, (Step(0.5, many, many),))
    kind = Curve(Target.DOCUMENT_TYPE, many, (Step(0.9, many, 0),))
    assert suggested_similarity((contact, kind, topic, tags)) == 0.7
    # A topic never right blocks it; one too seldom named to tell does not.
    never = replace(topic, steps=(Step(0.6, many, 0),))
    assert suggested_similarity((contact, never, tags)) is None
    assert suggested_similarity((contact, replace(topic, steps=()), tags)) == 0.6


async def test_the_report_names_numbers_and_the_suggestions() -> None:
    """Twenty right with 0.90, five wrong with 0.55: calibrated from 0.60 on; their similar
    documents, wrong up to 0.65: from 0.70 on. Each carries the tag both name rightly."""
    paid = frozenset({PAID})
    items = [held(A, 0.9, tags=paid, predicted={PAID: 0.9}) for _ in range(ENOUGH)] + [
        held(B, 0.55, tags=paid, predicted={PAID: 0.9}) for _ in range(5)
    ]
    near = Near([[(A, 0.9), (A, 0.85)]] * ENOUGH + [[(B, 0.7), (B, 0.65)]] * 5, tags=(PAID,))
    info = CalibrationInfo(
        at=datetime(2026, 12, 3, 20, 0, tzinfo=UTC),
        method="fake",
        classifier=NOW,
        neighbours=5,
        min_similarity=0.85,
    )
    report = render_calibration(await measure(items, near), info)
    assert "- `LEKTO_CLASSIFIER_CONTACT_THRESHOLD` now 0.65, suggested **0.60**." in report
    assert "- `LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD` now 0.70, suggested **0.50**." in report
    assert "- `LEKTO_CLASSIFIER_TOPIC_THRESHOLD` now 0.75, suggested none: too few" in report
    assert "- `LEKTO_CLASSIFIER_TAG_THRESHOLD` now 0.85, suggested **0.50**." in report
    assert (
        f"| 0.55 | 25 (100%) · 20 (80.0%) | 25 (100%) · 25 (100.0%) | {NONE} | {NONE} | "
        "25 (100%) · 25 (100.0%) |"
    ) in report
    assert "| Lowest at 98% | 0.60 | 0.50 |" in report
    assert "`LEKTO_NEIGHBOURS_MIN_SIMILARITY` now 0.85, suggested **0.70**" in report
    assert "| none | 25 (100%) · 20 (80.0%) | 25 (100%) · 25 (100.0%) |" in report
    assert "| 0.65 to 0.70 | 5 · 0 (0%) | 5 · 5 (100%) |" in report
    without = render_calibration(await measure(items), replace(info, neighbours=0))
    assert "Not measured" in without


async def test_the_report_suggests_the_least_similarity_of_what_the_neighbours_name() -> None:
    """Contact and tags right from 0.70 on, no topic to tell by: the type, wrong throughout,
    does not hold the suggestion back; tags wrong throughout do."""
    paid = frozenset({PAID})
    items = [held(A, 0.9, tags=paid) for _ in range(ENOUGH)] + [
        held(A, 0.9, wanted=B) for _ in range(5)
    ]
    near = Near([[(A, 0.9), (A, 0.85)]] * ENOUGH + [[(A, 0.7), (A, 0.65)]] * 5, tags=(PAID,))
    found = await measure(items, near)
    found = replace(
        found,
        neighbours=tuple(
            replace(item, steps=tuple(replace(step, right=0) for step in item.steps))
            if item.target is Target.DOCUMENT_TYPE
            else item
            for item in found.neighbours
        ),
    )
    info = CalibrationInfo(
        at=datetime(2026, 12, 3, tzinfo=UTC),
        method="x",
        classifier=NOW,
        neighbours=5,
        min_similarity=0.85,
    )
    report = render_calibration(found, info)
    assert "`LEKTO_NEIGHBOURS_MIN_SIMILARITY` now 0.85, suggested **0.70**" in report
    wrong = replace(
        found,
        neighbours=tuple(
            replace(item, steps=tuple(replace(step, right=0) for step in item.steps))
            if item.target is Target.TAGS
            else item
            for item in found.neighbours
        ),
    )
    assert "`LEKTO_NEIGHBOURS_MIN_SIMILARITY` now 0.85, suggested none" in render_calibration(
        wrong, info
    )


# --- held out by the classifier service -----------------------------------------------------


async def confirmed(
    world: World,
    contact: Contact,
    text: str,
    owner: User | None = None,
    space: Space | None = None,
) -> Document:
    owner = owner or await world.user()
    space = space or await world.personal_space(owner)
    document = builders.processed(owner, space, content=text)
    document.apply_changes(DocumentChanges(contact_id=contact.id), {}, world.clock.now())
    document.mark_confirmed(world.clock.now())
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    await world.object_store.put(text_key(document.id), text.encode(), content_type="text/markdown")
    return document


@pytest.mark.parametrize("count", [49, 60])
async def test_every_fifth_is_held_out_and_nothing_is_stored(world: World, count: int) -> None:
    utility = Contact.create(name="Muster Stadtwerke", now=builders.NOW)
    bank = Contact.create(name="Muster Bank", now=builders.NOW)
    async with world.uow() as uow:
        await uow.contacts.add(utility)
        await uow.contacts.add(bank)
        await uow.commit()
    for index in range(count):
        contact = utility if index % 2 else bank
        await confirmed(world, contact, f"{contact.name} Rechnung Kundennummer {index}")
    classifier = ClassifierService(
        world.uow, world.object_store, world.clock, FakeClassifier(), builders.CLASSIFIER
    )
    items, examples = await classifier.held_out()
    assert examples == count
    assert len(items) == (0 if count < 50 else 12)
    assert all(item.prediction.contacts[0][0] == item.example.contact for item in items)
    async with world.uow() as uow:
        assert await uow.classifier_models.latest() is None


async def test_the_real_signal_looks_for_each_held_out_document_s_neighbours(world: World) -> None:
    """Sixty letters, indexed: each held-out one finds four others of its uploader; two whose
    uploader is deactivated abstain, counted by their reason."""
    owner, gone = await world.user(), await world.user()
    space = await world.personal_space(owner)
    utility = Contact.create(name="Muster Stadtwerke", now=builders.NOW)
    async with world.uow() as uow:
        await uow.contacts.add(utility)
        await uow.commit()
    embeddings = BagOfWordsEmbeddings(dimensions=DIMENSIONS)
    index = MemorySearchIndex(dimensions=DIMENSIONS)
    letters = []
    for number in range(60):
        text = f"Muster Stadtwerke Abschlag Strom Zählerstand {number}"
        document = await confirmed(world, utility, text, owner, space)
        letters.append(document)
        (vector,) = (await embeddings.embed([text])).vectors
        await index.upsert(
            [
                IndexDocument(
                    id=document.id,
                    version=1,
                    space_id=document.space_id,
                    lane=document.lane,
                    title=document.title,
                    filename="scan.pdf",
                    created_at=builders.NOW,
                    contact_id=document.contact_id,
                    confirmed=True,
                    vectors=(tuple(vector),),
                    embedding=EmbeddingStamp(embeddings.model, "x"),
                )
            ]
        )
    # Two of those held out (every fifth by id), uploaded by the one deactivated.
    async with world.uow() as uow:
        for document in sorted(letters, key=lambda item: item.id)[:10:5]:
            await uow.documents.update(replace(document, uploaded_by=gone.id))
        await uow.users.update(replace(await uow.users.get(gone.id), active=False))
        await uow.commit()
    classifier = ClassifierService(
        world.uow, world.object_store, world.clock, FakeClassifier(), builders.CLASSIFIER
    )
    signal = NeighboursSignal(
        world.uow,
        world.object_store,
        index,
        embeddings,
        replace(builders.NEIGHBOURS, dimensions=DIMENSIONS, count=4),
    )
    found = await CalibrationService(classifier, signal).measure()
    assert found is not None
    assert (found.searched, found.unavailable) == (12, 0)
    assert found.abstained == (("no_uploader", 2),)
    contact = curve(found.neighbours, Target.CONTACT)
    assert contact.tested > 0
    assert step(contact, 0.0) == (contact.tested, contact.tested)
