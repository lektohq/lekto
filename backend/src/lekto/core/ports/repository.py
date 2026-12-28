"""Metadata persistence: one repository per aggregate, all reached through the unit of work.

First adapter: SQLAlchemy on SQLite or Postgres.

Common rules for every adapter:
- Reads return copies; changing an entity has no effect until `update` and commit.
- `add` keeps the entity's version; `update` succeeds only if the stored version equals the
  entity's version, then increments both. Otherwise it raises ConcurrencyError (at the latest on
  commit).
- Uniqueness (raises ConflictError at the latest on commit): usernames; names of roles; display
  names of
  users (that none is another user's username the services check under a lock); names of the
  spaces that are nobody's personal one; one personal space per user; names of contacts,
  document types and field definitions, and of tags per scope; the original (SHA-256).
  Names compare regardless of case. The services look a name up before they write and name it
  in their message ("'X' already exists"); the adapter's rule holds for two requests at once
  as well.
- `get` raises NotFoundError, `find` returns None.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.aggregates import FieldSum
from lekto.core.domain.bulk import BulkOperation
from lekto.core.domain.classifier import ClassifierModel
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.date_trigger import DateMark
from lekto.core.domain.document_facts import DocumentFact, FactCriterion
from lekto.core.domain.documents import Channel, Document, Sha256
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType, FieldValue, sort_value
from lekto.core.domain.filters import FilterCondition, Without
from lekto.core.domain.first_runs import FieldVerdict, FirstRun, Verdict
from lekto.core.domain.folder_intake import (
    FolderOrigin,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
)
from lekto.core.domain.folder_rules import FolderRule
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import (
    ApiTokenId,
    BulkOperationId,
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    FolderRecordId,
    FolderRuleId,
    IntakeFolderId,
    LensId,
    MailboxId,
    MailRecordId,
    MailRuleId,
    ProposalId,
    RoleId,
    RuleApplicationId,
    RuleId,
    SpaceId,
    TagId,
    TaskId,
    UserId,
    WebhookId,
    ends_with,
    id_reference,
)
from lekto.core.domain.inbox import Confirmation, InboxGroup, InboxTab
from lekto.core.domain.intake_folders import IntakeFolder
from lekto.core.domain.lenses import Lens
from lekto.core.domain.mail import Mailbox
from lekto.core.domain.mail_intake import MailOrigin, MailOutcome, MailRecord
from lekto.core.domain.mail_rules import MailRule
from lekto.core.domain.mail_traits import MailMarks
from lekto.core.domain.master_data import Contact, DocumentType, Tag, TagScope
from lekto.core.domain.open_identifiers import Sighting
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Lane, Node, NodeRun
from lekto.core.domain.profiles import Profile
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus
from lekto.core.domain.relations import Relation
from lekto.core.domain.retention_periods import RetentionBasis
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rule_conditions import Facts, holds
from lekto.core.domain.rules import (
    Condition,
    ConditionField,
    Operator,
    Rule,
    RuleApplication,
    RuleVersion,
)
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space
from lekto.core.domain.tasks import Task
from lekto.core.domain.users import User
from lekto.core.domain.verdict import KnownLabels
from lekto.core.domain.versions import DocumentVersion
from lekto.core.domain.webhooks import DeliveryOutcome, Webhook, WebhookDelivery


class Repository[K, E](Protocol):
    async def get(self, id: K) -> E: ...

    async def find(self, id: K) -> E | None: ...

    async def add(self, entity: E) -> None: ...

    async def update(self, entity: E) -> None: ...

    async def list_all(self) -> list[E]:
        """All entities, in no particular order."""
        ...


class NamedRepository[K, E](Repository[K, E], Protocol):
    async def find_by_name(self, name: str) -> E | None:
        """Case-insensitive lookup."""
        ...

    async def remove(self, id: K) -> None:
        """Delete it; NotFoundError if missing. No document may refer to it."""
        ...


class UserRepository(Repository[UserId, User], Protocol):
    """Users are never removed: deleting one keeps them, deleted (`User.deleted_at`)."""

    async def find_by_username(self, username: str) -> User | None:
        """Case-insensitive lookup."""
        ...


class RoleRepository(Repository[RoleId, CustomRole], Protocol):
    """The roles an admin makes; a user's are `User.roles`, and the user repository reads what
    they give (`User.granted`)."""

    async def find_by_name(self, name: str) -> CustomRole | None:
        """Case-insensitive lookup."""
        ...

    async def remove(self, id: RoleId) -> None:
        """Delete it, and take it from its users; NotFoundError if missing."""
        ...


class ProposalRepository(Repository[ProposalId, Proposal], Protocol):
    """The names proposed for master data (`domain.proposals`), one per kind and name. A
    document deleted for good leaves its proposals (`_trash.purge_document` takes it out of
    them first, as a change of each)."""

    async def find_by_name(self, kind: ProposalKind, name: str) -> Proposal | None:
        """The proposal of `kind` with `name`, regardless of case and of runs of white space
        (`proposals.proposal_key`)."""
        ...

    async def list_for_document(self, document: DocumentId) -> list[Proposal]:
        """The proposals made for `document`, in no particular order."""
        ...

    async def list_by_status(self, status: ProposalStatus) -> list[Proposal]:
        """The proposals with `status`, in no particular order."""
        ...

    async def remove(self, id: ProposalId) -> None:
        """Delete it with its documents; NotFoundError if missing."""
        ...


class ProfileRepository(Repository[UserId, Profile], Protocol):
    """The users' private profiles, by user id; a user without one has none (`find` returns
    None)."""

    async def remove(self, id: UserId) -> None:
        """Delete the profile with its aliases and identifiers; NotFoundError if missing."""
        ...


class SpaceRepository(Repository[SpaceId, Space], Protocol):
    async def get_personal(self, user: UserId) -> Space:
        """The user's personal space; NotFoundError if there is none."""
        ...

    async def personal_ids(self) -> dict[UserId, SpaceId]:
        """The id of every user's personal space, by user."""
        ...

    async def find_by_name(self, name: str) -> Space | None:
        """Case-insensitive lookup among the spaces that are nobody's personal one."""
        ...

    async def list_accessible(self, user: UserId) -> list[Space]:
        """Spaces the user is a member of, in any role."""
        ...

    async def remove(self, id: SpaceId) -> None:
        """Delete the space with its members and rules; NotFoundError if missing. It must hold
        no documents."""
        ...


class ContactRepository(NamedRepository[ContactId, Contact], Protocol):
    async def remove_identifiers_of(self, user: UserId) -> None:
        """Remove the contacts' identifiers that name the user (`Identifier.user_id`)."""
        ...

    async def find_by_identifier(self, kind: IdentifierKind, value: str) -> Contact | None:
        """The contact that carries the identifier of `kind` and `value` (normalised), in any
        source; at most one does (kind and value are unique across contacts)."""
        ...


class DocumentTypeRepository(NamedRepository[DocumentTypeId, DocumentType], Protocol): ...


class TagRepository(NamedRepository[TagId, Tag], Protocol):
    async def find_by_name(self, name: str, scope: TagScope = TagScope.DOCUMENT) -> Tag | None:
        """Case-insensitive lookup among the tags of `scope` (names are unique per scope)."""
        ...

    async def remove(self, id: TagId) -> None:
        """Delete it; NotFoundError if missing. No document, contact, identifier, type or tag
        may refer to it."""
        ...


class FieldDefinitionRepository(NamedRepository[FieldId, FieldDefinition], Protocol): ...


type TagSets = tuple[frozenset[TagId], ...]


def each_tag(tags: Iterable[TagId]) -> TagSets:
    """Each tag a set of its own, each once: a document carries all of them."""
    return tuple(frozenset({tag}) for tag in dict.fromkeys(tags))


def any_group(groups: Iterable[TagId]) -> TagSets:
    """The groups one set: a document's contact or type is in one of them."""
    chosen = frozenset(groups)
    return (chosen,) if chosen else ()


@dataclass(frozen=True)
class InboxCriterion:
    """Whether a document stands open in an inbox (`open`) or not: in `viewer`'s inbox, as
    `GET /inbox` lists it (`domain.inbox.open_tab`: in processing, review, intervene, or new and
    not seen by `viewer` since), in the spaces `viewer` edits; with `everyone`, in every user's
    inbox, new by `viewer`'s own seen marks (as `services.inbox.in_inbox` marks the lists). With
    `tab`, one of `OPEN_TABS`, open means open under that tab. The service sets it from the
    caller (.knowledge/plans/inbox-filter.md)."""

    viewer: UserId
    everyone: bool
    open: bool
    tab: InboxTab | None = None

    @property
    def inbox(self) -> InboxCriterion:
        """Which inbox (and tab) it asks, whether a document stands open there aside."""
        return replace(self, open=True)


