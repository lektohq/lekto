"""Reading and changing documents (`DocumentService`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-documents.md`.
"""

import asyncio
import copy
import hashlib
import json
import logging
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain import media_types
from lekto.core.domain.aggregates import Aggregate, FieldSum, GroupBy, aggregate
from lekto.core.domain.classification import CONFIRMING, SPACE
from lekto.core.domain.codes import Code, GiroCode, code_identifiers, giro_code
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.document_facts import (
    NUMBER_KINDS,
    DocumentFact,
    FactCriterion,
    FactOrigin,
    FactState,
    Holder,
    private,
    read_identifiers,
)
from lekto.core.domain.documents import (
    MAX_TAGS,
    Channel,
    Document,
    DocumentChanges,
    Unset,
    confirms,
)
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    UnprocessableDocumentError,
    ValidationError,
)
from lekto.core.domain.exchanges import RunExchange, exchanges_from_json
from lekto.core.domain.facts import (
    Facts,
    FoundIdentifier,
    Span,
    facts_in,
    identifier_spans,
    on_pages,
)
from lekto.core.domain.fields import (
    MAX_SUMMED_FIELDS,
    SORTABLE_TYPES,
    SUMMED_TYPES,
    FieldDefinition,
    FieldType,
    FieldValue,
)
from lekto.core.domain.filters import FilterCondition, Without
from lekto.core.domain.first_runs import Decision
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    id_reference,
)
from lekto.core.domain.locations import Box, Location
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import (
    can_edit_document,
    can_read_document,
    document_access,
)
from lekto.core.domain.pipeline import Node, NodeRun
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rule_planner import given_fields
from lekto.core.domain.rules import Rule, resubmission_rules
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.template_fields import Cause, Computed
from lekto.core.domain.text_places import TextPlaces
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import User
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.clock import Clock
from lekto.core.ports.metadata import FileMetadata, MetadataReader
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.pages import PAGE_MEDIA_TYPE
from lekto.core.ports.repository import (
    NEWEST_FIRST,
    PAGE_LIMIT,
    PAGE_SIZE,
    CountBy,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
    FacetBy,
    SortKey,
)
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    access_to,
    admin_only,
    cached_space,
    check_fact_filter,
    checked_changes,
    controllable_document,
    field_definitions,
    load_actor,
    load_lister,
    readable_document,
    readable_log,
)
from lekto.core.services._filters import check_conditions, check_filter
from lekto.core.services._first_runs import keep_verdicts
from lekto.core.services._identifiers import as_seen, knows, member_spaces
from lekto.core.services._moves import move_by_person, move_target
from lekto.core.services._tags import expand, expanded, tag_counts, tag_tree
from lekto.core.services._template_fields import (
    compute_document,
    follow_old_series,
    log_computed,
)
from lekto.core.services._trash import put_in_trash, went_into
from lekto.core.services.fact_decisions import FactDecision, decide_fact
from lekto.core.services.inbox import Review, inbox_filter, node_reviews, open_nodes
from lekto.core.services.inbox import in_inbox as open_in_inbox
from lekto.core.services.objects import (
    EXCHANGE_NODES,
    archive_key,
    exchanges_key,
    load_codes,
    load_layout,
    load_text,
    original_key,
    page_key,
    preview_key,
    structure_key,
)
from lekto.core.services.places import PLACES, Place, place_of
from lekto.core.services.profiles import matching_persons
from lekto.core.services.relating import queue_relate, relates_between
from lekto.core.services.retention import Retainer, RetentionView, retain
from lekto.core.services.rules.changes import ChangeRules
from lekto.core.services.rules.running import Prepared, RuleRun, corrected_fields

log = logging.getLogger(__name__)

_SHOWN_ALIKE = 5
"""Documents an ambiguous short id names at most in its error."""

TEXT_MAX = 20_000
"""The most characters of a document's text one piece holds, unless set otherwise
(`LEKTO_API_MAX_TEXT`)."""
AGGREGATE_MAX = 10_000
"""Documents `DocumentService.aggregate` counts at most, as many as an action on many takes."""
_AMONG_PER_QUERY = 200
"""Ids one query of `aggregate` names."""


@dataclass(frozen=True)
class MetadataChange:
    """A changed document; the caller's access afterwards (None if the rules filed it where
    the caller cannot see it); its space; the rules' run, for its editors and admins; the state
    before the change."""

    document: Document
    access: SpaceRole | None
    space: Space
    rules: RuleRun | None = None
    before: Document | None = None


