"""Committed state shared by the in-memory unit of work, job queue and event bus."""

import asyncio
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

from lekto.core.domain.bulk import BulkOperation
from lekto.core.domain.classifier import ClassifierModel
from lekto.core.domain.date_trigger import DateMark
from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.entity import Identified
from lekto.core.domain.events import DomainEvent
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.first_runs import FieldVerdict, FirstRun
from lekto.core.domain.folder_intake import FolderOrigin, FolderRecord, FolderSighting
from lekto.core.domain.folder_rules import FolderRule
from lekto.core.domain.identity import ApiToken, ExternalIdentity, KnownDevice, Session, ViaToken
from lekto.core.domain.ids import DocumentId, EventId, IntakeFolderId, JobId, RuleId, UserId
from lekto.core.domain.inbox import Confirmation
from lekto.core.domain.intake_folders import IntakeFolder
from lekto.core.domain.jobs import Job
from lekto.core.domain.lenses import Lens
from lekto.core.domain.mail import Mailbox
from lekto.core.domain.mail_intake import MailOrigin, MailRecord
from lekto.core.domain.mail_rules import MailRule
from lekto.core.domain.master_data import Contact, DocumentType, MasterData, Tag
from lekto.core.domain.pipeline import NodeRun
from lekto.core.domain.proposals import Proposal
from lekto.core.domain.push import PushDevice, PushPreferences
from lekto.core.domain.relations import Relation
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rules import Rule
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.domain.validation import name_key
from lekto.core.domain.versions import DocumentVersion
from lekto.core.ports.wakeup import Channel


@dataclass(frozen=True)
class Table[E: Identified[UUID]]:
    """A kind of entity: its name in errors and the keys that must be unique across the table;
    with `keeps_first` a row is only inserted, and the commit keeps a row another unit committed
    meanwhile, as SQL's insert with ON CONFLICT DO NOTHING."""

    name: str
    unique_keys: Callable[[E], Iterable[Hashable]]
    keeps_first: bool = False


def row_key(kind: str, *parts: object) -> UUID:
    """The key of a row that has no id of its own: of its table's `kind`, by what makes it one
    (`parts`), as the primary key of the SQL table."""
    return uuid5(NAMESPACE_URL, ":".join(["lekto", kind, *map(str, parts)]))


@dataclass
class DateMarkRow:
    """A mark of a rule with the trigger `date` (a row keyed by `date_mark_row_id`)."""

    id: UUID
    mark: DateMark


def date_mark_row_id(rule: RuleId, document: DocumentId, day: date) -> UUID:
    """The key of the row of `rule`'s mark on `document` for `day`."""
    return row_key("date-mark", rule, document, day)


@dataclass
class RelationRow:
    """A relation between two documents (a row keyed by `relation_row_id`)."""

    id: UUID
    relation: Relation
    version: int


@dataclass
class DocumentVersionRow:
    """A version of a document's original (a row keyed by `document_version_row_id`)."""

    id: UUID
    version: DocumentVersion
    trashed: bool = False  # its document lies in the trash


def document_version_row_id(document: DocumentId, number: int) -> UUID:
    """The key of the row of version `number` of `document`."""
    return row_key("document-version", document, number)


def _version_keys(row: DocumentVersionRow) -> Iterable[Hashable]:
    # Unique among the documents in use, as the SQL schema's partial index.
    return [] if row.trashed else [("sha256", row.version.sha256)]


def relation_row_id(newer: DocumentId, older: DocumentId) -> UUID:
    """The key of the row of the relation from `newer` to `older`."""
    return row_key("relation", newer, older)


@dataclass
class SightingRow:
    """A file a folder's run saw (a row keyed by `sighting_row_id`)."""

    id: UUID
    folder_id: IntakeFolderId
    sighting: FolderSighting


def sighting_row_id(folder: IntakeFolderId, path: str) -> UUID:
    """The key of the row of the sighting of `path` in `folder`."""
    return row_key("sighting", folder, path)


@dataclass
class FactsRow:
    """The facts of one document (a row keyed by the document's id)."""

    id: DocumentId
    facts: tuple[DocumentFact, ...]
    version: int


@dataclass(frozen=True)
class SeenMark:
    """A user's seen mark on a document: when, whether a move set it silently (it keeps the
    document from being new but is no seeing, `InboxRepository.mark_seen`), and through which
    API token."""

    at: datetime
    silent: bool = False
    via: ViaToken | None = None


@dataclass
class SeenRow:
    """A user's seen mark on a document (a row keyed by `seen_row_id`)."""

    id: UUID
    user_id: UserId
    document_id: DocumentId
    mark: SeenMark