@dataclass(frozen=True)
class Expiry:
    """Whether the retention date lies on `day` or before (`expired`, the status „expired“ on
    the day of the query), or the document has none or a later one."""

    day: date
    expired: bool

    def holds(self, retain_until: date | None) -> bool:
        return (retain_until is not None and retain_until <= self.day) is self.expired


@dataclass(frozen=True)
class Resubmitted:
    """Whether a resubmission is set (`set`), as its editors see it: in a space outside
    `spaces` (those the caller edits; None: every space) a document counts as without one."""

    set: bool
    spaces: frozenset[SpaceId] | None = None

    def holds(self, resubmission: bool, space: SpaceId) -> bool:
        seen = resubmission and (self.spaces is None or space in self.spaces)
        return seen is self.set


TAG_SETS = ("tags", "contact_groups", "document_type_groups")
"""The fields of a `DocumentFilter` that are `TagSets`."""
TAG_FIELDS = ("topics", "not_tags", "not_topics", "not_contact_groups", "not_document_type_groups")
"""Its fields that are one set of tags."""


@dataclass(frozen=True, kw_only=True)
class DocumentFilter:
    """Criteria for listing documents; all given ones must match.

    `contacts`, `document_types`, `spaces`: the document's is one of them. `tags`: sets of
    tags; the document carries one tag of each set. The core gives a tag with its descendants
    as one set (`TagTree.with_descendants`); no adapter walks the tree.
    `contact_groups`, `document_type_groups` likewise: the document's contact (type) is in one
    group of each set. `topics`: the document's topic is one of them (a topic with its
    descendants). `lanes`: one of them, where None stands for documents still in processing.
    `confirmed`: whether a person set or confirmed the metadata (`Document.confirmed_at`).
    `labelled`: whether a person confirmed the metadata or decided the space (the classifier's
    examples; not in the search index). `dated`: contact, type and document date are set (the
    documents a series can have; not in the search index).
    `field`: a value for it is set. `field_values`: that value, a date or a period, lies in the
    period or shares a day with it (needs `field`; a value of another type never matches).
    `document_dates`: the document date lies in the period (a document without one does not
    match). `facts`: the document has a fact that matches each
    (`FactCriterion`; none a person rejected). `ids`: the document's id ends with one of them
    (`ids.id_reference`: a short id or the whole one; not in the search index). `inbox`:
    whether it stands open in an inbox (`InboxCriterion`; not in the search index).
    `not_contacts`, `not_document_types`, `not_topics`, `not_spaces`: the document's is none of
    them (a document without one matches). `not_tags`: it carries none of them; the core gives
    each with its descendants, as it does `not_topics`. `not_contact_groups`,
    `not_document_type_groups` likewise: its contact (type) is in none of them. `without`: a
    document without the kind matches too: with values chosen, one of them or none; without,
    only those that have none (tags: all chosen tags, or no tag at all).
    `conditions`: a tree of conditions as a person writes it (`filters`), lenses by their id;
    the core prepares it into `checks` before it asks an adapter, which never sees it (not in
    the search index). `checks`: the tree ready to ask (`Check`, `Within`).
    `hidden`: whether it is hidden (None: either; every place where a person browses or counts
    asks false, `.knowledge/plans/retention.md`). `expired`: whether its retention date has
    come, today; `resubmitted`: whether a resubmission is set, as the caller sees them. The core
    prepares both, as `conditions`, into `expiry` (`Expiry`) and `resubmission` (`Resubmitted`;
    not in the search index) before it asks an adapter, which never sees them."""

    contacts: frozenset[ContactId] | None = None
    document_types: frozenset[DocumentTypeId] | None = None
    tags: TagSets = ()
    contact_groups: TagSets = ()
    document_type_groups: TagSets = ()
    topics: frozenset[TagId] | None = None
    spaces: frozenset[SpaceId] | None = None
    lanes: frozenset[Lane | None] | None = None
    confirmed: bool | None = None
    labelled: bool | None = None
    dated: bool = False
    field: FieldId | None = None
    field_values: Period | None = None
    document_dates: Period | None = None
    facts: tuple[FactCriterion, ...] = ()
    ids: frozenset[str] | None = None
    inbox: InboxCriterion | None = None
    not_contacts: frozenset[ContactId] = frozenset()
    not_document_types: frozenset[DocumentTypeId] = frozenset()
    not_topics: frozenset[TagId] = frozenset()
    not_spaces: frozenset[SpaceId] = frozenset()
    not_tags: frozenset[TagId] = frozenset()
    not_contact_groups: frozenset[TagId] = frozenset()
    not_document_type_groups: frozenset[TagId] = frozenset()
    without: frozenset[Without] = frozenset()
    conditions: Group[FilterCondition] | None = None
    checks: Group[Check | Within] | None = None
    hidden: bool | None = None
    expired: bool | None = None
    resubmitted: bool | None = None
    expiry: Expiry | None = None
    resubmission: Resubmitted | None = None

    @property
    def names_tags(self) -> bool:
        """Whether it names tags, groups or topics, which the core widens by their descendants, or
        lenses that may."""
        named = any(getattr(self, name) for name in (*TAG_SETS, *TAG_FIELDS))
        return named or self.checks is not None

    @classmethod
    def chosen(
        cls,
        *,
        contacts: Iterable[ContactId] = (),
        document_types: Iterable[DocumentTypeId] = (),
        tags: Iterable[TagId] = (),
        contact_groups: Iterable[TagId] = (),
        document_type_groups: Iterable[TagId] = (),
        topics: Iterable[TagId] = (),
        spaces: Iterable[SpaceId] = (),
        field: FieldId | None = None,
        field_values: Period | None = None,
        document_dates: Period | None = None,
        facts: Iterable[FactCriterion] = (),
    ) -> DocumentFilter:
        """The filter of what a person chose in a list of documents (a lens, the REST list,
        MCP): several contacts, types, topics, spaces or groups of a kind, one of them; each
        tag a set of its own, all of them; a kind none of which is chosen, any."""
        return cls(
            contacts=frozenset(contacts) or None,
            document_types=frozenset(document_types) or None,
            tags=each_tag(tags),
            contact_groups=any_group(contact_groups),
            document_type_groups=any_group(document_type_groups),
            topics=frozenset(topics) or None,
            spaces=frozenset(spaces) or None,
            field=field,
            field_values=field_values,
            document_dates=document_dates,
            facts=tuple(dict.fromkeys(facts)),
        )

    def __post_init__(self) -> None:
        for sets in (self.tags, self.contact_groups, self.document_type_groups):
            if any(not tags for tags in sets):
                raise ValueError("a set of tags in a filter is never empty")
        for name, chosen in (
            ("topics", self.topics),
            ("contacts", self.contacts),
            ("document types", self.document_types),
            ("spaces", self.spaces),
            ("ids", self.ids),
        ):
            if chosen is not None and not chosen:
                raise ValueError(f"a set of {name} in a filter is never empty")
        if self.field_values is not None and self.field is None:
            raise ValueError("a period of field values in a filter names its field")
        if self.ids is not None and any(id_reference(item) != item for item in self.ids):
            raise ValueError("an id in a filter is a short id or the whole one (`id_reference`)")

    def matches(self, view: FilterView) -> bool:
        """Whether a document (as `view` shows it) matches; for the core and the in-memory
        adapters, where SQL and the search index have their query languages. ValueError for
        `conditions`, `expired` or `resubmitted` not prepared."""
        if self.conditions is not None or self.expired is not None or self.resubmitted is not None:
            raise ValueError("the core prepares a filter's conditions before it asks")
        without = self.without
        return (
            _one_of(self.contacts, view.contact, Without.CONTACT in without)
            and _one_of(self.document_types, view.document_type, Without.DOCUMENT_TYPE in without)
            and _held_one(self.topics, view.topics, Without.TOPIC in without)
            and (
                all(tags & view.tags for tags in self.tags)
                if Without.TAGS not in without
                else (bool(self.tags) and all(tags & view.tags for tags in self.tags))
                or not view.tags
            )
            and view.contact not in self.not_contacts
            and view.document_type not in self.not_document_types
            and view.space not in self.not_spaces
            and not self.not_topics & view.topics
            and not self.not_tags & view.tags
            and not self.not_contact_groups & view.contact_groups
            and not self.not_document_type_groups & view.document_type_groups
            and all(groups & view.contact_groups for groups in self.contact_groups)
            and all(groups & view.document_type_groups for groups in self.document_type_groups)
            and (self.spaces is None or view.space in self.spaces)
            and (self.lanes is None or view.lane in self.lanes)
            and (self.confirmed is None or view.confirmed is self.confirmed)
            and (self.labelled is None or view.labelled is self.labelled)
            and (
                not self.dated
                or (
                    view.contact is not None
                    and view.document_type is not None
                    and view.document_date is not None
                )
            )
            and (self.field is None or self.field in view.fields)
            and (self.field_values is None or self._value_matches(view))
            and all(criterion.token in view.facts for criterion in self.facts)
            and (self.ids is None or (view.id is not None and ends_with(view.id, self.ids)))
            and (
                self.inbox is None
                or (
                    view.open_in is not None
                    and (self.inbox.inbox in view.open_in) is self.inbox.open
                )
            )
            and (
                self.document_dates is None
                or (
                    view.document_date is not None
                    and self.document_dates.start <= view.document_date <= self.document_dates.end
                )
            )
            and (self.checks is None or self.checks.holds(lambda item: item.holds(view)))
            and (self.hidden is None or view.hidden is self.hidden)
            and (self.expiry is None or self.expiry.holds(view.retain_until))
            and (
                self.resubmission is None
                or (
                    view.resubmission is not None
                    and self.resubmission.holds(view.resubmission, view.space)
                )
            )
        )

    @property
    def excludes(self) -> bool:
        """Whether it leaves out documents by a value or takes those without one (`not_*`,
        `without`)."""
        return bool(
            self.not_contacts
            or self.not_document_types
            or self.not_topics
            or self.not_spaces
            or self.not_tags
            or self.not_contact_groups
            or self.not_document_type_groups
            or self.without
        )

    @property
    def beyond_index(self) -> bool:
        """Whether it asks what the search index does not hold: values left out, kinds lacked
        (`excludes`), the inbox, conditions, the resubmission. The search checks those against
        the database."""
        return (
            self.excludes
            or self.inbox is not None
            or self.conditions is not None
            or self.checks is not None
            or self.resubmission is not None
        )

    def in_index(self) -> DocumentFilter:
        """What of it the search index answers: never narrower than the whole (a kind a
        document may lack asks for none of its values)."""
        without = self.without
        return replace(
            self,
            contacts=None if Without.CONTACT in without else self.contacts,
            document_types=None if Without.DOCUMENT_TYPE in without else self.document_types,
            topics=None if Without.TOPIC in without else self.topics,
            tags=() if Without.TAGS in without else self.tags,
            not_contacts=frozenset(),
            not_document_types=frozenset(),
            not_topics=frozenset(),
            not_spaces=frozenset(),
            not_tags=frozenset(),
            not_contact_groups=frozenset(),
            not_document_type_groups=frozenset(),
            without=frozenset(),
            inbox=None,
            conditions=None,
            checks=None,
            resubmission=None,
        )

    def _value_matches(self, view: FilterView) -> bool:
        value = None if self.field is None else view.field_dates.get(self.field)
        return (
            value is not None
            and self.field_values is not None
            and value.overlaps(self.field_values)
        )


