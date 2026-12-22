"""What each criterion of `DocumentFilter` and each `SortKey` means, as a table: a small library
of documents (`LIBRARY`) and the names each filter or order finds in it (`ROWS`). The contracts
of the repository and of the search index play the same rows; what the index does otherwise
stands at the row (`Otherwise`). `tests/unit/test_document_queries.py` checks that no criterion
and no order is left out.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactCriterion,
    FactOrigin,
    FactState,
    fact_tokens,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.fields import FieldDefinition, FieldType, FieldValue, Money
from lekto.core.domain.filters import Without
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
    new_id,
    short_id,
)
from lekto.core.domain.master_data import Contact, DocumentType, Tag, TagScope
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Lane, Node, NodeResult
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.rules import Condition, ConditionField, Operator
from lekto.core.domain.search import IndexDocument
from lekto.core.ports.repository import (
    Check,
    DocumentFilter,
    DocumentOrder,
    Expiry,
    InboxCriterion,
    Resubmitted,
    SortKey,
    Within,
    field_dates,
)
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import FAILED, NOW, UNCERTAIN

# --- the library --------------------------------------------------------------------------------

OWNER = UserId(new_id())
HOME, SHARED = SpaceId(new_id()), SpaceId(new_id())
NORD, SUED = ContactId(new_id()), ContactId(new_id())
INVOICE, CONTRACT = DocumentTypeId(new_id()), DocumentTypeId(new_id())
TAX, PAID = TagId(new_id()), TagId(new_id())
INSURANCE, HEALTH, WORK = TagId(new_id()), TagId(new_id()), TagId(new_id())
INSURER, EMPLOYER, BILLS = TagId(new_id()), TagId(new_id()), TagId(new_id())
TERM, DUE, TOTAL, NOTE = (FieldId(new_id()) for _ in range(4))
UNKNOWN = new_id()
"""The id of nothing."""

TEXT = "Rechnung"
"""A word that stands in the text of every document."""

CONTACT_GROUPS = {NORD: frozenset({INSURER, EMPLOYER}), SUED: frozenset({EMPLOYER})}
TYPE_GROUPS = {INVOICE: frozenset({BILLS})}
ABOVE = {HEALTH: INSURANCE}
"""The topic above a topic."""
FIELDS = {
    TERM: FieldType.PERIOD,
    DUE: FieldType.DATE,
    TOTAL: FieldType.AMOUNT,
    NOTE: FieldType.TEXT,
}


@dataclass(frozen=True, kw_only=True)
class Traits:
    """What the filters and orders look at of a document; its name is its title."""

    came_in: datetime
    space: SpaceId = HOME
    lane: Lane | None = Lane.GREEN
    contact: ContactId | None = None
    type: DocumentTypeId | None = None
    topic: TagId | None = None
    tags: frozenset[TagId] = frozenset()
    dated: date | None = None
    fields: dict[FieldId, FieldValue] = field(default_factory=dict)
    facts: tuple[DocumentFact, ...] = ()
    confirmed: bool = False
    space_confirmed: bool = False
    seen: bool = False  # by the owner, since it became new
    resubmission: bool = False
    retain_until: date | None = None
    hidden: bool = False


def _fact(kind: IdentifierKind, value: str, *, rejected: bool = False) -> DocumentFact:
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.PATTERN}),
        position=0,
        state=FactState.REJECTED if rejected else FactState.FOUND,
    )


LIBRARY = {  # in the order they reached Lekto, which is not the order they came in
    "Ärztebrief": Traits(
        came_in=datetime(2026, 5, 1, 9, tzinfo=UTC),
        contact=NORD,
        type=INVOICE,
        topic=HEALTH,
        tags=frozenset({TAX, PAID}),
        dated=date(2026, 3, 1),
        fields={
            TERM: Period.month(2026, 9),
            DUE: date(2026, 12, 31),
            TOTAL: Money(Decimal("100"), "EUR"),
        },
        facts=(
            _fact(IdentifierKind.INVOICE_NUMBER, "R20260815"),
            _fact(IdentifierKind.ORDER_NUMBER, "4711"),
        ),
        confirmed=True,
        resubmission=True,
        retain_until=date(2026, 3, 15),
    ),
    "arzt": Traits(
        came_in=datetime(2026, 7, 1, 9, tzinfo=UTC),
        lane=Lane.YELLOW,
        contact=SUED,
        topic=WORK,
        tags=frozenset({TAX}),
        dated=date(2026, 3, 31),
        fields={
            TERM: Period.quarter(2026, 3),
            DUE: date(2026, 10, 1),
            TOTAL: Money(Decimal("9.50"), "EUR"),
        },
        facts=(_fact(IdentifierKind.INVOICE_NUMBER, "R20260815"),),
        space_confirmed=True,
        retain_until=date(2026, 3, 16),
    ),
    "Zahnarzt": Traits(
        came_in=datetime(2026, 6, 15, 9, tzinfo=UTC),
        lane=None,
        facts=(_fact(IdentifierKind.INVOICE_NUMBER, "R20260815", rejected=True),),
    ),
    "bank": Traits(
        came_in=datetime(2023, 1, 2, 8, 30, tzinfo=UTC),
        space=SHARED,
        type=CONTRACT,
        tags=frozenset({PAID}),
        dated=date(2025, 12, 24),
        fields={
            TERM: Period.year(2025),
            DUE: date(2027, 1, 1),
            TOTAL: Money(Decimal("10.00"), "EUR"),
            NOTE: "2026-09",
        },
        confirmed=True,
        seen=True,
        resubmission=True,
        retain_until=KEPT_FOR_GOOD,
    ),
    "Abrechnung": Traits(
        came_in=datetime(2026, 9, 1, 7, tzinfo=UTC),
        space=SHARED,
        lane=Lane.RED,
        contact=SUED,
        type=INVOICE,
        fields={TERM: Period.month(2025, 1), TOTAL: Money(Decimal("10"), "USD")},
        hidden=True,
    ),
    "Beleg": Traits(  # came in with, and dated as, the first one
        came_in=datetime(2026, 5, 1, 9, tzinfo=UTC),
        lane=None,
        dated=date(2026, 3, 1),
        fields={DUE: date(2026, 10, 1)},
    ),
}

IDS = dict(zip(LIBRARY, sorted(DocumentId(new_id()) for _ in LIBRARY), strict=True))
"""The id of each document; they grow in the order the documents reached Lekto."""


def names(found: Iterable[DocumentId]) -> tuple[str, ...]:
    """The names of the documents found, in their order."""
    by_id = {id: name for name, id in IDS.items()}
    return tuple(by_id[id] for id in found)


def _above(topic: TagId | None) -> tuple[TagId, ...]:
    """A topic and those above it, as the index holds them."""
    return () if topic is None else (topic, *_above(ABOVE.get(topic)))


_RESULTS: dict[Lane | None, dict[Node, NodeResult]] = {
    Lane.GREEN: {},
    Lane.YELLOW: {Node.JUDGE: UNCERTAIN},
    Lane.RED: {Node.OCR: FAILED},
}


def _document(name: str, traits: Traits, definitions: dict[FieldId, FieldDefinition]) -> Document:
    document = builders.document(OWNER, traits.space)
    document.id = IDS[name]
    if traits.lane is not None:
        builders.run_pipeline(document, _RESULTS[traits.lane])
    changes = DocumentChanges(
        title=name,
        contact_id=traits.contact,
        document_type_id=traits.type,
        topic_id=traits.topic,
        tag_ids=traits.tags,
        document_date=traits.dated,
        fields=dict(traits.fields),
        created_at=traits.came_in,
    )
    document.apply_changes(changes, definitions, NOW)
    if traits.confirmed:
        document.mark_confirmed(NOW)
    if traits.space_confirmed:
        document.confirm_space(NOW)
    if traits.resubmission:
        document.resubmit(Resubmission(day=date(2026, 11, 1), at=NOW, by=OWNER), NOW)
    if traits.retain_until is not None:
        document.set_retention(
            Retention(until=traits.retain_until, origin=RetentionOrigin.MANUAL, by=OWNER, at=NOW),
            NOW,
        )
    if traits.hidden:
        document.hide(Hidden(at=NOW, by=OWNER))
    document.pull_events()
    assert document.lane is traits.lane
    return document


async def store_library(uow_factory: UnitOfWorkFactory) -> None:
    """The library in the repositories: `OWNER` edits both spaces."""
    owner = replace(builders.user(), id=OWNER)
    definitions = {
        id: replace(FieldDefinition.create(name=type.value, data_type=type, now=NOW), id=id)
        for id, type in FIELDS.items()
    }
    tags = {
        **{TAX: ("Tax", TagScope.DOCUMENT), PAID: ("Paid", TagScope.DOCUMENT)},
        **{INSURANCE: ("Insurance", TagScope.TOPIC), HEALTH: ("Health", TagScope.TOPIC)},
        **{WORK: ("Work", TagScope.TOPIC), INSURER: ("Insurer", TagScope.CONTACT)},
        **{EMPLOYER: ("Employer", TagScope.CONTACT), BILLS: ("Bills", TagScope.DOCUMENT_TYPE)},
    }
    async with uow_factory() as uow:
        await uow.users.add(owner)
        await uow.spaces.add(replace(builders.personal_space(owner), id=HOME))
        await uow.spaces.add(replace(builders.space(owner), id=SHARED))
        for tag, (name, scope) in tags.items():
            created = Tag.create(name=name, now=NOW, scope=scope)
            await uow.tags.add(replace(created, id=tag, parent_id=ABOVE.get(tag)))
        for contact, name in ((NORD, "Nord"), (SUED, "Süd")):
            made = Contact.create(name=name, now=NOW, topic_ids=[HEALTH, WORK])
            made.set_groups(CONTACT_GROUPS[contact])
            await uow.contacts.add(replace(made, id=contact))
        for type, name in ((INVOICE, "Invoice"), (CONTRACT, "Contract")):
            kind = DocumentType.create(name=name, now=NOW)
            kind.set_groups(TYPE_GROUPS.get(type, frozenset()))
            await uow.document_types.add(replace(kind, id=type))
        for definition in definitions.values():
            await uow.fields.add(definition)
        for name, traits in LIBRARY.items():
            await uow.documents.add(_document(name, traits, definitions))
        for name, traits in LIBRARY.items():
            read = [replace(fact, state=FactState.FOUND) for fact in traits.facts]
            await uow.document_facts.replace_found(IDS[name], read)
            for fact in traits.facts:
                if fact.state is FactState.REJECTED:
                    await uow.document_facts.decide(IDS[name], fact)
            if traits.seen:
                await uow.inbox.mark_seen(OWNER, IDS[name], NOW)
        await uow.commit()


def library_entries() -> list[IndexDocument]:
    """The library as the index holds it: topics with those above them, the groups of a
    document's contact and type, the facts none rejected."""
    return [
        builders.index_document(
            id=IDS[name],
            space_id=traits.space,
            lane=traits.lane,
            title=name,
            text=TEXT,
            contact_id=traits.contact,
            document_type_id=traits.type,
            tag_ids=tuple(traits.tags),
            contact_group_ids=tuple(_groups(CONTACT_GROUPS, traits.contact)),
            document_type_group_ids=tuple(_groups(TYPE_GROUPS, traits.type)),
            topic_ids=_above(traits.topic),
            field_ids=tuple(traits.fields),
            field_dates=tuple(field_dates(traits.fields).items()),
            facts=tuple(sorted(fact_tokens(traits.facts))),
            document_date=traits.dated,
            created_at=traits.came_in,
            confirmed=traits.confirmed,
            hidden=traits.hidden,
            retain_until=traits.retain_until,
        )
        for name, traits in LIBRARY.items()
    ]


