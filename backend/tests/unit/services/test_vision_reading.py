"""Reading a document with the vision language model: only when a person asks, from OCR on,
logged with what was sent; and the advice to ask for it."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FAKE_VISION, FakeOcr, FakePageRenderer, FakeParser
from lekto.adapters.outbound.memory.processing import FAKE_READING, FAKE_VISION_WORDS
from lekto.composition.container import node_lease, vision_lease
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import (
    InvalidTransitionError,
    LanguageModelError,
    NotFoundError,
    UnprocessableDocumentError,
)
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.locations import Box
from lekto.core.domain.pipeline import Lane, Node, NodeResult, NodeRun, Outcome, ProcessingStatus
from lekto.core.domain.reading import PageReading, PageWords, ReadWord, VisionAdvice
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.ports.ocr import OcrResult, VisionPages
from lekto.core.services.nodes import OcrNode, PagesNode, ParseNode
from lekto.core.services.objects import archive_key, exchanges_key, original_key
from lekto.core.services.pipeline import PipelineService
from tests import builders
from tests.builders import Returns
from tests.unit.services.support import World, ingest

MODEL: dict[str, Any] = {
    "vision_base_url": "https://vlm.example/v1",
    "vision_model": FAKE_VISION.model,
}
"""The settings of a vision language model."""


def pipeline(world: World, ocr: FakeOcr, text: str = "Rechnung") -> PipelineService:
    store = world.object_store
    return world.pipeline(
        {
            Node.OCR: OcrNode(store, ocr),
            Node.PAGES: PagesNode(store, FakePageRenderer()),
            Node.PARSE: ParseNode(store, FakeParser(text)),
        },
        ocr=ocr,
    )


async def ocr_runs(world: World, owner: User, document: Document) -> list[NodeRun]:
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    return [entry for entry in log if entry.node is Node.OCR]


async def test_the_model_reads_only_when_a_person_asks(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION)
    service = pipeline(world, ocr)
    owner, document = await ingest(world, service)
    assert (document.processing.vision, ocr.vision_calls) == (False, [])

    asked = (await service.read_with_vision(Actor(owner.id), document.id)).document
    assert asked.processing.vision
    assert asked.processing.run == document.processing.run + 1
    assert asked.processing.status is ProcessingStatus.PROCESSING
    await world.drain(service)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.processing.status is ProcessingStatus.COMPLETED
    assert len(ocr.vision_calls) == 1

    _, read = await ocr_runs(world, owner, document)
    assert read.run == asked.processing.run
    assert read.result.outcome is Outcome.OK
    assert read.result.input == {"original": original_key(document.sha256), "vision": True}
    assert read.result.output == {
        "archive": archive_key(document.id),
        "pages": 1,
        "pdfa": True,
        # Counted from its words, all sure.
        "readings": [PageReading.of(1, FAKE_VISION_WORDS[0].words).to_json()],
        "vision": {
            "model": FAKE_VISION.model,
            "endpoint": FAKE_VISION.endpoint,
            "prompt": "read-fake",
            "calls": 1,
            "why": "vision_read",
            "disputed": 0,
            "omitted": 0,
        },
        # How Tesseract had read the page before.
        "tesseract": [FAKE_READING.to_json()],
        # Per call, as the model nodes log theirs.
        "tokens": [
            {
                "prompt": 1500,
                "completion": 100,
                "usage": {"prompt_tokens": 1500, "completion_tokens": 100},
            }
        ],
    }
    assert read.result.reason == (
        "every page was read by the vision language model "
        f"{FAKE_VISION.model} ({FAKE_VISION.endpoint})"
    )
    assert read.result.model_version == f"fake-ocr 1, vision language model {FAKE_VISION.model}"
    # What was sent is kept like the language model's prompts.
    assert await world.object_store.exists(exchanges_key(document.id, Node.OCR))
    (exchange,) = await world.documents.exchanges(Actor(owner.id), document.id, Node.OCR)
    assert exchange.run == asked.processing.run
    (call,) = exchange.calls
    assert (call.model, call.usage["prompt_tokens"]) == (FAKE_VISION.model, 1500)


async def test_the_model_a_person_asked_reads_pages_with_text_of_their_own(world: World) -> None:
    """Every page (`VisionPages.EVERY`), where by itself it reads only what OCR reads."""
    ocr = FakeOcr(vision=FAKE_VISION)
    service = pipeline(world, ocr)
    owner, document = await ingest(world, service, "text.pdf")
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    assert len(ocr.vision_calls) == 1
    *_, read = await ocr_runs(world, owner, document)
    assert read.result.reasons == (
        because(ReasonCode.VISION_READ, model=FAKE_VISION.model, endpoint=FAKE_VISION.endpoint),
    )
    # Tesseract had read none of its pages.
    assert "tesseract" not in read.result.output


async def test_the_ocr_the_model_reads_holds_its_job_longer(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION)
    held: list[timedelta] = []

    class Watched(OcrNode):
        async def run(self, document: Document) -> NodeResult:
            held.extend(
                job.locked_until - world.clock.now()
                for job in world.jobs_of(status=JobStatus.RUNNING)
                if job.locked_until is not None
            )
            return await super().run(document)

    store = world.object_store
    service = world.pipeline(
        {
            Node.OCR: Watched(store, ocr),
            Node.PAGES: PagesNode(store, FakePageRenderer()),
            Node.PARSE: ParseNode(store, FakeParser("Rechnung")),
        },
        ocr=ocr,
        settings=MODEL,
    )
    owner, document = await ingest(world, service)
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    # Tesseract within the lease of every node, the model with its own.
    settings = builders.service_settings(**MODEL)
    assert held == [node_lease(settings), vision_lease(settings)]


async def test_reprocessing_reads_with_tesseract_again(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION)
    service = pipeline(world, ocr)
    owner, document = await ingest(world, service)
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    again = (await service.reprocess_from(Actor(owner.id), document.id, Node.OCR)).document
    assert not again.processing.vision
    await world.drain(service)
    assert len(ocr.vision_calls) == 1
    *_, last = await ocr_runs(world, owner, document)
    assert "vision" not in last.result.output


class Flaky(FakeOcr):
    """The vision model fails once, then reads."""

    failures = 1

    async def make_archive(
        self, source: Path, target: Path, *, media_type: str, vision: VisionPages = VisionPages.NONE
    ) -> OcrResult:
        if vision is not VisionPages.NONE and self.failures:
            self.failures -= 1
            raise LanguageModelError("HTTP 502: the model is down")
        return await super().make_archive(source, target, media_type=media_type, vision=vision)


async def test_a_retry_after_the_model_failed_asks_it_again(world: World) -> None:
    ocr = Flaky(vision=FAKE_VISION)
    service = pipeline(world, ocr)
    owner, document = await ingest(world, service)
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    world.clock.advance(builders.RETRY.delay)
    await world.drain(service)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.processing.status is ProcessingStatus.COMPLETED
    assert document.processing.vision
    assert len(ocr.vision_calls) == 1
    *_, last = await ocr_runs(world, owner, document)
    assert last.result.input["vision"] is True


class TesseractFails(FakeOcr):
    """Tesseract's run fails with `error`; the model reads."""

    error: Exception = RuntimeError("ocrmypdf failed with exit code 15")

    async def make_archive(
        self, source: Path, target: Path, *, media_type: str, vision: VisionPages = VisionPages.NONE
    ) -> OcrResult:
        if vision is VisionPages.NONE:
            raise self.error
        return await super().make_archive(source, target, media_type=media_type, vision=vision)


