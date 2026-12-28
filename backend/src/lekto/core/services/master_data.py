"""Contacts, document types, tags and field definitions: changing them (with a right of a role,
`master_data_right`) and reading them.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-master-data.md`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from lekto.core.domain.changes import UNSET, Unset
from lekto.core.domain.classification import CONTACT, DOCUMENT_TYPE
from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from lekto.core.domain.fields import (
    MAX_TYPE_FIELDS,
    FieldDefinition,
    FieldType,
    field_order,
    template_key,
)
from lekto.core.domain.identifiers import (
    Identifier,
    IdentifierKind,
    IdentifierSource,
    Key,
    normalise_identifier,
    seen_by,
)
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    ProposalId,
    SpaceId,
    TagId,
    UserId,
)
from lekto.core.domain.jobs import Job, JobKind, optional_id, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import (
    MAX_ALIASES,
    RETENTION_SCOPES,
    Assignment,
    Contact,
    DocumentType,
    MasterData,
    Tag,
    TagScope,
)
from lekto.core.domain.names import match_key, related
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.retention_periods import RetentionPeriod, held_by
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import References, Rule, RuleScope, SetField, title_rule
from lekto.core.domain.rules_json import definition_to_json
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.templates import rename_field_key, unknown_values
from lekto.core.domain.templates import uses_field as field_used
from lekto.core.domain.users import User
from lekto.core.domain.validation import name_key, one_line
from lekto.core.domain.webhooks import BodyFormat, Webhook
from lekto.core.ports.clock import Clock
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.repository import DocumentFilter, DocumentPosition, NamedRepository
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    check_right,
    contact_topics_lock,
    field_definitions,
    load_actor,
    master_data_right,
    require_right,
)
from lekto.core.services._identifiers import all_seen, claim_identifiers, member_spaces, seen
from lekto.core.services._jobs import LEASE, RETRY, JobRunner
from lekto.core.services._proposals import settle_proposals
from lekto.core.services._rejudge import new_identifiers, queue_rejudge
from lekto.core.services._tags import tag_tree
from lekto.core.services._template_fields import (
    check_templates,
    field_readers,
    queue_recompute,
    rename_field,
    rename_type,
    type_readers,
)

# A rename queues the indexing service's refresh job; the worker runs it through that service.
from lekto.core.services.classification.prompts import Listed, listed_name
from lekto.core.services.indexing import REFRESH_JOB, RefreshKind, refresh_payload
from lekto.core.services.logos import drop_logo, queue_logo_fetch
from lekto.core.services.retention import check_period_field, queue_source
from lekto.core.services.rules.management import renamed_field, uses_field
from lekto.core.services.rules.references import (
    disable_rules,
    misfits,
    pause_mail_rules_typing,
    refers_to,
)

log = logging.getLogger(__name__)

type Repo[K, E] = Callable[[UnitOfWork], NamedRepository[K, E]]
type NameCheck[E] = Callable[[UnitOfWork, E], Awaitable[None]]
"""Raises ConflictError if another item of the kind has the item's name."""

MANUAL = IdentifierSource.MANUAL
MASTER_DATA_LOCK = "master-data"
"""Held while a tag is made or changed, before the tree is read, and while a name is proposed or
the item that settles its proposals is created, before the proposals are read: one waits for the
other and sees what it did."""
NORMALISE_JOB = JobKind.TAGS_NORMALISE
"""Payload: `tag_id` of a tag that got another parent, `after` (optional) the document the step
starts after (`normalise_tagged`)."""
NORMALISE_BATCH = 200
"""Documents a step of `NORMALISE_JOB` changes at most, one job and one unit of work each
(`MasterDataService`, `normalise_batch`)."""


@dataclass(frozen=True)
class TagMembers:
    """How many contacts each contact group and topic holds, how many document types each type
    group (`MasterDataService.tag_members`); tags holding none are left out."""

    contacts: Mapping[TagId, int]
    document_types: Mapping[TagId, int]


@dataclass(frozen=True)
class ValuedDocuments:
    """How many documents have a value for a field (`total`), and how many of them lie in the
    trash (`trashed`)."""

    total: int
    trashed: int


@dataclass(frozen=True)
class Settles:
    """The proposals a new item settles: of `kind` with its name, and `chosen`, the one it is
    made from; `spared` the document it is made from (`_proposals.settle_proposals`)."""

    kind: ProposalKind
    chosen: ProposalId | None
    spared: DocumentId | None


def _contacts(uow: UnitOfWork) -> NamedRepository[ContactId, Contact]:
    return uow.contacts


def _document_types(uow: UnitOfWork) -> NamedRepository[DocumentTypeId, DocumentType]:
    return uow.document_types


def _tags(uow: UnitOfWork) -> NamedRepository[TagId, Tag]:
    return uow.tags


def _fields(uow: UnitOfWork) -> NamedRepository[FieldId, FieldDefinition]:
    return uow.fields