@dataclass(frozen=True, kw_only=True)
class Check:
    """A condition of a filter (`filters`), ready to ask. `field`: the definition of the field a
    field condition looks at (None: it is gone; the condition holds for no document).
    `holders`: the documents it holds for, where the core compares texts as the rules do
    (`compares_text`); an adapter takes the set as it is. `spaces`: for a condition on the
    resubmission, the spaces the caller edits (None: every space); in another space a document
    counts as without one, as `Resubmitted` counts it. `zone`: for a condition on the relations,
    the zone of the day a document without a date came in (`relations.age`)."""

    condition: Condition
    field: FieldDefinition | None = None
    holders: frozenset[DocumentId] | None = None
    spaces: frozenset[SpaceId] | None = None
    zone: ZoneInfo | None = None

    def __post_init__(self) -> None:
        if (self.condition.field is ConditionField.RELATION) != (self.zone is not None):
            raise ValueError("a condition on the relations, and no other, has a zone")

    def holds(self, view: FilterView) -> bool:
        if self.holders is not None:
            return view.id is not None and view.id in self.holders
        if view.conditions is None:
            raise ValueError("a view without what conditions look at")
        facts = view.conditions
        if self.spaces is not None and view.space not in self.spaces:
            facts = replace(facts, resubmission=None)
        definitions = {} if self.field is None else {self.field.id: self.field}
        return holds(self.condition, facts, definitions)


@dataclass(frozen=True, kw_only=True)
class Within:
    """The documents of a lens (`inside`), or the others: its filter, prepared and expanded
    (None: the lens is gone, no document is in it)."""

    filter: DocumentFilter | None
    inside: bool = True

    def holds(self, view: FilterView) -> bool:
        return (self.filter is not None and self.filter.matches(view)) is self.inside


FIELD_TEXT_OPERATORS = frozenset({Operator.IS, Operator.IN, Operator.CONTAINS})
"""The operators by which a condition on a custom field of texts or links compares texts."""
TEXT_FIELDS = frozenset(
    {
        ConditionField.MAIL_SENDER,
        ConditionField.MAIL_RECIPIENT,
        ConditionField.MAIL_TO,
        ConditionField.MAIL_CC,
        ConditionField.MAIL_SUBJECT,
        ConditionField.MAIL_KEYWORD,
        ConditionField.FOLDER_SUBFOLDER,
        ConditionField.FOLDER_FILENAME,
    }
)
"""The conditions on texts of a mail or a file: a mail's addresses (each name and address
itself), subject and keywords, a file's subfolder and name."""


def compares_text(condition: Condition, field: FieldDefinition | None) -> bool:
    """Whether a condition compares texts as the rules do (regardless of case, whole words,
    addresses one by one): the core finds the documents it holds for (`Check.holders`), no
    query language does it alike."""
    if condition.field is ConditionField.FIELD:
        return (
            field is not None
            and field.data_type in (FieldType.TEXT, FieldType.LINK)
            and condition.op in FIELD_TEXT_OPERATORS
        )
    return condition.field in TEXT_FIELDS


def _one_of[T](chosen: frozenset[T] | None, value: T | None, without: bool) -> bool:
    """A value of a kind with one value: one of `chosen` (None: any), or none with `without`."""
    if value is None and without:
        return True
    return (chosen is None and not without) or (chosen is not None and value in chosen)


def _held_one(chosen: frozenset[TagId] | None, held: frozenset[TagId], without: bool) -> bool:
    """A topic (with those above it): one of `chosen` (None: any), or none with `without`."""
    if not held and without:
        return True
    return (chosen is None and not without) or (chosen is not None and bool(chosen & held))


@dataclass(frozen=True, kw_only=True)
class FilterView:
    """What a `DocumentFilter` looks at of a document: from a `Document` and the groups of its
    contact and type (`of`), or from what the search index holds of it."""

    contact: ContactId | None
    document_type: DocumentTypeId | None
    topics: frozenset[TagId]  # the topic (the index: with those above it)
    tags: frozenset[TagId]
    contact_groups: frozenset[TagId]
    document_type_groups: frozenset[TagId]
    space: SpaceId
    lane: Lane | None
    confirmed: bool
    fields: frozenset[FieldId]
    # The values of its date and period fields, a date as its day (`DocumentFilter.field_values`).
    field_dates: Mapping[FieldId, Period] = dataclass_field(default_factory=dict)
    document_date: date | None = None
    labelled: bool = False  # not in the search index
    facts: frozenset[str] = frozenset()  # `document_facts.fact_tokens`
    id: DocumentId | None = None  # not in the search index
    # The inboxes it stands open in, of those the filter and its lenses ask
    # (`InboxCriterion.inbox`); None: unknown, as to the search index, which matches neither way.
    open_in: frozenset[InboxCriterion] | None = None
    # What a filter's conditions look at (`Check`); the in-memory adapter's, not the index's.
    conditions: Facts | None = None
    hidden: bool = False
    retain_until: date | None = None
    # Whether a resubmission is set; None: unknown, as to the search index, which matches
    # neither way.
    resubmission: bool | None = None

    @classmethod
    def of(
        cls,
        document: Document,
        *,
        contact_groups: frozenset[TagId] = frozenset(),
        document_type_groups: frozenset[TagId] = frozenset(),
        facts: frozenset[str] = frozenset(),
        open_in: frozenset[InboxCriterion] | None = None,
        conditions: Facts | None = None,
    ) -> FilterView:
        return cls(
            contact=document.contact_id,
            document_type=document.document_type_id,
            topics=frozenset() if document.topic_id is None else frozenset({document.topic_id}),
            tags=frozenset(document.tag_ids),
            contact_groups=contact_groups,
            document_type_groups=document_type_groups,
            space=document.space_id,
            lane=document.lane,
            confirmed=document.confirmed_at is not None,
            fields=frozenset(document.fields),
            field_dates=field_dates(document.fields),
            document_date=document.document_date,
            labelled=document.confirmed_at is not None or document.space_confirmed_at is not None,
            facts=facts,
            id=document.id,
            open_in=open_in,
            conditions=conditions,
            hidden=document.hidden is not None,
            retain_until=document.retain_until,
            resubmission=document.resubmission is not None,
        )


