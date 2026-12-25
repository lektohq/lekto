"""What the composition builds from the settings: the container's adapters and the services.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import importlib
import inspect
import json
import pkgutil
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import MISSING, fields, is_dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any

import httpx2
import pytest

from lekto.adapters.inbound.rest.paths import MCP_PATH
from lekto.adapters.inbound.services import Services
from lekto.adapters.outbound.anthropic import AnthropicLanguageModel
from lekto.adapters.outbound.crypto import Argon2PasswordHasher, PyotpTotp
from lekto.adapters.outbound.filesystem import FilesystemObjectStore
from lekto.adapters.outbound.http_client.resolver import system_resolver
from lekto.adapters.outbound.logos import HttpLogoFetcher
from lekto.adapters.outbound.meilisearch import MeilisearchIndex
from lekto.adapters.outbound.memory import (
    FakeLogoFetcher,
    FakeOcr,
    FakeParser,
    ManualClock,
    MemoryFolderFiles,
    MemoryMailServer,
)
from lekto.adapters.outbound.memory.oidc import FakeOidcProvider
from lekto.adapters.outbound.ocrmypdf import OcrmypdfEngine
from lekto.adapters.outbound.ocrmypdf import engine as ocrmypdf_engine
from lekto.adapters.outbound.ocrmypdf.vision import CONFIG_ENV
from lekto.adapters.outbound.oidc import AuthlibOidcProvider
from lekto.adapters.outbound.openai_compat import OpenAiCompatEmbeddings, OpenAiCompatLanguageModel
from lekto.adapters.outbound.pdfium import LayoutParser
from lekto.adapters.outbound.pillow import PillowImageNormaliser
from lekto.adapters.outbound.regex.matcher import RegexPatternMatcher
from lekto.adapters.outbound.s3 import S3ObjectStore
from lekto.adapters.outbound.sql import Database, SqlEventBus, SqlUnitOfWorkFactory, migrate
from lekto.adapters.outbound.system import Completed, SystemClock
from lekto.adapters.outbound.weasyprint import WeasyPrintMailRenderer
from lekto.adapters.outbound.webpush.sender import WebPushSender, new_private_key
from lekto.composition import container
from lekto.composition.api import api_context, build_app, health_checks
from lekto.composition.container import (
    USER_AGENT,
    Closer,
    Opened,
    Persistence,
    build_container,
    build_memory_container,
    build_services,
)
from lekto.composition.settings import Settings
from lekto.composition.worker import build_worker
from lekto.core import services as core_services
from lekto.core.domain import media_types
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.events import DocumentReceived, DomainEvent, LaneChanged, ReviewRequired
from lekto.core.domain.identifiers import FREE_MAIL, IdentifierKind, normalise_identifier
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import IntakeFolderChanges
from lekto.core.domain.jobs import WORK_LEASE_MARGIN, RetryPolicy
from lekto.core.domain.mail import MailboxChanges
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.reading import VisionRead
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    ConditionField,
    Operator,
    Rule,
    RuleDefinition,
    RuleScope,
    SetTitle,
    Trigger,
)
from lekto.core.domain.templates import TemplateValue
from lekto.core.domain.users import Role, User
from lekto.core.domain.verdict import ClassifierThresholds
from lekto.core.ports.ocr import VisionModel, VisionPages
from lekto.core.services.classification.nodes import (
    MOST_MODEL_CALLS,
    ClassificationPolicy,
)
from lekto.core.services.indexing import INDEX_ROUNDS
from lekto.core.services.nodes import OcrNode, ParseNode
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.rules.nodes import ApplyRulesNode
from tests import builders, mails
from tests.builders import NOW, SAMPLES, ZONE, incoming, service_settings
from tests.conditions import all_, cond
from tests.contracts.language_model import REQUEST


def settings(**values: Any) -> Settings:
    return Settings(**{"secret_key": builders.SECRET_KEY, **values})


async def _no_op() -> None:
    pass


def fake_persistence(_: Settings) -> Persistence:
    return Persistence(
        unit_of_work=object,  # type: ignore[arg-type]
        event_bus=object(),  # type: ignore[arg-type]
        wakeup=object(),  # type: ignore[arg-type]
        close=_no_op,
    )


@pytest.fixture
def offline_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    """No database, OCR program or parser: the container builds without them."""
    monkeypatch.setitem(container.PERSISTENCE, "sqlite", fake_persistence)
    monkeypatch.setitem(container.OCR_ENGINES, "ocrmypdf", lambda _: FakeOcr())
    monkeypatch.setitem(container.PARSERS, "layout", lambda _: FakeParser())


type Run = tuple[list[str], timedelta, dict[str, str]]


class OcrRuns:
    """Stands in for OCRmyPDF's process: keeps the command line, time limit, environment and
    memory limit of each run and fails it, so the engine stops there."""

    def __init__(self) -> None:
        self.runs: list[Run] = []
        self.memory: list[int | None] = []
        self.keys: list[str] = []

    async def __call__(
        self,
        args: Sequence[str],
        *,
        timeout: timedelta,
        env: dict[str, str] | None = None,
        tail: int = 0,
        memory: int | None = None,
    ) -> Completed:
        self.runs.append((list(args), timeout, env or {}))
        self.memory.append(memory)
        config = json.loads((env or {}).get(CONFIG_ENV, "{}"))
        if "key_file" in config:  # the folder goes after the run: read it while it stands
            self.keys.append(Path(config["key_file"]).read_text(encoding="utf-8"))
        return Completed(returncode=15, stdout="", stderr="stopped by the test")


@pytest.fixture
def ocr_runs(monkeypatch: pytest.MonkeyPatch) -> OcrRuns:
    runs = OcrRuns()
    monkeypatch.setattr(ocrmypdf_engine, "run_process", runs)
    return runs


async def first_run(
    ocr: OcrmypdfEngine, runs: OcrRuns, tmp_path: Path, *, vision: VisionPages = VisionPages.NONE
) -> Run:
    """How `ocr` starts OCRmyPDF for a scan."""
    with pytest.raises(RuntimeError, match="exit code 15"):
        await ocr.make_archive(
            SAMPLES / "scan.pdf",
            tmp_path / "archive.pdf",
            media_type=media_types.PDF,
            vision=vision,
        )
    (run,) = runs.runs
    return run


class Network:
    """Instead of the network, for every HTTP client built while it is installed (`network`):
    keeps each request and answers as a model endpoint or Meilisearch would."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.path.endswith("/chat/completions"):
            return httpx2.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
        if request.url.path.endswith("/embeddings"):
            return httpx2.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})
        if request.url.path.endswith("/messages"):
            content = [{"type": "text", "text": "{}"}]
            return httpx2.Response(200, json={"content": content, "stop_reason": "end_turn"})
        return httpx2.Response(200, json={"taskUid": 1, "status": "succeeded"})


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> Network:
    network = Network()

    class Offline(httpx2.AsyncClient):
        def __init__(self, **options: Any) -> None:
            super().__init__(**{**options, "transport": httpx2.MockTransport(network.answer)})

    monkeypatch.setattr(httpx2, "AsyncClient", Offline)
    return network


