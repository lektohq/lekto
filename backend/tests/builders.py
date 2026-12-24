"""Test data builders shared by unit tests and contract suites.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import itertools
import re
import tempfile
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Protocol
from zoneinfo import ZoneInfo

import pytest
from pydantic import TypeAdapter

from lekto.adapters.outbound.liquid import LiquidTemplateRenderer
from lekto.adapters.outbound.memory.releases import FakeReleaseFeed
from lekto.composition.container import (
    Container,
    build_memory_container,
    classifier_policy_of,
    event_retry_of,
    indexing_policy_of,
    links_of,
    neighbours_policy_of,
    policy_of,
    retry_policy_of,
    search_policy_of,
    session_policy_of,
    thresholds_of,
    webhook_policy_of,
)
from lekto.composition.settings import Settings
from lekto.core.domain.classification import CHECKS, FieldCheck, checks_to_json, node_reasons
from lekto.core.domain.documents import Document, RuleReview, Sha256
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.folder_intake import FolderOrigin
from lekto.core.domain.identity import Credential, ViaToken, check_new_password
from lekto.core.domain.ids import (
    ApiTokenId,
    DocumentId,
    FolderRecordId,
    IntakeFolderId,
    MailboxId,
    MailRecordId,
    RuleId,
    SpaceId,
    UserId,
    WebhookId,
    new_id,
)
from lekto.core.domain.jobs import Job, JobState
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.mail_intake import MailOrigin, OriginRole
from lekto.core.domain.master_data import Contact, DocumentType, Tag
from lekto.core.domain.pipeline import Lane, Node, NodeResult, NodeRun, Outcome
from lekto.core.domain.reasons import written
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.search import IndexDocument, Visibility
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.tasks import Task, TaskKind, TaskStep
from lekto.core.domain.text_match import path_regex, path_subject
from lekto.core.domain.users import Role, User
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.identity import PasswordHasher
from lekto.core.ports.search_index import SearchQuery
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._executors import DeferredResult
from lekto.core.services.pipeline import IncomingFile, PipelineService

RELEASE = "1.0.0"
"""A version of a release, for the composition to run as."""


def released_container(monkeypatch: pytest.MonkeyPatch) -> Container:
    """The memory container with a release feed, the composition running `RELEASE`: the services
    built from it name every kind of job they can run (the look for updates only so)."""
    monkeypatch.setattr("lekto.composition.container.__version__", RELEASE)
    return replace(build_memory_container(), release_feed=FakeReleaseFeed())


def settings_of(**values: Any) -> Settings:
    """The shipped defaults with `values`: a text is read as its setting reads it (a URL is a
    URL), and a name that is no setting is refused. Other values stand as given, and nothing
    else is checked (no secret key, no consistency, no limit a test goes below)."""
    unknown = sorted(set(values) - set(Settings.model_fields))
    if unknown:
        raise TypeError(f"no setting {', '.join(unknown)}")
    checked: dict[str, Any] = {}
    for name, value in values.items():
        if not isinstance(value, str):
            checked[name] = value
            continue
        field = Settings.model_fields[name]
        annotation: Any = field.annotation
        kind: Any = Annotated[annotation, *field.metadata] if field.metadata else annotation
        checked[name] = TypeAdapter(kind).validate_python(value)
    return Settings.model_construct(**checked)


DEFAULT_SETTINGS = settings_of()
"""The shipped defaults (`docs/reference/configuration.md`): tests take thresholds and
limits from here, so the one source of a default is `composition/settings.py`."""
# Templates of rules and title patterns, as the memory container renders them.
TEMPLATES = LiquidTemplateRenderer(
    locale=DEFAULT_SETTINGS.locale_code, currency=DEFAULT_SETTINGS.locale_currency
)
THRESHOLDS = thresholds_of(DEFAULT_SETTINGS)
PUBLIC_URL = "https://lekto.example.org"
PUBLIC_SETTINGS = settings_of(public_url=PUBLIC_URL)
"""The default settings with a public URL (`LEKTO_PUBLIC_URL`)."""
LINKS = links_of(PUBLIC_SETTINGS)
"""Where the core's links lead in tests: a public URL, the shipped prefixes."""
NO_LINKS = links_of(DEFAULT_SETTINGS)
"""Without `LEKTO_PUBLIC_URL`."""
CLASSIFICATION = policy_of(DEFAULT_SETTINGS)
CLASSIFIER = classifier_policy_of(DEFAULT_SETTINGS)
INDEXING = indexing_policy_of(DEFAULT_SETTINGS)
NEIGHBOURS = neighbours_policy_of(DEFAULT_SETTINGS)
SEARCH = search_policy_of(DEFAULT_SETTINGS)
RETENTION = DEFAULT_SETTINGS.cleanup_retention
"""How long logs and done jobs are kept, as configured by default."""

