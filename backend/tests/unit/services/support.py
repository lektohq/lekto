"""What the service tests share: `World`, the services on one in-memory unit of work, and
`Raises`. The `world` fixture is in `conftest.py`."""

import asyncio
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo

from lekto.adapters.inbound.services import Services
from lekto.adapters.outbound.memory import (
    FakeCipher,
    FakeMailOAuth,
    FakeOidcProvider,
    FakePasswordHasher,
    FakeTotp,
    FakeWebhookSender,
    ManualClock,
    MemoryDatabase,
    MemoryFolderFiles,
    MemoryMailServer,
    MemoryObjectStore,
    MemoryUnitOfWork,
    MemoryUnitOfWorkFactory,
    fake_pdf,
)
from lekto.composition.container import (
    build_memory_container,
    build_services,
    links_of,
)
from lekto.core.domain import media_types
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.editing import EditPart, PagePick
from lekto.core.domain.events import DocumentUpdated, DomainEvent
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.first_runs import RELATIONS
from lekto.core.domain.identity import ProviderGroups
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId, UserId
from lekto.core.domain.jobs import Job, JobStatus
from lekto.core.domain.links import Links
from lekto.core.domain.master_data import Contact, DocumentType, Tag
from lekto.core.domain.pipeline import NODES, Node, NodeResult, NodeRun, Outcome, ProcessingHistory
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import ReasonCode, written
from lekto.core.domain.relations import Relation
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import Role, User
from lekto.core.ports.composer import PageComposer
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.images import ImageNormaliser
from lekto.core.ports.logos import LogoFetcher
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.repository import PAGE_LIMIT, DocumentFilter
from lekto.core.services._executors import NodeExecutor
from lekto.core.services._push_queue import PUSH_JOB
from lekto.core.services.auth import AuthService
from lekto.core.services.automation import AutomationService
from lekto.core.services.bulk import BulkService
from lekto.core.services.classifier import ClassifierService
from lekto.core.services.configuration import ConfigurationService
from lekto.core.services.documents import DocumentService
from lekto.core.services.editing import EditingService
from lekto.core.services.expected import ExpectedService
from lekto.core.services.filling import FillingService
from lekto.core.services.folder_intake import FolderIntakeService
from lekto.core.services.folder_rules import FolderRuleService
from lekto.core.services.inbox import InboxService
from lekto.core.services.indexing import IndexingService
from lekto.core.services.intake_folders import IntakeFolderService
from lekto.core.services.jobs import JobsService
from lekto.core.services.lenses import LensService
from lekto.core.services.logos import LogoService
from lekto.core.services.mail_intake import MailIntakeService
from lekto.core.services.mail_rules import MailRuleService
from lekto.core.services.mail_sign_in import MailSignInService
from lekto.core.services.mailboxes import MailboxService
from lekto.core.services.maintenance import MaintenanceService
from lekto.core.services.master_data import MasterDataService
from lekto.core.services.objects import text_key
from lekto.core.services.oidc import OidcService
from lekto.core.services.open_identifiers import OpenIdentifierService
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.presets import PresetService
from lekto.core.services.profiles import ProfileService
from lekto.core.services.proposals import ProposalService
from lekto.core.services.push import PushService
from lekto.core.services.relations import RelationService
from lekto.core.services.retention import RetentionService
from lekto.core.services.roles import RoleService, RoleView
from lekto.core.services.rules import RuleService
from lekto.core.services.rules.dates import DateRules
from lekto.core.services.rules.retroactive import RuleApplicationService
from lekto.core.services.search import SearchService
from lekto.core.services.spaces import SpaceService
from lekto.core.services.stream import StreamService
from lekto.core.services.tasks.desk import TaskDesk
from lekto.core.services.tasks.service import TaskService
from lekto.core.services.template_fields import TemplateFieldsService
from lekto.core.services.template_previews import TemplatePreviewService
from lekto.core.services.trash import TrashService
from lekto.core.services.updates import UpdateService
from lekto.core.services.users import UserService
from lekto.core.services.webhooks import WebhookDeliveryService, WebhookService
from tests import builders
from tests.builders import SAMPLES, PlaceholderNode, incoming, incoming_pdf