def field_dates(values: Mapping[FieldId, object]) -> dict[FieldId, Period]:
    """The date and period values among a document's field values, each as a period (a date as
    its day): what a filter by a field's value compares (`DocumentFilter.field_values`)."""
    found: dict[FieldId, Period] = {}
    for field, value in values.items():
        if isinstance(value, Period):
            found[field] = value
        elif isinstance(value, date):
            found[field] = Period.day(value)
    return found


class SortKey(StrEnum):
    ARRIVAL = "arrival"  # the order documents reached Lekto, which is their ids'
    CREATED = "created_at"  # by when they came in (`Document.created_at`, which may be set)
    DOCUMENT_DATE = "document_date"
    TITLE = "title"  # by `sort_key` of the title
    FIELD = "field"  # by the value of a field (`DocumentOrder.field`, `fields.sort_value`)


@dataclass(frozen=True)
class DocumentOrder:
    """How a list of documents is sorted: by `key`, descending unless `ascending`, ties by id
    the same way. Documents without a document date come last either way, as do those without
    a value when sorted by the field `field` (only then given; one of `SORTABLE_TYPES`)."""

    key: SortKey = SortKey.ARRIVAL
    ascending: bool = False
    field: FieldId | None = None

    def __post_init__(self) -> None:
        if (self.key is SortKey.FIELD) != (self.field is not None):
            raise ValidationError("sort_field_id: needed to sort by a field, and only then")


NEWEST_FIRST = DocumentOrder()


class FacetBy(StrEnum):
    """What the documents of a filter are grouped by for their counts (`count_grouped`): the
    one value each document has, or none."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    DOCUMENT_DATE = "document_date"


class CountBy(StrEnum):
    """What documents are counted by: their contact, type, topic, each tag, each field with a
    value."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    TAG = "tag"
    FIELD = "field"


PAGE_SIZE = 50
"""Items of a page of a list when the caller names no size."""
PAGE_LIMIT = 200
"""Items a page may hold at most; the services clamp to it, the REST parameters declare it."""
ORDER_LIMIT = 1000
"""Documents the order of a list tells at most, without the documents (`DocumentRepository.ids`,
`InboxRepository.order`)."""


@dataclass(frozen=True)
class TrashPosition:
    """Where a page of the trash ended: its last document and when it was put there."""

    at: datetime
    id: DocumentId


@dataclass(frozen=True)
class DocumentPosition:
    """Where a page of a sorted list ended: its last document, and that document's value of
    the sort key (none for `ARRIVAL`, which sorts by id)."""

    id: DocumentId
    value: datetime | date | str | Decimal | None = None

    @classmethod
    def after(cls, id: DocumentId | None) -> DocumentPosition | None:
        """The position after the document `id` in a list sorted by `ARRIVAL`; None: from the
        start."""
        return None if id is None else cls(id)

    @classmethod
    def of(cls, document: Document, order: DocumentOrder) -> DocumentPosition:
        match order.key:
            case SortKey.ARRIVAL:
                return cls(document.id)
            case SortKey.CREATED:
                return cls(document.id, document.created_at)
            case SortKey.DOCUMENT_DATE:
                return cls(document.id, document.document_date)
            case SortKey.TITLE:
                return cls(document.id, sort_key(document.title))
            case SortKey.FIELD:
                value = None if order.field is None else document.fields.get(order.field)
                return cls(document.id, sort_value(value))


class DateColumn(StrEnum):
    """A date of the document's own (`DateSource`)."""

    DOCUMENT_DATE = "document_date"
    RESUBMISSION = "resubmission"  # the day of its resubmission
    RETENTION = "retention"  # its retention date; never `date.max`, kept for good


@dataclass(frozen=True)
class DateSource:
    """Where a document holds a date (`DocumentRepository.dated`): one of its own (`column`,
    `field_id` None), or the value of a date field, of a period field its start or (`end`) its
    end."""

    field_id: FieldId | None = None
    end: bool = False
    column: DateColumn = DateColumn.DOCUMENT_DATE


@dataclass(frozen=True)
class DateEventMark:
    """`document.date_reached` went out for the date of `document_id` at `source` on its day
    `day` (`DateEventMarkRepository`)."""

    document_id: DocumentId
    source: DateSource
    day: date


