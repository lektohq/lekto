"""The vision language model reading pages without being asked, as `LEKTO_VISION_READ` says
(`OcrNode`): `primary` wherever Tesseract read, `fallback` where it read a page poorly or found
no text; never a digital PDF nor a migration. Tesseract's reading stays when the model fails,
and numbers Tesseract read otherwise count as unsure.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

import json
import threading
from collections.abc import Sequence
from datetime import timedelta

import pytest

from lekto.adapters.outbound.memory import FAKE_VISION, FakeOcr, FakePageRenderer, FakeParser
from lekto.composition.container import node_lease, vision_lease
from lekto.core.domain.bulk import BulkAction, BulkKind
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import LanguageModelError
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.locations import Box
from lekto.core.domain.pipeline import Node, NodeResult, NodeRun, Outcome
from lekto.core.domain.reading import OcrOutput, PageReading, PageWords, ReadWord, VisionRead
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.domain.vision_check import CheckedPage, checked
from lekto.core.services import nodes
from lekto.core.services.bulk import BulkService, Selection
from lekto.core.services.nodes import OcrNode, PagesNode, ParseNode
from lekto.core.services.objects import reading_key
from lekto.core.services.pipeline import PipelineService
from tests import builders
from tests.builders import DEFAULT_SETTINGS, SAMPLES, drain, incoming
from tests.unit.services.support import World, ingest

MODEL = {"model": "fake-vlm", "endpoint": "vlm.example:443"}
POOR = PageReading(page=1, words=40, unsure=10)  # a quarter of its words unsure
WELL = PageWords(1, (ReadWord("Rechnung", 96, Box(0.1, 0.1, 0.2, 0.02), 0.02),))


def settings(read: VisionRead) -> dict[str, str]:
    """The settings of a vision language model that reads as `read` says."""
    return {
        "vision_base_url": "https://vlm.example/v1",
        "vision_model": MODEL["model"],
        "vision_read": read.value,
    }


def leases(read: VisionRead) -> tuple[timedelta, timedelta | None]:
    """How long the job of a node is held, and that of an OCR the model may read."""
    configured = builders.service_settings(**settings(read))
    return node_lease(configured), vision_lease(configured)


def pipeline(world: World, ocr: FakeOcr, read: VisionRead) -> PipelineService:
    store = world.object_store
    return world.pipeline(
        {
            Node.OCR: OcrNode(
                store, ocr, read=read, poor_reading=DEFAULT_SETTINGS.ocr_poor_reading_threshold
            ),
            Node.PAGES: PagesNode(store, FakePageRenderer()),
            Node.PARSE: ParseNode(store, FakeParser("Rechnung 4711")),
        },
        ocr=ocr,
        settings=settings(read),
    )


async def last_ocr(world: World, owner: User, document: Document) -> NodeRun:
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    *_, last = (entry for entry in log if entry.node is Node.OCR)
    return last


async def test_primary_reads_every_scan_but_never_a_digital_pdf(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, document = await ingest(world, service)
    assert len(ocr.vision_calls) == 1
    assert not document.processing.vision  # no person asked
    read = await last_ocr(world, owner, document)
    assert read.result.outcome is Outcome.OK
    assert read.result.reasons[0] == because(ReasonCode.VISION_READ_PRIMARY, **MODEL, pages="1")
    logged = OcrOutput.from_json(read.result.output)
    assert logged.vision is not None and logged.vision["why"] == "vision_read_primary"
    assert "vision" not in read.result.input
    # The reading is the model's, and nobody asked for it: a reprocessing follows the setting.
    reading = await service.reading(Actor(owner.id), document.id)
    assert (reading.vision, reading.asked) == (True, False)

    await ingest(world, service, "text.pdf")
    assert len(ocr.vision_calls) == 1


async def test_fallback_reads_where_tesseract_read_a_page_poorly(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, readings=(POOR,), words=(WELL,))
    service = pipeline(world, ocr, VisionRead.FALLBACK)
    owner, document = await ingest(world, service)
    assert len(ocr.vision_calls) == 1
    read = await last_ocr(world, owner, document)
    assert read.result.reasons[0] == because(
        ReasonCode.VISION_READ_POOR, **MODEL, pages="1", poor="1"
    )
    # The log keeps how Tesseract had read the page, beside the model's reading.
    assert read.result.output["tesseract"] == [POOR.to_json()]

    ocr.readings = (PageReading(page=1, words=40, unsure=1),)  # read well
    await ingest(world, service, "photo.jpg")
    assert len(ocr.vision_calls) == 1


async def test_the_log_keeps_tesseract_s_reading_of_the_pages_the_model_read(world: World) -> None:
    """Beside the model's reading of a page stands how Tesseract had read that page; a page
    Tesseract read and the model did not is in the readings of neither."""
    first, second = PageReading(page=1, words=40, unsure=1), PageReading(page=2, words=40, unsure=9)
    model = PageWords(2, WELL.words)
    ocr = FakeOcr(vision=FAKE_VISION, readings=(first, second), vision_words=(model,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, document = await ingest(world, service)
    logged = OcrOutput.from_json((await last_ocr(world, owner, document)).result.output)
    assert [page.page for page in logged.readings] == [2]
    assert logged.tesseract == (second,)


async def test_fallback_reads_where_tesseract_found_no_text(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, readings=(PageReading(page=1, words=0, unsure=0),))
    service = pipeline(world, ocr, VisionRead.FALLBACK)
    owner, document = await ingest(world, service)
    assert len(ocr.vision_calls) == 1
    read = await last_ocr(world, owner, document)
    assert read.result.reasons[0] == because(ReasonCode.VISION_READ_NO_TEXT, **MODEL, pages="1")

    # Marks without a letter or digit are no text either.
    marks = PageWords(1, (ReadWord("|||", 40, Box(0.1, 0.1, 0.2, 0.02), 0.02),))
    ocr.readings, ocr.words = (PageReading(page=1, words=1, unsure=1),), (marks,)
    await ingest(world, service, "photo.jpg")
    assert len(ocr.vision_calls) == 2


async def test_request_reads_only_when_a_person_asks(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, readings=(POOR,), words=(WELL,))
    service = pipeline(world, ocr, VisionRead.REQUEST)
    await ingest(world, service)
    assert ocr.vision_calls == []


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (LanguageModelError("HTTP 502: down"), "HTTP 502: down"),
        (TimeoutError("late"), "late"),
        (TimeoutError(), "timeout"),
        # Whatever fails the run with the model: Tesseract's archive is made already.
        (RuntimeError("ocrmypdf failed with exit code 15"), "ocrmypdf failed with exit code 15"),
        (KeyError(), "KeyError"),
    ],
)
async def test_tesseract_s_reading_stays_when_the_model_fails(
    world: World, error: Exception, detail: str
) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    ocr.vision_error = error
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, document = await ingest(world, service)
    assert len(ocr.vision_calls) == 1
    read = await last_ocr(world, owner, document)
    assert read.result.outcome is Outcome.OK
    assert read.result.reasons[0] == because(ReasonCode.VISION_FAILED, detail=detail)
    assert "vision" not in read.result.output
    # The run went on with Tesseract's words.
    assert document.processing.outcome(Node.PARSE) is Outcome.OK
    kept = json.loads(await world.object_store.get(reading_key(document.id)))
    assert kept["pages"][0]["words"][0]["text"] == "Rechnung"


async def test_never_in_a_migration_but_in_a_later_reprocessing(world: World) -> None:
    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    admin = await world.user(role=Role.ADMIN)
    migrated = await service.receive(
        Actor(admin.id),
        incoming((SAMPLES / "scan.pdf").read_bytes()),
        filename="scan.pdf",
        channel=Channel.MIGRATION,
    )
    await world.drain(service)
    assert not migrated.processing.vision_by_setting
    assert ocr.vision_calls == []

    # A person reprocesses the migrated document: the setting holds.
    again = await service.reprocess_from(Actor(admin.id), migrated.id, Node.OCR)
    assert again.document.processing.vision_by_setting
    await world.drain(service)
    assert len(ocr.vision_calls) == 1


async def test_a_reprocessing_of_many_documents_follows_the_setting(world: World) -> None:
    """The web UI says so before it starts (`readBySetting`); the API does as set."""
    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, first = await ingest(world, service)
    data = (SAMPLES / "photo.jpg").read_bytes()
    second = await service.receive(Actor(owner.id), incoming(data), filename="photo.jpg")
    await world.drain(service)
    assert len(ocr.vision_calls) == 2
    many = BulkService(world.uow, world.clock, world.documents, service, None)
    selection = Selection(ids=(first.id, second.id))
    await many.start(Actor(owner.id), selection, BulkAction(BulkKind.REPROCESS, node=Node.OCR))
    await drain(many)
    await world.drain(service)
    assert len(ocr.vision_calls) == 4


async def test_numbers_tesseract_read_otherwise_count_as_unsure(world: World) -> None:
    box = Box(0.1, 0.3, 0.1, 0.02)
    tesseract = PageWords(1, (*WELL.words, ReadWord("4711", 95, box, 0.02)))
    model = PageWords(
        1, (ReadWord("Rechnung", 100, WELL.words[0].box, 0.02), ReadWord("4741", 100, box, 0.02))
    )
    ocr = FakeOcr(vision=FAKE_VISION, words=(tesseract,), vision_words=(model,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, document = await ingest(world, service)
    read = await last_ocr(world, owner, document)
    assert because(ReasonCode.VISION_DISPUTED, numbers=1) in read.result.reasons
    logged = OcrOutput.from_json(read.result.output)
    assert logged.vision is not None and logged.vision["disputed"] == 1
    (reading,) = logged.readings
    assert reading.unsure == 1
    kept = json.loads(await world.object_store.get(reading_key(document.id)))
    assert [(word["text"], word["confidence"]) for word in kept["pages"][0]["words"]] == [
        ("Rechnung", 100),
        ("4741", 0),
    ]


async def test_numbers_the_model_left_out_are_counted_in_the_log_alone(world: World) -> None:
    """Counted and logged; the document's state stays as it is."""
    total = ReadWord("1.234,56", 95, Box(0.6, 0.3, 0.1, 0.02), 0.02)
    tesseract = PageWords(1, (*WELL.words, total))
    model = PageWords(1, (ReadWord("Rechnung", 100, WELL.words[0].box, 0.02),))
    ocr = FakeOcr(vision=FAKE_VISION, words=(tesseract,), vision_words=(model,))
    service = pipeline(world, ocr, VisionRead.PRIMARY)
    owner, document = await ingest(world, service)
    read = await last_ocr(world, owner, document)
    assert because(ReasonCode.VISION_OMITTED, numbers=1, pages="1") in read.result.reasons
    logged = OcrOutput.from_json(read.result.output)
    assert logged.vision is not None
    assert (logged.vision["disputed"], logged.vision["omitted"]) == (0, 1)
    # Nothing but the log tells of it: the run is as good as one without, no word is unsure.
    assert read.result.outcome is Outcome.OK
    (reading,) = logged.readings
    assert reading.unsure == 0
    kept = json.loads(await world.object_store.get(reading_key(document.id)))
    assert [(word["text"], word["confidence"]) for word in kept["pages"][0]["words"]] == [
        ("Rechnung", 100)
    ]