def body_of(request: httpx2.Request) -> Any:
    return json.loads(request.content)


def timeout_of(request: httpx2.Request) -> float:
    """The read timeout of the client that sent `request`, in seconds."""
    timeout: float = request.extensions["timeout"]["read"]
    return timeout


def test_a_missing_adapter_is_a_key_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """An adapter missing from its table raises KeyError with its name."""
    monkeypatch.setitem(container.PERSISTENCE, "sqlite", fake_persistence)
    monkeypatch.delitem(container.OBJECT_STORES, "filesystem")
    with pytest.raises(KeyError, match="filesystem"):
        build_container(settings())


def test_the_database_type_selects_the_sql_adapter(tmp_path: Path) -> None:
    for configured in (
        settings(db_sqlite_path=tmp_path / "lekto.db"),
        settings(db_type="postgres", db_host="h", db_name="n", db_user="u", db_password="p"),
    ):
        persistence = container.PERSISTENCE[configured.db_type](configured)
        assert isinstance(persistence.unit_of_work, SqlUnitOfWorkFactory)
        assert isinstance(persistence.event_bus, SqlEventBus)
    assert list(tmp_path.iterdir()) == []  # nothing is created before `migrate`


def test_the_storage_type_selects_the_object_store(tmp_path: Path) -> None:
    filesystem = container.OBJECT_STORES["filesystem"](settings(storage_path=tmp_path / "o"))
    assert isinstance(filesystem.adapter, FilesystemObjectStore)
    assert filesystem.close is None  # it holds nothing
    s3 = container.OBJECT_STORES["s3"](
        settings(
            storage_type="s3",
            storage_s3_endpoint_url="http://garage:3900",
            storage_s3_bucket="b",
            storage_s3_access_key_id="k",
            storage_s3_secret_access_key="s",
        )
    )
    assert isinstance(s3.adapter, S3ObjectStore)
    assert s3.close == s3.adapter.aclose
    assert list(tmp_path.iterdir()) == []  # directories are created on the first write


def test_each_port_is_checked_in_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(container.PERSISTENCE, "sqlite", fake_persistence)
    monkeypatch.delitem(container.OCR_ENGINES, "ocrmypdf")
    monkeypatch.delitem(container.PARSERS, "layout")
    with pytest.raises(KeyError, match="ocrmypdf"):
        build_container(settings())
    monkeypatch.setitem(container.OCR_ENGINES, "ocrmypdf", lambda _: object())
    with pytest.raises(KeyError, match="layout"):
        build_container(settings())


async def test_processing_adapters_follow_the_settings(tmp_path: Path, ocr_runs: OcrRuns) -> None:
    configured = settings(
        ocr_languages="deu+eng+fra",
        ocr_timeout="120",
        worker_max_child_memory="1GiB",
        storage_path=tmp_path,
    )
    ocr = container.OCR_ENGINES["ocrmypdf"](configured)
    assert isinstance(ocr, OcrmypdfEngine)
    assert ocr.vision is None
    command, timeout, _ = await first_run(ocr, ocr_runs, tmp_path)
    assert command[command.index("--language") + 1] == "deu+eng+fra"
    assert timeout == timedelta(minutes=2)
    assert ocr_runs.memory[-1] == 1024**3
    assert isinstance(container.PARSERS["layout"](configured), LayoutParser)


async def test_the_vision_model_s_api_and_effort_go_to_ocrmypdf_s_plugin(
    tmp_path: Path, ocr_runs: OcrRuns
) -> None:
    configured = settings(
        vision_type="anthropic",
        vision_base_url="https://api.anthropic.com/v1",
        vision_model="claude-sonnet-5-5",
        vision_anthropic_effort="low",
    )
    ocr = container.OCR_ENGINES["ocrmypdf"](configured)
    assert isinstance(ocr, OcrmypdfEngine)
    _, _, environment = await first_run(ocr, ocr_runs, tmp_path, vision=VisionPages.EVERY)
    config = json.loads(environment[CONFIG_ENV])
    assert (config["type"], config["effort"]) == ("anthropic", "low")