def _groups[T](groups: dict[T, frozenset[TagId]], of: T | None) -> frozenset[TagId]:
    return frozenset() if of is None else groups.get(of, frozenset())


# --- the rows -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Otherwise:
    """Why the search index does not answer a row as the repository does, and what it finds
    (None: it is not asked the row)."""

    reason: str
    finds: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Row:
    """What a filter finds of the library (`finds`): in the order asked for, any order without
    one; None: it is refused, as the core has to prepare it first (`ValueError`)."""

    name: str
    finds: tuple[str, ...] | None
    filter: DocumentFilter = field(default_factory=DocumentFilter)
    order: DocumentOrder | None = None
    index: Otherwise | None = None


DATABASE = Otherwise("not in the index: the search asks the database (`beyond_index`)")
NO_SEARCH = Otherwise("not in the index, and no search asks for it")
UNPREPARED = Otherwise("the core prepares it before it asks the index")
TIES = Otherwise("ties go by relevance in the index, by id in the repository")
NO_VALUES = Otherwise("the index holds no value of a field to sort by; the search refuses it")
WITH_ABOVE = Otherwise("the index holds a topic with those above it", finds=("Ärztebrief",))

EVERY = tuple(LIBRARY)
PROCESSED = DocumentFilter(lanes=frozenset({Lane.GREEN, Lane.YELLOW, Lane.RED}))
"""The four documents that share neither a date nor the moment they came in."""