LINK_BASE = builders.PUBLIC_URL
"""`LEKTO_PUBLIC_URL` of the services that need it."""
MAINTENANCE_INTERVAL = builders.DEFAULT_SETTINGS.cleanup_interval
TRASH_DAYS = builders.DEFAULT_SETTINGS.trash_days
STACK = fake_pdf(3, "three payslips")
"""A document of three pages (`received`)."""


class Raises:
    """Node executor that raises `times` times, then returns OK."""

    def __init__(self, times: int) -> None:
        self.times = times
        self.calls = 0

    async def run(self, document: Document) -> NodeResult:
        self.calls += 1
        if self.calls <= self.times:
            raise OSError("scanner glitch")
        return builders.OK


class CancelledCommit:
    """Units of work on `inner` whose first commit once `armed` is stored and then cancelled:
    a request stopped, or a connection lost, while the database answered its commit."""

    def __init__(self, inner: MemoryUnitOfWorkFactory) -> None:
        self._inner = inner
        self.armed = False

    def __call__(self) -> MemoryUnitOfWork:
        work = self._inner()
        commit = work.commit

        async def stored_then_cancelled() -> None:
            await commit()
            if self.armed:
                self.armed = False
                raise asyncio.CancelledError

        work.commit = stored_then_cancelled  # type: ignore[method-assign]
        return work


def _fake[T](kind: type[T], adapter: object) -> T:
    """An adapter of the container as the fake it is."""
    assert isinstance(adapter, kind)
    return adapter


class MeanwhileHasher(FakePasswordHasher):
    """Runs `meanwhile` once, while a password is being hashed (`during="hash"`) or checked."""

    def __init__(
        self,
        meanwhile: Callable[[], Awaitable[None]],
        *,
        during: Literal["hash", "verify"],
        round: int = 1,
    ) -> None:
        super().__init__(round)
        self._meanwhile: Callable[[], Awaitable[None]] | None = meanwhile
        self._during = during

    async def hash(self, password: str) -> str:
        await self._run("hash")
        return await super().hash(password)

    async def verify(self, hash: str, password: str) -> bool:
        result = await super().verify(hash, password)
        await self._run("verify")
        return result

    async def _run(self, during: str) -> None:
        if during == self._during and self._meanwhile is not None:
            action, self._meanwhile = self._meanwhile, None
            await action()