async def test_the_model_a_person_asked_reads_where_tesseract_fails(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    """Tesseract reads first, for the check of the model's numbers; the model a person asked
    reads every page and needs none of it, so it reads where Tesseract's run fails too, checked
    by the check sums alone."""
    owner, document = await ingest(world, pipeline(world, FakeOcr(vision=FAKE_VISION)))
    iban = ("DE89", "3704", "0044", "0532", "0130", "01")  # its check sum fails
    words = tuple(
        ReadWord(text, 100, Box(0.1 * index, 0.1, 0.08, 0.02), 0.02)
        for index, text in enumerate(("Rechnung", "12345", *iban))
    )
    ocr = TesseractFails(vision=FAKE_VISION, vision_words=(PageWords(1, words),))
    service = pipeline(world, ocr)
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.processing.status is ProcessingStatus.COMPLETED
    assert len(ocr.vision_calls) == 1
    *_, read = await ocr_runs(world, owner, document)
    assert read.result.outcome is Outcome.OK
    assert read.result.reasons == (
        because(ReasonCode.VISION_READ, model=FAKE_VISION.model, endpoint=FAKE_VISION.endpoint),
        because(ReasonCode.VISION_DISPUTED, numbers=len(iban)),
    )
    # Nothing tells how Tesseract had read the page; the worker's log says why.
    assert "tesseract" not in read.result.output
    (warning,) = (record for record in caplog.records if record.name == "lekto.core.services.nodes")
    assert warning.getMessage().startswith("Tesseract's run failed")
    assert isinstance(warning.exc_info, tuple) and warning.exc_info[1] is ocr.error


async def test_a_file_tesseract_cannot_read_is_not_sent_to_the_model(world: World) -> None:
    owner, document = await ingest(world, pipeline(world, FakeOcr(vision=FAKE_VISION)))
    ocr = TesseractFails(vision=FAKE_VISION)
    ocr.error = UnprocessableDocumentError(because(ReasonCode.FILE_DAMAGED))
    service = pipeline(world, ocr)
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.processing.outcome(Node.OCR) is Outcome.FAILED
    assert ocr.vision_calls == []


async def test_without_a_model_nobody_can_ask_for_it(world: World) -> None:
    service = pipeline(world, FakeOcr())
    owner, document = await ingest(world, service)
    with pytest.raises(InvalidTransitionError, match="no vision language model is configured"):
        await service.read_with_vision(Actor(owner.id), document.id)


async def test_a_model_configured_away_fails_the_ocr(world: World) -> None:
    """Asked for while there was one; the worker that runs the OCR has none."""
    owner, document = await ingest(world, pipeline(world, FakeOcr(vision=FAKE_VISION)))
    await pipeline(world, FakeOcr(vision=FAKE_VISION)).read_with_vision(
        Actor(owner.id), document.id
    )
    without = pipeline(world, FakeOcr())
    await world.drain(without)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.lane is Lane.RED
    *_, last = await ocr_runs(world, owner, document)
    assert last.result.outcome is Outcome.FAILED
    assert last.result.reasons == (because(ReasonCode.VISION_NOT_CONFIGURED),)


async def test_the_owner_and_admins_ask_for_the_model(world: World) -> None:
    service = pipeline(world, FakeOcr(vision=FAKE_VISION))
    _, document = await ingest(world, service)
    stranger = await world.user()
    with pytest.raises(NotFoundError):
        await service.read_with_vision(Actor(stranger.id), document.id)
    with pytest.raises(NotFoundError):
        await service.reading(Actor(stranger.id), document.id)
    admin = await world.user(role=Role.ADMIN)
    assert (await service.read_with_vision(Actor(admin.id), document.id)).document.processing.vision


async def test_no_text_advises_the_model(world: World) -> None:
    service = pipeline(world, FakeOcr(vision=FAKE_VISION), text="")
    owner, document = await ingest(world, service)
    assert document.lane is Lane.RED
    reading = await service.reading(Actor(owner.id), document.id)
    assert reading.advice is VisionAdvice.NO_TEXT
    assert (reading.vision, reading.asked) == (False, False)
    assert (reading.pages, reading.poor) == ((FAKE_READING,), ())
    # Once the model has read it, reading again would change nothing.
    await service.read_with_vision(Actor(owner.id), document.id)
    await world.drain(service)
    after = await service.reading(Actor(owner.id), document.id)
    assert (after.vision, after.asked, after.advice) == (True, True, None)


async def test_nothing_recognised_in_the_text_advises_the_model(world: World) -> None:
    # Most often a photo or a faint scan the OCR read too little of.
    nothing = NodeResult(outcome=Outcome.FAILED, reasons=(because(ReasonCode.NOTHING_RECOGNISED),))
    ocr = FakeOcr(vision=FAKE_VISION)
    service = world.pipeline(
        {
            Node.OCR: OcrNode(world.object_store, ocr),
            Node.PAGES: PagesNode(world.object_store, FakePageRenderer()),
            Node.PARSE: ParseNode(world.object_store, FakeParser("Danke")),
            Node.JUDGE: Returns(nothing),
        },
        ocr=ocr,
    )
    owner, document = await ingest(world, service)
    assert document.lane is Lane.RED
    reading = await service.reading(Actor(owner.id), document.id)
    assert reading.advice is VisionAdvice.NOTHING_RECOGNISED
    # Another failure of the judge is repeated: no advice.
    other = NodeResult(outcome=Outcome.FAILED, reasons=(because(ReasonCode.SIGNAL_DID_NOT_RUN),))
    service = world.pipeline(
        {
            Node.OCR: OcrNode(world.object_store, ocr),
            Node.PAGES: PagesNode(world.object_store, FakePageRenderer()),
            Node.PARSE: ParseNode(world.object_store, FakeParser("Danke")),
            Node.JUDGE: Returns(other),
        },
        ocr=ocr,
    )
    owner, document = await ingest(world, service, "photo.jpg")
    assert document.lane is Lane.RED
    assert (await service.reading(Actor(owner.id), document.id)).advice is None


class PoorAndPlain(FakeOcr):
    """A poorly read page, and an archive that is not PDF/A: the document waits for a person."""

    async def make_archive(
        self, source: Path, target: Path, *, media_type: str, vision: VisionPages = VisionPages.NONE
    ) -> OcrResult:
        await super().make_archive(source, target, media_type=media_type, vision=vision)
        readings = (
            PageReading(page=1, words=40, unsure=2),
            PageReading(page=2, words=50, unsure=9),
        )
        return OcrResult(pages=2, engine="fake-ocr 1", pdfa=False, readings=readings)


async def test_a_poorly_read_page_advises_the_model_while_a_person_must_look(
    world: World,
) -> None:
    service = pipeline(world, PoorAndPlain(vision=FAKE_VISION))
    owner, document = await ingest(world, service)
    assert document.lane is Lane.YELLOW
    reading = await service.reading(Actor(owner.id), document.id)
    assert reading.poor == (2,)
    assert reading.advice is VisionAdvice.POOR_PAGE


async def test_a_green_document_gets_no_advice(world: World) -> None:
    poor = FakeOcr([PageReading(page=1, words=50, unsure=20)], vision=FAKE_VISION)
    service = pipeline(world, poor)
    owner, document = await ingest(world, service)
    assert document.lane is Lane.GREEN
    reading = await service.reading(Actor(owner.id), document.id)
    assert (reading.poor, reading.advice) == ((1,), None)