def others(*left_out: str) -> tuple[str, ...]:
    """Every document but these."""
    assert set(left_out) <= set(EVERY)
    return tuple(name for name in EVERY if name not in left_out)


def _some[T](*values: T) -> frozenset[T]:
    return frozenset(values)


def _within(field: FieldId, start: date, end: date) -> DocumentFilter:
    return DocumentFilter(field=field, field_values=Period(start, end))


def _dated(start: date, end: date) -> DocumentFilter:
    return DocumentFilter(document_dates=Period(start, end))


def _facts(*criteria: FactCriterion) -> DocumentFilter:
    return DocumentFilter(facts=criteria)


def _expiry(day: date, *, expired: bool = True) -> DocumentFilter:
    return DocumentFilter(expiry=Expiry(day, expired))


def _resubmission(set: bool, spaces: Collection[SpaceId] | None = None) -> DocumentFilter:
    seen = None if spaces is None else frozenset(spaces)
    return DocumentFilter(resubmission=Resubmitted(set, seen))


def _by(key: SortKey, *, ascending: bool = False, field: FieldId | None = None) -> DocumentOrder:
    return DocumentOrder(key, ascending=ascending, field=field)


_INVOICE_NUMBER, _ORDER_NUMBER = IdentifierKind.INVOICE_NUMBER, IdentifierKind.ORDER_NUMBER
_OVER_FIFTY = Condition(
    field=ConditionField.FIELD,
    op=Operator.GT,
    value={"amount": "50.00", "currency": "EUR"},
    field_id=TOTAL,
)
_TOTAL = replace(
    FieldDefinition.create(name="Total", data_type=FieldType.AMOUNT, now=NOW), id=TOTAL
)

