"""Loading entities, together with the caller's rights where they matter.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-permissions.md`.
"""

import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from lekto.core.domain.classification import (
    CHECKS,
    FOREIGN_IDENTIFIERS,
    IDENTIFIER_CONTACT,
    IDENTIFIER_KIND,
    IDENTIFIER_VALUE,
    IDENTIFIERS,
    IN_CODE,
    KNOWN,
    NEIGHBOUR_DOCUMENT,
    NEIGHBOURS,
    PERSON_EVIDENCE,
    PERSON_PUBLIC,
    PERSON_STRENGTH,
    PERSON_USER,
    PERSONS,
    RELATED,
    RELATED_DOCUMENT,
    RELATED_DROPPED,
    SOURCE_DOCUMENTS,
    SOURCE_SIGNAL,
    UNKNOWN_IDENTIFIERS,
    UNSEEN_BY,
)
from lekto.core.domain.document_facts import (
    FactCriterion,
    person_only,
)
from lekto.core.domain.documents import Document, DocumentChanges, Sha256, Unset
from lekto.core.domain.errors import (
    AuthenticationError,
    DuplicateDocumentError,
    InvalidTransitionError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.facts import NAME, Strength
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.identifiers import IdentifierKind, matches
from lekto.core.domain.identifiers.visibility import seen_by
from lekto.core.domain.ids import ContactId, DocumentId, FieldId, SpaceId, UserId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.master_data import Contact, DocumentType, MasterData, Tag, TagScope
from lekto.core.domain.permissions import (
    can_edit_document,
    can_read_document,
    document_access,
    edits_in_reach,
    in_reach,
    space_role,
)
from lekto.core.domain.pipeline import Node, NodeRun
from lekto.core.domain.reasons import Action, Reason, ReasonCode, because
from lekto.core.domain.rights import CONTACTS, DOCUMENT_TYPES, FIELDS, Actor, TokenRight, holds
from lekto.core.domain.rules import Condition, ConditionField, RuleDefinition
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import User
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._tags import tag_tree

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DocumentRef:
    """A document as a list names it."""

    id: DocumentId
    title: str


class ReadableDocuments:
    """The documents `user` may read, as a list names them (the jobs, the deliveries of a
    webhook): each document and its space read once. One in the trash is gone, unless
    `with_trash`; `spaces`: those the request read already (`cached_space`)."""

    def __init__(
        self,
        uow: UnitOfWork,
        user: User,
        *,
        with_trash: bool = False,
        spaces: dict[SpaceId, Space] | None = None,
    ) -> None:
        self._user = user
        self._uow = uow
        self._find = uow.documents.find_with_trash if with_trash else uow.documents.find
        self._documents: dict[DocumentId, Document | None] = {}
        self._spaces = {} if spaces is None else spaces

    async def _document(self, id: DocumentId) -> Document | None:
        if id not in self._documents:
            self._documents[id] = await self._find(id)
        return self._documents[id]

    async def exists(self, id: DocumentId) -> bool:
        """Whether there is such a document, whoever may read it."""
        return await self._document(id) is not None

    async def ref(self, id: DocumentId) -> DocumentRef | None:
        """The document, if `user` may read it; None for one they may not, or one that is
        gone."""
        document = await self._document(id)
        if document is None:
            return None
        space = await cached_space(self._uow, self._spaces, document.space_id)
        if not can_read_document(self._user, document, space):
            return None
        return DocumentRef(document.id, document.title)

    async def titles(self, ids: Iterable[DocumentId]) -> dict[DocumentId, str]:
        """The titles of those of `ids` that `user` may read."""
        return {ref.id: ref.title for id in ids if (ref := await self.ref(id)) is not None}


async def load_actor(uow: UnitOfWork, actor: Actor) -> User:
    """The caller, with the rights they act with (`User.rights`); AuthenticationError if the
    account is unknown, deactivated or deleted."""
    user = await uow.users.find(actor.id)
    if user is None or not user.active:
        raise AuthenticationError(because(ReasonCode.AUTHENTICATION_REQUIRED))
    return user if actor.rights is None else replace(user, rights=actor.rights)


async def field_definitions(uow: UnitOfWork) -> dict[FieldId, FieldDefinition]:
    """Every field definition, by id."""
    return {item.id: item for item in await uow.fields.list_all()}


def admin_only(user: User, action: Action, right: TokenRight = TokenRight.ADMIN_MANAGE) -> None:
    """PermissionDeniedError unless `user` may `right`, an admin right: "only admins <action>"
    for one who is no active admin, "this API token lacks the right" for an admin acting through
    a token without it."""
    if not user.is_active_admin:
        raise PermissionDeniedError(because(ReasonCode.ADMINS_ONLY, action=action.value))
    if not user.may(right):
        raise PermissionDeniedError(because(ReasonCode.TOKEN_LACKS_RIGHT, right=right.value))


async def require_admin(
    uow: UnitOfWork, actor: Actor, action: Action, right: TokenRight = TokenRight.ADMIN_MANAGE
) -> User:
    """The caller, if they may `right` (`admin_only`)."""
    user = await load_actor(uow, actor)
    admin_only(user, action, right)
    return user


def master_data_right(item: MasterData, *, create: bool = False) -> TokenRight:
    """The right of a role to maintain the kind of master data `item` is of, with `create` to
    create it (`rights.Upkeep`)."""
    match item:
        case Contact():
            kind = CONTACTS
        case DocumentType():
            kind = DOCUMENT_TYPES
        case Tag():
            kind = item.scope.upkeep
        case FieldDefinition():
            kind = FIELDS
        case _:
            raise TypeError(f"no master data: {item!r}")
    return kind.create if create else kind.maintain


def check_right(user: User, right: TokenRight) -> None:
    """PermissionDeniedError unless `user` may `right`, a right of a role: "this needs the
    right" for one who does not hold it (no role gives it, and no admin), "this API token lacks
    the right" for one acting through a token without it."""
    if not user.active or not holds(user.held, right):
        raise PermissionDeniedError(because(ReasonCode.RIGHT_MISSING, right=right.value))
    if not user.may(right):
        raise PermissionDeniedError(because(ReasonCode.TOKEN_LACKS_RIGHT, right=right.value))


async def require_right(uow: UnitOfWork, actor: Actor, right: TokenRight) -> User:
    """The caller, if they may `right`, a right of a role (`check_right`)."""
    user = await load_actor(uow, actor)
    check_right(user, right)
    return user


async def load_lister(
    uow: UnitOfWork,
    actor: Actor,
    all_users: bool,
    action: Action,
    right: TokenRight = TokenRight.ADMIN_DOCUMENTS_ALL,
) -> User:
    """The caller of a list; with `all_users` (every user's instead of their own or their
    reach), only who may `right` (`admin_only`): `admin:count_all` for numbers,
    `admin:documents_all` for what shows documents."""
    user = await load_actor(uow, actor)
    if all_users:
        admin_only(user, action, right)
    return user


async def may_reach(
    uow: UnitOfWork, user: User, document: Document, *, editing: bool = False
) -> bool:
    """Whether `user` has `document` within reach where it lies now (`permissions.in_reach`),
    with `editing` as its editor (`permissions.edits_in_reach`); False if its space is gone.
    What a webhook's owner must have to hear of it."""
    space = await uow.spaces.find(document.space_id)
    if space is None:
        return False
    return (edits_in_reach if editing else in_reach)(user, document, space)


async def readable_document(
    uow: UnitOfWork, user: User, id: DocumentId, *, with_trash: bool = False
) -> tuple[Document, Space]:
    """The document and its space if `user` may read it, NotFoundError otherwise. One in the
    trash is read where `with_trash` (its read-only view); elsewhere it is
    InvalidTransitionError (`in_trash`) for who may read it: it is read there, not changed."""
    document = await (uow.documents.find_with_trash if with_trash else uow.documents.find)(id)
    if document is None:
        trashed = None if with_trash else await uow.documents.find_in_trash(id)
        if trashed is not None and can_read_document(
            user, trashed, await uow.spaces.get(trashed.space_id)
        ):
            raise InvalidTransitionError(because(ReasonCode.IN_TRASH, id=str(id)))
        raise NotFoundError("document", id)
    space = await uow.spaces.get(document.space_id)
    if not can_read_document(user, document, space):
        raise NotFoundError("document", id)
    return document, space


async def controllable_document(
    uow: UnitOfWork, user: User, id: DocumentId, action: Action, *, with_trash: bool = False
) -> tuple[Document, Space]:
    """The document and its space, if `user` edits it (`can_edit_document`: an editor of its
    space or an admin); NotFoundError if they cannot read it, PermissionDeniedError ("only
    editors and admins <action>") if they only read it: one code for every change of a
    document, the action says which. `with_trash`: also one in the trash, for what editors
    read there (its log), as `readable_document`."""
    document, space = await readable_document(uow, user, id, with_trash=with_trash)
    if not can_edit_document(user, document, space):
        raise PermissionDeniedError(because(ReasonCode.EDITORS_ONLY, action=action.value))
    return document, space


async def access_to(uow: UnitOfWork, user: User, document: Document) -> SpaceRole:
    """The access of `user`, who may read `document`, to it in the space it lies in now."""
    access = document_access(user, document, await uow.spaces.get(document.space_id))
    assert access is not None  # readable
    return access


async def listed_access(
    uow: UnitOfWork, user: User, document: Document, spaces: dict[SpaceId, Space]
) -> SpaceRole | None:
    """The access of `user` to a document the repository listed for them, checked against the
    permission rules once more (`spaces`: as `cached_space` takes them). None if they may not read
    it: that is logged, and the list leaves it out."""
    access = document_access(user, document, await cached_space(uow, spaces, document.space_id))
    if access is None:
        log.error(
            "the repository listed a document the user may not read",
            extra={"document_id": str(document.id), "user_id": str(user.id)},
        )
    return access


async def ended_at(uow: UnitOfWork, user: User, document: Document, *, everyone: bool) -> bool:
    """Whether a page of a list may have ended at `document`: `user` may read it (`everyone`: any
    document); one they may not read counts as gone."""
    if everyone:
        return True
    space = await uow.spaces.find(document.space_id)
    return space is not None and document_access(user, document, space) is not None


async def user_labels(uow: UnitOfWork) -> dict[UserId, str]:
    """How a person reads every user (`User.label`), by id."""
    return {user.id: user.label for user in await uow.users.list_all()}


async def visible_space(uow: UnitOfWork, user: User, id: SpaceId) -> Space:
    """The space, if `user` is a member or an admin; NotFoundError otherwise."""
    space = await uow.spaces.find(id)
    if space is None or space_role(user, space) is None:
        raise NotFoundError("space", id)
    return space


async def cached_space(uow: UnitOfWork, spaces: dict[SpaceId, Space], id: SpaceId) -> Space:
    """The space `id`, read once for all the documents of one request in it: `spaces`, the
    request's own, keeps each space read (and those its caller had at hand)."""
    if id not in spaces:
        spaces[id] = await uow.spaces.get(id)
    return spaces[id]


async def duplicate_of(
    uow: UnitOfWork, user: User, sha256: Sha256
) -> DuplicateDocumentError | None:
    """The error for a file that lies in Lekto already (every file exists once per
    installation): it names the document if `user` may read it; one in a space they cannot
    see stays unnamed. None for a new file."""
    existing = await uow.documents.find_by_sha256(sha256)
    number = None
    if existing is None:
        # An earlier version of a document has this file.
        version = await uow.document_versions.find_by_sha256(sha256)
        if version is None:
            return None
        existing, number = await uow.documents.get(version.document_id), version.number
    space = await uow.spaces.get(existing.space_id)
    if not can_read_document(user, existing, space):
        return DuplicateDocumentError(None)
    return DuplicateDocumentError(existing.id, version=number)


async def trash_twin(uow: UnitOfWork, user: User, sha256: Sha256) -> Reason | None:
    """Why a new file is held (`trash.holds`) if it lies in the trash, as a document's original
    or one of its versions: it names that document if `user` may read it. None otherwise."""
    twin = await uow.documents.find_in_trash_by_sha256(sha256)
    if twin is None:
        version = await uow.document_versions.find_in_trash_by_sha256(sha256)
        if version is None:
            return None
        twin = await uow.documents.find_in_trash(version.document_id)
        if twin is None:
            return None
    space = await uow.spaces.get(twin.space_id)
    if not can_read_document(user, twin, space):
        return because(ReasonCode.FILE_IN_TRASH_UNSEEN)
    return because(ReasonCode.FILE_IN_TRASH, id=str(twin.id))


def first_version(document: Document, now: datetime) -> DocumentVersion:
    """Version 1 of a document's original: the file as it came in, by its uploader."""
    return DocumentVersion(
        document_id=document.id,
        number=1,
        sha256=document.sha256,
        original_filename=document.original_filename,
        media_type=document.media_type,
        kind=VersionKind.RECEIVED,
        created_at=now,
        created_by=document.uploaded_by,
    )


def contact_topics_lock(contact: ContactId) -> str:
    """The lock (`UnitOfWork.lock`) a unit takes before it reads the topics a contact enables
    to give a document of the contact a topic, or to take topics away from the contact: one
    waits for the other and sees what it did."""
    return f"contact-topics:{contact}"


async def checked_changes(
    uow: UnitOfWork,
    changes: DocumentChanges,
    document: Document | None = None,
    actor: User | None = None,
) -> DocumentChanges:
    """The change as it is applied to `document` (None: a new one): its tags normalised (a
    child and its parent set together leave the child, `TagTree.normalise`), and its topic one
    the contact after the change enables.

    A contact given that does not enable the document's topic clears the topic. A topic given
    that the contact does not enable is enabled at the contact, in `uow`, if `actor` may
    maintain contacts (`manage:contacts`); otherwise, and for a topic without a contact, it is a
    ValidationError. A
    topic the document keeps or gets is checked under `contact_topics_lock`: the unit must
    not have written yet.
    NotFoundError if a contact, type, tag or topic it refers to does not exist,
    ValidationError for a tag that does not describe documents (a group, a topic) or a topic
    that is none, and for a value of a template field other than the document's (nothing but
    its template sets it, `FIELD_IS_TEMPLATE`)."""
    if changes.fields:
        await _no_template_fields(uow, changes, document)
    if not isinstance(changes.contact_id, Unset) and changes.contact_id is not None:
        await uow.contacts.get(changes.contact_id)
    if not isinstance(changes.document_type_id, Unset) and changes.document_type_id is not None:
        await uow.document_types.get(changes.document_type_id)
    topic_given = not isinstance(changes.topic_id, Unset)
    if isinstance(changes.tag_ids, Unset) and not topic_given:
        return await _fitted_topic(uow, changes, document, actor)
    tree = await tag_tree(uow)
    if not isinstance(changes.tag_ids, Unset):
        for id in changes.tag_ids:
            tree.require(id, TagScope.DOCUMENT)
        changes = replace(changes, tag_ids=tree.normalise(changes.tag_ids))
    if not isinstance(changes.topic_id, Unset) and changes.topic_id is not None:
        tree.require(changes.topic_id, TagScope.TOPIC)
    return await _fitted_topic(uow, changes, document, actor)


async def _no_template_fields(
    uow: UnitOfWork, changes: DocumentChanges, document: Document | None
) -> None:
    """ValidationError if `changes` give a template field another value than `document` has: a
    client that sends a document's values back unchanged passes."""
    for id, value in changes.fields.items():
        definition = await uow.fields.find(id)
        if definition is None or not definition.is_computed:
            continue
        if document is None or document.fields.get(id) != value:
            raise ValidationError(because(ReasonCode.FIELD_IS_TEMPLATE, name=definition.name))


async def _fitted_topic(
    uow: UnitOfWork, changes: DocumentChanges, document: Document | None, actor: User | None
) -> DocumentChanges:
    """`changes` with the topic the contact after it enables (see `checked_changes`); only a
    change of the contact or the topic looks at it."""
    contact_given = not isinstance(changes.contact_id, Unset)
    topic_given = not isinstance(changes.topic_id, Unset)
    if not (contact_given or topic_given):
        return changes
    current = document.contact_id if document is not None else None
    contact_id = changes.contact_id if not isinstance(changes.contact_id, Unset) else current
    topic_id = changes.topic_id if not isinstance(changes.topic_id, Unset) else None
    if not topic_given and document is not None:
        topic_id = document.topic_id
    if topic_id is None:
        return changes
    if contact_id is None:
        if topic_given:
            raise ValidationError("a topic is one of the contact's: give the document a contact")
        return replace(changes, topic_id=None)
    await uow.lock(contact_topics_lock(contact_id))
    contact = await uow.contacts.get(contact_id)
    if topic_id in contact.topic_ids:
        return changes
    if not topic_given:
        return replace(changes, topic_id=None)  # the new contact does not enable it
    if actor is not None and actor.may(TokenRight.MANAGE_CONTACTS):
        contact.enable_topic(topic_id)
        await uow.contacts.update(contact)
        return changes
    topic = await uow.tags.get(topic_id)
    raise ValidationError(
        f"'{contact.name}' does not enable the topic '{topic.name}' (who maintains contacts "
        "enables it at the contact, or by choosing it)"
    )


async def readable_log(uow: UnitOfWork, user: User, log: Sequence[NodeRun]) -> list[NodeRun]:
    """`log` as `user` may see it. The similar documents a signal found are searched from the
    uploader's reach, which an editor of the document's space need not share: they see a
    similar document (with what it carries, and as the source of a candidate) only if they may
    read it, and what the uploader's confirmed documents carry (`known`) not at all. Of the
    persons the facts and the judge found (`persons`, and the space check's `unseen_by`) they
    see themselves, and another user only as far as the text names them by their display name
    (`_persons_seen`): what is private about a person found them for admins and that person
    alone. The relations `relate` made name only documents they may read. Admins see
    everything (as caller: the documents with `admin:documents_all`, the persons with
    `admin:manage`); the stored log keeps everything."""
    persons_whole = user.may(TokenRight.ADMIN_MANAGE)
    if persons_whole and user.may(TokenRight.ADMIN_DOCUMENTS_ALL):
        return list(log)
    readable: dict[str, bool] = {}

    async def may_read(id: JsonValue) -> bool:
        if not isinstance(id, str):
            return False
        if id not in readable:
            try:
                document = await uow.documents.find(DocumentId(UUID(id)))
            except ValueError:
                document = None
            readable[id] = document is not None and can_read_document(
                user, document, await uow.spaces.get(document.space_id)
            )
        return readable[id]

    result = []
    for run in log:
        neighbours = run.node is Node.SIGNAL_NEIGHBOURS
        output = await _readable(run.result.output, may_read, neighbours=neighbours)
        assert isinstance(output, dict)
        if run.node in (Node.SIGNAL_FACTS, Node.JUDGE) and PERSONS in output and not persons_whole:
            output = _persons_seen(output, str(user.id))
        if run.node is Node.SIGNAL_FACTS:
            output = await _identifiers_seen(uow, user, output)
        if run.node is Node.RELATE:
            # A relation to a document the reader may not read is none of theirs, made
            # or removed.
            for key in (RELATED, RELATED_DROPPED):
                relations = output.get(key)
                if isinstance(relations, list):
                    output = {
                        **output,
                        key: [
                            item
                            for item in relations
                            if isinstance(item, dict) and await may_read(item.get(RELATED_DOCUMENT))
                        ],
                    }
        result.append(replace(run, result=replace(run.result, output=output)))
    return result


async def _identifiers_seen(
    uow: UnitOfWork, user: User, output: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """`output` of the facts signal with the identifiers at a contact that `user` sees there
    (`seen_by`: entered by hand, naming them, learned in a space of theirs); any other as an
    unknown one, as the facts show it to them."""
    spaces = frozenset(space.id for space in await uow.spaces.list_accessible(user.id))
    contacts: dict[str, Contact | None] = {}

    async def seen(item: Mapping[str, JsonValue]) -> bool:
        id, kind, value = (
            item.get(key) for key in (IDENTIFIER_CONTACT, IDENTIFIER_KIND, IDENTIFIER_VALUE)
        )
        if not isinstance(id, str) or not isinstance(kind, str) or not isinstance(value, str):
            return False
        if id not in contacts:
            try:
                contacts[id] = await uow.contacts.find(ContactId(UUID(id)))
            except ValueError:
                contacts[id] = None
        contact = contacts[id]
        try:
            key = (IdentifierKind(kind), value)
        except ValueError:
            return False
        return contact is not None and any(
            identifier.counts and matches(identifier, key) and seen_by(identifier, user.id, spaces)
            for identifier in contact.identifiers
        )

    result = dict(output)
    unknown: list[JsonValue] = list(_items(output.get(UNKNOWN_IDENTIFIERS)))
    for name in (IDENTIFIERS, FOREIGN_IDENTIFIERS):
        if name not in output:
            continue
        kept: list[JsonValue] = []
        for item in _items(output[name]):
            if await seen(item):
                kept.append(item)
            else:
                told = (IDENTIFIER_KIND, IDENTIFIER_VALUE, IN_CODE)
                unknown.append({key: item[key] for key in told if key in item})
        result[name] = kept
    if unknown or UNKNOWN_IDENTIFIERS in output:
        result[UNKNOWN_IDENTIFIERS] = unknown
    return result


def _items(value: JsonValue) -> list[dict[str, JsonValue]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _persons_seen(output: dict[str, JsonValue], viewer: str) -> dict[str, JsonValue]:
    """`output` of the facts or the judge with the persons `viewer` may see: themselves as
    found, another user only by the evidence anyone may know (the facts: their display name in
    the text, a weak one; the judge: `public`, the strength of that evidence) and otherwise
    not at all; the space check's `unseen_by` names another user only for medium public
    evidence (it lists those named with medium or hard evidence)."""
    public: dict[str, str] = {}
    persons: list[JsonValue] = []
    weak = Strength.WEAK.value
    found = output[PERSONS]
    for value in found if isinstance(found, list) else []:
        if not isinstance(value, dict) or not isinstance(value.get(PERSON_USER), str):
            continue
        user = value[PERSON_USER]
        assert isinstance(user, str)
        evidence = value.get(PERSON_EVIDENCE)
        if user == viewer:
            persons.append(value)
        elif isinstance(evidence, list):  # the facts
            if NAME in evidence:
                public[user] = weak
                persons.append({PERSON_USER: user, PERSON_STRENGTH: weak, PERSON_EVIDENCE: [NAME]})
        elif isinstance(value.get(PERSON_PUBLIC), str):  # the judge
            public[user] = str(value[PERSON_PUBLIC])
            persons.append({PERSON_USER: user, PERSON_STRENGTH: public[user]})
    seen = {**output, PERSONS: persons}
    checks = output.get(CHECKS)
    if isinstance(checks, list):
        seen[CHECKS] = [_unseen_seen(check, viewer, public) for check in checks]
    return seen


def _unseen_seen(check: JsonValue, viewer: str, public: Mapping[str, str]) -> JsonValue:
    if not isinstance(check, dict) or not isinstance(check.get(UNSEEN_BY), list):
        return check
    unseen = check[UNSEEN_BY]
    assert isinstance(unseen, list)
    medium = Strength.MEDIUM.value
    kept = [user for user in unseen if user == viewer or public.get(str(user)) == medium]
    if kept:
        return {**check, UNSEEN_BY: kept}
    return {key: item for key, item in check.items() if key != UNSEEN_BY}


async def _readable(
    value: JsonValue, may_read: Callable[[JsonValue], Awaitable[bool]], *, neighbours: bool
) -> JsonValue:
    if isinstance(value, list):
        return [await _readable(item, may_read, neighbours=False) for item in value]
    if not isinstance(value, dict):
        return value
    result: dict[str, JsonValue] = {}
    for key, item in value.items():
        if neighbours and key == KNOWN:
            continue
        if neighbours and key == NEIGHBOURS and isinstance(item, list):
            result[key] = [
                found
                for found in item
                if isinstance(found, dict) and await may_read(found.get(NEIGHBOUR_DOCUMENT))
            ]
        elif key == SOURCE_DOCUMENTS and SOURCE_SIGNAL in value and isinstance(item, list):
            result[key] = [document for document in item if await may_read(document)]
        else:
            result[key] = await _readable(item, may_read, neighbours=False)
    return result


def check_fact_filter(user: User, filter: DocumentFilter) -> None:
    """Only admins find documents by a person's facts: of a kind a person's alone (a tax ID
    found on a document is that person's), as a fact or a condition; PermissionDeniedError
    otherwise."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return
    conditions = () if filter.conditions is None else filter.conditions.conditions()
    if any(of_a_person(item) for item in filter.facts) or any(
        isinstance(item, Condition) and item.fact_kind is not None and person_only(item.fact_kind)
        for item in conditions
    ):
        raise PermissionDeniedError(because(ReasonCode.FACT_FILTER_OF_PERSON))


def check_rule_facts(user: User, definition: RuleDefinition) -> None:
    """Only admins write and apply rules on a person's facts, as only they find documents by
    them (`check_fact_filter`): a condition on a kind a person's alone; PermissionDeniedError
    otherwise."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return
    for condition in definition.all_conditions():
        if (
            condition.field is ConditionField.FACT
            and condition.fact_kind is not None
            and person_only(condition.fact_kind)
        ):
            raise PermissionDeniedError(because(ReasonCode.RULE_FACT_OF_PERSON))


def of_a_person(criterion: FactCriterion) -> bool:
    """Whether a filter by facts looks for a person's: by a kind a person's alone."""
    return person_only(criterion.kind)


async def edited_spaces(uow: UnitOfWork, user: UserId) -> set[SpaceId]:
    """The spaces `user` is an editor of, without the rights of an admin."""
    return {
        space.id
        for space in await uow.spaces.list_accessible(user)
        if space.role_of(user) is SpaceRole.EDIT
    }