WEBHOOKS = webhook_policy_of(DEFAULT_SETTINGS)
RETRY = retry_policy_of(DEFAULT_SETTINGS)
SESSIONS = session_policy_of(DEFAULT_SETTINGS)
EVENT_RETRY = event_retry_of(DEFAULT_SETTINGS)
ZONE = ZoneInfo("Europe/Berlin")
"""The zone of `TZ` in the service tests."""


def service_settings(*, zone: ZoneInfo = ZONE, **values: Any) -> Settings:
    """The shipped defaults with `values` (`settings_of`), the days counted in `zone`."""
    settings = settings_of(**values)
    settings._time_zone = zone.key
    return settings


NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
LATE = datetime(2026, 10, 6, 23, 30, tzinfo=UTC)
"""Just before midnight by UTC: 01:30 on 7 October in `ZONE`."""
WEST = ZoneInfo("America/New_York")
"""A zone west of UTC."""
EARLY = datetime(2026, 10, 6, 0, 30, tzinfo=UTC)
"""Just after midnight by UTC: 20:30 on 5 October in `WEST`."""
ARRIVALS = ((ZONE, LATE, date(2026, 10, 7)), (WEST, EARLY, date(2026, 10, 5)))
"""A zone of `TZ`, a moment on 6 October by UTC and its day in the zone, the next and the one
before."""
VIA = ViaToken(ApiTokenId(uuid.UUID("00000000-0000-4000-8000-00000000c1a0")), "Claude")
"""An API token a person decided through."""
HOUR = timedelta(hours=1)

# The sample files of the tests (made by `samples/make_samples.py`).
SAMPLES = Path(__file__).parent / "samples"

# LEKTO_SECRET_KEY for tests (32 bytes, base64); never use it elsewhere.
SECRET_KEY = "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdC0="
PASSWORD = "correct horse battery"
# LEKTO_API_FORWARDED_ALLOW_IPS for tests.
TRUSTED_PROXY = "127.0.0.1"

OK = NodeResult(outcome=Outcome.OK)
UNCERTAIN = NodeResult(outcome=Outcome.UNCERTAIN, reasons=(written("new contact"),), confidence=0.4)
FAILED = NodeResult(outcome=Outcome.FAILED, reasons=(written("OCR crashed"),))


class PlaceholderNode:
    """Node executor that does nothing and passes."""

    async def run(self, document: Document) -> NodeResult:
        return NodeResult(outcome=Outcome.OK)


class Returns:
    """Node executor that returns a fixed result (one to complete when stored, too)."""

    def __init__(self, result: NodeResult | DeferredResult) -> None:
        self.result = result
        self.calls = 0

    async def run(self, document: Document) -> NodeResult | DeferredResult:
        self.calls += 1
        return self.result


_numbers = itertools.count(1)


def _unique(prefix: str) -> str:
    return f"{prefix}-{next(_numbers)}"


def user(name: str | None = None, *, role: Role = Role.USER) -> User:
    return User.create(username=name or _unique("user"), role=role, now=NOW)


def admin(name: str | None = None) -> User:
    return user(name, role=Role.ADMIN)