ROWS = (
    Row("no criterion", EVERY),
    # Contact, type, topic, tags: one of several values; each set of tags.
    Row("a contact", ("Ärztebrief",), DocumentFilter(contacts=_some(NORD))),
    Row(
        "one of two contacts",
        ("Ärztebrief", "arzt", "Abrechnung"),
        DocumentFilter(contacts=_some(NORD, SUED)),
    ),
    Row(
        "a contact or an unknown one",
        ("Ärztebrief",),
        DocumentFilter(contacts=_some(NORD, ContactId(UNKNOWN))),
    ),
    Row("an unknown contact", (), DocumentFilter(contacts=_some(ContactId(UNKNOWN)))),
    Row("a type", ("Ärztebrief", "Abrechnung"), DocumentFilter(document_types=_some(INVOICE))),
    Row(
        "one of two types",
        ("Ärztebrief", "bank", "Abrechnung"),
        DocumentFilter(document_types=_some(INVOICE, CONTRACT)),
    ),
    Row("a topic", ("arzt",), DocumentFilter(topics=_some(WORK))),
    Row(
        "a topic with those below it",
        ("Ärztebrief",),
        DocumentFilter(topics=_some(INSURANCE, HEALTH)),
    ),
    Row("one of two topics", ("Ärztebrief", "arzt"), DocumentFilter(topics=_some(HEALTH, WORK))),
    Row(
        "a topic above that of a document, alone",
        (),
        DocumentFilter(topics=_some(INSURANCE)),
        index=WITH_ABOVE,
    ),
    Row("an unknown topic", (), DocumentFilter(topics=_some(TagId(UNKNOWN)))),
    Row("a tag", ("Ärztebrief", "arzt"), DocumentFilter(tags=(_some(TAX),))),
    Row("two tags", ("Ärztebrief",), DocumentFilter(tags=(_some(TAX), _some(PAID)))),
    Row(
        "one of two tags",
        ("Ärztebrief", "arzt", "bank"),
        DocumentFilter(tags=(_some(TAX, PAID),)),
    ),
    Row(
        "a tag or an unknown one",
        ("Ärztebrief", "bank"),
        DocumentFilter(tags=(_some(PAID, TagId(UNKNOWN)),)),
    ),
    Row("a contact group", ("Ärztebrief",), DocumentFilter(contact_groups=(_some(INSURER),))),
    Row(
        "a contact group of two contacts",
        ("Ärztebrief", "arzt", "Abrechnung"),
        DocumentFilter(contact_groups=(_some(EMPLOYER),)),
    ),
    Row(
        "one of two contact groups",
        ("Ärztebrief", "arzt", "Abrechnung"),
        DocumentFilter(contact_groups=(_some(INSURER, EMPLOYER),)),
    ),
    Row(
        "two contact groups",
        ("Ärztebrief",),
        DocumentFilter(contact_groups=(_some(INSURER), _some(EMPLOYER))),
    ),
    Row(
        "a type group",
        ("Ärztebrief", "Abrechnung"),
        DocumentFilter(document_type_groups=(_some(BILLS),)),
    ),
    Row(
        "a contact group among the type groups",
        (),
        DocumentFilter(document_type_groups=(_some(EMPLOYER),)),
    ),
    # Space, lane, what a person confirmed.
    Row("a space", ("bank", "Abrechnung"), DocumentFilter(spaces=_some(SHARED))),
    Row("one of two spaces", EVERY, DocumentFilter(spaces=_some(HOME, SHARED))),
    Row("a lane", ("arzt",), DocumentFilter(lanes=_some(Lane.YELLOW))),
    Row(
        "one of two lanes",
        ("Ärztebrief", "arzt", "bank"),
        DocumentFilter(lanes=_some(Lane.GREEN, Lane.YELLOW)),
    ),
    Row("in processing", ("Zahnarzt", "Beleg"), DocumentFilter(lanes=_some(None))),
    Row(
        "in processing or red",
        ("Zahnarzt", "Abrechnung", "Beleg"),
        DocumentFilter(lanes=_some(None, Lane.RED)),
    ),
    Row("no lane at all", (), DocumentFilter(lanes=frozenset())),
    Row("confirmed", ("Ärztebrief", "bank"), DocumentFilter(confirmed=True)),
    Row("not confirmed", others("Ärztebrief", "bank"), DocumentFilter(confirmed=False)),
    Row(
        "labelled: the metadata confirmed or the space decided",
        ("Ärztebrief", "arzt", "bank"),
        DocumentFilter(labelled=True),
        index=NO_SEARCH,
    ),
    Row(
        "not labelled",
        ("Zahnarzt", "Abrechnung", "Beleg"),
        DocumentFilter(labelled=False),
        index=NO_SEARCH,
    ),
    Row(
        "dated: with contact, type and date, not two of them",
        ("Ärztebrief",),
        DocumentFilter(dated=True),
        index=NO_SEARCH,
    ),
    # A field with a value; a period shares a day with the one asked for, a date lies in it, both
    # days included; a value of another type, or of another field, never matches.
    Row("a value of a field", ("bank",), DocumentFilter(field=NOTE)),
    Row("a value of a date field", others("Zahnarzt", "Abrechnung"), DocumentFilter(field=DUE)),
    Row(
        "a period with a day",
        ("Ärztebrief", "arzt"),
        _within(TERM, date(2026, 9, 15), date(2026, 9, 15)),
    ),
    Row(
        "a period within two months", ("arzt",), _within(TERM, date(2026, 7, 1), date(2026, 8, 31))
    ),
    Row(
        "a period from its last day",
        ("Ärztebrief", "arzt"),
        _within(TERM, date(2026, 9, 30), date.max),
    ),
    Row("a period from the day after", (), _within(TERM, date(2026, 10, 1), date.max)),
    Row(
        "a period until its first day",
        ("bank", "Abrechnung"),
        _within(TERM, date.min, date(2025, 1, 1)),
    ),
    Row("a period until the day before", (), _within(TERM, date.min, date(2024, 12, 31))),
    Row(
        "a date in a quarter",
        ("Ärztebrief", "arzt", "Beleg"),
        _within(DUE, date(2026, 10, 1), date(2026, 12, 31)),
    ),
    Row(
        "a date until the day before the last",
        ("arzt", "Beleg"),
        _within(DUE, date.min, date(2026, 12, 30)),
    ),
    Row("a date where another field lies", (), _within(DUE, date(2025, 1, 1), date(2025, 12, 31))),
    Row("a text like a month", (), _within(NOTE, date(2026, 1, 1), date(2026, 12, 31))),
    # The document date, both days included; one without a date never.
    Row(
        "dated in a month, on its first and last day",
        ("Ärztebrief", "arzt", "Beleg"),
        _dated(date(2026, 3, 1), date(2026, 3, 31)),
    ),
    Row("dated between these days", (), _dated(date(2026, 3, 2), date(2026, 3, 30))),
    Row(
        "dated from a day on",
        ("Ärztebrief", "arzt", "bank", "Beleg"),
        _dated(date(2025, 12, 24), date.max),
    ),
    Row("dated until the day before", (), _dated(date.min, date(2025, 12, 23))),
    # Facts by kind and value or by kind alone; none a person rejected.
    Row("a fact", ("Ärztebrief", "arzt"), _facts(FactCriterion(_INVOICE_NUMBER, "R20260815"))),
    Row("a fact of a kind", ("Ärztebrief", "arzt"), _facts(FactCriterion(_INVOICE_NUMBER))),
    Row("a fact of another value", (), _facts(FactCriterion(_INVOICE_NUMBER, "R20260816"))),
    Row("a value of another kind", (), _facts(FactCriterion(_ORDER_NUMBER, "R20260815"))),
    Row(
        "two facts",
        ("Ärztebrief",),
        _facts(FactCriterion(_INVOICE_NUMBER), FactCriterion(_ORDER_NUMBER, "4711")),
    ),
    # Hidden, and expired on the day itself; kept for good never.
    Row("hidden", ("Abrechnung",), DocumentFilter(hidden=True)),
    Row("not hidden", others("Abrechnung"), DocumentFilter(hidden=False)),
    Row("expired on the day itself", ("Ärztebrief",), _expiry(date(2026, 3, 15))),
    Row("not expired", others("Ärztebrief"), _expiry(date(2026, 3, 15), expired=False)),
    Row("expired the day before", (), _expiry(date(2026, 3, 14))),
    Row("expired long after", ("Ärztebrief", "arzt"), _expiry(date(2100, 1, 1))),
    Row(
        "several criteria",
        ("Ärztebrief",),
        DocumentFilter(
            contact_groups=(_some(EMPLOYER),), document_types=_some(INVOICE), tags=(_some(PAID),)
        ),
    ),
    Row(
        "a tag in a space and a lane",
        ("arzt",),
        DocumentFilter(tags=(_some(TAX),), spaces=_some(HOME), lanes=_some(Lane.YELLOW)),
    ),
    # By id: a short id, the whole one, its last group; an end that is no document's finds none.
    Row(
        "ids",
        ("Ärztebrief", "arzt", "bank"),
        DocumentFilter(
            ids=_some(
                short_id(IDS["Ärztebrief"]), IDS["arzt"].hex, IDS["bank"].hex[-12:], "00000000"
            )
        ),
        index=NO_SEARCH,
    ),
    Row(
        "ids of a type",
        ("Ärztebrief",),
        DocumentFilter(
            ids=_some(IDS["Ärztebrief"].hex, IDS["bank"].hex), document_types=_some(INVOICE)
        ),
        index=NO_SEARCH,
    ),
    # Values left out, and documents without one.
    Row(
        "not a contact",
        others("Ärztebrief"),
        DocumentFilter(not_contacts=_some(NORD)),
        index=DATABASE,
    ),
    Row(
        "without a contact",
        ("Zahnarzt", "bank", "Beleg"),
        DocumentFilter(without=_some(Without.CONTACT)),
        index=DATABASE,
    ),
    Row(
        "a contact or none",
        ("Ärztebrief", "Zahnarzt", "bank", "Beleg"),
        DocumentFilter(contacts=_some(NORD), without=_some(Without.CONTACT)),
        index=DATABASE,
    ),
    Row(
        "not a type",
        others("Ärztebrief", "Abrechnung"),
        DocumentFilter(not_document_types=_some(INVOICE)),
        index=DATABASE,
    ),
    Row(
        "a type or none",
        others("bank"),
        DocumentFilter(document_types=_some(INVOICE), without=_some(Without.DOCUMENT_TYPE)),
        index=DATABASE,
    ),
    Row(
        "not a topic",
        others("Ärztebrief"),
        DocumentFilter(not_topics=_some(HEALTH)),
        index=DATABASE,
    ),
    Row(
        "without a topic",
        others("Ärztebrief", "arzt"),
        DocumentFilter(without=_some(Without.TOPIC)),
        index=DATABASE,
    ),
    Row(
        "a topic or none",
        others("Ärztebrief"),
        DocumentFilter(topics=_some(WORK), without=_some(Without.TOPIC)),
        index=DATABASE,
    ),
    Row(
        "not a space",
        ("bank", "Abrechnung"),
        DocumentFilter(not_spaces=_some(HOME)),
        index=DATABASE,
    ),
    Row(
        "not a tag",
        others("Ärztebrief", "bank"),
        DocumentFilter(not_tags=_some(PAID)),
        index=DATABASE,
    ),
    Row(
        "a tag without another",
        ("arzt",),
        DocumentFilter(tags=(_some(TAX),), not_tags=_some(PAID)),
        index=DATABASE,
    ),
    Row(
        "without a tag",
        ("Zahnarzt", "Abrechnung", "Beleg"),
        DocumentFilter(without=_some(Without.TAGS)),
        index=DATABASE,
    ),
    Row(
        "a tag or none",
        others("arzt"),
        DocumentFilter(tags=(_some(PAID),), without=_some(Without.TAGS)),
        index=DATABASE,
    ),
    Row(
        "not a contact group",
        others("Ärztebrief"),
        DocumentFilter(not_contact_groups=_some(INSURER)),
        index=DATABASE,
    ),
    Row(
        "not a contact group of two contacts",
        ("Zahnarzt", "bank", "Beleg"),
        DocumentFilter(not_contact_groups=_some(EMPLOYER)),
        index=DATABASE,
    ),
    Row(
        "not a type group",
        others("Ärztebrief", "Abrechnung"),
        DocumentFilter(not_document_type_groups=_some(BILLS)),
        index=DATABASE,
    ),
    # The inbox: in processing, to review, to repair, or new and not seen since.
    Row(
        "open in the inbox",
        others("bank"),
        DocumentFilter(inbox=InboxCriterion(OWNER, everyone=False, open=True)),
        index=DATABASE,
    ),
    Row(
        "not open in the inbox",
        ("bank",),
        DocumentFilter(inbox=InboxCriterion(OWNER, everyone=False, open=False)),
        index=DATABASE,
    ),
    # A resubmission counts only in the spaces the caller edits.
    Row("a resubmission", ("Ärztebrief", "bank"), _resubmission(True), index=DATABASE),
    Row("a resubmission in a space", ("Ärztebrief",), _resubmission(True, [HOME]), index=DATABASE),
    Row("a resubmission in no space", (), _resubmission(True, []), index=DATABASE),
    Row("no resubmission", others("Ärztebrief", "bank"), _resubmission(False), index=DATABASE),
    Row(
        "no resubmission in a space",
        others("Ärztebrief"),
        _resubmission(False, [HOME]),
        index=DATABASE,
    ),
    Row("no resubmission in no space", EVERY, _resubmission(False, []), index=DATABASE),
    # Conditions, ready to ask; the repositories' contract asks each of them.
    Row(
        "a condition",
        ("Ärztebrief",),
        DocumentFilter(
            checks=Group(mode="all", items=(Check(condition=_OVER_FIFTY, field=_TOTAL),))
        ),
        index=DATABASE,
    ),
    Row(
        "outside a lens",
        others("Ärztebrief"),
        DocumentFilter(
            checks=Group(
                mode="all",
                items=(Within(filter=DocumentFilter(contacts=_some(NORD)), inside=False),),
            )
        ),
        index=DATABASE,
    ),
    Row(
        "conditions as a person writes them",
        None,
        DocumentFilter(conditions=Group(mode="all", items=(_OVER_FIFTY,))),
        index=UNPREPARED,
    ),
    Row("expired, not prepared", None, DocumentFilter(expired=True), index=UNPREPARED),
    Row("resubmitted, not prepared", None, DocumentFilter(resubmitted=True), index=UNPREPARED),
    # By when they reached Lekto: their ids, whatever date they carry.
    Row("the newest arrival first", EVERY[::-1], order=_by(SortKey.ARRIVAL)),
    Row("the oldest arrival first", EVERY, order=_by(SortKey.ARRIVAL, ascending=True)),
    # By when they came in.
    Row(
        "the last to come in first",
        ("Abrechnung", "arzt", "Ärztebrief", "bank"),
        PROCESSED,
        _by(SortKey.CREATED),
    ),
    Row(
        "the first to come in first",
        ("bank", "Ärztebrief", "arzt", "Abrechnung"),
        PROCESSED,
        _by(SortKey.CREATED, ascending=True),
    ),
    Row(
        "the last to come in first, two at once",
        ("Abrechnung", "arzt", "Zahnarzt", "Beleg", "Ärztebrief", "bank"),
        order=_by(SortKey.CREATED),
        index=TIES,
    ),
    Row(
        "the first to come in first, two at once",
        ("bank", "Ärztebrief", "Beleg", "Zahnarzt", "arzt", "Abrechnung"),
        order=_by(SortKey.CREATED, ascending=True),
        index=TIES,
    ),
    # By document date; without one last in both directions.
    Row(
        "the newest date first",
        ("arzt", "Ärztebrief", "bank", "Abrechnung"),
        PROCESSED,
        _by(SortKey.DOCUMENT_DATE),
    ),
    Row(
        "the oldest date first",
        ("bank", "Ärztebrief", "arzt", "Abrechnung"),
        PROCESSED,
        _by(SortKey.DOCUMENT_DATE, ascending=True),
    ),
    Row(
        "the newest date first, two of one day and two of none",
        ("arzt", "Beleg", "Ärztebrief", "bank", "Abrechnung", "Zahnarzt"),
        order=_by(SortKey.DOCUMENT_DATE),
        index=TIES,
    ),
    Row(
        "the oldest date first, two of one day and two of none",
        ("bank", "Ärztebrief", "Beleg", "arzt", "Zahnarzt", "Abrechnung"),
        order=_by(SortKey.DOCUMENT_DATE, ascending=True),
        index=TIES,
    ),
    # By title: case and accents aside.
    Row(
        "titles from A",
        ("Abrechnung", "arzt", "Ärztebrief", "bank", "Beleg", "Zahnarzt"),
        order=_by(SortKey.TITLE, ascending=True),
    ),
    Row(
        "titles from Z",
        ("Zahnarzt", "Beleg", "bank", "Ärztebrief", "arzt", "Abrechnung"),
        order=_by(SortKey.TITLE),
    ),
    # By the value of a field; without one last in both directions, ties by id the same way.
    Row(
        "the first date of a field first",
        ("arzt", "Beleg", "Ärztebrief", "bank", "Zahnarzt", "Abrechnung"),
        order=_by(SortKey.FIELD, ascending=True, field=DUE),
        index=NO_VALUES,
    ),
    Row(
        "the last date of a field first",
        ("bank", "Ärztebrief", "Beleg", "arzt", "Abrechnung", "Zahnarzt"),
        order=_by(SortKey.FIELD, field=DUE),
        index=NO_VALUES,
    ),
    # Amounts by value, whatever the currency; 9.50 before 10 before 100, not as text.
    Row(
        "the smallest amount first",
        ("arzt", "bank", "Abrechnung", "Ärztebrief", "Zahnarzt", "Beleg"),
        order=_by(SortKey.FIELD, ascending=True, field=TOTAL),
        index=NO_VALUES,
    ),
    Row(
        "the largest amount first",
        ("Ärztebrief", "Abrechnung", "bank", "arzt", "Beleg", "Zahnarzt"),
        order=_by(SortKey.FIELD, field=TOTAL),
        index=NO_VALUES,
    ),
    # Periods by their first day: January 2025 and the year 2025 tie.
    Row(
        "the first period first",
        ("bank", "Abrechnung", "arzt", "Ärztebrief", "Zahnarzt", "Beleg"),
        order=_by(SortKey.FIELD, ascending=True, field=TERM),
        index=NO_VALUES,
    ),
    Row(
        "the last period first",
        ("Ärztebrief", "arzt", "Abrechnung", "bank", "Beleg", "Zahnarzt"),
        order=_by(SortKey.FIELD, field=TERM),
        index=NO_VALUES,
    ),
)