def seen_row_id(user: UserId, document: DocumentId) -> UUID:
    """The key of the row of `user`'s mark on `document`."""
    return row_key("seen", user, document)


@dataclass
class ConfirmationRow:
    """Who confirmed a document last (a row keyed by the document's id)."""

    id: DocumentId
    confirmation: Confirmation


@dataclass
class FirstRunRow:
    """A document's first run (a row keyed by the document's id)."""

    id: DocumentId
    run: FirstRun


@dataclass
class VerdictRow:
    """A verdict on a field of a document (a row keyed by `verdict_row_id`)."""

    id: UUID
    verdict: FieldVerdict


def verdict_row_id(document: DocumentId, field: str) -> UUID:
    """The key of the row of the verdict on `field` of `document`."""
    return row_key("verdict", document, field)


def _user_keys(user: User) -> Iterable[Hashable]:
    keys: list[Hashable] = [("username", name_key(user.username))]
    if user.display_name is not None:
        keys.append(("display name", name_key(user.display_name)))
    return keys


def _space_keys(space: Space) -> Iterable[Hashable]:
    if space.personal_of is not None:
        return [("personal", space.personal_of)]
    return [("name", name_key(space.name))]


def _role_keys(role: CustomRole) -> Iterable[Hashable]:
    return [("name", name_key(role.name))]


def _proposal_keys(proposal: Proposal) -> Iterable[Hashable]:
    return [("name", proposal.kind, proposal.key)]


def _name_keys(item: MasterData) -> Iterable[Hashable]:
    return [("name", name_key(item.name))]


def _contact_keys(contact: Contact) -> Iterable[Hashable]:
    return [
        *_name_keys(contact),
        *(("alias", name_key(alias)) for alias in contact.aliases),
        *(("identifier", *item.key) for item in contact.identifiers),
    ]


def _tag_keys(tag: Tag) -> Iterable[Hashable]:
    return [("name", tag.scope, name_key(tag.name))]


def _document_keys(document: Document) -> Iterable[Hashable]:
    # Unique among the documents in use, as the SQL schema's partial index.
    return [] if document.trash is not None else [("sha256", document.sha256)]


def _lens_keys(lens: Lens) -> Iterable[Hashable]:
    return [("name", lens.owner_id, name_key(lens.name))]


def _mailbox_keys(mailbox: Mailbox) -> Iterable[Hashable]:
    return [("name", name_key(mailbox.name))]


def _mail_record_keys(record: MailRecord) -> Iterable[Hashable]:
    return [("uid", record.mailbox_id, record.folder, record.uidvalidity, record.uid)]


def _intake_folder_keys(folder: IntakeFolder) -> Iterable[Hashable]:
    return [("name", name_key(folder.name))]


def _rule_keys(rule: Rule) -> Iterable[Hashable]:
    """The rule of a type's title pattern: one per type while it lives, as the primary key of
    `title_pattern_rules`; a deleted rule keeps no type (`Rule.delete`)."""
    if rule.managed_by is not None and rule.deleted_at is None:
        return [("managed_by", rule.managed_by)]
    return []


def _no_keys(item: Identified[UUID]) -> Iterable[Hashable]:
    return []


def _session_keys(session: Session) -> Iterable[Hashable]:
    return [("token", session.token_hash)]


def _token_keys(token: ApiToken) -> Iterable[Hashable]:
    return [("token", token.token_hash)]


def _known_device_keys(device: KnownDevice) -> Iterable[Hashable]:
    return [("token", device.token_hash)]


def _push_device_keys(device: PushDevice) -> Iterable[Hashable]:
    return [("endpoint", device.endpoint)]


def _external_identity_keys(identity: ExternalIdentity) -> Iterable[Hashable]:
    return [("subject", identity.issuer, identity.subject)]


def _classifier_model_keys(model: ClassifierModel) -> Iterable[Hashable]:
    return [("number", model.number)]