class World:
    """The services as `build_services` wires them, on the adapters of `build_memory_container`,
    plus helpers to seed and inspect state. The nodes of its pipeline do nothing and pass; what
    a test replaces it names: an adapter of the container (`swap`, for good), or nodes, settings
    and adapters of services built anew (`wired`). `test_world_wiring.py` holds it to the
    container."""

    def __init__(
        self, *, groups: ProviderGroups | None = None, zone: ZoneInfo = builders.ZONE
    ) -> None:
        """`groups`: the identity provider's groups give roles. `zone`: the days count in it."""
        self._values: dict[str, Any] = {"public_url": LINK_BASE, "zone": zone}
        if groups is not None:
            self._values |= {
                "oidc_issuer": "https://idp.example.org",
                "oidc_groups_claim": groups.claim,
                "oidc_admin_group": groups.admin_group,
            }
        self.settings = builders.service_settings(**self._values)
        self.clock = ManualClock(builders.NOW)
        self.container = replace(
            build_memory_container(self.clock, self.settings), oidc=FakeOidcProvider()
        )
        self.services = self.wired()

    def swap(self, **adapters: Any) -> None:
        """Put `adapters` in the place of the container's, for every service from now on."""
        self.container = replace(self.container, **adapters)
        self.services = self.wired()

    def wired(
        self,
        executors: Mapping[Node, NodeExecutor] | None = None,
        *,
        keep: Collection[Node] = (),
        settings: Mapping[str, Any] | None = None,
        **adapters: Any,
    ) -> Services:
        """The services built anew on what is stored here, with `executors` for their nodes,
        `settings` of the services (their `zone` too, but not one the container's adapters
        take) and `adapters` in the place of the world's. The nodes in `keep` are those the
        container has; any other does nothing and passes."""
        services = build_services(
            replace(self.container, **adapters),
            builders.service_settings(**self._values | dict(settings or {})),
        )
        given = executors or {}
        for node in NODES:
            if node is not Node.RECEIVE and (node in given or node not in keep):
                services.pipeline.replace_executor(node, given.get(node, PlaceholderNode()))
        return services

    # --- what the container has ------------------------------------------------------------------

    @property
    def zone(self) -> ZoneInfo:
        """The zone of `TZ`: what today is for the services."""
        return self.settings.zone

    @property
    def uow(self) -> MemoryUnitOfWorkFactory:
        return _fake(MemoryUnitOfWorkFactory, self.container.unit_of_work)

    @property
    def database(self) -> MemoryDatabase:
        return self.uow._database

    @property
    def object_store(self) -> MemoryObjectStore:
        return _fake(MemoryObjectStore, self.container.object_store)

    @property
    def hasher(self) -> FakePasswordHasher:
        return _fake(FakePasswordHasher, self.container.password_hasher)

    @property
    def cipher(self) -> FakeCipher:
        return _fake(FakeCipher, self.container.cipher)

    @property
    def totp(self) -> FakeTotp:
        return _fake(FakeTotp, self.container.totp)

    @property
    def idp(self) -> FakeOidcProvider:
        return _fake(FakeOidcProvider, self.container.oidc)

    @property
    def sender(self) -> FakeWebhookSender:
        return _fake(FakeWebhookSender, self.container.webhook_sender)

    @property
    def mail_server(self) -> MemoryMailServer:
        return _fake(MemoryMailServer, self.container.mail_server)

    @property
    def mail_provider(self) -> FakeMailOAuth:
        return _fake(FakeMailOAuth, self.container.mail_oauth)

    @property
    def folder_files(self) -> MemoryFolderFiles:
        return _fake(MemoryFolderFiles, self.container.folder_files)

    @property
    def patterns(self) -> PatternMatcher:
        return self.container.patterns

    @property
    def images(self) -> ImageNormaliser:
        return self.container.images

    @property
    def composer(self) -> PageComposer:
        return self.container.composer

    # --- the services -----------------------------------------------------------------------------

    @property
    def auth(self) -> AuthService:
        return self.services.auth

    @property
    def users(self) -> UserService:
        return self.services.users

    @property
    def roles(self) -> RoleService:
        return self.services.roles

    @property
    def proposals(self) -> ProposalService:
        return self.services.proposals

    @property
    def profiles(self) -> ProfileService:
        return self.services.profiles

    @property
    def spaces(self) -> SpaceService:
        return self.services.spaces

    @property
    def master_data(self) -> MasterDataService:
        return self.services.master_data

    @property
    def open_identifiers(self) -> OpenIdentifierService:
        return self.services.open_identifiers

    @property
    def logos(self) -> LogoService:
        return self.services.logos

    @property
    def template_previews(self) -> TemplatePreviewService:
        return self.services.template_previews

    @property
    def rules(self) -> RuleService:
        return self.services.rules

    @property
    def rule_applications(self) -> RuleApplicationService:
        return self.services.rule_applications

    @property
    def dates(self) -> DateRules:
        return self.services.dates

    @property
    def bulk(self) -> BulkService:
        return self.services.bulk

    @property
    def webhooks(self) -> WebhookService:
        return self.services.webhooks

    @property
    def push(self) -> PushService:
        return self.services.push

    @property
    def tasks(self) -> TaskService:
        return self.services.tasks

    @property
    def lenses(self) -> LensService:
        return self.services.lenses

    @property
    def mailboxes(self) -> MailboxService:
        return self.services.mailboxes

    @property
    def mail_sign_in(self) -> MailSignInService:
        return self.services.mail_sign_in

    @property
    def mail_rules(self) -> MailRuleService:
        return self.services.mail_rules

    @property
    def intake_folders(self) -> IntakeFolderService:
        return self.services.intake_folders

    @property
    def folder_rules(self) -> FolderRuleService:
        return self.services.folder_rules

    @property
    def relations(self) -> RelationService:
        return self.services.relations

    @property
    def expected(self) -> ExpectedService:
        return self.services.expected

    @property
    def stream(self) -> StreamService:
        return self.services.stream

    @property
    def documents(self) -> DocumentService:
        return self.services.documents

    @property
    def inbox(self) -> InboxService:
        return self.services.inbox

    @property
    def filling(self) -> FillingService:
        return self.services.filling

    @property
    def template_fields(self) -> TemplateFieldsService:
        return self.services.template_fields

    @property
    def retention(self) -> RetentionService:
        return self.services.retention

    @property
    def editing(self) -> EditingService:
        return self.services.editing

    @property
    def trash(self) -> TrashService:
        return self.services.trash

    @property
    def updates(self) -> UpdateService:
        return self.services.updates

    @property
    def presets(self) -> PresetService:
        return self.services.presets

    @property
    def configuration(self) -> ConfigurationService:
        return self.services.configuration

    @property
    def jobs(self) -> JobsService:
        return self.services.jobs

    @property
    def automation(self) -> AutomationService:
        return self.services.automation

    @property
    def indexing(self) -> IndexingService | None:
        return self.services.indexing

    @property
    def search(self) -> SearchService | None:
        return self.services.search

    @property
    def classifier(self) -> ClassifierService | None:
        return self.services.classifier

    def pipeline(
        self,
        executors: Mapping[Node, NodeExecutor] | None = None,
        *,
        keep: Collection[Node] = (),
        settings: Mapping[str, Any] | None = None,
        **adapters: Any,
    ) -> PipelineService:
        """The pipeline; built anew where a test names something (`wired`)."""
        if not (executors or keep or settings or adapters):
            return self.services.pipeline
        return self.wired(executors, keep=keep, settings=settings, **adapters).pipeline

    def oidc(self, **settings: Any) -> OidcService:
        service = self._with(settings).oidc
        assert service is not None
        return service

    def mail_intake(self, **settings: Any) -> MailIntakeService:
        return self._with(settings).mail_intake

    def folder_intake(self, **settings: Any) -> FolderIntakeService:
        return self._with(settings).folder_intake

    def webhook_delivery(self, **settings: Any) -> WebhookDeliveryService:
        return self._with(settings).webhook_delivery

    def maintenance(self, bus: EventBus | None = None) -> MaintenanceService:
        """The cleanup, every `MAINTENANCE_INTERVAL`, keeping what ended `builders.RETENTION`
        long and what lies in the trash `TRASH_DAYS` long."""
        return (self.services if bus is None else self.wired(event_bus=bus)).maintenance

    def fetching(self, fetcher: LogoFetcher) -> tuple[MasterDataService, LogoService]:
        """Master data and logos with fetching on."""
        services = self.wired(logo_fetcher=fetcher)
        return services.master_data, services.logos

    def desk(self, links: Links | None = None) -> TaskDesk:
        """Places tasks; without `links` at those of the settings."""
        return TaskDesk(
            self.container.cipher,
            self.container.templates,
            links=links or links_of(self.settings),
        )

    def _with(self, settings: Mapping[str, Any]) -> Services:
        return self.wired(settings=settings) if settings else self.services

    # --- seeding and inspecting ------------------------------------------------------------------

    async def user(self, name: str | None = None, role: Role = Role.USER) -> User:
        """A user with their personal space, seeded directly."""
        return await builders.seed_user(self.uow, name, role=role)

    async def set_active(self, user: User | UserId, active: bool) -> None:
        """Set directly: no session ends and no rule is paused, as `UserService` would do."""
        async with self.uow() as uow:
            stored = await uow.users.get(user.id if isinstance(user, User) else user)
            stored.active = active
            await uow.users.update(stored)
            await uow.commit()

    async def give(self, admin: User, member: User, *rights: TokenRight) -> RoleView:
        """`admin` gives `member` a role with `rights`."""
        name = f"{member.username} {rights[0]}"
        return await self.roles.create(Actor(admin.id), name, rights, [member.id])

    async def add(
        self, *items: Contact | DocumentType | Tag | FieldDefinition | Space | Document
    ) -> None:
        """Stored directly, without the service: no right is asked for, no event comes."""
        async with self.uow() as uow:
            for item in items:
                match item:
                    case Contact():
                        await uow.contacts.add(item)
                    case DocumentType():
                        await uow.document_types.add(item)
                    case Tag():
                        await uow.tags.add(item)
                    case FieldDefinition():
                        await uow.fields.add(item)
                    case Space():
                        await uow.spaces.add(item)
                    case Document():
                        await uow.documents.add(item)
            await uow.commit()

    async def shared_space(
        self, owner: User, *, readers: Iterable[User] = (), editors: Iterable[User] = ()
    ) -> Space:
        """A space of `owner` with these further members, stored directly."""
        space = builders.space(owner, readers=readers, editors=editors)
        await self.add(space)
        return space

    async def relations_of(self, document: Document) -> list[Relation]:
        """As stored, whoever may see them."""
        async with self.uow() as uow:
            return list(await uow.document_relations.of_document(document.id))

    def relations_told(self, since: int = 0) -> set[tuple[DocumentId, DocumentId | None]]:
        """The documents told of a relation since the `since`-th event, each with the other."""
        return {
            (event.document_id, event.related)
            for event in self.events()[since:]
            if isinstance(event, DocumentUpdated) and event.fields == (RELATIONS,)
        }

    async def mark_confirmed(self, document: Document) -> None:
        """Set directly on the stored document: nothing runs again as after a person's."""
        async with self.uow() as uow:
            stored = await uow.documents.get(document.id)
            stored.mark_confirmed(self.clock.now())
            await uow.documents.update(stored)
            await uow.commit()

    async def delete_for_good(self, actor: Actor, id: DocumentId) -> None:
        """`actor` deletes the document, and an admin deletes it from the trash for good."""
        await self.documents.delete(actor, id)
        admin = await self.user(role=Role.ADMIN)
        await self.trash.purge(Actor(admin.id), id)

    async def account(
        self, name: str | None = None, role: Role = Role.USER, password: str = builders.PASSWORD
    ) -> User:
        """A user with their personal space and password."""
        return await builders.seed_account(
            self.uow, self.hasher, name, role=role, password=password
        )

    async def personal_space(self, user: User) -> Space:
        async with self.uow() as uow:
            return await uow.spaces.get_personal(user.id)

    async def put_text(self, document: Document | DocumentId, text: str | bytes) -> None:
        """`text` as the parsed text of the document, stored as the parse step stores it."""
        id = document.id if isinstance(document, Document) else document
        data = text.encode() if isinstance(text, str) else text
        await self.object_store.put(text_key(id), data, content_type=media_types.TEXT)

    async def stored(
        self,
        owner: User,
        text: str | None = None,
        *,
        space: Space | None = None,
        contact: Contact | None = None,
        dated: date | None = None,
        confirmed: bool = False,
    ) -> Document:
        """A document of `owner` that went through the pipeline, with `text` as its parsed text
        where one is given, stored directly; in their personal space unless another is given."""
        document = builders.processed(owner, space or await self.personal_space(owner))
        changes: dict[str, Any] = {}
        if contact is not None:
            changes["contact_id"] = contact.id
        if dated is not None:
            changes["document_date"] = dated
        if changes:
            document.apply_changes(DocumentChanges(**changes), {}, self.clock.now())
        if confirmed:
            document.mark_confirmed(self.clock.now())
        await self.add(document)
        if text is not None:
            await self.put_text(document, text)
        return document

    async def arrive(
        self,
        owner: User,
        data: bytes | None = None,
        *,
        pipeline: PipelineService | None = None,
        text: str | bytes | None = None,
        filename: str = "a.pdf",
        **received: Any,
    ) -> Document:
        """A file `owner` uploads (a PDF of its own without `data`), with `text` as its parsed
        Markdown, processed by `pipeline`; the document as it is stored then."""
        pipeline = pipeline or self.pipeline()
        file = incoming_pdf() if data is None else incoming(data)
        document = await pipeline.receive(Actor(owner.id), file, filename=filename, **received)
        if text is not None:
            await self.put_text(document, text)
        await self.drain(pipeline)
        return await self.reload(document)

    async def reload(self, document: Document | DocumentId) -> Document:
        """The document as it is stored now, whoever may read it."""
        async with self.uow() as uow:
            return await uow.documents.get(
                document.id if isinstance(document, Document) else document
            )

    async def visible(self, user: UserId) -> list[Document]:
        """The documents within `user`'s reach, oldest first (as the lists read them)."""
        async with self.uow() as uow:
            found = await uow.documents.query_visible(user, DocumentFilter(), limit=PAGE_LIMIT)
        return found[::-1]

    async def drain(self, pipeline: PipelineService | None = None) -> int:
        """Run due jobs until none is left; returns how many ran."""
        return await builders.drain(pipeline or self.pipeline())

    def jobs_of(
        self,
        kind: str | None = None,
        *,
        node: Node | None = None,
        status: JobStatus | None = None,
    ) -> list[Job]:
        """The jobs there are, oldest first: of `kind`, of `node` and in `status`, where given."""
        return [
            job
            for job in self.database.jobs.values()
            if kind in (None, job.kind)
            and node in (None, job.payload.get("node"))
            and status in (None, job.status)
        ]

    def pushes(self, kind: PushKind) -> list[Job]:
        """The jobs that tell someone by push that `kind` happened."""
        return [job for job in self.jobs_of(PUSH_JOB) if job.payload.get("kind") == kind]

    def events(self) -> list[DomainEvent]:
        return list(self.database.outbox)

    def event_types(self) -> list[str]:
        return [event.type for event in self.database.outbox]