class DocumentRepository(Repository[DocumentId, Document], Protocol):
    """Every lookup and query sees the documents in use only: one in the trash
    (`domain.trash`) is as good as gone, unless the call asks for it (`with_trash`,
    `find_in_trash`, `query_trash`). `update` and `remove` take either; `exists` and
    `field_in_use` count the documents in the trash too (they still refer to what they name)."""

    async def field_values(self, field: FieldId) -> dict[DocumentId, FieldValue]:
        """The values of `field`, by document, those in the trash too (a filter's condition on a
        text)."""
        ...

    async def find_many(
        self, ids: Collection[DocumentId], *, with_trash: bool = False
    ) -> dict[DocumentId, Document]:
        """The documents of `ids` that exist, by id, read in few queries however many there
        are (the other ends of a document's relations); those in the trash too if
        `with_trash`."""
        ...

    async def find_by_sha256(self, sha256: Sha256) -> Document | None:
        """The document in use with that original: every file exists once per installation."""
        ...

    async def find_with_trash(self, id: DocumentId) -> Document | None:
        """The document, in use or in the trash."""
        ...

    async def retained_by(self, source: UUID) -> list[DocumentId]:
        """The documents in use whose retention date came from the type, type group or tag
        `source` (`Retention.source_id`)."""
        ...

    async def find_in_trash(self, id: DocumentId) -> Document | None:
        """The document if it lies in the trash."""
        ...

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> Document | None:
        """A document in the trash with that original."""
        ...

    async def query_trash(
        self,
        user: UserId | None,
        *,
        space: SpaceId | None = None,
        ids: frozenset[str] | None = None,
        after: TrashPosition | None = None,
        offset: int = 0,
        limit: int,
    ) -> list[Document]:
        """The documents in the trash within the user's reach (as `query_visible`; None: every
        one), of `space` if given, with an id ending with one of `ids` if given
        (`DocumentFilter.ids`), the latest put there first, only those after `after`, from the
        `offset`-th on, at most `limit`."""
        ...

    async def count_trash(
        self, user: UserId | None, *, space: SpaceId | None = None, field: FieldId | None = None
    ) -> int:
        """How many documents in the trash the user may read (None: every one), of `space` and
        with a value for `field` if given."""
        ...

    async def dated(
        self,
        source: DateSource,
        first: date,
        last: date,
        *,
        spaces: Collection[SpaceId] | None,
    ) -> list[tuple[DocumentId, date]]:
        """The documents in use in `spaces` (None: in every space) whose date of `source` lies
        from `first` to `last`, both included, each with it; by id. Found by an index, not by
        reading every document."""
        ...

    async def added(
        self, start: datetime, end: datetime, *, spaces: Collection[SpaceId] | None
    ) -> list[tuple[DocumentId, datetime]]:
        """The documents in use in `spaces` (None: in every space) that came in
        (`Document.created_at`) at or after `start` and before `end`, each with when; by id."""
        ...

    async def trash_due(self, before: datetime, *, limit: int) -> list[Document]:
        """Documents put in the trash at or before `before`, those longest there first, at
        most `limit`."""
        ...

    async def merged_in_trash(self) -> dict[DocumentId, DocumentId]:
        """The documents in the trash that were merged into another (`TrashReason.MERGED`),
        each with the one it was merged into (`Trash.into`), whose versions are its; only
        their trash is read, not the documents."""
        ...

    async def field_in_use(
        self,
        field: FieldId,
        *,
        values: Collection[str] | None = None,
        outside_types: Collection[DocumentTypeId] | None = None,
    ) -> bool:
        """Whether any document has a value for `field`; with `values`, a text value that
        is one of them; with `outside_types`, on a document whose type is none of them (a
        document without type counts as outside)."""
        ...

    async def query_visible(
        self,
        user: UserId,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        """Documents within the user's reach (`domain.permissions.within_reach`: every
        document in the spaces they edit, the green ones in the spaces they read; whether the
        user is active the services check) that match `filter`, in `order`, only those after
        `after` in it, skipping the first `offset` of them, at most `limit`."""
        ...

    async def query(
        self,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        """As `query_visible`, over every document (for admins)."""
        ...

    async def ages(
        self, filter: DocumentFilter, *, limit: int
    ) -> list[tuple[DocumentId, date | None, datetime]]:
        """Where the documents `filter` matches stand in time (`relations.age`): each one's id,
        document date and when it came in, at most `limit`, over every document (as `query`),
        in no order; read without the documents (a series a template field reads)."""
        ...

    async def retention_bases(
        self,
        filter: DocumentFilter,
        fields: Collection[FieldId],
        *,
        after: DocumentId | None = None,
        limit: int,
    ) -> list[RetentionBasis]:
        """What the retention dates of the documents `filter` matches are computed from, over
        every document (as `query`), with the values of `fields` alone: by id, only those after
        `after`, at most `limit`; read without the documents (the outlook of a period)."""
        ...

    async def count(self, filter: DocumentFilter, user: UserId | None) -> int:
        """How many documents match `filter` that the user may read (as `query_visible`;
        None: every document)."""
        ...

    async def ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        limit: int,
    ) -> list[DocumentId]:
        """The ids of the documents that match `filter` and the user may read (as `count`), in
        `order` as `query` lists them, at most `limit`; read without the documents."""
        ...

    async def matching_ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        among: Collection[DocumentId],
        *,
        with_trash: bool = False,
    ) -> set[DocumentId]:
        """Those of `among` that match `filter` and the user may read (as `count`): the hits
        of a search checked against what the index does not hold. `with_trash`: those in the
        trash too."""
        ...

    async def count_grouped(
        self, filter: DocumentFilter, user: UserId | None, by: FacetBy
    ) -> dict[UUID | date | None, int]:
        """How many documents that match `filter` and the user may read (as `count`) have each
        contact, type, topic or document date (`by`), counted by the database; those without
        one under None. Only values with documents."""
        ...

    async def sum_fields(
        self, filter: DocumentFilter, user: UserId | None, fields: Collection[FieldId]
    ) -> list[FieldSum]:
        """The sums of the values of `fields` (amounts and numbers) of the documents that match
        `filter` and the user may read (as `count`), exactly; by field and currency, only those
        with values."""
        ...

    async def count_by(self, by: CountBy, user: UserId | None) -> dict[UUID, int]:
        """How many documents the user may read (as `query_visible`; None: every document)
        have each contact, type, topic or tag, or a value for each field. Only ids with
        documents."""
        ...

    async def count_tagged(
        self,
        sets: Mapping[UUID, Collection[TagId]],
        user: UserId | None,
        filter: DocumentFilter | None = None,
    ) -> dict[UUID, int]:
        """For each key, how many documents the user may read (as `count_by`; those that match
        `filter`, if given) carry a tag of its set, each document once (the core gives a tag
        with its descendants). Only keys with documents."""
        ...

    async def remove(self, id: DocumentId) -> None:
        """Delete the document, its processing log and what the inbox keeps of it (`inbox`);
        NotFoundError if it does not exist."""
        ...

    async def count_all(self) -> int:
        """How many documents there are."""
        ...

    async def count_confirmed(self, *, after: datetime | None = None) -> int:
        """Documents a person set or confirmed the metadata or decided the space of, after
        `after` if given (the decisions since the classifier was trained)."""
        ...

    async def confirmed_labels(self, reader: UserId) -> KnownLabels:
        """The contacts, document types, topics and tags the confirmed documents `reader` may
        read carry: what a document similar to one of theirs can name. `spaces`: the decided
        spaces of those confirmed documents (the ones that vote, `NeighboursSignal`), as the
        reader's candidates: one in its uploader's personal space counts as the reader's
        personal space."""
        ...

    async def exists(
        self,
        *,
        uploaded_by: UserId | None = None,
        space: SpaceId | None = None,
        contact: ContactId | None = None,
        document_type: DocumentTypeId | None = None,
        tag: TagId | None = None,
        topic: TagId | None = None,
        field: FieldId | None = None,
        sha256: Sha256 | None = None,
    ) -> bool:
        """Whether any document matches all given criteria, regardless of who may read it
        (for checks before deleting what documents refer to). At least one is required."""
        ...


class DocumentVersionRepository(Protocol):
    """The versions of each document's original (`domain.versions`), gone with their document."""

    async def add(self, version: DocumentVersion) -> None:
        """ConflictError if the document has this number already, or any document a version
        with this file (every file exists once per installation)."""
        ...

    async def of_document(self, document: DocumentId) -> list[DocumentVersion]:
        """The document's versions, the first first."""
        ...

    async def find_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        """The version whose original is this file, of any document in use (not in the
        trash)."""
        ...

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        """A version whose original is this file, of a document in the trash."""
        ...

    async def mark_trashed(self, document: DocumentId, trashed: bool) -> None:
        """Mark the document's versions as in the trash, or in use again, as their document
        is (`Document.trash`): a file in the trash may come in again."""
        ...

    async def move(self, version: DocumentVersion, to: DocumentVersion) -> None:
        """Put `to`, the same file, in the place of `version`: as a version of another document
        or under another number (merging documents, `services.editing`). NotFoundError if
        `version` is not there; ConflictError if that document has the number already."""
        ...


class DocumentRelationRepository(Protocol):
    """The relations between documents (`domain.relations`)."""

    async def of_document(self, document: DocumentId) -> list[Relation]:
        """The relations of `document` in both directions, rejected ones included; the newest
        first by when they were made."""
        ...

    async def of_documents(self, documents: Collection[DocumentId]) -> list[Relation]:
        """The relations of any of `documents`, in both directions, rejected ones included."""
        ...

    async def find(self, newer: DocumentId, older: DocumentId) -> Relation | None: ...

    async def put(self, relation: Relation) -> None:
        """Keep `relation`, in place of one between the same documents."""
        ...

    async def remove(self, newer: DocumentId, older: DocumentId) -> None:
        """Forget the relation; nothing if there is none."""
        ...


class DocumentFactRepository(Protocol):
    """The facts of each document (`domain.document_facts`): what its sources found, as the
    facts signal last ran, and what a person decided. They tell on how many contacts' documents
    a value stands (the IBAN of the owner's own account stands on many)."""

    async def of_document(self, document: DocumentId) -> list[DocumentFact]:
        """The facts of `document` as the text reads (`reading_order`), those a person rejected
        included."""
        ...

    async def of_documents(
        self, documents: Collection[DocumentId]
    ) -> dict[DocumentId, list[DocumentFact]]:
        """`of_document` for each of `documents` at once; one without facts is left out."""
        ...

    async def replace_found(self, document: DocumentId, found: Collection[DocumentFact]) -> None:
        """Make `found` (each `FactState.FOUND`, a kind and value once) the facts the sources
        found for `document`: those found before go, what a person decided stays and is not
        replaced by a fact found of its kind and value (`document_facts.merged`).
        ValidationError for a fact of another state or a key twice."""
        ...

    async def decide(self, document: DocumentId, fact: DocumentFact) -> None:
        """Keep a person's decision about a fact of `document` (a state by a person: added,
        corrected, rejected): it takes the place of the fact of its kind and value.
        ValidationError for a fact as found."""
        ...

    async def withdraw(self, document: DocumentId, key: tuple[IdentifierKind, str]) -> None:
        """A person's decision about the fact of `key` no longer stands (`withdrawn`): a fact a
        source found is as found again, one only a person gave goes. Nothing where no person
        decided the fact of `key`."""
        ...

    async def contacts_of(
        self, identifiers: Collection[tuple[IdentifierKind, str]]
    ) -> dict[tuple[IdentifierKind, str], frozenset[ContactId]]:
        """For each of `identifiers`, the contacts of the confirmed documents that show it (a
        fact not rejected); one that no confirmed document with a contact shows is left out."""
        ...

    async def sightings(
        self, kinds: Collection[IdentifierKind], *, zone: ZoneInfo
    ) -> list[Sighting]:
        """Every fact of one of `kinds` that a confirmed document with a contact shows (not
        rejected), in no particular order; a document without a date is dated by the day in
        `zone` it came in."""
        ...


@dataclass(frozen=True)
class InboxEntry:
    """A document in a viewer's inbox, with what `domain.inbox.inbox_state` decides by: when
    the viewer saw it last (None: never), and who confirmed it out of yellow or red last.
    `silent`: the viewer's mark is a move's (`InboxRepository.mark_seen`); `seen_via`: the API
    token the viewer marked it through. `group`: the group it stands in where the query listed
    it under the open tabs (`domain.inbox.groups`); None under done and from `entry`."""

    document: Document
    seen_at: datetime | None
    confirmation: Confirmation | None
    silent: bool = False
    seen_via: ViaToken | None = None
    group: InboxGroup | None = None