USERS = Table("user", _user_keys)
ROLES = Table("role", _role_keys)
PROPOSALS = Table("proposal", _proposal_keys)
PROFILES = Table("profile", _no_keys)
SPACES = Table("space", _space_keys)
CONTACTS = Table("contact", _contact_keys)
DOCUMENT_TYPES = Table[DocumentType]("document type", _name_keys)
TAGS = Table("tag", _tag_keys)
FIELDS = Table[FieldDefinition]("field", _name_keys)
DOCUMENTS = Table("document", _document_keys)
CREDENTIALS = Table("credential", _no_keys)
SESSIONS = Table("session", _session_keys)
API_TOKENS = Table("API token", _token_keys)
KNOWN_DEVICES = Table("known device", _known_device_keys)
PUSH_DEVICES = Table("push device", _push_device_keys)
PUSH_PREFERENCES: Table[PushPreferences] = Table("push preferences", _no_keys)
EXTERNAL_IDENTITIES = Table("external identity", _external_identity_keys)
LOGIN_FAILURES = Table("login failures", _no_keys)
RULES = Table("rule", _rule_keys)
RULE_VERSIONS = Table("rule version", _no_keys)
RULE_APPLICATIONS = Table("rule application", _no_keys)
RULE_DATE_MARKS = Table("rule date mark", _no_keys)
DATE_EVENT_MARKS = Table("date event mark", _no_keys)
BULK_OPERATIONS = Table[BulkOperation]("bulk operation", _no_keys)
DOCUMENT_FACTS = Table[FactsRow]("document facts", _no_keys)
DOCUMENT_RELATIONS = Table[RelationRow]("document relation", _no_keys)
DOCUMENT_VERSIONS = Table[DocumentVersionRow]("document version", _version_keys)
CLASSIFIER_MODELS = Table("classifier model", _classifier_model_keys)
WEBHOOKS = Table("webhook", _no_keys)
WEBHOOK_DELIVERIES = Table("webhook delivery", _no_keys)
TASKS = Table("task", _no_keys)
LENSES = Table("lens", _lens_keys)
MAILBOXES = Table("mailbox", _mailbox_keys)
MAIL_RECORDS = Table("mail record", _mail_record_keys)
MAIL_ORIGINS = Table[MailOrigin]("mail origin", _no_keys)
MAIL_RULES = Table[MailRule]("mail rule", _no_keys)
INTAKE_FOLDERS = Table("intake folder", _intake_folder_keys)
FOLDER_RULES = Table[FolderRule]("folder rule", _no_keys)
FOLDER_RECORDS = Table[FolderRecord]("folder record", _no_keys)
FOLDER_SIGHTINGS = Table[SightingRow]("folder sighting", _no_keys)
FOLDER_ORIGINS = Table[FolderOrigin]("folder origin", _no_keys)
# What the inbox keeps: when each user saw a document last, who confirmed it last.
SEEN_MARKS = Table[SeenRow]("seen mark", _no_keys)
CONFIRMATIONS = Table[ConfirmationRow]("confirmation", _no_keys)
# What processing facts keep: the first runs, the verdicts by document and field.
FIRST_RUNS = Table[FirstRunRow]("first run", _no_keys, keeps_first=True)
FIELD_VERDICTS = Table[VerdictRow]("field verdict", _no_keys, keeps_first=True)


@dataclass
class Retry:
    """A failed delivery, due again at `due`."""

    position: int
    attempts: int
    due: datetime


@dataclass
class SubscriptionState:
    """Delivery state of one subscriber, kept with the outbox: it outlives the bus."""

    cursor: int  # outbox position of the next new event
    retries: list[Retry] = field(default_factory=list)  # failed events, in order of failure


@dataclass
class MemoryDatabase:
    """What has been committed. Rows are private copies; insertion order is creation order."""

    tables: dict[str, dict[UUID, Identified[UUID]]] = field(default_factory=dict)
    processing_log: list[NodeRun] = field(default_factory=list)
    outbox: list[DomainEvent] = field(default_factory=list)
    recorded_at: dict[EventId, datetime] = field(default_factory=dict)  # when committed
    purged: set[int] = field(default_factory=set)  # outbox positions removed by `purge`
    jobs: dict[JobId, Job] = field(default_factory=dict)
    subscriptions: dict[str, SubscriptionState] = field(default_factory=dict)
    locks: dict[str, asyncio.Lock] = field(default_factory=dict)  # see MemoryUnitOfWork.lock
    # Told what a commit queued (a channel, and the job's kind on `JOBS`): see `MemoryWakeup`.
    listeners: list[Callable[[Channel, str | None], None]] = field(default_factory=list)

    @property
    def seen(self) -> dict[tuple[UserId, DocumentId], SeenMark]:
        """The seen marks committed, by user and document."""
        rows = cast(Iterable[SeenRow], self.tables.get(SEEN_MARKS.name, {}).values())
        return {(row.user_id, row.document_id): row.mark for row in rows}

    @property
    def confirmations(self) -> dict[DocumentId, Confirmation]:
        """The confirmations committed, by document."""
        rows = cast(Iterable[ConfirmationRow], self.tables.get(CONFIRMATIONS.name, {}).values())
        return {row.id: row.confirmation for row in rows}