async def received(world: World) -> tuple[User, Document]:
    """A user and their document of three pages (`STACK`), processed."""
    owner = await world.user()
    document = await world.arrive(owner, STACK, filename="stack.pdf")
    return owner, document


def part(*pages: int | tuple[int, int] | tuple[int, int, int], replaces: bool = False) -> EditPart:
    """A part of pages of the original (a number), or of a source (source, page[, turn])."""
    picks = []
    for page in pages:
        if isinstance(page, int):
            picks.append(PagePick(0, page))
        else:
            picks.append(PagePick(*page))
    return EditPart(tuple(picks), replaces=replaces)


class StoredScene:
    """A user and their personal space, and what tests store there directly: contacts and
    document types (the documents are each test's own)."""

    def __init__(self, world: World, owner: User, space: Space) -> None:
        self.world, self.owner, self.space = world, owner, space

    @classmethod
    async def of(cls, world: World) -> Self:
        owner = await world.user()
        return cls(world, owner, await world.personal_space(owner))

    async def contact(self, name: str) -> ContactId:
        contact = builders.contact(name)
        await self.world.add(contact)
        return contact.id

    async def document_type(self, name: str, *, target: bool = False) -> DocumentTypeId:
        kind = builders.document_type(name, relation_target=target)
        await self.world.add(kind)
        return kind.id