async def test_a_vision_model_reads_pages_when_configured(
    tmp_path: Path, ocr_runs: OcrRuns, monkeypatch: pytest.MonkeyPatch
) -> None:
    configured = settings(
        vision_base_url="https://user:pw@chat.example/api",
        vision_model="claude-sonnet",
        vision_api_key="vlm-key",
        vision_timeout="600",
    )
    ocr = container.OCR_ENGINES["ocrmypdf"](configured)
    assert isinstance(ocr, OcrmypdfEngine)
    assert ocr.vision == VisionModel(model="claude-sonnet", endpoint="chat.example")
    _, timeout, environment = await first_run(ocr, ocr_runs, tmp_path, vision=VisionPages.EVERY)
    assert all("vlm-key" not in value for value in environment.values())
    assert ocr_runs.keys == ["vlm-key"]  # the plugin reads it from the file the config names
    config = json.loads(environment[CONFIG_ENV])
    assert config["timeout"] == 300  # seconds for one page
    assert (config["type"], config["effort"]) == ("openai-compatible", None)
    assert timeout == timedelta(minutes=10)  # for the whole document
    # Reading a document with the model may take longer than OCR: that OCR holds its job
    # longer, every other node as before.
    # The model's signal may ask four times (proposal and facts, each once more): 4 times 5 min,
    # and read the PDF once more (10 min).
    longest = MOST_MODEL_CALLS * timedelta(minutes=5) + timedelta(minutes=10)
    assert container.node_lease(configured) == longest + WORK_LEASE_MARGIN
    # Tesseract first (10 min), then the model (10 min), each after reading the PDF (10 min).
    assert container.vision_lease(configured) == timedelta(minutes=40) + WORK_LEASE_MARGIN
    quick = settings(
        vision_base_url="https://chat.example/api",
        vision_model="m",
        vision_timeout="60",
        ocr_timeout="60",
        pdf_timeout="60",
    )
    assert container.vision_lease(quick) is None  # no longer than the others
    slow = settings(
        vision_base_url="https://chat.example/api", vision_model="m", vision_timeout="2400"
    )
    assert container.node_lease(slow) == longest + WORK_LEASE_MARGIN
    # With page images a model node may ask once more, where the endpoint refused them.
    images = settings(llm_page_images=2)
    once_more = longest + timedelta(minutes=5)
    assert container.node_lease(images) == once_more + WORK_LEASE_MARGIN
    assert container.vision_lease(slow) == timedelta(minutes=70) + WORK_LEASE_MARGIN
    made = pipeline_made(monkeypatch, slow)
    assert made["vision_lease"] == timedelta(minutes=70) + WORK_LEASE_MARGIN
    assert made["vision_read"] is VisionRead.REQUEST
    fallback = settings(
        vision_base_url="https://chat.example/api", vision_model="m", vision_read="fallback"
    )
    assert pipeline_made(monkeypatch, fallback)["vision_read"] is VisionRead.FALLBACK
    assert container.vision_lease(settings()) is None  # no vision model


def test_the_ocr_node_has_the_model_read_as_set() -> None:
    configured = settings(
        vision_base_url="https://chat.example/api",
        vision_model="m",
        vision_read="fallback",
        ocr_poor_reading_threshold="0.2",
    )
    node = build_services(build_memory_container(), configured).pipeline.executor(Node.OCR)
    assert isinstance(node, OcrNode)
    assert (node._read, node._poor_reading) == (VisionRead.FALLBACK, 0.2)
    unset = build_services(build_memory_container(), settings()).pipeline.executor(Node.OCR)
    assert isinstance(unset, OcrNode) and unset._read is VisionRead.REQUEST


def pipeline_made(monkeypatch: pytest.MonkeyPatch, configured: Settings) -> dict[str, Any]:
    """What `build_services` gives the pipeline of `configured`, by name."""
    made: dict[str, Any] = {}

    def pipeline(*args: Any, **named: Any) -> Any:
        made.update(named)
        return PipelineService(*args, **named)

    with monkeypatch.context() as patched:
        patched.setattr("lekto.composition.container.PipelineService", pipeline)
        build_services(build_memory_container(), configured)
    return made


def test_services_take_their_tuning_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = settings(
        pipeline_max_attempts="5",
        pipeline_retry_delay="10",
        ocr_timeout="300",
        llm_timeout="100",
        pdf_timeout="60",
        cleanup_interval="60",
        cleanup_retention="P1D",
    )
    made = pipeline_made(monkeypatch, configured)
    assert made["retry"] == RetryPolicy(max_attempts=5, delay=timedelta(seconds=10))
    # The model's signal may ask four times: 4 times 100 s beyond the OCR's 300 s; a node may
    # read a PDF besides (60 s).
    asking = MOST_MODEL_CALLS * timedelta(seconds=100)
    assert asking > timedelta(seconds=300)
    assert made["lease"] == asking + timedelta(seconds=60) + WORK_LEASE_MARGIN
    longer = pipeline_made(monkeypatch, settings(llm_timeout="400"))
    assert longer["lease"] == (
        MOST_MODEL_CALLS * timedelta(seconds=400) + timedelta(seconds=600) + WORK_LEASE_MARGIN
    )
    services = build_services(build_memory_container(), configured)
    pipeline = services.pipeline
    assert isinstance(pipeline.executor(Node.OCR), OcrNode)
    assert isinstance(pipeline.executor(Node.PARSE), ParseNode)
    maintenance = services.maintenance
    assert (maintenance.interval, maintenance.retention) == (
        timedelta(minutes=1),
        timedelta(days=1),
    )