def space(
    editor: User,
    name: str | None = None,
    *,
    readers: Iterable[User] = (),
    editors: Iterable[User] = (),
) -> Space:
    """A space `editor` edits (as its creator), shared with `readers` and further `editors`."""
    members = {
        **{reader.id: SpaceRole.READ for reader in readers},
        **{other.id: SpaceRole.EDIT for other in editors},
        editor.id: SpaceRole.EDIT,
    }
    return Space.create(name=name or _unique("space"), members=members, now=NOW)


async def seed_user(
    uow: UnitOfWorkFactory, name: str | None = None, *, role: Role = Role.USER
) -> User:
    """A user with their personal space, stored directly."""
    seeded = user(name, role=role)
    async with uow() as unit:
        await unit.users.add(seeded)
        await unit.spaces.add(personal_space(seeded))
        await unit.commit()
    return seeded


async def seed_account(
    uow: UnitOfWorkFactory,
    hasher: PasswordHasher,
    name: str | None = None,
    *,
    role: Role = Role.USER,
    password: str = PASSWORD,
) -> User:
    """A user with their personal space and `password`, stored directly."""
    seeded = await seed_user(uow, name, role=role)
    async with uow() as unit:
        await unit.credentials.add(
            Credential(
                user_id=seeded.id,
                password_hash=await hasher.hash(check_new_password(password, seeded.username)),
            )
        )
        await unit.commit()
    return seeded


def personal_space(user: User) -> Space:
    return Space.create_personal(user=user.id, now=NOW)


def contact(name: str, **fields: Any) -> Contact:
    """`fields` as `Contact.create` takes them, at `NOW` unless they say when."""
    return Contact.create(**{"name": name, "now": NOW, **fields})


def document_type(name: str, **fields: Any) -> DocumentType:
    """`fields` as `DocumentType.create` takes them, at `NOW` unless they say when."""
    return DocumentType.create(**{"name": name, "now": NOW, **fields})


def tag(name: str, *, parent: Tag | None = None, **fields: Any) -> Tag:
    """`fields` as `Tag.create` takes them, at `NOW` unless they say when; below `parent`."""
    above = {} if parent is None else {"parent_id": parent.id}
    return Tag.create(**{"name": name, "now": NOW, **above, **fields})


def field(name: str, data_type: FieldType, **fields: Any) -> FieldDefinition:
    """`fields` as `FieldDefinition.create` takes them, at `NOW` unless they say when."""
    return FieldDefinition.create(**{"name": name, "data_type": data_type, "now": NOW, **fields})


def path_results(
    wanted: Iterable[tuple[str, str]], paths: Mapping[str, str]
) -> dict[tuple[str, str], bool]:
    """Whether each path matches each pattern, by field and pattern (`text_match.PathMatches`),
    as a run computes them beforehand; here with `re`, without a time limit."""
    found: dict[tuple[str, str], bool] = {}
    for field, pattern in wanted:
        subject = path_subject(paths.get(field, ""))
        if subject is not None:
            found[(field, pattern)] = (
                re.search(path_regex(pattern), subject, re.IGNORECASE) is not None
            )
    return found


def sha256(content: str | None = None) -> Sha256:
    return Sha256.of((content or _unique("content")).encode())


def document(
    uploader: User | UserId | None,
    in_space: Space | SpaceId,
    *,
    content: str | None = None,
    filename: str = "scan.pdf",
) -> Document:
    """A freshly received document `uploader` uploaded; OCR is due."""
    document = Document.receive(
        uploaded_by=uploader.id if isinstance(uploader, User) else uploader,
        space_id=in_space.id if isinstance(in_space, Space) else in_space,
        sha256=sha256(content),
        original_filename=filename,
        media_type="application/pdf",
        result=OK,
        now=NOW,
    )
    document.pull_events()
    return document


def received() -> Document:
    """A freshly received document of a new user, in their personal space."""
    uploader = user()
    return document(uploader, personal_space(uploader))