def node_run(document: Document, node: Node, output: dict[str, object], *, why: str) -> NodeRun:
    """The first run of `node` that gave `output`: the judge's uncertain about `why`, any other
    node's OK."""
    result = NodeResult(
        outcome=Outcome.UNCERTAIN if node is Node.JUDGE else Outcome.OK,
        reasons=(written(why),) if node is Node.JUDGE else (),
        output=output,  # type: ignore[arg-type]
    )
    return builders.node_run(document, node, result)


async def ingest(
    world: World, service: PipelineService, sample: str = "scan.pdf"
) -> tuple[User, Document]:
    """A user's upload of a file of `SAMPLES`, processed by `service`."""
    owner = await world.user()
    data = (SAMPLES / sample).read_bytes()
    document = await world.arrive(owner, data, pipeline=service, filename=sample)
    return owner, document


CONFIRMED_ON = date(2022, 11, 25)
"""The date a person set on the document of `confirmed`."""


@dataclass(frozen=True)
class Confirmed:
    """A user's processed document of three pages (`STACK`) whose contact and date
    (`CONFIRMED_ON`) a person set, and a pipeline whose rules node runs the rules."""

    owner: User
    document: Document
    contact: ContactId
    pipeline: PipelineService


async def confirmed(world: World) -> Confirmed:
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Versicherung")
    document = await world.arrive(owner, STACK, filename="stack.pdf")
    await world.documents.change_metadata(
        Actor(owner.id),
        document.id,
        DocumentChanges(contact_id=contact.id, document_date=CONFIRMED_ON),
    )
    pipeline = world.pipeline(keep={Node.APPLY_RULES})
    return Confirmed(owner, document, contact.id, pipeline)


async def held_as_a_new_version(world: World, owner: User, document: Document) -> bool:
    """Whether the last run of the rules holds `document` for a review as a new version."""
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    entry = ProcessingHistory(log).latest(Node.APPLY_RULES)
    return entry is not None and ReasonCode.NEW_VERSION in {
        reason.code for reason in entry.result.reasons
    }