class MasterDataService:
    """Contacts, document types, tags and field definitions. Changes need a right of a role:
    creating a kind, or maintaining it (`master_data_right`)."""

    job_kinds = (NORMALISE_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        templates: TemplateRenderer,
        *,
        index_renames: bool = False,
        store: ObjectStore | None = None,
        fetch_logos: bool = False,
        normalise_batch: int = NORMALISE_BATCH,
    ) -> None:
        """`templates`: reads which fields the templates of rules use. `index_renames`:
        renaming a contact, type or tag, nesting a tag elsewhere and changing the groups of a
        contact or type queue a job that brings the search index of the documents concerned
        up to date (set when there is a search index). `store`: where the logos of contacts
        are, which go with a deleted contact. `fetch_logos`: a contact without a logo, or with a
        fetched one, that gets a new domain entered among its identifiers queues fetching its
        logo (`logos.queue_logo_fetch`). `normalise_batch`: documents per step of normalising after
        a move (`normalise_tagged`)."""
        self._uow = uow
        self._clock = clock
        self._templates = templates
        self._index_renames = index_renames
        self._store = store
        self._fetch_logos = fetch_logos
        self._normalise_batch = normalise_batch
        self._jobs = JobRunner(uow, clock)

    @property
    def index_renames(self) -> bool:
        """Whether renames and moves queue a refresh of the search index."""
        return self._index_renames

    @property
    def fetch_logos(self) -> bool:
        """Whether a new domain of a contact queues fetching its logo."""
        return self._fetch_logos

    async def create_contact(
        self,
        actor: Actor,
        name: str,
        aliases: Collection[str] = (),
        identifiers: Collection[Identifier] = (),
        group_ids: Collection[TagId] = (),
        topic_ids: Collection[TagId] = (),
        *,
        spared: DocumentId | None = None,
        from_proposal: ProposalId | None = None,
    ) -> Contact:
        """`identifiers`: entered by hand, each pointing to one of `topic_ids` or none;
        `group_ids`: contact groups; `topic_ids`: the topics it enables (see
        `change_contact`). The documents waiting for a person that proposed one of its names,
        or whose contact is open and that show one of its identifiers, are judged again
        (`_rejudge`), except `spared`: the document it was made from, which the person
        reviewing it decides. `identifiers` and `topic_ids` need the right to maintain contacts
        (`_maintains`). The proposal it is made from (`from_proposal`) and the one of its name
        are done, and it is set in their documents (`_proposals`)."""
        item = Contact.create(name=name, now=self._now(), aliases=aliases)

        async def check(uow: UnitOfWork) -> None:
            if identifiers or topic_ids:
                await _maintains(uow, actor, item)
            item.set_groups(await _groups(uow, group_ids, TagScope.CONTACT))
            item.set_topics(await _topics(uow, topic_ids))
            item.set_identifiers(identifiers)
            await _check_contact(uow, item, actor)

        async def after(uow: UnitOfWork) -> None:
            await self._logo_for(uow, item, ())
            await queue_rejudge(
                uow,
                CONTACT,
                item.id,
                item.names(),
                self._now(),
                identifiers=new_identifiers((), item.identifiers),
                spared=spared,
            )

        return await self._seen(
            actor,
            await self._create(
                actor,
                _contacts,
                item,
                check,
                after=after,
                settles=Settles(ProposalKind.CONTACT, from_proposal, spared),
            ),
        )

    async def change_contact(
        self,
        actor: Actor,
        id: ContactId,
        *,
        name: str | None = None,
        aliases: Collection[str] | None = None,
        identifiers: Collection[Identifier] | None = None,
        rejected_identifiers: Collection[Identifier] | None = None,
        group_ids: Collection[TagId] | None = None,
        topic_ids: Collection[TagId] | None = None,
        version: int | None = None,
    ) -> Contact:
        """`None` leaves a part as it is. `version`: the one the change rests on (as the caller
        read the contact); if the contact changed since, nothing changes (ConcurrencyError;
        `.knowledge/closed/contact-patch-version.md`). `aliases` replaces all of them;
        `identifiers` replaces those entered by hand (a learned one given is then entered by
        hand) and `rejected_identifiers` the rejected ones (a learned one given no longer counts
        and is not learned again). A value entered here that another contact learned or
        rejected moves here; one another contact has entered is a conflict. `group_ids`
        replaces the contact groups (tags of scope `contact`; a child and its parent leave the
        child).

        `topic_ids` replaces the topics it enables (tags of scope `topic`). Taking one away is
        a conflict while a document of the contact carries it; its identifiers lose it. An
        identifier points to one of the topics the contact enables after the change, or to
        none (ValidationError otherwise). A new domain entered (a learned one taken over too)
        for a contact without a logo, or with a fetched one, queues fetching it, with fetching
        on. A name or alias it did not have makes the documents waiting for a person that
        proposed one of its names be judged again, an identifier that counts now and did not
        before those whose contact is open and that show it (`_rejudge`)."""
        known: list[str] = []
        named: set[str] = set()
        held: list[Identifier] = []

        def change(item: Contact) -> None:
            if version is not None and item.version != version:
                raise ConcurrencyError(
                    because(ReasonCode.CONTACT_CHANGED_MEANWHILE, contact=item.name)
                )
            known.extend(item.domains)
            named.update(name_key(own) for own in item.names())
            held.extend(item.identifiers)  # before the change, for `new_identifiers`
            if name is not None:
                item.rename(name)
            if aliases is not None:
                item.set_aliases(aliases)

        async def check(uow: UnitOfWork, item: Contact) -> None:
            if group_ids is not None:
                item.set_groups(await _groups(uow, group_ids, TagScope.CONTACT))
            if topic_ids is not None:
                for removed in item.set_topics(await _topics(uow, topic_ids)):
                    if await uow.documents.exists(contact=item.id, topic=removed):
                        topic = await uow.tags.get(removed)
                        raise ConflictError(
                            because(ReasonCode.TOPIC_CARRIED, contact=item.name, topic=topic.name)
                        )
            if identifiers is not None or rejected_identifiers is not None:
                entered = identifiers
                if entered is None:
                    entered = [entry for entry in item.identifiers if entry.source is MANUAL]
                rejected = rejected_identifiers
                user = await load_actor(uow, actor)
                if not user.may(TokenRight.ADMIN_MANAGE):
                    spaces = await member_spaces(uow, user)
                    entered, rejected = _keep_hidden(item, user, spaces, entered, rejected)
                item.set_identifiers(entered, rejected)
            await _check_contact(uow, item, actor, names=name is not None or aliases is not None)

        async def after(uow: UnitOfWork, item: Contact) -> None:
            await self._logo_for(uow, item, known)
            new = [own for own in item.names() if name_key(own) not in named]
            await queue_rejudge(
                uow,
                CONTACT,
                item.id,
                new,
                self._now(),
                identifiers=new_identifiers(held, item.identifiers),
            )

        changed = await self._change(
            actor,
            _contacts,
            id,
            change,
            check=check,
            after=after,
            index_as=RefreshKind.CONTACT,
            indexed=lambda item: (item.name, item.group_ids),
            lock=None if topic_ids is None else contact_topics_lock(id),
        )
        return await self._seen(actor, changed)

    async def add_identifier(
        self,
        actor: Actor,
        id: ContactId,
        identifier: Identifier,
        *,
        spared: DocumentId | None = None,
    ) -> Contact:
        """Enter one identifier by hand for the contact (`manage:contacts`), from a document that
        shows it, with its topic (one the contact enables, ValidationError otherwise) or none; the
        others stay as they are. One the contact learned or rejected is then entered; one another
        contact learned or rejected moves here; one another contact has entered is a conflict. If it
        did not count for the contact before, the documents waiting for a person whose contact is
        open and that show it are judged again (`_rejudge`), except `spared`: the document it was
        given from, which the person reviewing it decides."""
        known: list[str] = []
        held: list[Identifier] = []

        def change(item: Contact) -> None:
            known.extend(item.domains)
            held.extend(item.identifiers)  # before the change, for `new_identifiers`
            item.enter_identifier(identifier)

        async def after(uow: UnitOfWork, item: Contact) -> None:
            await self._logo_for(uow, item, known)
            await queue_rejudge(
                uow,
                CONTACT,
                item.id,
                (),
                self._now(),
                identifiers=new_identifiers(held, item.identifiers),
                spared=spared,
            )

        changed = await self._change(
            actor,
            _contacts,
            id,
            change,
            check=lambda uow, item: _check_contact(uow, item, actor, names=False),
            after=after,
        )
        return await self._seen(actor, changed)

    async def reject_identifier(self, actor: Actor, id: ContactId, key: Key) -> Contact:
        """Reject one identifier at the contact (`manage:contacts`): one it learned no longer
        counts, one no contact has is noted there; training learns neither again. The others stay as
        they are. One the contact entered by hand is a conflict (change the contact instead); one
        another contact learned or rejected moves here, one it entered is a conflict."""
        changed = await self._change(
            actor,
            _contacts,
            id,
            lambda item: item.reject_identifier(key),
            check=lambda uow, item: _check_contact(uow, item, actor, names=False),
        )
        return await self._seen(actor, changed)

    async def _seen(self, actor: Actor, contact: Contact) -> Contact:
        """`contact` with the identifiers the caller sees (`as_seen`), as `get_contact` gives
        it."""
        async with self._uow() as uow:
            return await seen(uow, await load_actor(uow, actor), contact)

    async def _logo_for(self, uow: UnitOfWork, contact: Contact, known: Collection[str]) -> None:
        """With fetching on: the contact's logo is fetched for a domain beyond `known`."""
        if self._fetch_logos:
            await queue_logo_fetch(uow, contact, known, self._now())

    async def create_document_type(
        self,
        actor: Actor,
        name: str,
        description: str | None = None,
        title_pattern: str | None = None,
        group_ids: Collection[TagId] = (),
        icon: str | None = None,
        fields: Mapping[FieldId, bool] | None = None,
        relation_target: bool = False,
        *,
        retention: RetentionPeriod | None = None,
        spared: DocumentId | None = None,
        from_proposal: ProposalId | None = None,
    ) -> DocumentType:
        """`fields`: the fields that belong to it besides the global ones, each required (True)
        or optional, as `assign_fields` sets them (with its right, `manage:fields`), in the same
        transaction (all or nothing). `title_pattern` (a template, `domain.templates`) may name
        them and the global fields; it is carried out by a rule of the type
        (`rules.title_rule`). `group_ids`: type groups (tags of scope `document_type`). `icon`:
        the name of a Lucide icon.
        `relation_target`: documents refer to those of the type by a contract or customer
        number (`DocumentType.relation_target`). `retention`: how long its documents are kept
        (`retention_periods`; its base field must hold a date). The documents waiting for a
        person that proposed its name are judged again (`_rejudge`), except `spared`; the
        proposal it is made from and the one of its name are done (as `create_contact`).
        `title_pattern` and `retention` need the right to maintain types (`_maintains`)."""
        item = DocumentType.create(
            name=name,
            now=self._now(),
            description=description,
            title_pattern=title_pattern,
            icon=icon,
            relation_target=relation_target,
        )

        item.set_retention(retention)

        async def check(uow: UnitOfWork) -> None:
            if title_pattern or retention is not None:
                await _maintains(uow, actor, item)
            if fields:
                check_right(await load_actor(uow, actor), TokenRight.MANAGE_FIELDS)
            item.set_groups(await _groups(uow, group_ids, TagScope.DOCUMENT_TYPE))
            await check_period_field(uow, retention)

        async def after(uow: UnitOfWork) -> None:
            if fields:
                await self._fit_fields(uow, item, fields)
            await self._check_title_pattern(uow, item)
            await self._keep_title_rule(uow, actor.id, item)
            await queue_rejudge(
                uow, DOCUMENT_TYPE, item.id, [item.name], self._now(), spared=spared
            )

        return await self._create(
            actor,
            _document_types,
            item,
            check,
            after=after,
            settles=Settles(ProposalKind.DOCUMENT_TYPE, from_proposal, spared),
        )

    async def change_document_type(
        self,
        actor: Actor,
        id: DocumentTypeId,
        *,
        name: str | None = None,
        description: str | Unset | None = UNSET,
        title_pattern: str | Unset | None = UNSET,
        group_ids: Collection[TagId] | None = None,
        icon: str | Unset | None = UNSET,
        fields: Mapping[FieldId, bool] | None = None,
        relation_target: bool | None = None,
        retention: RetentionPeriod | Unset | None = UNSET,
    ) -> DocumentType:
        """`None` (name, groups, fields, relation target) or UNSET (description, title pattern,
        icon, retention) leaves it as it is; None removes a description, pattern, icon or
        period. `fields`: the fields that belong to it besides the global ones, as
        `assign_fields` sets them (with its right, `manage:fields`), in the same transaction
        (all or nothing). A pattern's fields must apply to the type; it may name those that come
        with it. `group_ids` replaces the type groups (tags of scope `document_type`). A new
        name makes the documents waiting for a person that proposed it be judged again
        (`_rejudge`). Another period or other groups compute the retention dates of its
        documents anew (`retention.queue_source`)."""
        renamed = False
        old_key: list[str] = []
        held: list[tuple[RetentionPeriod | None, frozenset[TagId]]] = []

        def change(item: DocumentType) -> None:
            nonlocal renamed
            old_key.append(template_key(item.name))
            held.append((item.retention, frozenset(item.group_ids)))
            if not isinstance(retention, Unset):
                item.set_retention(retention)
            if name is not None:
                renamed = name_key(name) != name_key(item.name)
                item.rename(name)
            if not isinstance(description, Unset):
                item.describe(description)
            if not isinstance(title_pattern, Unset):
                item.set_title_pattern(title_pattern)
            if not isinstance(icon, Unset):
                item.set_icon(icon)
            if relation_target is not None:
                item.mark_relation_target(relation_target)

        async def check(uow: UnitOfWork, item: DocumentType) -> None:
            if fields is not None:
                check_right(await load_actor(uow, actor), TokenRight.MANAGE_FIELDS)
                await self._fit_fields(uow, item, fields)
            if group_ids is not None:
                item.set_groups(await _groups(uow, group_ids, TagScope.DOCUMENT_TYPE))
            if not isinstance(title_pattern, Unset):
                await self._check_title_pattern(uow, item)
            if not isinstance(retention, Unset):
                await check_period_field(uow, retention)
            if template_key(item.name) != old_key[0]:
                for field in type_readers(await uow.fields.list_all(), old_key[0]):
                    assert field.template is not None
                    field.assign(
                        field.assignment,
                        rename_type(field.template, old_key[0], template_key(item.name)),
                    )
                    await uow.fields.update(field)

        async def after(uow: UnitOfWork, item: DocumentType) -> None:
            await self._keep_title_rule(uow, actor.id, item)
            if renamed:
                await queue_rejudge(uow, DOCUMENT_TYPE, item.id, [item.name], self._now())
            if held[0] != (item.retention, frozenset(item.group_ids)):
                await queue_source(uow, self._now(), document_type=item.id)

        return await self._change(
            actor,
            _document_types,
            id,
            change,
            check=check,
            after=after,
            index_as=RefreshKind.DOCUMENT_TYPE,
            indexed=lambda item: (item.name, item.group_ids),
        )

    async def create_tag(
        self,
        actor: Actor,
        name: str,
        *,
        scope: TagScope = TagScope.DOCUMENT,
        parent_id: TagId | None = None,
        assignment: Assignment | None = None,
        shown: bool | None = None,
        icon: str | None = None,
        color: str | None = None,
        retention: RetentionPeriod | None = None,
        from_proposal: ProposalId | None = None,
    ) -> Tag:
        """A tag of `scope` (fixed from now on), under `parent_id` (a tag of the same scope;
        at most five levels). `assignment` and `shown` follow the scope unless given: a group
        is set by hand only (ValidationError for `auto`) and hidden at documents. `icon`: the
        name of a Lucide icon; `color`: one of the palette or `#rrggbb`. `retention`: how long
        the documents with it (a document tag) or of the types in it (a type group) are kept;
        None: as the tag above it; it needs the right to maintain the tag's kind (`_maintains`).
        A document tag settles the proposal it is made from and the one of its name (as
        `create_contact`); another scope is made from none (ValidationError for
        `from_proposal`)."""
        if from_proposal is not None and scope is not TagScope.DOCUMENT:
            raise ValidationError(because(ReasonCode.PROPOSAL_OF_OTHER_KIND, name=name.strip()))
        tag = Tag.create(
            name=name,
            now=self._now(),
            scope=scope,
            parent_id=parent_id,
            assignment=assignment,
            shown=shown,
            icon=icon,
            color=color,
        )

        tag.set_retention(retention)

        async def check(uow: UnitOfWork) -> None:
            if retention is not None:
                await _maintains(uow, actor, tag)
            (await tag_tree(uow)).check_parent(tag, parent_id)
            await check_period_field(uow, retention)

        return await self._create(
            actor,
            _tags,
            tag,
            check,
            lock=MASTER_DATA_LOCK,
            name_free=_check_tag_name_free,
            settles=Settles(ProposalKind.TAG, from_proposal, None)
            if scope is TagScope.DOCUMENT
            else None,
        )

    async def change_tag(
        self,
        actor: Actor,
        id: TagId,
        *,
        name: str | None = None,
        parent_id: TagId | Unset | None = UNSET,
        assignment: Assignment | None = None,
        shown: bool | None = None,
        icon: str | Unset | None = UNSET,
        color: str | Unset | None = UNSET,
        closed: bool | None = None,
        retention: RetentionPeriod | Unset | None = UNSET,
    ) -> Tag:
        """Who maintains tags of its scope (`master_data_right`). `None` (name, assignment, shown,
        closed) or UNSET (parent, icon, colour) leaves it as it is; a `parent_id` of None makes it a
        top-level tag, an `icon` or `color` of None removes it. `closed` closes a document tag (now;
        one closed already keeps when) or opens it again (`Tag.closed_at`). The scope never changes.
        A new name or parent queues the refresh of the search index of the documents concerned. A
        new parent of a document tag or a group queues normalising what carries the tag and one now
        above it (`NORMALISE_JOB`, `normalise_tagged`). `retention` (UNSET: as it is) sets or
        removes the period of a document tag or a type group; another period or parent computes the
        retention dates of its documents anew (`retention.queue_source`)."""
        parents: list[TagId | None] = []
        held: list[RetentionPeriod | None] = []

        def change(tag: Tag) -> None:
            parents.append(tag.parent_id)
            held.append(tag.retention)
            if name is not None:
                tag.rename(name)
            if not isinstance(retention, Unset):
                tag.set_retention(retention)

        inherits: list[bool] = []  # whether the tag takes another period from above

        async def check(uow: UnitOfWork, tag: Tag) -> None:
            if not isinstance(parent_id, Unset):
                tree = await tag_tree(uow)
                tree.check_parent(tag, parent_id)
                inherits.append(_held_above(tree, parents[0]) != _held_above(tree, parent_id))
                tag.move(parent_id)
            if assignment is not None:
                tag.assign(assignment)
            if shown is not None:
                tag.shown = shown
            if not isinstance(icon, Unset):
                tag.set_icon(icon)
            if not isinstance(color, Unset):
                tag.set_color(color)
            if closed is True:
                tag.close(self._clock.now())
            elif closed is False:
                tag.reopen()
            if not isinstance(retention, Unset):
                await check_period_field(uow, retention)

        async def normalise(uow: UnitOfWork, tag: Tag) -> None:
            moved = tag.parent_id != parents[0] and tag.parent_id is not None
            if moved and tag.scope is not TagScope.TOPIC:
                await uow.jobs.enqueue(
                    NORMALISE_JOB, _normalise_payload(id, None), run_at=self._clock.now()
                )
            inherited = tag.retention is None and any(inherits)
            if tag.scope in RETENTION_SCOPES and (inherited or tag.retention != held[0]):
                await queue_source(uow, self._now(), tag=tag.id)

        return await self._change(
            actor,
            _tags,
            id,
            change,
            check=check,
            after=normalise,
            index_as=RefreshKind.TAG,
            indexed=lambda tag: (tag.name, tag.parent_id),
            lock=MASTER_DATA_LOCK,
            name_free=_check_tag_name_free,
        )

    # --- normalising after a move ---------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Claim and run a due normalisation (`NORMALISE_JOB`); False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._normalise)

    async def _normalise(self, job: Job) -> None:
        """One step: the batch, completing the job and queueing the next step commit together;
        a row changed meanwhile (or a lost claim) leaves all of it to the next attempt."""
        try:
            tag, start = _payload_normalise(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            async with self._uow() as uow:
                await uow.lock(MASTER_DATA_LOCK)
                changed, last = await normalise_tagged(
                    uow, tag, start, self._now(), batch=self._normalise_batch
                )
                await uow.jobs.complete(job, now=self._now())
                if last is not None:
                    await uow.jobs.enqueue(
                        NORMALISE_JOB,
                        _normalise_payload(tag, last),
                        run_at=self._clock.now(),
                    )
                await uow.commit()
        except Exception as error:  # a row changed meanwhile, or the database failed: again
            await self._jobs.failed(job, error, RETRY, "normalising tags failed")
            return
        log.info("tags normalised", extra={"tag_id": str(tag), "changed": changed})

    async def create_field(
        self,
        actor: Actor,
        name: str,
        data_type: FieldType,
        *,
        document_type_ids: Collection[DocumentTypeId] | None = None,
        choices: Collection[str] = (),
        required: bool = False,
        required_document_type_ids: Collection[DocumentTypeId] = (),
        description: str | None = None,
        assignment: Assignment = Assignment.AUTO,
        template: str | None = None,
        position: int = 0,
    ) -> FieldDefinition:
        """`document_type_ids=None` creates a global field; `required` makes it required
        (global), `required_document_type_ids` for those of its types (typed); `description`
        tells the language model what belongs in it; `assignment` whether the model reads it,
        only a person or a rule sets it, or Lekto computes it from `template` (then a job
        computes it on every document it applies to, which needs the right to maintain fields,
        `_maintains`); `position` where it stands among the fields."""
        definition = FieldDefinition.create(
            name=name,
            data_type=data_type,
            now=self._now(),
            document_type_ids=document_type_ids,
            choices=choices,
            required=required,
            required_types=required_document_type_ids,
            description=description,
            assignment=assignment,
            template=template,
            position=position,
        )

        async def check(uow: UnitOfWork) -> None:
            if definition.is_computed:
                await _maintains(uow, actor, definition)
            for document_type in definition.document_type_ids or ():
                await uow.document_types.get(document_type)
            await _check_key_free(uow, definition)
            if definition.is_computed:
                definitions = {**await field_definitions(uow), definition.id: definition}
                await check_templates(uow, self._templates, definitions, definition)
                await queue_recompute(uow, self._now(), field=definition.id)

        return await self._create(actor, _fields, definition, check)

    async def change_field(
        self,
        actor: Actor,
        id: FieldId,
        *,
        name: str | None = None,
        choices: Collection[str] | None = None,
        document_type_ids: Collection[DocumentTypeId] | Unset | None = UNSET,
        required: bool | None = None,
        required_document_type_ids: Collection[DocumentTypeId] | None = None,
        description: str | Unset | None = UNSET,
        assignment: Assignment | None = None,
        template: str | Unset | None = UNSET,
        position: int | None = None,
    ) -> FieldDefinition:
        """With `manage:fields`. Description (None or empty removes it; UNSET leaves it); whether
        the model reads it, a person or a rule sets it or Lekto computes it (`assignment`; None
        leaves it) and from what (`template`; UNSET leaves it): switched to a template, or with a
        new template or scope, a job computes it anew on every document it applies to, empty ones
        too (not while a rule sets it: ConflictError); switched back, its values stay as they are;
        where it stands (`position`; None leaves it); name (title patterns and templates that use it
        follow); choices (adding is free, removing only what no document uses); scope (`None`:
        global; widening is free, narrowing only while no document outside the new scope has a
        value; the types it is required for narrow with it); required (global) or the types it is
        required for. The data type never changes. ConflictError if values are in use."""
        old_keys: list[str] = []
        old_scopes: list[frozenset[DocumentTypeId] | None] = []

        def change(definition: FieldDefinition) -> None:
            old_keys.append(definition.key)
            old_scopes.append(definition.document_type_ids)
            if name is not None:
                definition.rename(name)

        async def check(uow: UnitOfWork, definition: FieldDefinition) -> None:
            old_key = old_keys[0]
            if name is not None:
                await _check_key_free(uow, definition)
                if definition.key != old_key:
                    await self._rename_in_patterns(uow, old_key, definition.key)
                    await self._rename_in_rules(uow, old_key, definition.key)
                    await self._rename_in_webhooks(uow, old_key, definition.key)
                    await self._rename_in_template_fields(uow, definition, old_key)
            if choices is not None:
                removed = definition.change_choices(choices)
                if removed and await uow.documents.field_in_use(id, values=removed):
                    raise ConflictError(because(ReasonCode.CHOICES_IN_USE, choices=sorted(removed)))
            if not isinstance(document_type_ids, Unset):
                for document_type in document_type_ids or ():
                    await uow.document_types.get(document_type)
                narrower = definition.change_scope(document_type_ids)
                scope = definition.document_type_ids
                if (
                    narrower
                    and scope is not None
                    and await uow.documents.field_in_use(id, outside_types=scope)
                ):
                    raise ConflictError(because(ReasonCode.VALUES_OUTSIDE_SCOPE))
                if narrower:
                    for patterned in await self._patterns_using(uow, definition.key):
                        if not definition.applies_to(patterned.id):
                            raise ConflictError(
                                because(
                                    ReasonCode.TITLE_PATTERN_USES_FIELD,
                                    type=patterned.name,
                                    key=definition.key,
                                )
                            )
            definition.require(required=required, types=required_document_type_ids)
            if not isinstance(description, Unset):
                definition.describe(description)
            was, before = definition.assignment, definition.template
            if assignment is not None or not isinstance(template, Unset):
                wanted = definition.assignment if assignment is None else assignment
                given = definition.template if isinstance(template, Unset) else template
                definition.assign(wanted, given if wanted is Assignment.TEMPLATE else None)
            if position is not None:
                definition.place(position)
            if definition.is_computed and was is not Assignment.TEMPLATE:
                setting = await self._rules_setting(uow, definition.id)
                if setting:
                    names = sorted((rule.definition.name for rule in setting), key=sort_key)
                    raise ConflictError(
                        because(ReasonCode.FIELD_SET_BY_RULES, name=definition.name, rules=names)
                    )
            if definition.is_computed or definition.key != old_key:
                definitions = {**await field_definitions(uow), definition.id: definition}
                await check_templates(uow, self._templates, definitions, definition)
            # A scope sent unchanged (a client sends the whole field) computes nothing anew.
            if definition.is_computed and (
                was is not Assignment.TEMPLATE
                or before != definition.template
                or definition.document_type_ids != old_scopes[0]
            ):
                await queue_recompute(uow, self._now(), field=definition.id)

        async def after(uow: UnitOfWork, definition: FieldDefinition) -> None:
            if choices is not None:
                fields = await field_definitions(uow)
                fields[definition.id] = definition
                await disable_rules(
                    uow,
                    self._now(),
                    because(ReasonCode.RULE_DISABLED_CHOICE, field=definition.name),
                    misfits(definition.id, fields, self._templates.writing),
                )

        return await self._change(actor, _fields, id, change, check=check, after=after)

    async def assign_fields(
        self, actor: Actor, id: DocumentTypeId, fields: Mapping[FieldId, bool]
    ) -> list[FieldDefinition]:
        """With `manage:fields`. The fields of a document type, from the type: exactly `fields`
        belong to it besides the global ones, each required (True) or optional. A field taken off
        narrows its scope as `change_field` does: ConflictError while documents of the type have a
        value for it or the type's title pattern uses it; ValidationError for a field of no other
        type or a global one, or a template field that would close a cycle; one the type takes is
        computed on its documents. One transaction; returns the fields that changed."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_FIELDS)
            document_type = await uow.document_types.get(id)
            changed = await self._fit_fields(uow, document_type, fields)
            await uow.commit()
        return changed

    async def _fit_fields(
        self, uow: UnitOfWork, document_type: DocumentType, fields: Mapping[FieldId, bool]
    ) -> list[FieldDefinition]:
        """Make `fields` the type's fields besides the global ones (`assign_fields`), in `uow`
        without committing; the fields that changed. A template field with another scope must
        close no cycle and is computed anew, as in `change_field`."""
        if len(fields) > MAX_TYPE_FIELDS:
            raise ValidationError(because(ReasonCode.INPUT_TOO_MANY, max=MAX_TYPE_FIELDS))
        id = document_type.id
        definitions = await field_definitions(uow)
        for field in fields:
            if field not in definitions:
                raise NotFoundError("field", field)
            if definitions[field].document_type_ids is None:
                name = definitions[field].name
                raise ValidationError(because(ReasonCode.FIELD_IS_GLOBAL, field=name))
        pattern = document_type.title_pattern
        changed: list[FieldDefinition] = []
        computed: list[FieldDefinition] = []
        for definition in definitions.values():
            scope = definition.document_type_ids
            if scope is None:
                continue
            required = set(definition.required_types)
            if definition.id in fields:
                new_scope = scope | {id}
                required = required | {id} if fields[definition.id] else required - {id}
            elif id in scope:
                new_scope, required = scope - {id}, required - {id}
                if not new_scope:
                    raise ValidationError(
                        because(ReasonCode.FIELD_ONLY_THIS_TYPE, field=definition.name)
                    )
                if await uow.documents.field_in_use(definition.id, outside_types=new_scope):
                    raise ConflictError(
                        because(
                            ReasonCode.TYPE_HAS_VALUES,
                            type=document_type.name,
                            field=definition.name,
                        )
                    )
                if pattern and field_used(self._templates.check(pattern), definition.key):
                    raise ConflictError(
                        because(
                            ReasonCode.TITLE_PATTERN_USES_FIELD,
                            type=document_type.name,
                            key=definition.key,
                        )
                    )
            else:
                continue
            if new_scope == scope and required == definition.required_types:
                continue
            definition.change_scope(new_scope)
            definition.require(types=required)
            await uow.fields.update(definition)
            changed.append(definition)
            if definition.is_computed and new_scope != scope:
                computed.append(definition)
        for definition in computed:
            await check_templates(uow, self._templates, definitions, definition)
            await queue_recompute(uow, self._now(), field=definition.id)
        return changed

    # --- reading (every signed-in user) ----------------------------------------------------------

    async def holders_of(self, actor: Actor, kind: IdentifierKind, value: str) -> list[Contact]:
        """The contacts that hold the identifier `value` of `kind` (normalised here), by name,
        each as the caller sees it (`list_contacts`): a number of a person, or one learned in a
        space, only for those who may see it."""
        normal = normalise_identifier(kind, value)
        return [
            contact
            for contact in await self.list_contacts(actor)
            if any(item.kind is kind and item.value == normal for item in contact.identifiers)
        ]

    async def list_contacts(self, actor: Actor) -> list[Contact]:
        """By name, each with the identifiers the caller sees (`identifiers.seen_by`): a
        number that names a user only for admins and that user, a learned one only for the
        members of the spaces it was learned in."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            items = await all_seen(uow, user)
        return sorted(items, key=lambda item: sort_key(item.name))

    async def list_document_types(self, actor: Actor) -> list[DocumentType]:
        return await self._list(actor, _document_types)

    async def list_tags(self, actor: Actor, scope: TagScope | None = None) -> list[Tag]:
        """All tags, or those of `scope`; by name."""
        tags = await self._list(actor, _tags)
        return [tag for tag in tags if scope is None or tag.scope is scope]

    async def list_fields(self, actor: Actor) -> list[FieldDefinition]:
        """By position, the same by name (`field_order`)."""
        return sorted(await self._list(actor, _fields), key=field_order)

    async def tag_members(self, actor: Actor) -> TagMembers:
        """What the groups and topics hold, as their filters find it (`TagTree.holders`):
        the contacts of each contact group and topic (in it or one below it, each once) and
        the document types of each type group. Master data are global: no reach."""
        async with self._uow() as uow:
            await load_actor(uow, actor)
            tree = await tag_tree(uow)
            contacts = await uow.contacts.list_all()
            types = await uow.document_types.list_all()
        return TagMembers(
            contacts=tree.holders(
                [*(item.group_ids for item in contacts), *(item.topic_ids for item in contacts)]
            ),
            document_types=tree.holders(item.group_ids for item in types),
        )

    async def get_contact(self, actor: Actor, id: ContactId) -> Contact:
        """With the identifiers the caller sees (`list_contacts`)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            return await seen(uow, user, await uow.contacts.get(id))

    async def get_document_type(self, actor: Actor, id: DocumentTypeId) -> DocumentType:
        return await self._get(actor, _document_types, id)

    async def get_tag(self, actor: Actor, id: TagId) -> Tag:
        return await self._get(actor, _tags, id)

    async def get_field(self, actor: Actor, id: FieldId) -> FieldDefinition:
        return await self._get(actor, _fields, id)

    # --- deleting (who maintains the kind; only what no document uses) ---------------------------

    async def delete_contact(self, actor: Actor, id: ContactId) -> None:
        """Not while a document has it; its logo goes with it."""
        store = self._store

        async def drop(uow: UnitOfWork) -> None:
            if store is not None:
                await drop_logo(uow, store, id)

        await self._delete(
            actor,
            _contacts,
            id,
            lambda uow: uow.documents.exists(contact=id),
            ("contact", lambda refs: refs.contacts),
            before=drop,
        )

    async def delete_document_type(self, actor: Actor, id: DocumentTypeId) -> None:
        async def used(uow: UnitOfWork) -> bool:
            """By documents, by fields and by mailboxes that file the mail text as it."""
            if await uow.documents.exists(document_type=id):
                return True
            fields = await uow.fields.list_all()
            if any(id in (field.document_type_ids or ()) for field in fields):
                return True
            kind = await uow.document_types.get(id)
            readers = type_readers(fields, template_key(kind.name))
            if readers:
                names = sorted((item.name for item in readers), key=sort_key)
                raise ConflictError(
                    because(
                        ReasonCode.TYPE_USED_BY_TEMPLATE_FIELDS,
                        key=template_key(kind.name),
                        fields=names,
                    )
                )
            return any(mailbox.body_type_id == id for mailbox in await uow.mailboxes.list_all())

        async def drop_title_rule(uow: UnitOfWork) -> None:
            rule = await _title_rule(uow, id)
            if rule is not None:
                rule.delete(self._now())
                await uow.rules.update(rule)
            await pause_mail_rules_typing(uow, self._now(), id)

        await self._delete(
            actor,
            _document_types,
            id,
            used,
            ("document type", lambda refs: refs.document_types),
            before=drop_title_rule,
        )

    async def delete_tag(self, actor: Actor, id: TagId) -> None:
        """Only a tag without tags below it that nothing uses: no document carries it (as a
        tag or its topic), no contact or type is in it, no contact enables it as a topic and
        no identifier points to it, no rule refers to it (ConflictError naming what does)."""

        async def used(uow: UnitOfWork) -> bool:
            tag = await uow.tags.get(id)
            if any(item.parent_id == id for item in await uow.tags.list_all()):
                raise ConflictError(because(ReasonCode.TAG_HAS_CHILDREN, tag=tag.name))
            if await uow.documents.exists(tag=id) or await uow.documents.exists(topic=id):
                return True
            contacts = await uow.contacts.list_all()
            for code, items in (
                (ReasonCode.TAG_HAS_CONTACTS, contacts),
                (ReasonCode.TAG_HAS_TYPES, await uow.document_types.list_all()),
            ):
                if any(id in item.group_ids for item in items):
                    raise ConflictError(because(code, tag=tag.name))
            enabling = sorted(
                item.name
                for item in contacts
                if id in item.topic_ids or any(entry.topic_id == id for entry in item.identifiers)
            )
            if enabling:
                raise ConflictError(
                    because(ReasonCode.TOPIC_ENABLED_BY, contacts=enabling, tag=tag.name)
                )
            rules = [
                rule
                for rule in await uow.rules.list_for(spaces=None, include_global=True)
                if id in rule.definition.references().tags
            ]
            if rules:
                names = sorted((rule.definition.name for rule in rules), key=sort_key)
                raise ConflictError(
                    because(ReasonCode.TAG_USED_BY_RULES, tag=tag.name, rules=names)
                )
            return False

        await self._delete(actor, _tags, id, used, ("tag", lambda refs: refs.tags))

    async def documents_with_value(self, actor: Actor, id: FieldId) -> ValuedDocuments:
        """How many documents have a value for the field, whoever may read them: only the
        numbers, for who may delete the field with its values or have a template replace them,
        in the trash too."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_FIELDS)
            await uow.fields.get(id)
            used = await uow.documents.count(DocumentFilter(field=id), None)
            trashed = await uow.documents.count_trash(None, field=id)
            return ValuedDocuments(used + trashed, trashed)

    async def delete_field(self, actor: Actor, id: FieldId) -> None:
        """Not while a document has a value or a template uses it (a title pattern's, a
        rule's, a webhook's body, a template field's), nor while a retention period counts from
        it. A field computed from a template goes with its values."""

        async def used(uow: UnitOfWork) -> bool:
            definition = await uow.fields.get(id)
            if not definition.is_computed and await uow.documents.exists(field=id):
                return True
            readers = field_readers(await uow.fields.list_all(), definition.key)
            if readers:
                names = sorted((item.name for item in readers), key=sort_key)
                raise ConflictError(
                    because(
                        ReasonCode.FIELD_USED_BY_TEMPLATE_FIELDS, key=definition.key, fields=names
                    )
                )
            patterns = await self._patterns_using(uow, definition.key)
            if patterns:
                types = sorted((item.name for item in patterns), key=sort_key)
                raise ConflictError(
                    because(ReasonCode.FIELD_USED_BY_PATTERNS, key=definition.key, types=types)
                )
            rules = await self._rules_using(uow, definition.key, definition.id)
            if rules:
                names = sorted((rule.definition.name for rule in rules), key=sort_key)
                raise ConflictError(
                    because(ReasonCode.FIELD_USED_BY_RULES, key=definition.key, rules=names)
                )
            holding = await _retaining(uow, definition.id)
            if holding:
                raise ConflictError(
                    because(ReasonCode.FIELD_USED_BY_RETENTION, key=definition.key, sources=holding)
                )
            webhooks = await self._webhooks_using(uow, definition.key)
            if webhooks:
                names = sorted((webhook.name for webhook in webhooks), key=sort_key)
                raise ConflictError(
                    because(ReasonCode.FIELD_USED_BY_WEBHOOKS, key=definition.key, webhooks=names)
                )
            return False

        async def drop_values(uow: UnitOfWork) -> None:
            if (await uow.fields.get(id)).is_computed:
                await _drop_values(uow, id, self._now())

        await self._delete(
            actor, _fields, id, used, ("field", lambda refs: refs.fields), before=drop_values
        )

    async def _rules_setting(self, uow: UnitOfWork, field: FieldId) -> list[Rule]:
        """The rules with a step that sets the field."""
        return [
            rule
            for rule in await uow.rules.list_for(spaces=None, include_global=True)
            if any(
                isinstance(action, SetField) and action.field_id == field
                for action in rule.definition.actions
            )
        ]

    async def _rename_in_template_fields(
        self, uow: UnitOfWork, renamed: FieldDefinition, old: str
    ) -> None:
        """The templates of template fields that name `field.<old>` take the new key; the
        renamed field's own (its running sum) too, saved with it."""
        for item in await uow.fields.list_all():
            current = renamed if item.id == renamed.id else item
            if current.template is None:
                continue
            template = rename_field(current.template, old, renamed.key)
            if template != current.template:
                current.assign(current.assignment, template)
                if current is not renamed:
                    await uow.fields.update(current)

    async def _rules_using(
        self, uow: UnitOfWork, key: str, id: FieldId | None = None
    ) -> list[Rule]:
        """The rules whose templates use the field `key`, but those of title patterns; with
        `id`, also those that count from the field (the trigger `date`, the day of a step
        `set_resubmission`)."""
        return [
            rule
            for rule in await uow.rules.list_for(spaces=None, include_global=True)
            if rule.managed_by is None
            and (
                uses_field(self._templates, rule.definition, key)
                or (id is not None and rule.definition.counts_from(id))
            )
        ]

    async def _patterns_using(self, uow: UnitOfWork, key: str) -> list[DocumentType]:
        return [
            item
            for item in await uow.document_types.list_all()
            if item.title_pattern is not None
            and field_used(self._templates.check(item.title_pattern), key)
        ]

    async def _rename_in_patterns(self, uow: UnitOfWork, old: str, new: str) -> None:
        """Title patterns that use `field.<old>` take the new key, and so do their rules, each
        version by the author of the one before (`_keep_title_rule`)."""
        for document_type in await self._patterns_using(uow, old):
            pattern = document_type.title_pattern or ""
            document_type.set_title_pattern(rename_field_key(pattern, old, new))
            await uow.document_types.update(document_type)
            await self._keep_title_rule(uow, None, document_type)

    async def _check_title_pattern(self, uow: UnitOfWork, document_type: DocumentType) -> None:
        """A pattern is a valid template whose fields apply to the type."""
        if document_type.title_pattern is None:
            return
        unknown = await self._unknown_in_pattern(uow, document_type)
        if unknown:
            raise ValidationError(
                because(
                    ReasonCode.TITLE_PATTERN_UNKNOWN,
                    value=unknown[0],
                    type=document_type.name,
                )
            )

    async def _unknown_in_pattern(self, uow: UnitOfWork, document_type: DocumentType) -> list[str]:
        """The values the type's title pattern names that a pattern of the type cannot use
        (`templates.unknown_values`)."""
        if document_type.title_pattern is None:
            return []
        keys = {
            item.key for item in await uow.fields.list_all() if item.applies_to(document_type.id)
        }
        return unknown_values(self._templates.check(document_type.title_pattern), keys)

    async def _keep_title_rule(
        self, uow: UnitOfWork, by: UserId | None, document_type: DocumentType
    ) -> None:
        """The type's rule as its pattern says: made, given a new version, or deleted. `by`:
        who changed the pattern; None for a change the pattern took from another (a field
        renamed), whose version keeps the author of the one before. A rule disabled because
        its pattern wrote what Lekto no longer knows (revision 0099) is on again once the
        pattern names nothing unknown."""
        rule = await _title_rule(uow, document_type.id)
        now = self._now()
        if document_type.title_pattern is None:
            if rule is not None:
                rule.delete(now)
                await uow.rules.update(rule)
            return
        definition = title_rule(document_type)
        if rule is None:
            await uow.rules.add(
                Rule.create(
                    scope=RuleScope.GLOBAL,
                    space_id=None,
                    definition=definition,
                    by=by,
                    now=now,
                    managed_by=document_type.id,
                )
            )
            return
        changed = definition_to_json(rule.definition) != definition_to_json(definition)
        if changed:
            rule.change(definition, rule.current.created_by if by is None else by, now)
        enable = not rule.enabled and not await self._unknown_in_pattern(uow, document_type)
        if enable:
            rule.enable(now)
        if changed or enable:
            await uow.rules.update(rule)

    async def _rename_in_rules(self, uow: UnitOfWork, old: str, new: str) -> None:
        """The templates of rules that use `field.<old>` take the new key: a new version by the
        author of the one before, whose rights the rule keeps acting with."""
        for rule in await self._rules_using(uow, old):
            by = rule.current.created_by
            rule.change(renamed_field(rule.definition, old, new), by, self._now())
            await uow.rules.update(rule)

    async def _webhooks_using(self, uow: UnitOfWork, key: str) -> list[Webhook]:
        """The webhooks whose body template uses the field `key`."""
        return [
            webhook
            for webhook in await uow.webhooks.list_all()
            if webhook.body is BodyFormat.TEMPLATE
            and webhook.body_template is not None
            and field_used(self._templates.check(webhook.body_template), key)
        ]

    async def _rename_in_webhooks(self, uow: UnitOfWork, old: str, new: str) -> None:
        """The body templates of webhooks that use `field.<old>` take the new key."""
        for webhook in await self._webhooks_using(uow, old):
            template = rename_field_key(webhook.body_template or "", old, new)
            webhook.set_body(webhook.body, template, now=self._now())
            await uow.webhooks.update(webhook)

    async def _list[K, E: MasterData](self, actor: Actor, repository: Repo[K, E]) -> list[E]:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            items = await repository(uow).list_all()
        return sorted(items, key=lambda item: sort_key(item.name))

    async def _get[K, E: MasterData](self, actor: Actor, repository: Repo[K, E], id: K) -> E:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            return await repository(uow).get(id)

    async def _delete[K, E: MasterData](
        self,
        actor: Actor,
        repository: Repo[K, E],
        id: K,
        used: Callable[[UnitOfWork], Awaitable[bool]],
        referenced: tuple[str, Callable[[References], frozenset[K]]],
        *,
        before: Callable[[UnitOfWork], Awaitable[None]] | None = None,
    ) -> None:
        """Only what no document uses; rules that refer to it are disabled. `before`: what
        goes with it, before it goes. Who maintains its kind (`master_data_right`)."""
        kind, select = referenced
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            item = await repository(uow).get(id)
            check_right(user, master_data_right(item))
            if await used(uow):
                raise ConflictError(because(ReasonCode.IN_USE, name=item.name))
            if before is not None:
                await before(uow)
            await repository(uow).remove(id)
            await disable_rules(
                uow,
                self._now(),
                because(ReasonCode.RULE_DISABLED_DELETED, kind=kind, name=item.name),
                refers_to(select, id),
            )
            await uow.commit()

    def _now(self) -> datetime:
        return self._clock.now()

    async def _create[K, E: MasterData](
        self,
        actor: Actor,
        repository: Repo[K, E],
        item: E,
        check: Callable[[UnitOfWork], Awaitable[None]] | None = None,
        *,
        after: Callable[[UnitOfWork], Awaitable[None]] | None = None,
        lock: str | None = None,
        name_free: NameCheck[E] | None = None,
        settles: Settles | None = None,
    ) -> E:
        """`after`: what follows from the new item, in the same unit of work. `lock`: a name
        the unit locks before it reads (`MASTER_DATA_LOCK` if none and it settles proposals).
        `name_free`: the check that no other item has the name (None: `_check_name_free`,
        unique per kind). `settles`: the proposals it settles (`_proposals.settle_proposals`).
        Who may create its kind (`master_data_right`)."""
        if lock is None and settles is not None:
            lock = MASTER_DATA_LOCK
        async with self._uow() as uow:
            if lock is not None:
                await uow.lock(lock)
            creator = await load_actor(uow, actor)
            check_right(creator, master_data_right(item, create=True))
            if check is not None:
                await check(uow)
            if name_free is None:
                await _check_name_free(repository(uow), item)
            else:
                await name_free(uow, item)
            await repository(uow).add(item)
            if after is not None:
                await after(uow)
            if settles is not None:
                await settle_proposals(
                    uow,
                    settles.kind,
                    item.id,
                    item.name,
                    actor.id,
                    self._now(),
                    chosen=settles.chosen,
                    spared=settles.spared,
                    creator=creator,
                )
            await uow.commit()
        return item

    async def _change[K, E: MasterData](
        self,
        actor: Actor,
        repository: Repo[K, E],
        id: K,
        change: Callable[[E], None],
        *,
        check: Callable[[UnitOfWork, E], Awaitable[None]] | None = None,
        after: Callable[[UnitOfWork, E], Awaitable[None]] | None = None,
        index_as: RefreshKind | None = None,
        indexed: Callable[[E], object] = lambda item: item.name,
        lock: str | None = None,
        name_free: NameCheck[E] | None = None,
    ) -> E:
        """`change`, then the name's check (`name_free` as for `_create`), then `check`: the
        part of the change that reads the unit of work. `after`: what follows from the change,
        in the same unit of work. `index_as`: the kind whose documents' search index is brought
        up to date when what the index holds of it (`indexed`: the name) changed. `lock`: a
        name the unit locks before it reads. Who maintains its kind (`master_data_right`)."""
        async with self._uow() as uow:
            if lock is not None:
                await uow.lock(lock)
            user = await load_actor(uow, actor)
            item = await repository(uow).get(id)
            check_right(user, master_data_right(item))
            before = indexed(item)
            change(item)
            if name_free is None:
                await _check_name_free(repository(uow), item)
            else:
                await name_free(uow, item)
            if check is not None:
                await check(uow, item)
            await repository(uow).update(item)
            if after is not None:
                await after(uow, item)
            if index_as is not None and indexed(item) != before:
                await self._refresh(uow, index_as, item.id)
            await uow.commit()
        return item

    async def _refresh(self, uow: UnitOfWork, kind: RefreshKind, id: UUID) -> None:
        """Queue the refresh of the search index of the documents of the contact, type or tag
        (`IndexingService`), with a search index."""
        if self._index_renames:
            await uow.jobs.enqueue(REFRESH_JOB, refresh_payload(kind, id), run_at=self._clock.now())


def _held_above(tree: TagTree, parent: TagId | None) -> TagId | None:
    """The tag whose period a tag under `parent` (None: at the top) takes from above."""
    holder = None if parent is None else held_by(tree, parent)
    return None if holder is None else holder.id


async def _retaining(uow: UnitOfWork, field: FieldId) -> list[str]:
    """The names of the types and tags whose retention period counts from `field`."""
    holders: list[DocumentType | Tag] = [
        *await uow.document_types.list_all(),
        *await uow.tags.list_all(),
    ]
    return sorted(
        (item.name for item in holders if item.retention and item.retention.field_id == field),
        key=sort_key,
    )


def _normalise_payload(tag: TagId, after: DocumentId | None) -> JsonObject:
    """The payload of a `NORMALISE_JOB`: its tag, and the document the step before ended at."""
    payload: JsonObject = {"tag_id": str(tag)}
    if after is not None:
        payload["after"] = str(after)
    return payload


def _payload_normalise(payload: JsonObject) -> tuple[TagId, DocumentId | None]:
    """What a `_normalise_payload` holds; KeyError or ValueError for a payload that is none."""
    after = optional_id(payload, "after")
    return (
        TagId(payload_id(payload, "tag_id")),
        None if after is None else DocumentId(after),
    )


async def normalise_tagged(
    uow: UnitOfWork, id: TagId, after: DocumentId | None, now: datetime, *, batch: int
) -> tuple[int, DocumentId | None]:
    """One step of `NORMALISE_JOB` after `id` got another parent, in `uow` (which holds
    `MASTER_DATA_LOCK`): what carries `id` or a tag below it together with a tag now above it
    keeps only the one below (`TagTree.normalise`), as if set anew. For a document tag the
    next `batch` documents (by id, after `after`) that carry one of them, each changed one an
    update of its own (`document.updated`
    refreshes its search entry); for a group the contacts or document types in it (their
    groups with ancestors, what the index holds, stay the same). Neither lane nor confirmation
    changes. Returns how many were changed, and the last document of a full batch: the next
    step starts after it (None: done; also for a tag that is gone)."""
    tree = await tag_tree(uow)
    if id not in tree:
        return 0, None
    scope = tree.tags[id].scope
    below = tree.with_descendants([id])
    changed = 0
    if scope is TagScope.DOCUMENT:
        page = await uow.documents.query(
            DocumentFilter(tags=(below,)),
            after=DocumentPosition.after(after),
            limit=batch,
        )
        definitions = None
        for document in page:
            tags = tree.normalise(document.tag_ids)
            if tags == document.tag_ids:
                continue
            if definitions is None:
                definitions = await field_definitions(uow)
            document.apply_changes(DocumentChanges(tag_ids=tags), definitions, now)
            await uow.documents.update(document)
            await uow.outbox.add(document.pull_events())
            changed += 1
        return changed, page[-1].id if len(page) == batch else None
    if not scope.is_group:
        return 0, None  # a topic
    members: Sequence[Contact | DocumentType] = (
        await uow.contacts.list_all()
        if scope is TagScope.CONTACT
        else await uow.document_types.list_all()
    )
    for member in members:
        groups = tree.normalise(member.group_ids)
        if not member.group_ids & below or groups == member.group_ids:
            continue
        member.set_groups(groups)
        if isinstance(member, Contact):
            await uow.contacts.update(member)
        else:
            await uow.document_types.update(member)
        changed += 1
    return changed, None


async def _check_name_free[K, E: MasterData](repository: NamedRepository[K, E], item: E) -> None:
    """Names are unique per kind. The repository holds that rule too (`core.ports.repository`);
    this look-up gives the message."""
    existing = await repository.find_by_name(item.name)
    if existing is not None and existing.id != item.id:
        raise ConflictError(because(ReasonCode.NAME_TAKEN, name=item.name))


async def _check_tag_name_free(uow: UnitOfWork, tag: Tag) -> None:
    """Names are unique per scope (as `_check_name_free`)."""
    existing = await uow.tags.find_by_name(tag.name, tag.scope)
    if existing is not None and existing.id != tag.id:
        raise ConflictError(because(ReasonCode.NAME_TAKEN, name=tag.name))


async def _groups(uow: UnitOfWork, ids: Collection[TagId], scope: TagScope) -> frozenset[TagId]:
    """`ids` as the groups of a contact or a type: tags of `scope` (NotFoundError for one
    that does not exist, ValidationError for one of another scope), normalised."""
    if not ids:
        return frozenset()
    tree = await tag_tree(uow)
    for id in ids:
        tree.require(id, scope)
    return tree.normalise(ids)


async def _topics(uow: UnitOfWork, ids: Collection[TagId]) -> frozenset[TagId]:
    """`ids` as the topics a contact enables: tags of scope `topic` (NotFoundError for one that
    does not exist, ValidationError for one of another scope). A topic and one below it are
    both enabled."""
    if not ids:
        return frozenset()
    tree = await tag_tree(uow)
    for id in ids:
        tree.require(id, TagScope.TOPIC)
    return frozenset(ids)


async def _check_key_free(uow: UnitOfWork, definition: FieldDefinition) -> None:
    """No two fields share a key."""
    for other in await uow.fields.list_all():
        if other.id != definition.id and other.key == definition.key:
            raise ConflictError(
                because(
                    ReasonCode.FIELD_KEY_TAKEN,
                    field=definition.name,
                    key=definition.key,
                    other=other.name,
                )
            )


async def _title_rule(uow: UnitOfWork, document_type: DocumentTypeId) -> Rule | None:
    """The live rule of the type's title pattern, if it has one."""
    for rule in await uow.rules.list_for(spaces=[], include_global=True):
        if rule.managed_by == document_type:
            return rule
    return None


def _keep_hidden(
    contact: Contact,
    user: User,
    spaces: frozenset[SpaceId],
    entered: Collection[Identifier],
    rejected: Collection[Identifier] | None,
) -> tuple[list[Identifier], list[Identifier] | None]:
    """`entered` and `rejected` as `user`, no admin, gives them for `contact` (`spaces`: theirs),
    with the identifiers of the contact they do not see (`seen_by`) and do not give anew: one
    entered by hand for another person stays entered, a rejected one stays rejected."""
    given = {item.key for item in entered} | {item.key for item in rejected or ()}
    hidden = [
        item
        for item in contact.identifiers
        if item.key not in given and not seen_by(item, user.id, spaces)
    ]
    kept = [*entered, *(item for item in hidden if item.source is MANUAL)]
    if rejected is None:
        return kept, None
    return kept, [*rejected, *(item for item in hidden if item.source is IdentifierSource.REJECTED)]


async def _maintains(uow: UnitOfWork, actor: Actor, item: MasterData) -> None:
    """Who creates `item` with what maintaining its kind covers (a contact's identifiers and
    topics, a type's title pattern and retention, a tag's retention, a template field) holds
    the right to maintain it (`master_data_right`, `check_right`)."""
    check_right(await load_actor(uow, actor), master_data_right(item))


async def _check_contact(
    uow: UnitOfWork, contact: Contact, actor: Actor, *, names: bool = True
) -> None:
    """`names`: whether its name or aliases changed, which the other contacts' are checked
    against then. A conflict names to `actor` only what they see (`claim_identifiers`)."""
    if names:
        await _check_contact_names(uow, contact)
    await _check_contact_identifiers(uow, contact, await load_actor(uow, actor))


async def _check_contact_identifiers(uow: UnitOfWork, contact: Contact, viewer: User) -> None:
    """No identifier of the contact is one another contact entered by hand, or a person's (a
    user's profile). Another contact's learned or rejected one gives way, in `uow`
    (`claim_identifiers`), and a conflict names the other contact, or the person's value, only
    where `viewer` sees it. A user an identifier names exists and is not deleted; one it names
    anew is active, one it named before stays while the user is deactivated (NotFoundError
    otherwise, as the user list)."""
    stored = await uow.contacts.find(contact.id)
    named = (
        set()
        if stored is None
        else {(item.key, item.user_id) for item in stored.identifiers if item.user_id is not None}
    )
    for item in contact.identifiers:
        if item.user_id is None:
            continue
        user = await uow.users.find(item.user_id)
        if user is None or user.deleted or not (user.active or (item.key, user.id) in named):
            raise NotFoundError("user", item.user_id)
    await claim_identifiers(uow, [contact], viewer)


async def replace_learned_identifiers(
    uow: UnitOfWork,
    learned: Mapping[ContactId, Collection[Identifier]],
    *,
    now: datetime,
) -> int:
    """Make `learned` the learned identifiers of all contacts (training found them), in `uow`
    without committing; a contact not in `learned` has none afterwards. Values entered or
    rejected anywhere stay where they are. A learned one points to its topic if its contact
    enables it (`Contact.set_learned`). Returns how many are learned. A learned domain fetches
    no logo: only one entered does (`Contact.domains`). A contact that has an identifier it
    did not have before makes the documents waiting for a person whose contact is open and
    that show it be judged again (`_rejudge`)."""
    contacts = await uow.contacts.list_all()
    before = {contact.id: list(contact.identifiers) for contact in contacts}
    taken = {
        item.key
        for contact in contacts
        for item in contact.identifiers
        if item.source is not IdentifierSource.LEARNED
    }
    fresh = {
        contact.id: [item for item in learned.get(contact.id, ()) if item.key not in taken]
        for contact in contacts
    }
    # First every contact gives up what it no longer holds, then takes what is new.
    for contact in contacts:
        keep = {item.key for item in fresh[contact.id]}
        held = [item for item in contact.identifiers if item.source is IdentifierSource.LEARNED]
        if any(item.key not in keep for item in held):
            contact.set_learned([item for item in held if item.key in keep])
            await uow.contacts.update(contact)
    count = 0
    for contact in contacts:
        held = list(contact.identifiers)
        contact.set_learned(fresh[contact.id])
        count += sum(item.source is IdentifierSource.LEARNED for item in contact.identifiers)
        if contact.identifiers != held:
            await uow.contacts.update(contact)
        await queue_rejudge(
            uow,
            CONTACT,
            contact.id,
            (),
            now,
            identifiers=new_identifiers(before[contact.id], contact.identifiers),
        )
    return count


async def _check_contact_names(uow: UnitOfWork, contact: Contact) -> None:
    """No name or alias of the contact is a name or an alias of another contact. An alias
    must not even match another contact's name or alias the way classification compares
    names (legal forms and punctuation aside). Compared in a worker thread, each name's key
    once."""
    others = [other for other in await uow.contacts.list_all() if other.id != contact.id]
    conflict = await asyncio.to_thread(_name_conflict, contact, others)
    if conflict is not None:
        raise ConflictError(conflict)


def _name_conflict(contact: Contact, others: Sequence[Contact]) -> Reason | None:
    mine = [(name, match_key(name), name in contact.aliases) for name in contact.names()]
    for other in others:
        for name in contact.names():
            if other.is_named(name):
                return because(ReasonCode.NAME_OF_CONTACT, name=name, contact=other.name)
        theirs = [(name, match_key(name), name in other.aliases) for name in other.names()]
        for name, key, alias in mine:
            for their_name, their_key, their_alias in theirs:
                if (alias or their_alias) and key and key == their_key:
                    return because(
                        ReasonCode.NAME_TOO_CLOSE, name=name, other=their_name, contact=other.name
                    )
    return None


async def learn_alias(
    uow: UnitOfWork, contact_id: ContactId, alias: str, *, threshold: float
) -> str | None:
    """Make `alias` an alias of the contact, in `uow` without committing: a person chose the
    contact for a document in which the language model read `alias`. The alias as the contact
    keeps it (on one line), or None if nothing is learned:

    - it is a name or an alias of the contact already, or the contact has all aliases it may;
    - it copies a contact's line of the prompt (`listed_name`): that is the contact's name;
    - it is not related to the contact's names (`names.related` with `threshold`, the one
      from which a name suggests a contact);
    - it matches another contact's name (see `names.match_key`).

    An alias of another contact that it matches moves.
    """
    contacts = await uow.contacts.list_all()
    # Every contact's names compared, in a worker thread.
    learned = await asyncio.to_thread(_learned, contacts, contact_id, alias, threshold)
    if learned is None:
        return None
    target, word, giving = learned
    for other, kept in giving:
        other.set_aliases(kept)
        await uow.contacts.update(other)
    target.set_aliases([*target.aliases, word])
    await uow.contacts.update(target)
    return word


def _learned(
    contacts: Sequence[Contact], contact_id: ContactId, alias: str, threshold: float
) -> tuple[Contact, str, list[tuple[Contact, list[str]]]] | None:
    """The contact that learns the alias, as written once, and the others that give it up with
    the aliases they keep; None if nothing is learned (`learn_alias`)."""
    alias = listed_name(one_line(alias), (Listed(item.name) for item in contacts))
    key = match_key(alias)
    target = next((item for item in contacts if item.id == contact_id), None)
    if not key or target is None or target.is_named(alias):
        return None
    if len(target.aliases) >= MAX_ALIASES or not _related(key, target, threshold):
        return None
    others = [item for item in contacts if item.id != contact_id]
    if any(match_key(other.name) == key for other in others):
        return None
    giving = []
    for other in others:
        kept = [item for item in other.aliases if match_key(item) != key]
        if len(kept) < len(other.aliases):
            giving.append((other, kept))
    return target, alias, giving


def _related(key: str, contact: Contact, threshold: float) -> bool:
    return any(related(key, match_key(own), threshold=threshold) for own in contact.names())


async def _drop_values(uow: UnitOfWork, field: FieldId, now: datetime) -> None:
    """Take the values of `field` off every document, those in the trash too
    (`document.updated`)."""
    definitions = await field_definitions(uow)
    values = await uow.documents.field_values(field)
    for document in (await uow.documents.find_many(list(values), with_trash=True)).values():
        document.apply_changes(DocumentChanges(fields={field: None}), definitions, now)
        await uow.documents.update(document)
        await uow.outbox.add(document.pull_events())