def run_pipeline(
    document: Document,
    results: dict[Node, NodeResult] | None = None,
    *,
    now: datetime = NOW,
    before: Callable[[Node], object] | None = None,
) -> Document:
    """Run the due nodes with OK (or the given results) at `now`, one at a time in graph order,
    until processing stops; `before` is called with each node before its result is stored
    (to change the document as the node would)."""
    results = results or {}
    while True:
        run = document.processing.run
        due = [node for node in document.processing.due() if document.is_awaiting(node, run)]
        if not due:
            return document
        if before is not None:
            before(due[0])
        document.record_result(due[0], run, results.get(due[0], OK), now)


def processed(
    owner: User | None,
    in_space: Space,
    results: dict[Node, NodeResult] | None = None,
    *,
    content: str | None = None,
) -> Document:
    """A document whose pipeline has run; green unless `results` say otherwise."""
    result = run_pipeline(document(owner, in_space, content=content), results)
    result.pull_events()
    return result


def sure(field: str, value: JsonValue, **fields: Any) -> FieldCheck:
    """A check that found `value` for `field`."""
    values: dict[str, Any] = {"outcome": Outcome.OK, "confidence": 1.0, "value": value}
    return FieldCheck(field=field, **{**values, **fields})


def unsure(field: str, suggestion: JsonValue = None, **fields: Any) -> FieldCheck:
    """A check that leaves `field` to a person."""
    values: dict[str, Any] = {
        "outcome": Outcome.UNCERTAIN,
        "confidence": 0.5,
        "reasons": (written("unsure"),),
        "suggestion": suggestion,
    }
    return FieldCheck(field=field, **{**values, **fields})


def checked(*checks: FieldCheck, **fields: Any) -> NodeResult:
    """What a node gives with `checks`: uncertain by the reasons of those that are open."""
    uncertain = [check for check in checks if not check.ok]
    values: dict[str, Any] = {
        "outcome": Outcome.UNCERTAIN if uncertain else Outcome.OK,
        "reasons": node_reasons(uncertain),
        "model_version": "fake-llm 1",
        "output": {CHECKS: checks_to_json(list(checks))},
    }
    return NodeResult(**{**values, **fields})


def _id_of(document: Document | DocumentId) -> DocumentId:
    return document.id if isinstance(document, Document) else document


def node_run(
    document: Document | DocumentId,
    node: Node = Node.RECEIVE,
    result: NodeResult = OK,
    **fields: Any,
) -> NodeRun:
    """The entry of a node in the processing log, of the first run unless `fields` say
    otherwise."""
    values: dict[str, Any] = {
        "run": 1,
        "pipeline_version": "0.1.0",
        "started_at": NOW,
        "duration": timedelta(0),
    }
    return NodeRun(document_id=_id_of(document), node=node, result=result, **{**values, **fields})


def version(document: Document, **fields: Any) -> DocumentVersion:
    """The version `document` came in with: its file, by who uploaded it; `fields` override any
    of its fields."""
    values: dict[str, Any] = {
        "number": 1,
        "sha256": document.sha256,
        "original_filename": "scan.pdf",
        "media_type": "application/pdf",
        "kind": VersionKind.RECEIVED,
        "created_at": NOW,
        "created_by": document.uploaded_by,
    }
    return DocumentVersion(document_id=document.id, **{**values, **fields})


def relation(newer: Document | DocumentId, older: Document | DocumentId, **fields: Any) -> Relation:
    """A relation Lekto suggests, from the newer to the older document; `fields` override any
    of its fields."""
    values: dict[str, Any] = {
        "origin": RelationOrigin.LEKTO,
        "state": RelationState.SUGGESTED,
        "created_at": NOW,
    }
    return Relation(newer=_id_of(newer), older=_id_of(older), **{**values, **fields})


def mail_origin(document: Document | DocumentId, **fields: Any) -> MailOrigin:
    """A document that came as the letter of a mail, in a mailbox and record of its own unless
    `fields` give them; they override any of its fields."""
    values: dict[str, Any] = {
        "record_id": MailRecordId(new_id()),
        "mailbox_id": MailboxId(new_id()),
        "mailbox": "Household",
        "rule": None,
        "role": OriginRole.COVER,
        "letter": 0,
        "message_id": None,
        "sender": (),
        "to": (),
        "cc": (),
        "subject": "Rechnung",
        "sent_at": None,
        "arrived_at": NOW,
    }
    return MailOrigin(document_id=_id_of(document), **{**values, **fields})