async def test_closing_runs_every_closer_in_reverse_order() -> None:
    closed: list[str] = []

    def closer(name: str, fail: bool = False) -> Closer:
        async def close() -> None:
            closed.append(name)
            if fail:
                raise RuntimeError(name)

        return close

    built = replace(
        build_memory_container(),
        closers=(closer("database"), closer("store", fail=True), closer("other")),
    )
    with pytest.raises(ExceptionGroup) as info:
        await built.aclose()
    assert closed == ["other", "store", "database"]
    assert [str(error) for error in info.value.exceptions] == ["store"]


@pytest.mark.usefixtures("offline_adapters")
def test_optional_ports_are_only_selected_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = build_container(settings())
    assert built.search_index is None
    assert built.language_model is None
    assert built.embeddings is None
    assert isinstance(built.password_hasher, Argon2PasswordHasher)
    assert isinstance(built.totp, PyotpTotp)
    assert built.oidc is None
    assert built.logo_fetcher is None  # Lekto asks no website unless told to
    assert isinstance(built.images, PillowImageNormaliser)
    fetching = build_container(settings(master_data_contact_logo_fetch_enabled="true")).logo_fetcher
    assert isinstance(fetching, HttpLogoFetcher)
    assert fetching.user_agent.startswith("Lekto/")
    assert fetching.resolver is system_resolver and fetching.transport is None

    monkeypatch.setitem(container.SEARCH_INDEXES, "meilisearch", lambda _: Opened(object()))
    assert build_container(settings(meilisearch_url="http://meilisearch:7700")).search_index
    monkeypatch.delitem(container.SEARCH_INDEXES, "meilisearch")
    with pytest.raises(KeyError, match="meilisearch"):
        build_container(settings(meilisearch_url="http://meilisearch:7700"))


@pytest.mark.usefixtures("offline_adapters")
async def test_language_model_and_embeddings_from_settings(network: Network) -> None:
    built = build_container(
        settings(
            llm_base_url="http://ollama:11434/v1",
            llm_model="qwen3",
            llm_api_key="sk-1",
            llm_temperature=0.1,
            llm_seed=3,
            llm_timeout=timedelta(minutes=2),
            llm_response_format="json_object",
            embedding_base_url="http://ollama:11434/v1",
            embedding_model="bge-m3",
            embedding_timeout=timedelta(seconds=20),
        )
    )
    model = built.language_model
    assert isinstance(model, OpenAiCompatLanguageModel)
    assert (model.model, model.endpoint) == ("qwen3", "ollama:11434")
    await model.complete(REQUEST)
    (asked,) = network.requests
    assert asked.url == "http://ollama:11434/v1/chat/completions"
    assert asked.headers["Authorization"] == "Bearer sk-1"
    body = body_of(asked)
    assert (body["temperature"], body["seed"], timeout_of(asked)) == (0.1, 3, 120)
    assert body["response_format"] == {"type": "json_object"}
    embeddings = built.embeddings
    assert isinstance(embeddings, OpenAiCompatEmbeddings)
    assert embeddings.model == "bge-m3"
    await embeddings.embed(["Rechnung"])
    embedded = network.requests[-1]
    assert embedded.url == "http://ollama:11434/v1/embeddings"
    assert "Authorization" not in embedded.headers
    assert timeout_of(embedded) == 20
    assert model.aclose in built.closers and embeddings.aclose in built.closers
    await built.aclose()
    keyed = build_container(
        settings(
            embedding_base_url="http://ollama:11434/v1",
            embedding_model="bge-m3",
            embedding_api_key="sk-2",
        )
    )
    assert keyed.embeddings is not None
    await keyed.embeddings.embed(["Rechnung"])
    assert network.requests[-1].headers["Authorization"] == "Bearer sk-2"
    await keyed.aclose()


@pytest.mark.usefixtures("offline_adapters")
async def test_anthropic_s_language_model_from_settings(network: Network) -> None:
    """Temperature, seed and format given go nowhere: the adapter takes none."""
    built = build_container(
        settings(
            llm_type="anthropic",
            llm_base_url="https://api.anthropic.com/v1",
            llm_model="claude-sonnet-5-5",
            llm_api_key="sk-ant-1",
            llm_anthropic_effort="medium",
            llm_temperature=0.1,
            llm_seed=3,
            llm_response_format="json_object",
            llm_timeout=timedelta(minutes=2),
        )
    )
    model = built.language_model
    assert isinstance(model, AnthropicLanguageModel)
    assert (model.model, model.endpoint) == ("claude-sonnet-5-5", "api.anthropic.com")
    await model.complete(REQUEST)
    (asked,) = network.requests
    assert asked.url == "https://api.anthropic.com/v1/messages"
    assert asked.headers["Authorization"] == "Bearer sk-ant-1"
    body = body_of(asked)
    assert body["output_config"] == {"effort": "medium"}
    assert not {"temperature", "seed", "response_format"} & set(body)
    assert "format" not in body["output_config"]
    assert timeout_of(asked) == 120
    assert model.aclose in built.closers
    await built.aclose()


async def test_the_memory_bus_waits_on_the_clock_it_is_given() -> None:
    clock = ManualClock(NOW)
    memory = build_memory_container(clock)

    async def fails(event: DomainEvent) -> None:
        raise RuntimeError("not today")

    memory.event_bus.subscribe("failing", fails)
    async with memory.unit_of_work() as uow:
        await uow.outbox.add([DocumentReceived(document_id=DocumentId(new_id()), occurred_at=NOW)])
        await uow.commit()
    await memory.event_bus.dispatch()
    assert await memory.event_bus.due_in() == builders.EVENT_RETRY.delay
    clock.advance(builders.EVENT_RETRY.delay)
    assert await memory.event_bus.due_in() == timedelta(0)