@dataclass(frozen=True)
class InboxPosition:
    """Where a page of an inbox ended: its last document, and under done when that document
    left the inbox (`domain.inbox.left_at`), which done is sorted by; under the open tabs the
    group it stood in (`InboxEntry.group`), which they are sorted by first, then by arrival,
    the id."""

    id: DocumentId
    left_at: datetime | None = None
    group: InboxGroup | None = None


class InboxRepository(Protocol):
    """What the inbox keeps beside the documents (`domain.inbox`): when each user saw a
    document last, and who confirmed a document out of yellow or red last; and the inbox's
    queries over both and the documents.

    `editor`: whose inbox, a user's (the documents in the spaces they edit) or, None, every
    user's (an admin with `all_users`); `viewer`: whose seen counts. `since`: from when done
    counts (`DONE_PERIOD` back). Marks go with their document and their user; the seen marks
    of a user who is deleted are removed first (`remove_for_user`)."""

    async def query(
        self,
        viewer: UserId,
        *,
        editor: UserId | None,
        tab: InboxTab | None,
        since: datetime,
        after: InboxPosition | None = None,
        limit: int,
        grouped: bool = False,
    ) -> list[InboxEntry]:
        """The documents of `editor` that stand under `tab` in the inbox (`inbox_state`; None:
        under any open tab), newest first: by id, and under done by when they left
        (`domain.inbox.left_at`), ties by id; those after `after` in that order, at most
        `limit`. `grouped` (not under done): each once in each of its groups instead
        (`domain.inbox.groups`, a yellow one once per question, with `InboxEntry.group`), by
        group in their order, then newest first; a yellow document that names no question
        stands under other."""
        ...

    async def order(
        self, viewer: UserId, *, editor: UserId | None, limit: int
    ) -> list[tuple[DocumentId, InboxGroup]]:
        """The documents under any open tab in the order `query` lists them `grouped`, each once
        where it stands first, with that group; at most `limit`, read without the documents."""
        ...

    async def entry(self, viewer: UserId, document: DocumentId) -> InboxEntry | None:
        """The document with `viewer`'s seen mark and its confirmation, wherever it stands; None
        if it does not exist or lies in the trash."""
        ...

    async def count(
        self, viewer: UserId, *, editor: UserId | None, since: datetime
    ) -> dict[InboxTab, int]:
        """How many documents of `editor` stand under each tab of the inbox (as `query`)."""
        ...

    async def count_groups(self, viewer: UserId, *, editor: UserId | None) -> dict[InboxGroup, int]:
        """How many entries of `editor`'s inbox stand in each group under the open tabs (as
        `query` lists them: a yellow document once per question); every group, zero too."""
        ...

    async def seen(
        self, viewer: UserId, documents: Collection[DocumentId]
    ) -> dict[DocumentId, datetime]:
        """When `viewer` saw each of `documents` last; those never seen are left out."""
        ...

    async def mark_seen(
        self,
        viewer: UserId,
        document: DocumentId,
        at: datetime,
        *,
        silent: bool = False,
        via: ViaToken | None = None,
    ) -> None:
        """`viewer` saw `document` at `at` (through the API token `via`), which replaces when
        they saw it before. A `silent` mark, which a move sets for someone who knew the
        document, keeps it from being new for them but does not make it done
        (`domain.inbox.departure`); the next mark replaces it."""
        ...

    async def mark_all_seen(
        self, viewer: UserId, *, editor: UserId | None, at: datetime, via: ViaToken | None = None
    ) -> int:
        """Mark every document of `editor` that is new and unseen in the inbox as seen by
        `viewer` at `at` (through `via`; `domain.inbox.is_unseen`); returns how many."""
        ...

    async def unmark_seen(self, viewer: UserId, document: DocumentId) -> None:
        """Forget that `viewer` saw `document` (it is new for them again while it is new); no
        error if they never did."""
        ...

    async def record_confirmation(self, document: DocumentId, confirmation: Confirmation) -> None:
        """A person confirmed `document` out of yellow or red; it replaces the confirmation
        before."""
        ...

    async def purge(self, *, before: datetime) -> int:
        """Remove what only done needs, from before `before`: the confirmations, and the seen
        marks that tell nothing any more (their document became new again since, or it is new
        for no one); returns how many."""
        ...

    async def remove_for_user(self, user: UserId) -> int:
        """Remove the user's seen marks; returns how many. Confirmations stay with their
        document (they name who confirmed, also once the user is deleted)."""
        ...


class ProcessingLog(Protocol):
    """Append-only log of node executions."""

    async def append(self, run: NodeRun) -> None: ...

    async def list_for(self, document: DocumentId) -> list[NodeRun]:
        """All entries of the document in the order they were appended."""
        ...

    async def newest(self, model_version: str, *, limit: int) -> list[NodeRun]:
        """The entries of every document with `model_version`, the newest first, at most
        `limit`."""
        ...


# `.knowledge/closed/mcp-token-filter.md`
class DecidedVia(StrEnum):
    """How the verdicts statistics count were made: in Lekto itself, with a session, or over an
    API token (an agent through MCP, a script), to tell the automation against a person from it
    against an agent."""

    SESSION = "session"
    TOKEN = "token"


@dataclass(frozen=True)
class FactsScope:
    """The documents statistics count: those in use (not in the trash) that came in through
    `channels` (None: through any), and since `since` (None: ever): whose first run stopped
    then or later, or, for the verdicts, whose field a person decided then or later; the
    verdicts made `via` a session or a token (None: either), also for whether a document counts
    as decided (`LaneCount`)."""

    channels: frozenset[Channel] | None = None
    since: datetime | None = None
    via: DecidedVia | None = None


@dataclass(frozen=True)
class LaneCount:
    """How many documents whose first run stopped in `first_lane` lie in `lane` now (None:
    being processed), and whether a person decided a field of them (`decided`, any verdict)."""

    first_lane: Lane
    lane: Lane | None
    decided: bool
    count: int


MICROSECOND = timedelta(microseconds=1)
"""The unit of the processing times the adapters store and `RunTimes` gives."""


@dataclass(frozen=True)
class RunTimes:
    """The times of the first runs in microseconds, one value per document, in no particular
    order: how long each took (`durations`) and worked (`work`); per node, how long it worked in
    each first run it ran in (`steps`). Plain numbers."""

    durations: list[int]
    work: list[int]
    steps: dict[Node, list[int]]


@dataclass(frozen=True)
class SignalCount:
    """How often a signal named the value a person decided for a field (`hits`), and how often
    another (`misses`)."""

    hits: int
    misses: int


class ProcessingFacts(Protocol):
    """What Lekto keeps of each document's processing for the page "System"
    (`domain.first_runs`): its first run and the verdicts per field, written once, as they
    happen; and the statistics over them, counted live. Rows go with their document. The lanes
    are the documents' (`Document.first_lane`, `Document.lane`); a document whose first lane is
    unknown is not counted."""

    async def add_first_run(self, run: FirstRun) -> None:
        """Keep the document's first run; one kept already stays."""
        ...

    async def add_verdicts(self, verdicts: Collection[FieldVerdict]) -> None:
        """Keep the verdicts; a field of a document that has a verdict keeps it."""
        ...

    async def first_run(self, document: DocumentId) -> FirstRun | None:
        """The document's first run, for tests and diagnosis; the services read the counts."""
        ...

    async def verdicts(self, document: DocumentId) -> list[FieldVerdict]:
        """The verdicts on the document's fields, by field, for tests and diagnosis (as
        `first_run`)."""
        ...

    async def values_of_field(
        self, field: str, since: datetime | None, limit: int
    ) -> list[FieldVerdict]:
        """The latest `limit` verdicts on `field` (`field:<id>`) decided since `since` (None:
        ever) that keep its values (`FieldVerdict.read`, `kept`), newest first."""
        ...

    async def lane_counts(self, scope: FactsScope) -> list[LaneCount]:
        """The documents of `scope` by first lane, lane now and whether decided; combinations
        without documents are left out."""
        ...

    async def lanes_by_period(
        self, scope: FactsScope, starts: Sequence[datetime]
    ) -> list[dict[Lane, int]]:
        """The documents of `scope` by first lane, per period: from each of `starts` (ascending)
        to the next, the last one open. Documents whose first run stopped before the first are
        left out."""
        ...

    async def run_times(self, scope: FactsScope) -> RunTimes:
        """The times of the first runs of `scope`."""
        ...

    async def verdict_counts(self, scope: FactsScope) -> dict[tuple[str, Verdict], int]:
        """How many verdicts of each kind each field got in `scope`, by when they were decided;
        combinations without any are left out."""
        ...

    async def signal_counts(self, scope: FactsScope) -> dict[tuple[str, Node], SignalCount]:
        """Per field and signal, how often the signal named the person's value or another, in
        the verdicts of `scope`; combinations in which the signal named nothing are left out."""
        ...