@dataclass(frozen=True)
class DocumentView:
    """A document with the caller's access to it; for one in the trash, the documents it went
    into (`Trash.into`) by their title now, those the caller may read (`went_into`)."""

    document: Document
    access: SpaceRole
    into: Mapping[DocumentId, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentFacets:
    """How many documents of a filter have each value (`DocumentService.facets`). `contacts`
    and `document_types` count those without one under None; `months` by `2026-09`, those
    without a document date in `undated`."""

    total: int
    contacts: dict[ContactId | None, int]
    document_types: dict[DocumentTypeId | None, int]
    contact_groups: dict[TagId, int]
    document_type_groups: dict[TagId, int]
    topics: dict[TagId, int]
    tags: dict[TagId, int]
    months: dict[str, int]
    undated: int


@dataclass(frozen=True)
class ListedDocument:
    """A document of a list with the caller's access to it, and whether it stands open in the
    caller's inbox (`inbox.in_inbox`)."""

    document: Document
    access: SpaceRole
    in_inbox: bool


@dataclass(frozen=True, kw_only=True)
class CodeFacts:
    """A code on the document's pages, once for its format and text however often it is
    printed: where it stands (page by page, a box per copy), a GiroCode read as its credit
    transfer, the identifiers it holds, and the amount fields of the document with the
    GiroCode's amount."""

    format: str
    text: str
    places: tuple[Location, ...]
    giro: GiroCode | None
    identifiers: tuple[tuple[IdentifierKind, str], ...]
    fields: tuple[FieldId, ...]


@dataclass(frozen=True, kw_only=True)
class DocumentFacts:
    """What the document shows of its contact (`domain.facts`, with spans of the text), the
    codes on its pages (None while they are not read), and, for admins, on the confirmed
    documents of which contacts besides the document's an identifier stands."""

    contact_id: ContactId | None
    facts: Facts
    codes: tuple[CodeFacts, ...] | None
    other_contacts: dict[tuple[IdentifierKind, str], frozenset[ContactId]] | None
    # The names of the persons found, for the editors of the document's space and admins; None
    # for readers, whose facts then hold no persons.
    person_names: dict[UserId, str] | None = None
    # The facts kept for the document (`domain.document_facts`) by kind and value: where they
    # come from; one the facts signal has not kept yet has none.
    stored: Mapping[tuple[IdentifierKind, str], DocumentFact] = field(default_factory=dict)
    # The document's numbers that are no contact's or person's identifier (its own, a strand's,
    # another document's it refers to), as the text reads, with where they stand; those a
    # person rejected too.
    numbers: tuple[DocumentNumber, ...] = ()
    # The kept facts of the other kinds the identifiers found in the text do not show: for
    # admins all of them (a person's numbers, those only the model read), for others those a
    # person decided, none of a person's (`_other_fact_shown`).
    decided: tuple[DocumentNumber, ...] = ()
    # Whether the caller decides about the facts: an editor of the space or an admin, while
    # the document is not in the trash.
    editable: bool = False

    @property
    def identifiers(self) -> tuple[IdentifierFact, ...]:
        """The identifiers found (`facts.identifiers`), each with the fact kept for it: what REST
        and MCP show alike."""
        return tuple(
            IdentifierFact.of(item, self.stored.get(item.key)) for item in self.facts.identifiers
        )


@dataclass(frozen=True, kw_only=True)
class IdentifierFact:
    """An identifier the document shows (`found`) as the fact kept for it tells: its state,
    whose it is, where it comes from, and whether it is `kept`."""

    found: FoundIdentifier
    state: FactState
    origins: frozenset[FactOrigin]
    holder: Holder | None
    kept: bool

    @classmethod
    def of(cls, found: FoundIdentifier, kept: DocumentFact | None) -> IdentifierFact:
        """The text's patterns and a code as the facts are found now, other sources as kept."""
        origins = {
            *([FactOrigin.PATTERN] if found.in_text else []),
            *([FactOrigin.CODE] if found.in_code else []),
        }
        if kept is None:
            return cls(
                found=found,
                state=FactState.FOUND,
                origins=frozenset(origins),
                holder=None,
                kept=False,
            )
        return cls(
            found=found,
            state=kept.state,
            origins=frozenset(origins | (kept.origins - {FactOrigin.PATTERN, FactOrigin.CODE})),
            holder=kept.holder,
            kept=True,
        )


@dataclass(frozen=True)
class DocumentNumber:
    """A fact of a kind that is no contact's identifier nor a person's alone (`NUMBER_KINDS`) and
    where it stands."""

    fact: DocumentFact
    spans: tuple[Span, ...]

    def on(self, places: TextPlaces) -> DocumentNumber:
        placed = tuple(
            replace(span, locations=places.locations(span.start, span.end)) for span in self.spans
        )
        return DocumentNumber(self.fact, placed)


def _kept_fact(
    facts: Sequence[DocumentFact], kind: IdentifierKind, value: str
) -> DocumentFact | None:
    """The first of `facts` of `kind` and `value` no person rejected."""
    return next(
        (
            fact
            for fact in facts
            if fact.kind is kind and fact.value == value and fact.state is not FactState.REJECTED
        ),
        None,
    )


def _other_fact_shown(user: User, fact: DocumentFact) -> bool:
    """Whether the facts report lists a kept fact the identifiers do not show: every one to an
    admin; to others one a person decided and no person's (`private`)."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return True
    return fact.state.by_person and not private(fact)


def _number_shown(user: User, fact: DocumentFact) -> bool:
    """Whether the facts report lists a fact among the document's numbers: a person's (an IBAN
    in a user's profile, `private`) only to admins."""
    return user.may(TokenRight.ADMIN_MANAGE) or not private(fact)


async def _check_sortable(uow: UnitOfWork, order: DocumentOrder) -> None:
    """ValidationError if `order` sorts by a field that is missing or of another type than
    `SORTABLE_TYPES`."""
    if order.field is None:
        return
    definition = await uow.fields.find(order.field)
    if definition is None or definition.data_type not in SORTABLE_TYPES:
        raise ValidationError(because(ReasonCode.SORT_FIELD_INVALID))


async def _origins(
    uow: UnitOfWork, user: User, versions: Iterable[DocumentVersion]
) -> dict[DocumentId, str]:
    """The documents `versions` were split off by their title now, those `user` may read (also
    in the trash, where splitting leaves them)."""
    found: dict[DocumentId, str] = {}
    for version in versions:
        named = version.detail.get("document")
        if version.kind is not VersionKind.SPLIT or not isinstance(named, str):
            continue
        origin = await uow.documents.find_with_trash(DocumentId(UUID(named)))
        space = None if origin is None else await uow.spaces.find(origin.space_id)
        if origin is not None and space is not None and can_read_document(user, origin, space):
            found[origin.id] = origin.title
    return found


async def _position(
    uow: UnitOfWork, user: User, order: DocumentOrder, after: DocumentId | None, *, everyone: bool
) -> DocumentPosition | None:
    """Where a page ended: by the last document's id, and its value of the sort key. That
    document is looked up within the caller's reach (`everyone`: all documents): one they may
    not read counts as gone."""
    if after is None:
        return None
    if order.key is SortKey.ARRIVAL:
        return DocumentPosition(after)
    last = await uow.documents.find(after)
    if last is not None and not everyone:
        space = await uow.spaces.find(last.space_id)
        if space is None or document_access(user, last, space) is None:
            last = None
    if last is None:
        raise ValidationError("cursor: its document is gone; start from the first page")
    return DocumentPosition.of(last, order)


def _size_and_digest(path: Path) -> tuple[int, str]:
    with path.open("rb") as handle:
        return path.stat().st_size, hashlib.file_digest(handle, "sha256").hexdigest()


def _code_facts(codes: Sequence[Code], amounts: dict[FieldId, FieldValue]) -> tuple[CodeFacts, ...]:
    """The codes once for each format and text, in the order they first stand."""
    copies: dict[tuple[str, str], list[Code]] = {}
    for code in codes:
        copies.setdefault((code.format, code.text), []).append(code)
    return tuple(_one_code(found, amounts) for found in copies.values())


def _one_code(copies: Sequence[Code], amounts: dict[FieldId, FieldValue]) -> CodeFacts:
    code = copies[0]
    boxes: dict[int, list[Box]] = {}
    for item in copies:
        boxes.setdefault(item.page, []).append(item.box)
    giro = giro_code(code.text)
    fields: tuple[FieldId, ...] = ()
    if giro is not None and giro.amount is not None:
        fields = tuple(field for field, value in amounts.items() if value == giro.amount)
    return CodeFacts(
        format=code.format,
        text=code.text,
        places=tuple(Location(page, tuple(found)) for page, found in sorted(boxes.items())),
        giro=giro,
        identifiers=tuple(sorted(code_identifiers(code), key=lambda key: (key[0].value, key[1]))),
        fields=fields,
    )


@dataclass(frozen=True, kw_only=True)
class StoredFile:
    """A file of a document as it is stored: its size in bytes, its SHA-256, and what it says
    about itself (None if it cannot be read for that)."""

    size: int
    sha256: str
    metadata: FileMetadata | None


@dataclass(frozen=True, kw_only=True)
class DocumentFiles:
    """A document's files: the original, the archive once there is one, and the versions of
    the original."""

    document: Document
    original: StoredFile
    archive: StoredFile | None
    # Its versions, the first first; the last is the current one.
    versions: tuple[DocumentVersion, ...] = ()
    # The documents its versions were split off (`VersionKind.SPLIT`) by their title now, those
    # the caller may read.
    origins: Mapping[DocumentId, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentText:
    """A piece of the text read from the archive: `offset` and lengths count characters."""

    text: str
    offset: int
    total_length: int
    next_offset: int | None  # where the next piece starts; None at the end


class DocumentFile(StrEnum):
    ORIGINAL = "original"
    ARCHIVE = "archive"
    PREVIEW = "preview"
    PAGE = "page"  # the image of one page; `download` takes its number


@dataclass(frozen=True)
class FileInfo:
    """A downloaded file: its media type and a filename to offer."""

    media_type: str
    filename: str


class DocumentService:
    """Reading and changing documents. Ingest and processing live in PipelineService."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        object_store: ObjectStore | None = None,
        *,
        rules: ChangeRules | None = None,
        metadata: MetadataReader | None = None,
        templates: TemplateRenderer | None = None,
        pipeline_version: str = "",
        text_max: int = TEXT_MAX,
        zone: ZoneInfo,
    ) -> None:
        """`rules`: run the change rules when a person changes a document's metadata;
        `metadata` reads what its files say about themselves; `templates`: compute the
        template fields when a person changes a document's metadata, and log them with
        `pipeline_version`; `text_max`: the most characters of a document's text one piece
        holds (`read_text`); `zone`: the time zone of `TZ`, in which days are counted (today,
        the day a document was added)."""
        self._text_max = text_max
        self._zone = zone
        self._templates = templates
        self._version = pipeline_version
        self._uow = uow
        self._clock = clock
        self._store = object_store
        self._rules = rules
        self._metadata = metadata

    @property
    def text_max(self) -> int:
        """The most characters of a document's text one piece holds."""
        return self._text_max

    @property
    def _object_store(self) -> ObjectStore:
        """Reading a document's files and what was read from them needs the object store."""
        assert self._store is not None, "DocumentService needs an object store to read files"
        return self._store

    async def get(self, actor: Actor, id: DocumentId) -> Document:
        async with self._uow() as uow:
            document, _ = await readable_document(uow, await load_actor(uow, actor), id)
            return document

    async def view(self, actor: Actor, id: DocumentId) -> DocumentView:
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, space = await readable_document(uow, user, id, with_trash=True)
            access = document_access(user, document, space)
            into = await went_into(uow, user, document)
        assert access is not None  # readable
        return DocumentView(document, access, into)

    async def read_text(
        self, actor: Actor, id: DocumentId, *, offset: int = 0, limit: int | None = None
    ) -> DocumentText:
        """`limit` characters of the document's text from `offset`; none or more than a piece
        holds (`text_max`) give a whole piece, the rest follows from `next_offset`, for REST and
        MCP alike. NotFoundError if the caller may not read the document; ValidationError for a
        negative offset or a limit below 1; ConflictError while the document has no text yet
        (it is not parsed)."""
        if offset < 0 or (limit is not None and limit < 1):
            raise ValidationError("offset must be 0 or more and limit 1 or more")
        limit = self._text_max if limit is None else min(limit, self._text_max)
        store = self._object_store
        async with self._uow() as uow:
            await readable_document(uow, await load_actor(uow, actor), id, with_trash=True)
        try:
            text = await load_text(store, id)
        except NotFoundError:
            raise ConflictError(because(ReasonCode.NO_TEXT_YET)) from None
        end = offset + limit
        return DocumentText(
            text=text[offset:end],
            offset=offset,
            total_length=len(text),
            next_offset=end if end < len(text) else None,
        )

    async def facts(self, actor: Actor, id: DocumentId) -> DocumentFacts:
        """The facts of the document's text and codes, as the facts signal finds them now:
        a contact named or an identifier attached since counts at once; the persons it names
        only for the editors of its space and admins, and what is private about a person
        (aliases, birth date, identifiers, a contact's number that names them) only for admins
        and that person: anyone else sees another user named by their display name alone, and
        their numbers as unknown (`matching_persons`). NotFoundError if the caller may not read
        the document; ConflictError while it has no text yet."""
        store = self._object_store
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, space = await readable_document(uow, user, id, with_trash=True)
            # The contacts' identifiers as the caller sees them (`as_seen`): another's number,
            # one learned in a space not theirs or rejected shows as unknown.
            spaces = await member_spaces(uow, user)
            contacts = [as_seen(item, user, spaces) for item in await uow.contacts.list_all()]
            definitions = await field_definitions(uow)
            editor = document_access(user, document, space) is SpaceRole.EDIT
            persons = await matching_persons(uow, user)
            labels = {item.id: item.label for item in await uow.users.list_all()}
            stored = {fact.key: fact for fact in await uow.document_facts.of_document(id)}
        try:
            text = await load_text(store, id)
        except NotFoundError:
            raise ConflictError(because(ReasonCode.NO_TEXT_YET)) from None
        codes = await self._codes(id)
        pages = await load_layout(store, id)

        def found() -> tuple[Facts, tuple[DocumentNumber, ...], tuple[DocumentNumber, ...]]:
            # All of them, also those rejected at a contact. One the language model read (or a
            # person added) counts as the judge counts it: an identifier, to attach if no
            # contact's.
            facts = facts_in(
                text,
                contacts,
                codes or (),
                persons=persons,
                places=True,
                most=None,
                rejected=True,
                read=read_identifiers(stored.values()),
            )
            numbers = tuple(
                DocumentNumber(fact, identifier_spans(text, fact.kind, fact.value))
                for fact in stored.values()
                if fact.kind in NUMBER_KINDS and _number_shown(user, fact)
            )
            shown = {item.key for item in facts.identifiers}
            decided = tuple(
                DocumentNumber(fact, identifier_spans(text, fact.kind, fact.value))
                for fact in stored.values()
                if (fact.kind not in NUMBER_KINDS or not _number_shown(user, fact))
                and fact.key not in shown
                and _other_fact_shown(user, fact)
            )
            if pages:
                places = TextPlaces(text, pages)
                facts = on_pages(facts, places)
                numbers = tuple(item.on(places) for item in numbers)
                decided = tuple(item.on(places) for item in decided)
            return facts, numbers, decided

        # Matched in a thread, outside the event loop.
        facts, numbers, decided = await asyncio.to_thread(found)
        amounts = {
            field: value
            for field, value in document.fields.items()
            if field in definitions and definitions[field].data_type is FieldType.AMOUNT
        }
        views = None
        if codes is not None:
            views = _code_facts(codes, amounts)
        others = None
        if user.may(TokenRight.ADMIN_MANAGE):
            async with self._uow() as uow:
                carrying = await uow.document_facts.contacts_of(
                    [item.key for item in facts.identifiers]
                )
            others = {key: contacts_ - {document.contact_id} for key, contacts_ in carrying.items()}
        return DocumentFacts(
            contact_id=document.contact_id,
            facts=facts,
            codes=views,
            other_contacts=others,
            person_names=(
                {
                    item.user_id: labels.get(item.user_id, str(item.user_id))
                    for item in facts.persons
                }
                if editor
                else None
            ),
            stored=stored,
            numbers=numbers,
            decided=decided,
            editable=can_edit_document(user, document, space) and document.trash is None,
        )

    async def decide_fact(
        self, actor: Actor, id: DocumentId, decision: FactDecision, *, via: ViaToken | None = None
    ) -> None:
        """Keep a person's decision about a fact of the document (`fact_decisions`; through the
        API token `via`); the change rules of its space and the global ones run on the facts
        before and after it, the document's values as they are (a field a rule fills from a
        fact follows it)."""
        rules = self._rules
        if rules is None:
            await decide_fact(
                self._uow, self._object_store, self._clock, actor, id, decision, via=via
            )
            return
        async with self._uow() as uow:
            document, _ = await controllable_document(
                uow, await load_actor(uow, actor), id, Action.DECIDE_FACTS
            )
            candidates = await rules.rules(uow, document)
            candidates += await rules.followers(uow, candidates)
        prepared = await rules.prepare(candidates, document) if candidates else Prepared()

        async def run_rules(
            uow: UnitOfWork, user: User, document: Document, kept_before: Sequence[DocumentFact]
        ) -> None:
            if not await rules.rules(uow, document):
                return
            await rules.after_change(
                uow,
                actor=user,
                before=copy.deepcopy(document),
                document=document,
                changes=DocumentChanges(),
                prepared=prepared,
                definitions=await field_definitions(uow),
                now=self._clock.now(),
                kept_before=kept_before,
                via=via,
            )
            await _save(uow, document)

        await decide_fact(
            self._uow,
            self._object_store,
            self._clock,
            actor,
            id,
            decision,
            after=run_rules,
            via=via,
        )

    async def _codes(self, id: DocumentId) -> tuple[Code, ...] | None:
        """The codes read from the archive's pages, None while they are not (or of an earlier
        version)."""
        return await load_codes(self._object_store, id)

    async def read_structure(self, actor: Actor, id: DocumentId) -> bytes:
        """The structure of the text as JSON: its pages, lines and words with their boxes
        (`structure_key`). NotFoundError if the caller may not read the document; ConflictError
        while it is not parsed."""
        store = self._object_store
        async with self._uow() as uow:
            await readable_document(uow, await load_actor(uow, actor), id, with_trash=True)
        try:
            return await store.get(structure_key(id))
        except NotFoundError:
            raise ConflictError(because(ReasonCode.NO_STRUCTURE_YET)) from None

    async def check_conditions(self, actor: Actor, conditions: Group[FilterCondition]) -> None:
        """Whether the caller may filter documents by `conditions` (`_filters.check_conditions`):
        PermissionDeniedError for a person's facts, NotFoundError for a lens not theirs,
        ValidationError for what does not fit."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await check_conditions(uow, user, conditions, self.today(), zone=self._zone)

    async def check_referable(self, actor: Actor, kind: IdentifierKind) -> None:
        """Whether the caller may turn a value of `kind` into its reference or a reference back
        into its value (`/identifiers/refs`): a person's kinds only admins, as the `fact` filter
        and the places (PermissionDeniedError). A reference in an address must tell nobody the
        value they could not find documents by."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
        check_fact_filter(user, DocumentFilter(facts=(FactCriterion(kind=kind),)))

    async def check_known(
        self, actor: Actor, kind: IdentifierKind, opened: Callable[[], str]
    ) -> str:
        """The value (normalised) of `kind` that `opened` gives from its reference, if the
        caller may learn it (`GET /identifiers/refs`): admins always, anyone else only a value
        they find elsewhere (`knows`). ValidationError otherwise, as for a reference that names
        nothing (and as `opened` raises for one): a reference from someone else's address tells
        them nothing. A person's kinds only admins (PermissionDeniedError, as
        `check_referable`), before the reference is opened. One unit of work for all of it."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            check_fact_filter(user, DocumentFilter(facts=(FactCriterion(kind=kind),)))
            value = opened()
            if not await knows(uow, user, kind, value):
                raise ValidationError(because(ReasonCode.REF_UNKNOWN))
        return value

    async def identifier_place(
        self, actor: Actor, id: DocumentId, kind: IdentifierKind, value: str
    ) -> Place:
        """Where the identifier of `kind` and `value` (normalised, from a reference) stands in
        the document, as its fact (none a person rejected): the text around it and each place
        its pages show it. NotFoundError if the caller may not read the document or it has no
        such fact; that one names the value only to a caller who finds it elsewhere
        (`check_known`), anyone else gets ValidationError as for a reference that names
        nothing. A person's kinds only for admins (PermissionDeniedError, as the `fact`
        filter)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            check_fact_filter(user, DocumentFilter(facts=(FactCriterion(kind, value),)))
            document, _ = await readable_document(uow, user, id, with_trash=True)
            fact = _kept_fact(await uow.document_facts.of_document(id), kind, value)
            if fact is None and not await knows(uow, user, kind, value):
                raise ValidationError(because(ReasonCode.REF_UNKNOWN))
        if fact is None:
            raise NotFoundError(
                "fact", value, because(ReasonCode.FACT_NOT_FOUND, kind=kind.value, value=value)
            )
        dated = document.document_date or local_day(document.created_at, self._zone)
        return await place_of(self._object_store, id, document.title, dated, fact)

    async def identifier_places(
        self, actor: Actor, kind: IdentifierKind, value: str, *, limit: int = PLACES
    ) -> list[Place]:
        """Where the identifier of `kind` and `value` (normalised) stands in the newest
        documents within the caller's reach that have it as a fact (none a person rejected), by
        document date: the text around it and each place its pages show it. A person's kinds
        only for admins, as the `fact` filter (PermissionDeniedError)."""
        listed = await self.query(
            actor,
            DocumentFilter(facts=(FactCriterion(kind, value),)),
            order=DocumentOrder(SortKey.DOCUMENT_DATE),
            limit=limit,
        )
        async with self._uow() as uow:  # all at once, not one query a document
            kept = await uow.document_facts.of_documents([item.document.id for item in listed])
        places = []
        for item in listed:
            document = item.document
            fact = _kept_fact(kept.get(document.id, []), kind, value)
            if fact is None:
                continue
            dated = document.document_date or local_day(document.created_at, self._zone)
            places.append(
                await place_of(self._object_store, document.id, document.title, dated, fact)
            )
        return places

    async def query(
        self,
        actor: Actor,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
        all_users: bool = False,
        in_inbox: bool | None = None,
    ) -> list[ListedDocument]:
        """Documents within the caller's reach matching `filter`, in `order` (newest first),
        after the page ending at the document `after` or from the `offset`-th on (pages by
        number); with `all_users` (admins only), every
        document. Each is checked against the permission rules once more, and says whether it
        stands open in the caller's inbox (with `all_users`, in every user's); `in_inbox` keeps
        those that do (true) or do not (false), see `inbox_filter`. ValidationError
        if `after` is gone or out of reach while the list sorts by another key than the order of
        arrival, or if the order is by a field that is missing or of a type no list sorts by."""
        limit = max(1, min(limit, PAGE_LIMIT))
        async with self._uow() as uow:
            user = await load_lister(uow, actor, all_users, Action.LIST_ALL_DOCUMENTS)
            filter = await check_filter(uow, user, filter, self.today(), zone=self._zone)
            await _check_sortable(uow, order)
            position = await _position(uow, user, order, after, everyone=all_users)
            filter = await expanded(
                uow, inbox_filter(filter, actor.id, in_inbox, all_users=all_users)
            )
            if all_users:
                documents = await uow.documents.query(
                    filter, order=order, after=position, limit=limit, offset=offset
                )
            else:
                documents = await uow.documents.query_visible(
                    actor.id, filter, order=order, after=position, limit=limit, offset=offset
                )
            spaces: dict[SpaceId, Space] = {}
            readable = []
            for document in documents:
                space = await cached_space(uow, spaces, document.space_id)
                access = document_access(user, document, space)
                if access is None:
                    log.error(
                        "the repository listed a document the user may not read",
                        extra={"document_id": str(document.id), "user_id": str(actor.id)},
                    )
                    continue
                readable.append((document, access))
            waiting = await open_in_inbox(
                uow, actor.id, [document for document, _ in readable], all_users=all_users
            )
        return [
            ListedDocument(document, access, document.id in waiting)
            for document, access in readable
        ]

    async def aggregate(
        self,
        actor: Actor,
        filter: DocumentFilter,
        *,
        by: GroupBy | None = None,
        field: FieldId | None = None,
        among: Collection[DocumentId] | None = None,
    ) -> Aggregate:
        """Count the documents within the caller's reach that match `filter` (and are `among`
        the given ones: the hits of a search), grouped `by` a key, adding up the amount or
        number `field` (`domain.aggregates`). Neither grouped nor among hits, they are counted
        and added up as `count` and `sums` do, over all of them; otherwise ValidationError for
        more than `AGGREGATE_MAX` documents. ValidationError for a field that is neither an
        amount nor a number."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            filter = await check_filter(uow, user, filter, self.today(), zone=self._zone)
            if field is not None:
                definition = (await field_definitions(uow)).get(field)
                if definition is None or definition.data_type not in SUMMED_TYPES:
                    raise ValidationError(because(ReasonCode.SUM_FIELD_INVALID))
            filter = await expanded(uow, filter)
            if by is None and among is None:
                total = await uow.documents.count(filter, actor.id)
                sums = (
                    []
                    if field is None
                    else await uow.documents.sum_fields(filter, actor.id, [field])
                )
                return Aggregate(total, tuple(sums))
            if among is None:
                documents = await uow.documents.query_visible(
                    actor.id, filter, limit=AGGREGATE_MAX + 1
                )
            else:
                ids = sorted({id.hex for id in among})
                documents = []
                for start in range(0, len(ids), _AMONG_PER_QUERY):
                    chunk = replace(filter, ids=frozenset(ids[start : start + _AMONG_PER_QUERY]))
                    documents += await uow.documents.query_visible(
                        actor.id, chunk, limit=_AMONG_PER_QUERY
                    )
        if len(documents) > AGGREGATE_MAX:
            raise ValidationError(
                f"more than {AGGREGATE_MAX} documents to count: narrow the filter"
            )
        return aggregate(documents, by, field)

    async def resolve(self, actor: Actor, reference: str) -> DocumentId:
        """The document `reference` names: its whole id, or its end (`ids.short_id`, up to the
        last group), among the documents within the caller's reach, else among those in the
        trash. ValidationError for text that is neither, and for an end several of them share
        (naming each by a longer end and its title); NotFoundError if it names none of them. A
        whole id is taken as it is: the call it goes to checks the access."""
        hex = id_reference(reference)
        if hex is None:
            raise ValidationError(f"'{reference}' is no document id")
        if len(hex) == 32:
            return DocumentId(UUID(hex=hex))
        ends = frozenset({hex})
        listed = await self.query(actor, DocumentFilter(ids=ends), limit=_SHOWN_ALIKE)
        found = [item.document for item in listed]
        if not found:
            async with self._uow() as uow:
                user = await load_actor(uow, actor)
                found = await uow.documents.query_trash(user.id, ids=ends, limit=_SHOWN_ALIKE)
        if not found:
            raise NotFoundError("document", reference)
        if len(found) > 1:
            alike = ", ".join(f"{document.id.hex[-12:]} ({document.title})" for document in found)
            raise ValidationError(
                f"the id '{reference}' fits several documents: {alike}; give more of its end"
            )
        return found[0].id

    async def download(
        self, actor: Actor, id: DocumentId, file: DocumentFile, target: Path, *, page: int = 1
    ) -> FileInfo:
        """Write a file of a readable document to the local path `target`. NotFoundError if
        the caller may not read the document or the file does not exist (yet); for a page,
        also if the document has fewer pages."""
        store = self._object_store
        async with self._uow() as uow:
            document, _ = await readable_document(
                uow, await load_actor(uow, actor), id, with_trash=True
            )
        stem = document.file_title
        match file:
            case DocumentFile.ORIGINAL:
                key = original_key(document.sha256)
                info = FileInfo(document.media_type, document.original_filename)
            case DocumentFile.ARCHIVE:
                key, info = archive_key(id), FileInfo(media_types.PDF, f"{stem}.pdf")
            case DocumentFile.PREVIEW:
                key, info = preview_key(id), FileInfo(PAGE_MEDIA_TYPE, f"{stem}.webp")
            case DocumentFile.PAGE:
                if document.page_count is None or not 1 <= page <= document.page_count:
                    raise NotFoundError(
                        "page", id, because(ReasonCode.PAGE_NOT_FOUND, page=page, id=str(id))
                    )
                key, info = page_key(id, page), FileInfo(PAGE_MEDIA_TYPE, f"{stem}-{page}.webp")
        if not await store.exists(key):
            raise NotFoundError(
                file.value, id, because(ReasonCode.FILE_NOT_FOUND, file=file.value, id=str(id))
            )
        await store.download(key, target)
        return info

    async def files(self, actor: Actor, id: DocumentId) -> DocumentFiles:
        """The files of a readable document as they are stored: size, SHA-256 and their
        metadata (a PDF's document information and XMP, an image's EXIF). NotFoundError if
        the caller may not read the document."""
        store = self._object_store
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await readable_document(uow, user, id, with_trash=True)
            versions = tuple(await uow.document_versions.of_document(id))
            origins = await _origins(uow, user, versions)
        original = await self._stored(original_key(document.sha256))
        archive = None
        if await store.exists(archive_key(id)):
            archive = await self._stored(archive_key(id))
        return DocumentFiles(
            document=document,
            original=original,
            archive=archive,
            versions=versions,
            origins=origins,
        )

    async def download_version(
        self, actor: Actor, id: DocumentId, number: int, target: Path
    ) -> FileInfo:
        """Write the original of version `number` of a readable document to `target`.
        NotFoundError if the caller may not read the document or it has no such version."""
        async with self._uow() as uow:
            await readable_document(uow, await load_actor(uow, actor), id, with_trash=True)
            versions = await uow.document_versions.of_document(id)
        version = next((item for item in versions if item.number == number), None)
        key = None if version is None else original_key(version.sha256)
        if version is None or key is None or not await self._object_store.exists(key):
            raise NotFoundError(
                "version", id, because(ReasonCode.VERSION_NOT_FOUND, number=number, id=str(id))
            )
        await self._object_store.download(key, target)
        return FileInfo(version.media_type, version.original_filename)

    async def _stored(self, key: str) -> StoredFile:
        """Size, SHA-256 and metadata of a stored file, read from a temporary copy."""
        with tempfile.TemporaryDirectory(prefix="lekto-file-") as work:
            path = Path(work) / "file"
            await self._object_store.download(key, path)
            size, digest = await asyncio.to_thread(_size_and_digest, path)
            metadata = None
            if self._metadata is not None:
                try:
                    metadata = await self._metadata.read_metadata(path)
                except UnprocessableDocumentError as error:
                    log.warning(
                        "a file's metadata cannot be read",
                        extra={"key": key, "reason": str(error)},
                    )
        return StoredFile(size=size, sha256=digest, metadata=metadata)

    async def document_counts(
        self, actor: Actor, by: CountBy, *, all_users: bool = False
    ) -> dict[UUID, int]:
        """How many documents within the caller's reach (with `all_users`, admins only: every
        document) have each contact, type or tag, or a value for each field. A tag counts what
        its filter finds: the documents with it or a tag below it (each once), a group those
        whose contact or type is in it or a group below it (`_tags.tag_counts`)."""
        async with self._uow() as uow:
            await load_lister(
                uow, actor, all_users, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_COUNT_ALL
            )
            user = None if all_users else actor.id
            if by is CountBy.TAG:
                return await tag_counts(uow, user)
            return await uow.documents.count_by(by, user)

    async def count(
        self,
        actor: Actor,
        filter: DocumentFilter,
        *,
        all_users: bool = False,
        in_inbox: bool | None = None,
    ) -> int:
        """How many documents within the caller's reach (with `all_users`, admins only: every
        document) match `filter` and `in_inbox` (`inbox_filter`), counted as `facets` counts
        its total (a lens in the sidebar)."""
        async with self._uow() as uow:
            lister = await load_lister(
                uow, actor, all_users, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_COUNT_ALL
            )
            filter = await check_filter(uow, lister, filter, self.today(), zone=self._zone)
            tree = await tag_tree(uow)
            filter = inbox_filter(filter, actor.id, in_inbox, all_users=all_users)
            return await uow.documents.count(expand(filter, tree), None if all_users else actor.id)

    async def sums(
        self,
        actor: Actor,
        filter: DocumentFilter,
        fields: Collection[FieldId],
        *,
        all_users: bool = False,
        in_inbox: bool | None = None,
    ) -> list[FieldSum]:
        """The sums of the amount and number `fields` over the documents `count` counts, an
        amount per currency. A field named twice counts once. With `all_users` they are values
        of every user's documents: only who may reach them (`admin:documents_all`), not who may
        only count them. ValidationError for a field that is none of them or missing, and for
        more than `MAX_SUMMED_FIELDS` of them."""
        fields = list(dict.fromkeys(fields))
        if len(fields) > MAX_SUMMED_FIELDS:
            raise ValidationError(because(ReasonCode.INPUT_TOO_MANY, max=MAX_SUMMED_FIELDS))
        async with self._uow() as uow:
            lister = await load_lister(
                uow, actor, all_users, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_DOCUMENTS_ALL
            )
            filter = await check_filter(uow, lister, filter, self.today(), zone=self._zone)
            for id in fields:
                definition = await uow.fields.find(id)
                if definition is None or definition.data_type not in SUMMED_TYPES:
                    raise ValidationError(because(ReasonCode.SUM_FIELD_INVALID))
            tree = await tag_tree(uow)
            filter = inbox_filter(filter, actor.id, in_inbox, all_users=all_users)
            return await uow.documents.sum_fields(
                expand(filter, tree), None if all_users else actor.id, fields
            )

    async def facets(
        self,
        actor: Actor,
        filter: DocumentFilter,
        *,
        all_users: bool = False,
        in_inbox: bool | None = None,
    ) -> DocumentFacets:
        """How many documents within the caller's reach (with `all_users`, admins only: every
        document) that match `filter` and `in_inbox` (`inbox_filter`) have each contact, type,
        group of contacts and types, topic, tag and month of their document date. What combines
        as either-or (contacts, types, groups, topics, the period) counts without its own
        choice, so that it tells what one more would add; tags combine as all-of and count with
        the whole filter. A tag, topic or group counts the documents with it or one below it,
        each once, as its filter finds them."""
        async with self._uow() as uow:
            lister = await load_lister(
                uow, actor, all_users, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_COUNT_ALL
            )
            filter = await check_filter(uow, lister, filter, self.today(), zone=self._zone)
            user = None if all_users else actor.id
            tree = await tag_tree(uow)
            documents = uow.documents
            filter = inbox_filter(filter, actor.id, in_inbox, all_users=all_users)

            # Counted by the database, never row by row: each either-or part without its own
            # choice.
            async def grouped(criteria: DocumentFilter, by: FacetBy) -> dict[Any, int]:
                return await documents.count_grouped(expand(criteria, tree), user, by)

            whole = expand(filter, tree)
            total = await documents.count(whole, user)
            without = filter.without
            contacts = await grouped(
                replace(
                    filter,
                    contacts=None,
                    not_contacts=frozenset(),
                    without=without - {Without.CONTACT},
                ),
                FacetBy.CONTACT,
            )
            types = await grouped(
                replace(
                    filter,
                    document_types=None,
                    not_document_types=frozenset(),
                    without=without - {Without.DOCUMENT_TYPE},
                ),
                FacetBy.DOCUMENT_TYPE,
            )
            topics = await grouped(
                replace(
                    filter, topics=None, not_topics=frozenset(), without=without - {Without.TOPIC}
                ),
                FacetBy.TOPIC,
            )
            days = await grouped(replace(filter, document_dates=None), FacetBy.DOCUMENT_DATE)
            in_contact_groups = await grouped(
                replace(filter, contact_groups=(), not_contact_groups=frozenset()),
                FacetBy.CONTACT,
            )
            in_type_groups = await grouped(
                replace(filter, document_type_groups=(), not_document_type_groups=frozenset()),
                FacetBy.DOCUMENT_TYPE,
            )
            # A tag with the tags below it, each document once; tags combine as all-of, so
            # they count with the whole filter. A tag left out counts the documents with it,
            # as if none were left out.
            below: dict[UUID, Collection[TagId]] = {
                tag.id: tree.with_descendants([tag.id]) for tag in tree.of_scope(TagScope.DOCUMENT)
            }
            tags = await documents.count_tagged(below, user, whole)
            left_out = {id: held for id, held in below.items() if id in filter.not_tags}
            if left_out:
                kept = expand(replace(filter, not_tags=frozenset()), tree)
                tags |= await documents.count_tagged(left_out, user, kept)
            contact_groups = {item.id: item.group_ids for item in await uow.contacts.list_all()}
            type_groups = {item.id: item.group_ids for item in await uow.document_types.list_all()}
        months: Counter[str] = Counter()
        for day, count in days.items():
            if day is not None:
                months[f"{day.year:04d}-{day.month:02d}"] += count
        return DocumentFacets(
            total=total,
            contacts=contacts,
            document_types=types,
            contact_groups=_held(
                tree,
                [
                    (contact_groups.get(id, frozenset()), count)
                    for id, count in in_contact_groups.items()
                    if id is not None
                ],
            ),
            document_type_groups=_held(
                tree,
                [
                    (type_groups.get(id, frozenset()), count)
                    for id, count in in_type_groups.items()
                    if id is not None
                ],
            ),
            topics=_held(tree, [([id], count) for id, count in topics.items() if id is not None]),
            tags={TagId(id): count for id, count in tags.items()},
            months=dict(months),
            undated=days.get(None, 0),
        )

    async def filter_readers(
        self, id: DocumentId, candidates: Collection[Actor], *, editing: bool = False
    ) -> set[Actor]:
        """Those of `candidates` who may read the document now with their rights, or with
        `editing` edit it (an admin with `admin:documents_all`: always); none if it does not
        exist. For pushing events to users (SSE), so it reads the current state."""
        if not candidates:
            return set()
        allowed = can_edit_document if editing else can_read_document
        async with self._uow() as uow:
            document = await uow.documents.find(id)
            if document is None:
                return set()
            space = await uow.spaces.get(document.space_id)
            readers: set[Actor] = set()
            for candidate in set(candidates):
                user = await uow.users.find(candidate.id)
                if user is None:
                    continue
                if allowed(replace(user, rights=candidate.rights), document, space):
                    readers.add(candidate)
            return readers

    async def who_may(self, candidates: Collection[Actor], right: TokenRight) -> set[Actor]:
        """Those of `candidates` who may `right`, an admin right or one of a role, with their
        rights: who hears of every document event (SSE, `admin:documents_all`), also of a
        deletion, whose stored readers name only those who had it within reach, and of a fetched
        mailbox or a scanned folder (`manage:intake`)."""
        if not candidates:
            return set()
        async with self._uow() as uow:
            allowed: set[Actor] = set()
            for candidate in set(candidates):
                user = await uow.users.find(candidate.id)
                if user is not None and replace(user, rights=candidate.rights).may(right):
                    allowed.add(candidate)
            return allowed

    async def processing_log(self, actor: Actor, id: DocumentId) -> list[NodeRun]:
        """Editors and admins. Similar documents the caller may not read are left out
        (`_access.readable_log`)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await controllable_document(uow, user, id, Action.READ_PROCESSING_LOG, with_trash=True)
            return await readable_log(uow, user, await uow.processing_log.list_for(id))

    async def exchanges(self, actor: Actor, id: DocumentId, node: Node) -> list[RunExchange]:
        """Editors and admins, as the log: what `node` sent to the language model and got back,
        every run, oldest first; none if it never asked one. ValidationError for a node that
        does not ask the model."""
        if node not in EXCHANGE_NODES:
            raise ValidationError(f"node {node.value} does not ask a language model")
        store = self._object_store
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await controllable_document(uow, user, id, Action.READ_EXCHANGES, with_trash=True)
        try:
            data = await store.get(exchanges_key(id, node))
        except NotFoundError:
            return []
        return exchanges_from_json(json.loads(data))

    async def review(self, actor: Actor, id: DocumentId) -> Review:
        """Editors and admins: what is open, and what the model proposed and how it was
        checked."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(
                uow, user, id, Action.REVIEW_DOCUMENT, with_trash=True
            )
            access = await access_to(uow, user, document)
            log = await readable_log(uow, user, await uow.processing_log.list_for(id))
        return Review(document, access, open_nodes(document, log), node_reviews(log))

    async def change_metadata(
        self,
        actor: Actor,
        id: DocumentId,
        changes: DocumentChanges,
        *,
        dry_run: bool = False,
        confirm: bool = True,
        via: ViaToken | None = None,
        based_on: int | None = None,
        keep_unconfirmed: bool = False,
    ) -> MetadataChange:
        """Needs write access. Referenced contact, type, topic, tags and fields must exist; the
        topic is one the contact enables, or an admin's choice enables it there
        (`_access.checked_changes`). A change of confirming metadata confirms the document,
        unless it only adds or removes tags set by hand (`documents.confirms`). The change
        rules of the document's space and the global ones run (see `rules.changes`). The
        rules' report is for its editors and admins. With `dry_run`, nothing is stored: what
        would happen. Without `confirm` (an admin, on a
        document taken over from another system: the migration aligns it with its source), the
        change neither confirms the document nor counts as a person's decision; the checks and
        the rules are the same. `via`: the API token the caller acts through, kept with the
        verdicts and in the log. `based_on`: the version of the document the change was worked
        out from; ConcurrencyError if it changed since. `keep_unconfirmed` (the job that sets a
        created proposal, `services.proposals`): a document not confirmed yet stays so, its
        review open, and the change counts as no person's decision there; a confirmed one is
        changed as by hand."""
        if not isinstance(changes.tag_ids, Unset) and len(changes.tag_ids) > MAX_TAGS:
            raise ValidationError(because(ReasonCode.INPUT_TOO_MANY, max=MAX_TAGS))
        # When the document came in is no metadata the rules decide on: changed alone, they
        # do not run.
        rules = None if changes.only_receipt else self._rules
        prepared = Prepared()
        if rules is not None:
            async with self._uow() as uow:
                document, _ = await controllable_document(
                    uow, await load_actor(uow, actor), id, Action.CHANGE_DOCUMENT
                )
                candidates = await rules.rules(uow, document)
                candidates += await rules.followers(uow, candidates)
            prepared = await rules.prepare(candidates, document)
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.CHANGE_DOCUMENT)
            if based_on is not None and document.version != based_on:
                raise ConcurrencyError(f"document {id} was changed concurrently")
            if not confirm:
                admin_only(user, Action.CHANGE_UNCONFIRMED)
                if document.channel is not Channel.MIGRATION:
                    raise ValidationError(
                        "only a document taken over from another system (channel "
                        "'migration') is changed without confirming it"
                    )
            confirming = confirm and not (keep_unconfirmed and document.confirmed_at is None)
            # What the person decided is the change as given; one the checks add (a topic the
            # new contact does not enable, cleared) is none of their decisions.
            given = changes
            changes = await checked_changes(uow, given, document, user)
            definitions = await field_definitions(uow)
            now = self._clock.now()
            before = copy.deepcopy(document)
            changed = document.apply_changes(changes, definitions, now)
            by_person = corrected_fields(before, document)
            # Without `confirming`: the migration's alignment, the source system's values, or
            # a created proposal set where nobody confirmed yet.
            if confirming and confirms(
                changed, before.tag_ids, document.tag_ids, await _manual(uow, before, document)
            ):
                document.mark_confirmed(now)
                if not dry_run:  # before the rules: the verdicts are on the person's change
                    await keep_verdicts(
                        uow,
                        Decision.CHANGE,
                        before=before,
                        after=document,
                        given=given_fields(given),
                        definitions=definitions,
                        now=now,
                        via=via,
                    )
            elif confirming and CONFIRMING & set(changed):
                document.record_decision()  # tags set by hand: no confirmation, but a decision
            # The change rules see the template fields computed; what they change computes
            # them again.
            computed = await self._compute(uow, document, definitions, now)
            run = None
            if rules is not None:
                run = await rules.after_change(
                    uow,
                    actor=user,
                    before=before,
                    document=document,
                    changes=given,
                    prepared=prepared,
                    definitions=definitions,
                    now=now,
                    log=not dry_run,
                    via=via,
                )
                computed = await self._compute(uow, document, definitions, now)
            # Its retention date follows the change at once (a done document).
            await retain(uow, document, self._zone, now)
            space = await uow.spaces.get(document.space_id)
            access = document_access(user, document, space)
            if not dry_run:
                if self._templates is not None:
                    await follow_old_series(
                        uow, self._templates, before, document, definitions, now
                    )
                    await log_computed(
                        uow,
                        document,
                        computed,
                        before.fields,
                        Cause.CHANGE,
                        version=self._version,
                        now=now,
                        changed=by_person,
                    )
                await _save(uow, document)
                # What its relations rest on changed, by the person or by the rules.
                if relates_between(before, document):
                    await queue_relate(uow, document.id, now)
                await uow.commit()
        report = access is not None and access.can_edit
        return MetadataChange(document, access, space, run if report else None, before)

    async def _compute(
        self,
        uow: UnitOfWork,
        document: Document,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
    ) -> Computed | None:
        if self._templates is None:
            return None
        return await compute_document(
            uow, self._templates, document, now, zone=self._zone, definitions=definitions
        )

    async def move(
        self, actor: Actor, id: DocumentId, space: SpaceId, *, via: ViaToken | None = None
    ) -> None:
        """The editors of the document's space move it into a space they edit, or hand it over
        into another, active user's personal space; an admin moves any document into any space,
        but, as everyone, hands nothing over to a deactivated user (unless a member of their
        personal space). A green document becomes new for the editors of the target who could
        not read it before (`inbox.arrived`). A completed document then runs the target's rules
        (as change rules, `ChangeRules.after_arrival`); they leave the space the person chose.
        `via`: the API token the caller acts through."""
        prepared = Prepared()
        if self._rules is not None:
            async with self._uow() as uow:
                user = await load_actor(uow, actor)
                document, _ = await controllable_document(uow, user, id, Action.MOVE_DOCUMENT)
                entering = await uow.spaces.find(space)
                arriving = (
                    []
                    if entering is None
                    else await self._rules.arrival_rules(uow, document, entering)
                )
            prepared = await self._rules.prepare(arriving, document)
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, source = await controllable_document(uow, user, id, Action.MOVE_DOCUMENT)
            target = await move_target(uow, user, space)
            if target.id == source.id:
                return
            now = self._clock.now()
            before = copy.deepcopy(document)
            await move_by_person(
                uow,
                document,
                source,
                target,
                by=user,
                now=now,
                rules=self._rules,
                prepared=prepared,
                via=via,
            )
            await keep_verdicts(
                uow,
                Decision.MOVE,
                before=before,
                after=document,
                given={SPACE},
                definitions=await field_definitions(uow),
                now=now,
                via=via,
            )
            await uow.commit()

    # --- resubmission, retention, hidden ---------------------------------------------------

    async def resubmit(self, actor: Actor, id: DocumentId, day: date, note: str = "") -> Document:
        """Editors and admins: the day the document's editors want to look at it again, with a
        note, replacing one it has. ValidationError (`resubmission_in_past`) for a day before
        today, InvalidTransitionError (`in_trash`) in the trash."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.RESUBMIT_DOCUMENT)
            now = self._clock.now()
            resubmission = Resubmission(day=day, note=note, at=now, by=user.id)
            resubmission.require_ahead(self._today(now))
            document.resubmit(resubmission, now)
            await _save(uow, document)
            await uow.commit()
        return document

    async def clear_resubmission(self, actor: Actor, id: DocumentId) -> Document:
        """Editors and admins: remove the document's resubmission, if it has one."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.RESUBMIT_DOCUMENT)
            document.clear_resubmission(self._clock.now())
            await _save(uow, document)
            await uow.commit()
        return document

    async def later(
        self, actor: Actor, id: DocumentId, day: date, note: str | None = None
    ) -> Document:
        """Editors and admins, "later" in the inbox: the due resubmission moves to `day`, with
        `note` (None: the one it has); the reviews of the rules that count from the
        resubmission end, the others stay; nothing is confirmed. ValidationError
        (`resubmission_in_past`) for a day before today, InvalidTransitionError
        (`resubmission_not_due`) without a due resubmission."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.RESUBMIT_DOCUMENT)
            now = self._clock.now()
            today = self._today(now)
            current = document.resubmission
            kept = "" if current is None else current.note
            resubmission = Resubmission(
                day=day, note=kept if note is None else note, at=now, by=user.id
            )
            resubmission.require_ahead(today)
            document.later(resubmission, await _by_resubmission(uow), today, now)
            await _save(uow, document)
            await uow.commit()
        return document

    async def rules_by_resubmission(self, documents: Iterable[Document]) -> frozenset[RuleId]:
        """Of the rules that asked the reviews of `documents`, those whose reviews "later" ends
        (`later`); the rules are read only where one of them has a review."""
        asked = {review.rule_id for document in documents for review in document.reviews}
        if not asked:
            return frozenset()
        async with self._uow() as uow:
            return await _by_resubmission(uow) & asked

    async def set_retention(self, actor: Actor, id: DocumentId, until: date | None) -> Document:
        """Editors and admins: keep the document until `until` (None: for good), over every
        period, an earlier one too."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.CHANGE_DOCUMENT)
            now = self._clock.now()
            kept = Retention(
                until=KEPT_FOR_GOOD if until is None else until,
                origin=RetentionOrigin.MANUAL,
                by=user.id,
                at=now,
            )
            document.set_retention(kept, now)
            await _save(uow, document)
            await uow.commit()
        return document

    async def reset_retention(self, actor: Actor, id: DocumentId) -> Document:
        """Editors and admins: let go of the retention date set by hand: the document has the
        one of its periods again (none while it is not done)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.CHANGE_DOCUMENT)
            computed = (
                (await Retainer.load(uow, self._zone)).retention(document)
                if document.done
                else None
            )
            document.reset_retention(computed, self._clock.now())
            await _save(uow, document)
            await uow.commit()
        return document

    async def hide(self, actor: Actor, id: DocumentId) -> Document:
        """Editors and admins: hide the document (`domain.hiding`); nothing changes for one
        hidden already."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.HIDE_DOCUMENT)
            document.hide(Hidden(at=self._clock.now(), by=user.id))
            await _save(uow, document)
            await uow.commit()
        return document

    async def unhide(self, actor: Actor, id: DocumentId) -> Document:
        """Editors and admins: show the hidden document again; nothing changes for one shown."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.HIDE_DOCUMENT)
            document.unhide(self._clock.now())
            await _save(uow, document)
            await uow.commit()
        return document

    async def resubmission_view(
        self, actor: Actor, id: DocumentId
    ) -> tuple[Resubmission | None, list[Rule]]:
        """Editors and admins: the document's resubmission, and the rules by the date
        `resubmission` that reach it, switched on, global or of its space, whatever their
        conditions say. No rule: its resubmission sets nothing off by itself (the hint of the
        web UI)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(
                uow, user, id, Action.RESUBMIT_DOCUMENT, with_trash=True
            )
            rules = await uow.rules.list_for(spaces=[document.space_id], include_global=True)
        return document.resubmission, resubmission_rules(rules, document.space_id)

    async def retention_view(self, actor: Actor, id: DocumentId) -> RetentionView:
        """Whoever reads the document: its retention date and where it comes from, each period
        that holds for it with its day (`Retainer.view`)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await readable_document(uow, user, id, with_trash=True)
            retainer = await Retainer.load(uow, self._zone)
        return retainer.view(document)

    def today(self) -> date:
        """Today in the time zone of `TZ`: a person's resubmission is checked against it, and a
        filter finds the expired documents as of it."""
        return self._today(self._clock.now())

    def _today(self, now: datetime) -> date:
        return local_day(now, self._zone)

    async def delete(self, actor: Actor, id: DocumentId) -> None:
        """Editors and admins: lay the document in the trash (`domain.trash`); it stays there
        until its time is up or it is restored. InvalidTransitionError (`in_trash`) if it lies
        there already."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await controllable_document(uow, user, id, Action.DELETE_DOCUMENT)
            await put_in_trash(
                uow, document, self._clock.now(), by=user.id, reason=TrashReason.DELETED
            )
            await uow.commit()


async def _manual(uow: UnitOfWork, before: Document, after: Document) -> frozenset[TagId]:
    """The tags added or removed between `before` and `after` that are set by hand only."""
    manual = set()
    for id in before.tag_ids ^ after.tag_ids:
        tag = await uow.tags.find(id)
        if tag is not None and tag.assignment is Assignment.MANUAL:
            manual.add(id)
    return frozenset(manual)


async def _by_resubmission(uow: UnitOfWork) -> frozenset[RuleId]:
    """The rules whose reviews "later" ends: by the date `resubmission`, of every space,
    switched off too (`resubmission_rules`)."""
    every = await uow.rules.list_for(spaces=None, include_global=True)
    return frozenset(rule.id for rule in resubmission_rules(every))


async def _save(uow: UnitOfWork, document: Document) -> None:
    await uow.documents.update(document)
    await uow.outbox.add(document.pull_events())


def _held(tree: TagTree, members: Iterable[tuple[Iterable[TagId], int]]) -> dict[TagId, int]:
    """As `TagTree.holders`, for members counted together: each set of tags (a contact's groups,
    a type's, a topic) with how many documents have it, each document once per tag."""
    counts: dict[TagId, int] = {}
    for tags, count in members:
        for id in tree.with_ancestors(tags):
            counts[id] = counts.get(id, 0) + count
    return counts