@pytest.mark.usefixtures("offline_adapters")
def test_templates_from_settings() -> None:
    """Dates and amounts of templates in `LEKTO_LOCALE_CODE`, the `currency` filter in
    `LEKTO_LOCALE_CURRENCY`; the memory container takes the defaults."""
    values: dict[str, TemplateValue] = {"day": date(2026, 3, 31), "sum": Decimal("12.5")}
    template = "{{ day | datetime: format: 'MMMM' }} {{ sum | currency }}"
    built = build_container(settings(locale_code="en_US", locale_currency="CHF"))
    assert built.templates.render(template, values) == "March CHF12.50"
    memory = build_memory_container()
    assert memory.templates.render(template, values) == "März 12,50\xa0€"


@pytest.mark.usefixtures("offline_adapters")
def test_the_head_of_a_mail_speaks_the_language_of_the_locale() -> None:
    """`de_AT` makes a German head, not an English one."""
    built = build_container(settings(locale_code="de_AT"))
    assert isinstance(built.mail_renderer, WeasyPrintMailRenderer)
    assert built.mail_renderer.language == "de"


async def title_of_a_template(services: Services, admin: User, rule: Rule, id: DocumentId) -> str:
    shown = await services.template_previews.preview(
        Actor(admin.id), "{{ trigger.date }}", document=id, date=rule.definition.date
    )
    return str(shown.rendered)


async def title_of_a_dry_run(services: Services, admin: User, rule: Rule, id: DocumentId) -> str:
    (item,) = (await services.rule_applications.preview(Actor(admin.id), rule.id)).items
    (title,) = [effect for effect in item.effects if effect.field == "title"]
    return str(title.new)


async def title_of_the_run_by_date(
    services: Services, admin: User, rule: Rule, id: DocumentId
) -> str:
    assert await builders.drain(services.dates) == 1
    return (await services.documents.get(Actor(admin.id), id)).title


@pytest.mark.parametrize(
    "written", [title_of_a_template, title_of_a_dry_run, title_of_the_run_by_date]
)
async def test_the_rules_name_the_base_of_a_date_in_the_language_of_the_templates(
    written: Callable[[Services, User, Rule, DocumentId], Awaitable[str]],
) -> None:
    """`trigger.date` is German for `de-AT`, a locale written with a hyphen."""
    clock = ManualClock(NOW)
    configured = builders.settings_of(locale_code="de-AT")
    container = build_memory_container(clock, configured)
    services = build_services(container, configured)
    admin = await builders.seed_user(container.unit_of_work, role=Role.ADMIN)
    rule = await services.rules.create(
        Actor(admin.id),
        RuleScope.GLOBAL,
        RuleDefinition(
            name="Due",
            conditions=all_(cond(ConditionField.CHANNEL, Operator.IS, "api")),
            actions=(SetTitle("{{ trigger.date }}"),),
            triggers=frozenset({Trigger.DATE}),
            date=DateTrigger(base=DateBase.DOCUMENT_DATE),
        ),
    )
    await services.dates.schedule()
    clock.set(services.dates.next_run())
    document = builders.processed(admin, builders.personal_space(admin))
    async with container.unit_of_work() as uow:
        document.space_id = (await uow.spaces.get_personal(admin.id)).id
        document.document_date = services.dates.next_run().date() - timedelta(days=1)
        await uow.documents.add(document)
        await uow.commit()

    assert await written(services, admin, rule, document.id) == "Dokumentdatum"


async def index_settings(index: MeilisearchIndex, network: Network) -> httpx2.Request:
    """The request that sets the index up, which comes before its first write."""
    await index.remove(DocumentId(new_id()))
    return next(request for request in reversed(network.requests) if request.method == "PATCH")


@pytest.mark.usefixtures("offline_adapters")
async def test_search_index_from_settings(network: Network) -> None:
    built = build_container(
        settings(
            meilisearch_url="http://meilisearch:7700",
            meilisearch_api_key="key",
            meilisearch_index="lekto-test",
            meilisearch_timeout=timedelta(seconds=7),
            meilisearch_task_timeout=timedelta(seconds=9),
            search_locales="deu",
            embedding_base_url="http://ollama:11434/v1",
            embedding_model="bge-m3",
            embedding_dimensions=1024,
        )
    )
    index = built.search_index
    assert isinstance(index, MeilisearchIndex)
    assert index.task_timeout == 9
    assert index.aclose in built.closers
    wanted = await index_settings(index, network)
    assert wanted.url == "http://meilisearch:7700/indexes/lekto-test/settings"
    assert (wanted.headers["Authorization"], timeout_of(wanted)) == ("Bearer key", 7)
    body = body_of(wanted)
    assert body["localizedAttributes"] == [{"locales": ["deu"], "attributePatterns": ["*"]}]
    assert [embedder["dimensions"] for embedder in body["embedders"].values()] == [1024]

    # Without a model there are no vectors, whatever the length says.
    plain = build_container(
        settings(meilisearch_url="http://meilisearch:7700", embedding_dimensions=1024)
    )
    assert isinstance(plain.search_index, MeilisearchIndex)
    assert "embedders" not in body_of(await index_settings(plain.search_index, network))
    await built.aclose()
    await plain.aclose()