class RuleRepository(Protocol):
    """Rules with their versions. A rule is stored with its current version; `update` stores a
    new current version as well and keeps the earlier ones. Deleted rules (`deleted_at`) stay
    stored for their versions; `get` and `find` return them, the lists leave them out.

    The marks of the dates (`DateMark`) stay for good: they go with their rule (deleted, or
    removed with its space) or their document (removed for good), not with time."""

    async def get(self, id: RuleId) -> Rule: ...

    async def find(self, id: RuleId) -> Rule | None: ...

    async def add(self, rule: Rule) -> None: ...

    async def update(self, rule: Rule) -> None:
        """Version check as for every repository. If `rule.current` is a version that is not
        stored yet, it is added. A deleted rule's marks of the dates are forgotten."""
        ...

    async def list_for(
        self, *, spaces: Collection[SpaceId] | None, include_global: bool
    ) -> list[Rule]:
        """Rules that are not deleted: the rules of `spaces` (None: of every space), and
        global rules if `include_global`."""
        ...

    async def versions(self, id: RuleId) -> list[RuleVersion]:
        """All versions of the rule, oldest first; NotFoundError if the rule does not exist."""
        ...

    async def get_version(self, id: RuleId, number: int) -> RuleVersion:
        """NotFoundError if the rule or the version does not exist."""
        ...

    async def remove_applications_by(self, user: UserId) -> int:
        """Delete every application of a rule the user asked for, for good; returns how
        many."""
        ...

    async def date_marks(self, rule: RuleId, documents: Collection[DocumentId]) -> list[DateMark]:
        """The marks of `rule` on `documents` (`DateMark`), whatever their day."""
        ...

    async def pending_date_marks(self) -> list[DateMark]:
        """Every mark still pending, of any rule (`DateMark.pending`)."""
        ...

    async def mark_dates(self, marks: Collection[DateMark]) -> None:
        """Keep `marks`, each in place of one of the same rule, document and day."""
        ...

    async def unmark_date(self, rule: RuleId, document: DocumentId, day: date) -> None:
        """Forget the mark of `rule` on `document` for `day`, if there is one."""
        ...


class DateEventMarkRepository(Protocol):
    """What `document.date_reached` went out for (`DateEventMark`): the run of the dates sends
    one event per document, date and day. A field is known by its id, not by its name; a
    document's marks go with it (removed for good)."""

    async def within(self, first: date, last: date) -> set[DateEventMark]:
        """The marks of a day from `first` to `last`, both included."""
        ...

    async def add(self, marks: Collection[DateEventMark]) -> None:
        """Keep `marks`; one kept already stays as it is."""
        ...

    async def purge(self, before: date) -> int:
        """Forget the marks of a day before `before`. Returns how many."""
        ...


class RuleApplicationRepository(Protocol):
    """Applications of a rule to existing documents (`RuleApplication`)."""

    async def get(self, id: RuleApplicationId) -> RuleApplication: ...

    async def find(self, id: RuleApplicationId) -> RuleApplication | None: ...

    async def add(self, application: RuleApplication) -> None: ...

    async def update(self, application: RuleApplication) -> None: ...


class BulkOperationRepository(Protocol):
    """Actions on many documents at once (`BulkOperation`)."""

    async def get(self, id: BulkOperationId) -> BulkOperation: ...

    async def find(self, id: BulkOperationId) -> BulkOperation | None: ...

    async def add(self, operation: BulkOperation) -> None: ...

    async def update(self, operation: BulkOperation) -> None: ...

    async def remove_for_user(self, user: UserId) -> int:
        """Delete the user's operations, whatever their status; how many."""
        ...


class ClassifierModelRepository(Protocol):
    """The trained classifiers (their files are in the object store)."""

    async def add(self, model: ClassifierModel) -> None: ...

    async def latest(self) -> ClassifierModel | None:
        """The model with the highest number."""
        ...

    async def list_all(self) -> list[ClassifierModel]:
        """Newest first. The rows of older models stay; only their files go."""
        ...


class LensRepository(Protocol):
    """A user's lenses (`domain.lenses`)."""

    async def get(self, id: LensId) -> Lens: ...

    async def find(self, id: LensId) -> Lens | None: ...

    async def add(self, lens: Lens) -> None:
        """ConflictError if the owner has a lens of that name (regardless of case)."""
        ...

    async def update(self, lens: Lens) -> None:
        """As `add` for the name; ConcurrencyError if it was changed meanwhile."""
        ...

    async def remove(self, id: LensId) -> None:
        """NotFoundError if it does not exist."""
        ...

    async def remove_for_owner(self, owner: UserId) -> int:
        """Delete the user's lenses; returns how many."""
        ...

    async def list_for_owner(self, owner: UserId) -> list[Lens]:
        """The user's lenses by `position`, ties oldest first."""
        ...


class MailboxRepository(Protocol):
    """The mailboxes Lekto fetches from (`domain.mail`)."""

    async def get(self, id: MailboxId) -> Mailbox: ...

    async def find(self, id: MailboxId) -> Mailbox | None: ...

    async def add(self, mailbox: Mailbox) -> None:
        """ConflictError if a mailbox has that name (regardless of case)."""
        ...

    async def update(self, mailbox: Mailbox) -> None:
        """As `add` for the name; ConcurrencyError if it was changed meanwhile."""
        ...

    async def remove(self, id: MailboxId) -> None:
        """NotFoundError if it does not exist."""
        ...

    async def list_all(self) -> list[Mailbox]:
        """All mailboxes, in no order: the service sorts them by name (`sort_key`)."""
        ...


