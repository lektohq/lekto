"""The in-memory adapters pass every contract suite.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import math
from collections.abc import Sequence

import pytest

from lekto.adapters.outbound.memory import (
    FAKE_GIRO_CODE,
    FAKE_VISION,
    BagOfWordsEmbeddings,
    FakeCipher,
    FakeClassifier,
    FakeCodeReader,
    FakeEmbeddings,
    FakeImageNormaliser,
    FakeLanguageModel,
    FakeLogoFetcher,
    FakeMetadataReader,
    FakeOcr,
    FakeOidcProvider,
    FakePageComposer,
    FakePageRenderer,
    FakeParser,
    FakePasswordHasher,
    FakePushSender,
    FakeRefCipher,
    FakeTextLocator,
    FakeTotp,
    ManualClock,
    MemoryDatabase,
    MemoryEventBus,
    MemoryObjectStore,
    MemorySearchIndex,
    MemoryUnitOfWorkFactory,
    MemoryWakeup,
)
from lekto.adapters.outbound.memory.presets import FakePresetSource
from lekto.adapters.outbound.memory.releases import FakeReleaseFeed
from lekto.core.domain.errors import EmbeddingsError, LanguageModelError
from lekto.core.domain.ids import DocumentId, UserId, new_id
from lekto.core.domain.jobs import RetryPolicy
from lekto.core.domain.presets import PresetFile
from lekto.core.domain.releases import Release
from lekto.core.ports.clock import Clock
from lekto.core.ports.embeddings import EmbeddingResult
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.llm import StructuredRequest
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.preset_source import PresetSource
from lekto.core.ports.releases import ReleaseFeed
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import DEFAULT_SETTINGS
from tests.contracts.cascades import AddedAgainContract, CascadeContract
from tests.contracts.classifier import ClassifierContract
from tests.contracts.clock import ClockContract
from tests.contracts.date_events import DateEventMarkRepositoryContract
from tests.contracts.event_bus import EventBusContract, EventBusFactory
from tests.contracts.identity import (
    Consent,
    IdentityRepositoriesContract,
    OidcProviderContract,
    PasswordHasherContract,
    RefCipherContract,
    SecretCipherContract,
    TotpContract,
)
from tests.contracts.images import ImageNormaliserContract
from tests.contracts.inbox import InboxRepositoryContract
from tests.contracts.intake_channel import (
    FolderIntakeChannelContract,
    MailIntakeChannelContract,
)
from tests.contracts.intake_folders import (
    FolderRecordRepositoryContract,
    FolderRuleRepositoryContract,
    FolderSightingRepositoryContract,
    IntakeFolderRepositoryContract,
)
from tests.contracts.job_queue import JobQueueContract
from tests.contracts.language_model import (
    EmbeddingsContract,
    LanguageModelContract,
    RemoteEmbeddingsContract,
)
from tests.contracts.lenses import LensRepositoryContract
from tests.contracts.logos import LOGO_PNG, LogoFetcherContract
from tests.contracts.mail_records import (
    MailOriginRepositoryContract,
    MailRecordRepositoryContract,
    MailRuleRepositoryContract,
)
from tests.contracts.mailboxes import MailboxRepositoryContract
from tests.contracts.object_store import ObjectStoreContract
from tests.contracts.preset_source import PresetSourceContract
from tests.contracts.processing import (
    CodeReaderContract,
    MetadataReaderContract,
    OcrContract,
    PageComposerContract,
    PageRendererContract,
    ParserContract,
    TextLocatorContract,
)
from tests.contracts.processing_facts import ProcessingFactsContract
from tests.contracts.push import (
    PushDeviceRepositoryContract,
    PushPreferencesRepositoryContract,
    PushSenderContract,
)
from tests.contracts.release_feed import ReleaseFeedContract
from tests.contracts.rules import RuleRepositoriesContract
from tests.contracts.search_index import DIMENSIONS, SearchIndexContract
from tests.contracts.tasks import TaskRepositoryContract
from tests.contracts.unit_of_work import UnitOfWorkContract
from tests.contracts.wakeup import WakeupContract, WakeupFactory
from tests.contracts.webhooks import WebhookRepositoryContract
from tests.service_suite import ServicesOverPersistence


@pytest.fixture
def database() -> MemoryDatabase:
    return MemoryDatabase()


@pytest.fixture
def uow_factory(database: MemoryDatabase) -> UnitOfWorkFactory:
    return MemoryUnitOfWorkFactory(database)


@pytest.fixture
def event_bus_factory(database: MemoryDatabase) -> EventBusFactory:
    def create(
        *, clock: Clock | None = None, retry: RetryPolicy = builders.EVENT_RETRY
    ) -> EventBus:
        return MemoryEventBus(database, clock=clock, retry=retry)

    return create


@pytest.fixture
def wakeup_factory(database: MemoryDatabase) -> WakeupFactory:
    return lambda: MemoryWakeup(database)


@pytest.fixture
def object_store() -> ObjectStore:
    return MemoryObjectStore()


@pytest.fixture
def clock() -> Clock:
    return ManualClock()


class TestMemoryUnitOfWork(UnitOfWorkContract):
    pass


class TestMemoryCascades(CascadeContract):
    pass


class TestMemoryAddedAgain(AddedAgainContract):
    pass


class TestMemoryInboxRepository(InboxRepositoryContract):
    pass


class TestMemoryProcessingFacts(ProcessingFactsContract):
    pass


class TestMemoryServices(ServicesOverPersistence):
    pass


class TestMemoryRuleRepositories(RuleRepositoriesContract):
    pass


class TestMemoryDateEventMarkRepository(DateEventMarkRepositoryContract):
    pass


class TestMemoryWebhookRepository(WebhookRepositoryContract):
    pass


class TestMemoryTaskRepository(TaskRepositoryContract):
    pass


class TestMemoryLensRepository(LensRepositoryContract):
    pass


class TestMemoryMailIntakeChannel(MailIntakeChannelContract):
    pass


class TestMemoryFolderIntakeChannel(FolderIntakeChannelContract):
    pass


class TestMemoryMailboxRepository(MailboxRepositoryContract):
    pass


class TestMemoryMailRecordRepository(MailRecordRepositoryContract):
    pass


class TestMemoryMailOriginRepository(MailOriginRepositoryContract):
    pass


class TestMemoryMailRuleRepository(MailRuleRepositoryContract):
    pass


class TestMemoryIntakeFolderRepository(IntakeFolderRepositoryContract):
    pass


class TestMemoryFolderRuleRepository(FolderRuleRepositoryContract):
    pass


class TestMemoryFolderRecordRepository(FolderRecordRepositoryContract):
    pass


class TestMemoryFolderSightingRepository(FolderSightingRepositoryContract):
    pass


class TestMemoryJobQueue(JobQueueContract):
    pass


class TestMemoryEventBus(EventBusContract):
    pass


class TestMemoryWakeup(WakeupContract):
    pass


class TestMemoryObjectStore(ObjectStoreContract):
    pass


class TestManualClock(ClockContract):
    pass


@pytest.fixture
def ocr() -> FakeOcr:
    return FakeOcr()


@pytest.fixture
def vision_ocr() -> FakeOcr:
    return FakeOcr(vision=FAKE_VISION)


@pytest.fixture
def failing_vision_ocr() -> FakeOcr:
    ocr = FakeOcr(vision=FAKE_VISION)
    ocr.vision_error = LanguageModelError("HTTP 503: the model is down")
    return ocr


@pytest.fixture
def code_reader() -> FakeCodeReader:
    return FakeCodeReader([FAKE_GIRO_CODE])


class TestFakeCodeReader(CodeReaderContract):
    pass


@pytest.fixture
def metadata_reader() -> FakeMetadataReader:
    return FakeMetadataReader()


class TestFakeMetadataReader(MetadataReaderContract):
    pass


@pytest.fixture
def image_normaliser() -> FakeImageNormaliser:
    return FakeImageNormaliser()


class TestFakeImageNormaliser(ImageNormaliserContract):
    pass


@pytest.fixture
def logo_fetcher() -> FakeLogoFetcher:
    return FakeLogoFetcher({"logo.example": LOGO_PNG})


class TestFakeLogoFetcher(LogoFetcherContract):
    pass


@pytest.fixture
def parser() -> FakeParser:
    return FakeParser()


@pytest.fixture
def page_renderer() -> FakePageRenderer:
    return FakePageRenderer()


class TestFakeOcr(OcrContract):
    pass


class TestFakeParser(ParserContract):
    pass


@pytest.fixture
def text_locator() -> FakeTextLocator:
    return FakeTextLocator(["Rechnung Nummer 4711\nLekto Testdokument\nBetrag 123,45 EUR"])


class TestFakeTextLocator(TextLocatorContract):
    pass


class TestFakePageRenderer(PageRendererContract):
    pass


@pytest.fixture
def page_composer() -> FakePageComposer:
    return FakePageComposer()


class TestFakePageComposer(PageComposerContract):
    pass


class TestMemoryIdentityRepositories(IdentityRepositoriesContract):
    pass


@pytest.fixture
def password_hasher() -> FakePasswordHasher:
    return FakePasswordHasher()


@pytest.fixture
def cipher() -> FakeCipher:
    return FakeCipher()


@pytest.fixture
def refs() -> FakeRefCipher:
    return FakeRefCipher()


@pytest.fixture
def totp() -> FakeTotp:
    return FakeTotp()


class TestFakePasswordHasher(PasswordHasherContract):
    pass


class TestFakeCipher(SecretCipherContract):
    pass


class TestFakeRefCipher(RefCipherContract):
    pass


class TestFakeTotp(TotpContract):
    pass


@pytest.fixture
def fake_idp() -> FakeOidcProvider:
    return FakeOidcProvider()


@pytest.fixture
def oidc_provider(fake_idp: FakeOidcProvider) -> FakeOidcProvider:
    return fake_idp


@pytest.fixture
def oidc_consent(fake_idp: FakeOidcProvider) -> Consent:
    return lambda url, subject, username: fake_idp.consent(url, subject, username=username)


class TestFakeOidcProvider(OidcProviderContract):
    pass


@pytest.fixture
def language_model() -> FakeLanguageModel:
    return FakeLanguageModel(lambda request: {"answer": "ok"})


@pytest.fixture
def failing_language_model() -> FakeLanguageModel:
    def fail(request: StructuredRequest) -> str:
        raise LanguageModelError("unreachable")

    return FakeLanguageModel(fail)


@pytest.fixture
def imageless_language_model() -> FakeLanguageModel:
    return FakeLanguageModel(lambda request: {"answer": "ok"}, takes_images=False)


class TestFakeLanguageModel(LanguageModelContract):
    pass


class FailingEmbeddings(FakeEmbeddings):
    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        if texts:
            raise EmbeddingsError("unreachable")
        return await super().embed(texts)


@pytest.fixture
def embeddings() -> FakeEmbeddings:
    return FakeEmbeddings()


@pytest.fixture
def failing_embeddings() -> FakeEmbeddings:
    return FailingEmbeddings()


class TestFakeEmbeddings(RemoteEmbeddingsContract):
    pass


def dot(left: Sequence[float], right: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


class TestBagOfWordsEmbeddings(EmbeddingsContract):
    @pytest.fixture
    def embeddings(self) -> BagOfWordsEmbeddings:
        return BagOfWordsEmbeddings()

    async def test_texts_with_words_in_common_are_closer(self) -> None:
        model = BagOfWordsEmbeddings()
        result = await model.embed(
            ["Rechnung für Strom", "Stromrechnung März", "Mietvertrag Wohnung"]
        )
        bill, compound, lease = result.vectors
        assert math.isclose(sum(value * value for value in bill), 1.0)
        assert dot(bill, compound) > dot(bill, lease)
        assert dot(compound, bill) > 0.2  # the letters "rech", "chn", ... are shared

    async def test_a_text_without_words_still_has_a_vector(self) -> None:
        (vector,) = (await BagOfWordsEmbeddings().embed(["--"])).vectors
        assert math.isclose(sum(value * value for value in vector), 1.0)


@pytest.fixture
def search_index() -> MemorySearchIndex:
    return MemorySearchIndex(
        dimensions=DIMENSIONS, locales=DEFAULT_SETTINGS.search_locales.split("+")
    )


class TestMemorySearchIndex(SearchIndexContract):
    pass


@pytest.fixture
def classifier() -> FakeClassifier:
    return FakeClassifier()


class TestFakeClassifier(ClassifierContract):
    pass


class TestMemoryPushDevices(PushDeviceRepositoryContract):
    pass


class TestFakePushSender(PushSenderContract):
    @pytest.fixture
    def sender(self) -> FakePushSender:
        return FakePushSender()


class TestMemoryPushPreferences(PushPreferencesRepositoryContract):
    pass


class TestMemoryReleaseFeed(ReleaseFeedContract):
    def feed(self, releases: list[Release], *, draft: str | None = None) -> ReleaseFeed:
        return FakeReleaseFeed(releases)  # it knows no drafts

    def failing(self) -> ReleaseFeed:
        feed = FakeReleaseFeed()
        feed.error = "offline"
        return feed


async def test_a_closed_unit_reads_no_inbox_entry(uow_factory: UnitOfWorkFactory) -> None:
    """Also for a document that is not there: the closed unit, not None."""
    async with uow_factory() as uow:
        await uow.commit()
        with pytest.raises(RuntimeError, match="closed"):
            await uow.inbox.entry(UserId(new_id()), DocumentId(new_id()))


class TestMemoryPresetSource(PresetSourceContract):
    def source(self, files: list[PresetFile]) -> PresetSource:
        return FakePresetSource(files)

    def failing(self) -> PresetSource:
        source = FakePresetSource()
        source.error = "offline"
        return source