@pytest.mark.usefixtures("offline_adapters")
async def test_search_services_follow_the_search_index() -> None:
    without = build_container(settings())
    assert without.search_index is None
    services = build_services(without)
    assert (services.indexing, services.search) == (None, None)
    assert services.master_data.index_renames is False

    with_index = build_container(
        settings(
            meilisearch_url="http://meilisearch:7700",
            embedding_base_url="http://ollama:11434/v1",
            embedding_model="bge-m3",
            embedding_dimensions=1024,
            search_semantic_ratio=0.7,
            search_embed_timeout=timedelta(seconds=3),
            search_max_text=5000,
            search_chunk_size=500,
            search_max_chunks=4,
            search_reconcile_interval=timedelta(hours=2),
            search_rebuild_timeout=timedelta(hours=9),
            embedding_query_prefix="query:",
            embedding_document_prefix="passage:",
        )
    )
    services = build_services(with_index, settings(search_semantic_ratio=0.7))
    assert services.indexing is not None and services.search is not None
    assert services.master_data.index_renames is True
    await without.aclose()
    await with_index.aclose()


def test_fetching_logos_follows_the_logo_fetcher() -> None:
    off = build_services(build_memory_container())
    assert not off.logos.fetching
    assert not off.master_data.fetch_logos
    on = build_services(replace(build_memory_container(), logo_fetcher=FakeLogoFetcher()))
    assert on.logos.fetching and on.master_data.fetch_logos


def test_the_services_are_tuned_by_the_settings() -> None:
    values = settings(
        search_max_text=5000,
        search_chunk_size=500,
        search_max_chunks=4,
        search_reconcile_interval=timedelta(hours=2),
        search_rebuild_timeout=timedelta(hours=9),
        embedding_document_prefix="passage:",
        embedding_timeout=timedelta(minutes=1),
        meilisearch_task_timeout=timedelta(minutes=2),
    )
    policy = container.indexing_policy_of(values)
    assert (policy.max_text, policy.chunk_size, policy.max_chunks) == (5000, 500, 4)
    assert policy.document_prefix == "passage: "
    assert policy.reconcile_interval == timedelta(hours=2)
    assert policy.rebuild_lease == timedelta(hours=9)
    # The rounds of embedding and writing, and a margin.
    assert policy.job_lease == INDEX_ROUNDS * timedelta(minutes=3) + WORK_LEASE_MARGIN
    assert container.indexing_policy_of(settings()).document_prefix == ""


def test_the_policies_take_each_setting_as_set() -> None:
    """Each policy takes its setting, given a value that is no default for each."""
    values = settings(
        session_idle_timeout=timedelta(hours=5),
        session_max_age=timedelta(days=9),
        webhook_max_per_user=7,
        webhook_secret_grace=timedelta(hours=3),
        webhook_timeout=timedelta(seconds=17),
        webhook_max_attempts=4,
        webhook_retry_delay=timedelta(seconds=11),
        webhook_disable_after=6,
        webhook_private_targets="all",
        event_max_attempts=3,
        llm_max_text=9000,
        llm_max_tags=40,
        llm_page_images=2,
        locale_currency="CHF",
        ocr_poor_reading_threshold=0.2,
        locale_code="fr_CH",
        classifier_min_examples=7,
        classifier_retrain_after=9,
        classifier_contact_threshold=0.61,
        classifier_document_type_threshold=0.62,
        classifier_topic_threshold=0.63,
        classifier_space_threshold=0.64,
        classifier_tag_threshold=0.66,
        neighbours_min_similarity=0.7,
        master_data_contact_match_threshold=0.95,
        master_data_contact_suggest_threshold=0.65,
        search_min_meaning_score=0.4,
        pdf_separator_codes="PATCHT, SEP",
    )
    sessions = container.session_policy_of(values)
    assert (sessions.idle, sessions.max_age) == (timedelta(hours=5), timedelta(days=9))
    webhooks = container.webhook_policy_of(values)
    assert (webhooks.per_user, webhooks.secret_grace, webhooks.timeout) == (
        7,
        timedelta(hours=3),
        timedelta(seconds=17),
    )
    assert (webhooks.max_attempts, webhooks.retry_delay, webhooks.disable_after) == (
        4,
        timedelta(seconds=11),
        6,
    )
    assert webhooks.private_targets.value == "all"
    assert container.event_retry_of(values).max_attempts == 3
    policy = container.policy_of(values)
    assert (policy.input_budget, policy.max_tags, policy.default_currency) == (9000, 40, "CHF")
    assert (policy.poor_reading, policy.naming_language) == (0.2, "French")
    assert policy.page_images == 2
    classifier = container.classifier_policy_of(values)
    assert (classifier.min_examples, classifier.retrain_after) == (7, 9)
    assert classifier.thresholds == ClassifierThresholds(
        contact=0.61, document_type=0.62, topic=0.63, space=0.64, tags=0.66
    )
    thresholds = container.thresholds_of(values)
    assert (thresholds.accept, thresholds.suggest) == (0.95, 0.65)
    assert (thresholds.classifier, thresholds.similarity) == (classifier.thresholds, 0.7)
    assert container.search_policy_of(values).meaning_min_score == 0.4
    assert values.items_of("pdf_separator_codes") == ("PATCHT", "SEP")


@pytest.fixture
def free_mail() -> Iterator[None]:
    """Leaves the free mail domains as they are without a setting."""
    yield
    FREE_MAIL.add_of_instance(())


@pytest.mark.usefixtures("free_mail")
def test_an_instance_adds_free_mail_domains() -> None:
    values = settings(master_data_contact_free_mail_domains="Mail.example, post.example,")
    build_services(build_memory_container(settings=values), values)
    assert all(domain in FREE_MAIL for domain in ("mail.example", "post.example", "gmail.com"))
    with pytest.raises(ValidationError, match=r"'mail\.example' is a free mail provider"):
        normalise_identifier(IdentifierKind.EMAIL_DOMAIN, "info@mail.example")
    # Those of the setting alone: another start without it knows none of them.
    build_services(build_memory_container())
    assert "mail.example" not in FREE_MAIL