class MailRecordRepository(Protocol):
    """The mails Lekto fetched (`domain.mail_intake.MailRecord`)."""

    async def add(self, record: MailRecord) -> None:
        """ConflictError if the mailbox's folder has a record of that UIDVALIDITY and UID."""
        ...

    async def known_uids(self, mailbox: MailboxId, folder: str, uidvalidity: int) -> set[int]:
        """The UIDs fetched from the folder while it had `uidvalidity`."""
        ...

    async def has_message(self, message_id: str) -> bool:
        """Whether a mail with that Message-ID was taken (`TAKEN_OUTCOMES`), from any folder or
        mailbox: one no rule took, or that failed, does not count."""
        ...

    async def page(
        self,
        mailbox: MailboxId,
        *,
        outcomes: Collection[MailOutcome] | None = None,
        rule: MailRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[MailRecord]:
        """The mailbox's records, the latest fetched first, `offset` in; only `outcomes` (none
        or empty: every outcome) and those `rule` took where given."""
        ...

    async def counts(
        self, mailbox: MailboxId, *, rule: MailRuleId | None = None
    ) -> dict[MailOutcome, int]:
        """How many of the mailbox's records by outcome (of those `rule` took, if given);
        outcomes without any left out."""
        ...

    async def waiting(self, mailbox: MailboxId) -> list[MailRecord]:
        """The mailbox's mails a rule may still take (`MailRecord.waiting`), the latest first."""
        ...

    async def steps_due(self, mailbox: MailboxId) -> list[MailRecord]:
        """The mailbox's records with steps on the server still to run, the earliest fetched
        first."""
        ...

    async def settle(self, record: MailRecord) -> None:
        """Store what became of the mail since it was recorded: its outcome, reason, rule,
        documents, when it was decided, its steps on the server (done and due) and whether it
        is gone. What the mail's head said stays as stored. Only the fetch of its mailbox changes
        a record, one at a time. NotFoundError if there is none."""
        ...

    async def forget_beyond(self, mailbox: MailboxId, *, keep: int, now: datetime) -> int:
        """Let the mailbox's records beyond its latest `keep` go of what the mail's head said
        (`MailRecord.forget`, at `now`); those that did before stay as they are. How many
        did now."""
        ...


class MailRuleRepository(Protocol):
    """The mail rules of the mailboxes (`domain.mail_rules`)."""

    async def get(self, id: MailRuleId) -> MailRule: ...

    async def find(self, id: MailRuleId) -> MailRule | None: ...

    async def add(self, rule: MailRule) -> None: ...

    async def update(self, rule: MailRule) -> None:
        """ConcurrencyError if it was changed meanwhile."""
        ...

    async def remove(self, id: MailRuleId) -> None:
        """NotFoundError if it does not exist."""
        ...

    async def of_mailbox(self, mailbox: MailboxId) -> list[MailRule]:
        """The mailbox's rules in `domain.mail_rules.rule_order`, the order they are asked in."""
        ...

    async def list_all(self) -> list[MailRule]:
        """Every mail rule, by mailbox, then as `of_mailbox`."""
        ...


class MailOriginRepository(Protocol):
    """Where documents came from that a mail brought (`domain.mail_intake.MailOrigin`)."""

    async def add(self, origin: MailOrigin) -> None: ...

    async def find(self, document: DocumentId) -> MailOrigin | None:
        """None if the document came by no mail (or is gone)."""
        ...

    async def of_record(self, record: MailRecordId) -> list[MailOrigin]:
        """The origins of the documents one mail brought, by letter, the cover letter first."""
        ...

    async def texts(self, trait: str) -> dict[DocumentId, tuple[str, ...]]:
        """By document that came by mail, the texts of `trait` of the mail's head as
        `MailHead.texts` gives them (`sender`, `recipient`, `to`, `cc`, `subject`): a filter's
        condition on them. Only what the trait needs is read. ValueError for another trait."""
        ...

    async def marks(self) -> dict[DocumentId, MailMarks]:
        """By document that came by mail, the marks of the mail on the server, where Lekto
        knows them: a filter's condition on its keywords."""
        ...


class IntakeFolderRepository(Protocol):
    """The folders Lekto reads files from (`domain.intake_folders`)."""

    async def get(self, id: IntakeFolderId) -> IntakeFolder: ...

    async def find(self, id: IntakeFolderId) -> IntakeFolder | None: ...

    async def add(self, folder: IntakeFolder) -> None:
        """ConflictError if a folder has that name (regardless of case)."""
        ...

    async def update(self, folder: IntakeFolder) -> None:
        """As `add` for the name; ConcurrencyError if it was changed meanwhile."""
        ...

    async def remove(self, id: IntakeFolderId) -> None:
        """Delete the folder with its rules, records and sightings. NotFoundError if it does
        not exist."""
        ...

    async def list_all(self) -> list[IntakeFolder]:
        """All folders, in no order: the service sorts them by name (`sort_key`)."""
        ...


class FolderRuleRepository(Protocol):
    """The folder rules of the intake folders (`domain.folder_rules`)."""

    async def get(self, id: FolderRuleId) -> FolderRule: ...

    async def find(self, id: FolderRuleId) -> FolderRule | None: ...

    async def add(self, rule: FolderRule) -> None: ...

    async def update(self, rule: FolderRule) -> None:
        """ConcurrencyError if it was changed meanwhile."""
        ...

    async def remove(self, id: FolderRuleId) -> None:
        """NotFoundError if it does not exist."""
        ...

    async def of_folder(self, folder: IntakeFolderId) -> list[FolderRule]:
        """The folder's rules in `domain.intake.rule_order`, the order they are asked in."""
        ...

    async def list_all(self) -> list[FolderRule]:
        """Every folder rule, by folder, then as `of_folder`."""
        ...


class FolderRecordRepository(Protocol):
    """The files Lekto looked at in the folders (`domain.folder_intake.FolderRecord`)."""

    async def find(self, id: FolderRecordId) -> FolderRecord | None: ...

    async def put(self, record: FolderRecord) -> None:
        """Store the record, in place of the one with its id. Only the run of its folder
        writes records, one at a time."""
        ...

    async def page(
        self,
        folder: IntakeFolderId,
        *,
        outcomes: Collection[FolderOutcome] | None = None,
        rule: FolderRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[FolderRecord]:
        """The folder's records, the latest read first, `offset` in; only `outcomes` (none or
        empty: every outcome) and those `rule` took where given."""
        ...

    async def counts(
        self, folder: IntakeFolderId, *, rule: FolderRuleId | None = None
    ) -> dict[FolderOutcome, int]:
        """How many of the folder's records by outcome (of those `rule` took, if given);
        outcomes without any left out."""
        ...

    async def present(self, folder: IntakeFolderId) -> list[FolderRecord]:
        """The folder's records of files that lie in it still (`FolderRecord.present`), the
        latest read first."""
        ...

    async def prune(self, folder: IntakeFolderId, *, keep: int) -> int:
        """Delete the folder's records beyond its latest `keep`, but none of a file that lies
        in it still (`present`). How many."""
        ...


class FolderSightingRepository(Protocol):
    """The files a folder's runs saw that Lekto has not taken yet (`FolderSighting`)."""

    async def of_folder(self, folder: IntakeFolderId) -> list[FolderSighting]:
        """By path."""
        ...

    async def replace(self, folder: IntakeFolderId, sightings: Iterable[FolderSighting]) -> None:
        """The folder's sightings are `sightings` from now on."""
        ...


class FolderOriginRepository(Protocol):
    """Where documents came from that a folder brought (`domain.folder_intake.FolderOrigin`)."""

    async def add(self, origin: FolderOrigin) -> None: ...

    async def find(self, document: DocumentId) -> FolderOrigin | None:
        """None if the document came from no folder (or is gone)."""
        ...

    async def list_all(self) -> list[FolderOrigin]:
        """Every origin, in no order (a filter's condition on the file's subfolder or name)."""
        ...


class WebhookRepository(Protocol):
    """Webhooks with the log of their deliveries."""

    async def get(self, id: WebhookId) -> Webhook: ...

    async def find(self, id: WebhookId) -> Webhook | None: ...

    async def add(self, webhook: Webhook) -> None: ...

    async def update(self, webhook: Webhook) -> None: ...

    async def remove(self, id: WebhookId) -> None:
        """Delete the webhook with its deliveries; no-op if it does not exist."""
        ...

    async def list_for_owner(self, owner: UserId) -> list[Webhook]:
        """The user's webhooks, oldest first."""
        ...

    async def list_all(self) -> list[Webhook]:
        """Everybody's webhooks, oldest first."""
        ...

    async def list_for_token(self, token: ApiTokenId) -> list[Webhook]:
        """The webhooks created through the API token, oldest first."""
        ...

    async def count_for_owner(self, owner: UserId) -> int: ...

    async def list_active_for(self, event_type: str) -> list[Webhook]:
        """The active webhooks that want the event type (it is listed, or they want all)."""
        ...

    async def list_model_calls(self) -> list[Webhook]:
        """The webhooks that serve as a model call (`Webhook.model_call`), active or not, oldest
        first."""
        ...

    async def add_delivery(self, delivery: WebhookDelivery) -> None:
        """Log an attempt. The webhook must exist (NotFoundError otherwise)."""
        ...

    async def deliveries(
        self,
        webhook: WebhookId,
        *,
        outcomes: Collection[DeliveryOutcome] | None = None,
        event_type: str | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[WebhookDelivery]:
        """The log of a webhook, newest first (by id), `offset` entries in; only `outcomes`
        and `event_type` where given."""
        ...

    async def delivery_counts(
        self, webhook: WebhookId, *, event_type: str | None = None
    ) -> dict[DeliveryOutcome, int]:
        """How many entries the log of a webhook holds by outcome (of `event_type` where
        given); an outcome without any is missing."""
        ...

    async def delivery_event_types(self, webhook: WebhookId) -> list[str]:
        """The event types the log of a webhook holds, in order of their names."""
        ...

    async def purge_deliveries(self, *, before: datetime) -> int:
        """Remove deliveries that started before `before`; returns how many."""
        ...


class TaskRepository(Protocol):
    """Tasks (`domain.tasks`). They outlive their webhook (an open one runs to its deadline)
    and their document (a late answer is refused as stale)."""

    async def find(self, id: TaskId) -> Task | None: ...

    async def add(self, task: Task) -> None: ...

    async def update(self, task: Task) -> None: ...

    async def list_for_run(self, document: DocumentId, node: Node, run: int) -> list[Task]:
        """The tasks of `node` of the document in processing run `run`, oldest first."""
        ...

    async def list_unsettled_for(self, document: DocumentId) -> list[Task]:
        """The document's queued and open tasks, of any run, oldest first."""
        ...

    async def count_open(self, webhook: WebhookId) -> int:
        """How many tasks through the webhook are open (sent, not ended)."""
        ...

    async def queued(self, webhook: WebhookId, *, limit: int) -> list[Task]:
        """The tasks through the webhook that wait to be sent, oldest first, at most
        `limit`."""
        ...

    async def purge(self, *, before: datetime) -> int:
        """Remove the tasks that ended before `before`; returns how many."""
        ...