async def test_the_model_s_words_are_checked_off_the_event_loop(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check compares every number of every page with Tesseract's words there."""
    threads: list[threading.Thread] = []

    def watched(
        vision: Sequence[PageWords], tesseract: Sequence[PageWords]
    ) -> tuple[CheckedPage, ...]:
        threads.append(threading.current_thread())
        return checked(vision, tesseract)

    monkeypatch.setattr(nodes, "checked", watched)
    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    await ingest(world, pipeline(world, ocr, VisionRead.PRIMARY))
    assert len(threads) == 1 and threading.current_thread() not in threads


def watched(world: World, read: VisionRead) -> tuple[PipelineService, list[timedelta]]:
    """A pipeline whose vision model reads as `read` says, and how long the worker holds the
    job of each OCR it runs."""
    held: list[timedelta] = []

    class Watched(OcrNode):
        async def run(self, document: Document) -> NodeResult:
            held.extend(
                job.locked_until - world.clock.now()
                for job in world.database.jobs.values()
                if job.status is JobStatus.RUNNING and job.locked_until is not None
            )
            return await super().run(document)

    ocr = FakeOcr(vision=FAKE_VISION, words=(WELL,))
    service = pipeline(world, ocr, read)
    node = Watched(world.object_store, ocr, read=read, poor_reading=0.08)
    service.replace_executor(Node.OCR, node)
    return service, held


async def test_the_ocr_the_model_may_read_holds_its_job_longer(world: World) -> None:
    fallback, may = watched(world, VisionRead.FALLBACK)
    await ingest(world, fallback, "scan.pdf")
    request, asked_only = watched(world, VisionRead.REQUEST)
    await ingest(world, request, "photo.jpg")
    # Fallback: the model may read, whatever Tesseract does; on request only when a person asks.
    node, vision = leases(VisionRead.FALLBACK)
    assert (may, asked_only) == ([vision], [node])


async def test_the_ocr_of_a_migration_holds_its_job_no_longer(world: World) -> None:
    """The model never reads in the run that migrates a document, so its OCR waits for none;
    in a later reprocessing it may."""
    service, held = watched(world, VisionRead.PRIMARY)
    admin = await world.user(role=Role.ADMIN)
    migrated = await service.receive(
        Actor(admin.id),
        incoming((SAMPLES / "scan.pdf").read_bytes()),
        filename="scan.pdf",
        channel=Channel.MIGRATION,
    )
    await world.drain(service)
    await service.reprocess_from(Actor(admin.id), migrated.id, Node.OCR)
    await world.drain(service)
    assert held == list(leases(VisionRead.PRIMARY))


def test_fallback_needs_the_threshold_of_a_poor_reading(world: World) -> None:
    with pytest.raises(ValueError, match="poor reading threshold"):
        OcrNode(world.object_store, FakeOcr(vision=FAKE_VISION), read=VisionRead.FALLBACK)