def counting_days() -> set[type]:
    """The core's services and nodes that are given a zone, by their code."""
    found = set()
    for module in pkgutil.walk_packages(core_services.__path__, f"{core_services.__name__}."):
        for _, one in inspect.getmembers(importlib.import_module(module.name), inspect.isclass):
            if one.__module__.startswith(core_services.__name__) and not is_dataclass(one):
                making = inspect.signature(one.__init__)
                if "zone" in making.parameters:
                    found.add(one)
    return found


def with_a_zone(root: object) -> list[object]:
    """Every object of Lekto below `root` that keeps a zone."""
    found: list[object] = []
    seen: set[int] = set()
    waiting = [root]
    while waiting:
        one = waiting.pop()
        if id(one) in seen:
            continue
        seen.add(id(one))
        if isinstance(one, Mapping):
            waiting += one.values()
        elif isinstance(one, list | tuple | set | frozenset):
            waiting += one
        elif type(one).__module__.startswith("lekto."):
            slots = (name for kind in type(one).__mro__ for name in getattr(kind, "__slots__", ()))
            names = {*getattr(one, "__dict__", {}), *slots}
            waiting += (getattr(one, name, None) for name in names)
            if hasattr(one, "_zone"):
                found.append(one)
    return found


def test_the_services_count_days_in_the_zone_of_tz() -> None:
    """Today for the resubmission and the retention, the rules on arrival, on a change and by a
    date, a relative period of a lens or a search, the older of two related documents, the dates
    read from a document and the day one came in: every service and node that is given a zone. None
    has a zone of its own."""
    values = service_settings(zone=ZONE)
    counting = with_a_zone(build_services(build_memory_container(), values))
    assert {type(one) for one in counting} == counting_days()
    others = {type(one).__name__ for one in counting if one._zone != ZONE}  # type: ignore[attr-defined]
    assert not others


def test_the_classification_policy_has_no_default_for_what_a_setting_sets() -> None:
    # The settings' defaults are the one source.
    with_default = {
        field.name for field in fields(ClassificationPolicy) if field.default is not MISSING
    }
    assert with_default == {"max_contacts"}


async def test_the_services_take_each_setting_as_set() -> None:
    """The rules, the sign-in through a provider, the worker, the MCP endpoint, push and the
    patterns' time limit."""
    key = new_private_key()
    values = settings(
        rule_max_text=5000,
        rule_max_apply_documents=50,
        rule_pattern_timeout=timedelta(seconds=0.5),
        oidc_display_name="Muster Login",
        worker_concurrency=3,
        worker_shutdown_timeout=timedelta(seconds=12),
        mcp_enabled=False,
        push_vapid_private_key=key,
        push_subject="mailto:jane.doe@example.org",
    )
    built = build_container(values)
    assert isinstance(built.patterns, RegexPatternMatcher)
    assert built.patterns._timeout == 0.5
    assert isinstance(built.push_sender, WebPushSender)
    assert built.push_sender._subject == "mailto:jane.doe@example.org"
    same_key = WebPushSender(private_key=key, subject="mailto:x", user_agent=USER_AGENT)
    assert built.push_sender.public_key == same_key.public_key
    await built.aclose()

    memory = replace(build_memory_container(), oidc=FakeOidcProvider())
    services = build_services(memory, values)
    assert (services.rule_applications._max_text, services.rule_applications._max_documents) == (
        5000,
        50,
    )
    applying = services.pipeline.executor(Node.APPLY_RULES)
    assert isinstance(applying, ApplyRulesNode) and applying._max_text == 5000
    assert services.oidc is not None and services.oidc.display_name == "Muster Login"
    worker = build_worker(memory, values, services)
    assert (worker._concurrency, worker._shutdown_timeout) == (3, timedelta(seconds=12))
    paths = {getattr(route, "path", "") for route in build_app(memory, values, services).routes}
    with_mcp = build_app(build_memory_container(), settings()).routes
    assert MCP_PATH not in paths and MCP_PATH in {getattr(r, "path", "") for r in with_mcp}


async def test_the_api_the_worker_and_the_updates_take_each_setting_as_set() -> None:
    """The cookies, the currency, the shortcut, the sizes and the polling of the API, the dispatch
    of the worker, the check for updates and the neighbours, each given a value that is no
    default."""
    values = settings(
        session_cookie_secure=False,
        locale_currency="CHF",
        ui_shortcut_url="https://shortcuts.example.org/lekto",
        api_max_upload_size="2MiB",
        api_max_request_size="3MiB",
        event_poll_interval=timedelta(milliseconds=250),
        worker_poll_interval=timedelta(seconds=7),
        update_check_enabled=False,
        neighbours_count=3,
    )
    memory = build_memory_container()
    services = build_services(memory, values)
    context = api_context(memory, values, services)
    assert not context.cookie_secure
    assert context.currency == "CHF"
    assert context.shortcut_url == "https://shortcuts.example.org/lekto"
    assert (context.max_upload_size, context.max_request_size) == (2 * 1024**2, 3 * 1024**2)
    assert context.events_poll_interval == timedelta(milliseconds=250)
    worker = build_worker(memory, values, services)
    assert worker._dispatch_interval == timedelta(milliseconds=250)
    assert worker._poll == timedelta(seconds=7)
    assert container.neighbours_policy_of(values).count == 3
    built = build_container(values)
    assert built.release_feed is None
    await built.aclose()
    default = build_container(settings())
    assert default.release_feed is not None
    await default.aclose()