def folder_origin(document: Document | DocumentId, **fields: Any) -> FolderOrigin:
    """A document that came as a file of an intake folder, a folder and record of its own
    unless `fields` give them; they override any of its fields."""
    values: dict[str, Any] = {
        "record_id": FolderRecordId(new_id()),
        "folder_id": IntakeFolderId(new_id()),
        "folder": "Scanner",
        "rule": None,
        "path": "post/brief.pdf",
        "read_at": NOW,
    }
    return FolderOrigin(document_id=_id_of(document), **{**values, **fields})


def rule_review(
    text: str,
    rule: RuleId | None = None,
    since: datetime = NOW,
    *,
    by: str = "Audit",
    version: int = 1,
) -> RuleReview:
    """A review the rule named `by` asks with `text`."""
    return RuleReview(written(text).by_rule(by), rule or RuleId(new_id()), version, since)


def task(**fields: Any) -> Task:
    """A task of a rule's step, not sent yet; `fields` override what it is created with."""
    values: dict[str, Any] = {
        "kind": TaskKind.ASK,
        "document_id": DocumentId(new_id()),
        "node": Node.APPLY_RULES,
        "run": 1,
        "webhook_id": WebhookId(new_id()),
        "owner_id": UserId(new_id()),
        "step": TaskStep(RuleId(new_id()), 2, "Invoices", "ask", SpaceId(new_id())),
        "timeout": timedelta(minutes=5),
        "now": NOW,
    }
    return Task.create(**{**values, **fields})


# Received files of the tests; the directory is removed when the test process ends.
_INCOMING = tempfile.TemporaryDirectory(prefix="lekto-tests-")


def incoming(data: bytes) -> IncomingFile:
    """`data` as a received file, ready for `PipelineService.receive`."""
    path = Path(_INCOMING.name) / uuid.uuid4().hex
    path.write_bytes(data)
    return IncomingFile.of(path)


def incoming_pdf() -> IncomingFile:
    """A PDF file with unique content."""
    return incoming(b"%PDF-1.7\n" + new_id().hex.encode())


def skip_classification(pipeline: PipelineService) -> PipelineService:
    """Let classification and field extraction pass as OK, for tests about other things."""
    for node in (Node.JUDGE, Node.FIELDS):
        pipeline.replace_executor(node, PlaceholderNode())
    return pipeline


def index_document(**fields: Any) -> IndexDocument:
    """A green document in a random space, for the search index; `fields` override any of its
    fields."""
    values: dict[str, Any] = {
        "id": DocumentId(new_id()),
        "version": 1,
        "space_id": SpaceId(new_id()),
        "lane": Lane.GREEN,
        "title": _unique("title"),
        "filename": "scan.pdf",
        "created_at": NOW,
    }
    values.update(fields)
    return IndexDocument(**values)


def search_query(text: str, visibility: Visibility, **fields: Any) -> SearchQuery:
    """A query of the index with the shipped semantic ratio unless `fields` give one."""
    fields.setdefault("semantic_ratio", SEARCH.semantic_ratio)
    return SearchQuery(text=text, visibility=visibility, **fields)


class RunsJobs(Protocol):
    async def run_next_job(self) -> bool: ...


async def drain(runner: RunsJobs) -> int:
    """Run `runner`'s due jobs until none is left; returns how many ran."""
    count = 0
    while await runner.run_next_job():
        count += 1
    return count


async def queued_jobs(uow: UnitOfWorkFactory, kind: str, *, now: datetime) -> list[Job]:
    """The jobs of `kind` that wait to run at `now`, due or planned, as the queue lists them
    (`JobQueue.find`, by when they are due): read, none claimed."""
    async with uow() as unit:
        return await unit.jobs.find(
            now=now, states=(JobState.DUE, JobState.PLANNED), kind=kind, limit=1000
        )