async def test_the_folders_and_the_mailboxes_take_nothing_larger_than_an_upload() -> None:
    """The largest upload, given a value that is no default, bounds a folder's file and a
    mail's attachment, and so the mail (`mail_limit`): a file of 3 MiB fails, as does a mail of
    4 MiB."""
    clock = ManualClock(NOW)
    files, server = MemoryFolderFiles(), MemoryMailServer()
    memory = replace(build_memory_container(clock), folder_files=files, mail_server=server)
    services = build_services(memory, settings(api_max_upload_size="2MiB"))
    admin = await builders.seed_user(memory.unit_of_work, role=Role.ADMIN)
    files.make_folder("/inbox")
    folder = await services.intake_folders.create(
        Actor(admin.id),
        name="Scanner",
        path="/inbox",
        changes=IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=admin.id),
    )
    files.write("/inbox/scan.pdf", mails.PDF + bytes(3 * 1024**2), modified_at=NOW)
    server.add_account(mails.LOGIN).deliver(
        "INBOX", mails.plain_mail("Fotos", "x" * 4 * 1024**2), arrived_at=NOW + timedelta(minutes=1)
    )
    mailbox = await services.mailboxes.create(
        Actor(admin.id),
        name="Household",
        host=mails.LOGIN.host,
        port=mails.LOGIN.port,
        security=mails.LOGIN.security,
        username=mails.LOGIN.username,
        password=mails.LOGIN.password,
        changes=MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=admin.id),
    )

    for _ in range(2):  # the file stands still at the second run
        clock.advance(timedelta(hours=1))
        await builders.drain(services.folder_intake)
        await builders.drain(services.mail_intake)

    async with memory.unit_of_work() as uow:
        (file,) = await uow.folder_records.page(folder.id)
        (mail,) = await uow.mail_records.page(mailbox.id, limit=5)
    assert file.reason is not None and file.reason.code is ReasonCode.FOLDER_FILE_TOO_LARGE
    assert mail.reason is not None and mail.reason.code is ReasonCode.MAIL_TOO_LARGE


async def test_no_intake_folder_overlaps_where_lekto_keeps_its_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stored files, the SQLite database, the configuration file and the secrets' files,
    absolute and where a link among them leads."""
    root = tmp_path.resolve()
    monkeypatch.chdir(root)
    (root / "real").mkdir()
    (root / "data").symlink_to(root / "real")
    values = settings(storage_path="data/objects", db_sqlite_path="data/lekto.db")
    values._config_file = root / "lekto.toml"
    values._secret_files = {"secret_key": "/run/secrets/lekto-key"}
    assert set(container.own_paths_of(values)) == {
        PurePosixPath(path)
        for path in (
            root / "data/objects",
            root / "real/objects",
            root / "data/lekto.db",
            root / "real/lekto.db",
            root / "lekto.toml",
            "/run/secrets/lekto-key",
        )
    }
    elsewhere = Settings.model_construct(storage_type="s3", db_type="postgres")
    assert container.own_paths_of(elsewhere) == ()

    memory = build_memory_container()
    services = build_services(memory, values)
    admin = await builders.seed_user(memory.unit_of_work, role=Role.ADMIN)
    with pytest.raises(ValidationError) as raised:
        await services.intake_folders.create(
            Actor(admin.id), name="Scanner", path=str(root / "real/objects")
        )
    assert raised.value.reason.code is ReasonCode.FOLDER_OWN_DATA


async def test_memory_container_runs_the_core() -> None:
    clock = ManualClock(NOW)
    built = build_memory_container(clock)
    assert built.clock is clock
    services = build_services(built)

    admin = await builders.seed_user(built.unit_of_work, role=Role.ADMIN)
    user = await services.users.create_user(Actor(admin.id), "dana", Role.USER)

    received: list[DomainEvent] = []

    async def record(event: DomainEvent) -> None:
        received.append(event)

    built.event_bus.subscribe("test", record)
    document = await services.pipeline.receive(
        Actor(user.id), incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
    )
    await builders.drain(services.pipeline)
    # Without a language model, a person classifies the document.
    stored = await services.documents.get(Actor(user.id), document.id)
    assert stored.lane is Lane.YELLOW
    log = await services.documents.processing_log(Actor(user.id), document.id)
    classify = next(entry for entry in log if entry.node is Node.JUDGE)
    assert "no language model" in (classify.result.reason or "")
    await built.event_bus.dispatch()
    assert received[0].type == DocumentReceived.type
    assert [event.type for event in received[-2:]] == [LaneChanged.type, ReviewRequired.type]


def test_memory_containers_are_independent() -> None:
    first, second = build_memory_container(), build_memory_container()
    assert first.unit_of_work is not second.unit_of_work
    assert isinstance(first.clock, SystemClock)


async def test_health_checks_reach_database_and_store(tmp_path: Path) -> None:
    database = Database.sqlite(tmp_path / "lekto.db")
    built = replace(
        build_memory_container(),
        unit_of_work=SqlUnitOfWorkFactory(database),
        object_store=FilesystemObjectStore(tmp_path / "objects"),
    )
    checks = health_checks(built)
    try:
        with pytest.raises(Exception, match="no such table"):
            await checks["database"]()  # not migrated
        await migrate(database)
        await checks["database"]()
        await checks["object_store"]()
    finally:
        await database.dispose()


def test_oidc_provider_with_its_redirect_uri() -> None:
    configured = settings(
        oidc_issuer="https://idp.example",
        oidc_client_id="lekto",
        oidc_client_secret="secret",
        public_url="https://lekto.example/",
    )
    assert container.redirect_uri(configured) == "https://lekto.example/api/v1/auth/oidc/callback"
    assert isinstance(container.oidc_provider(configured), AuthlibOidcProvider)
    services = build_services(build_memory_container(), configured)
    assert services.oidc is None  # the memory container has no provider
