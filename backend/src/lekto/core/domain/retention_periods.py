"""The periods of retention at types, type groups and document tags (`RetentionPeriod`), and
the retention date they give a document (`retained`, `.knowledge/plans/retention.md`).

- A period is the date building block of the trigger `date` (`DateTrigger`: a base date of the
  document, shifted, then to the end of a month, quarter or year), or "never": kept for good.
  Its bases are the document date, the day it was added and a date or period field; a source
  whose base the document lacks gives no date.
- A type group or a document tag without a period takes the one of the nearest tag above it.
- Of every source, the latest date holds; "never" beats every date. A date set by hand beats
  every source, an earlier one too (`Document.retention`).
- The date comes when a document is done (green, out of processing); until then it keeps the
  one it had (`services.retention`).
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldValue
from lekto.core.domain.ids import DocumentId, DocumentTypeId, FieldId, TagId
from lekto.core.domain.json_value import JsonObject, JsonValue, require_object
from lekto.core.domain.master_data import DocumentType, Tag, TagScope
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.rules_json import date_trigger_from_json, date_trigger_to_json
from lekto.core.domain.tag_tree import TagTree

PERIOD_BASES = frozenset({DateBase.DOCUMENT_DATE, DateBase.ADDED, DateBase.FIELD})
"""The base dates a period counts from."""


@dataclass(frozen=True)
class RetentionPeriod:
    """A period of retention at a type, a type group or a document tag: from a date of the
    document (`block`), or never (`block` None): kept for good."""

    block: DateTrigger | None = None

    def __post_init__(self) -> None:
        if self.block is not None and self.block.base not in PERIOD_BASES:
            raise ValidationError(
                f"a retention period counts from the document date, the day it was added or a "
                f"field, not from {self.block.base}"
            )

    @classmethod
    def never(cls) -> Self:
        return cls(None)

    @property
    def kept_for_good(self) -> bool:
        return self.block is None

    @property
    def field_id(self) -> FieldId | None:
        """The field the period counts from, if any."""
        return None if self.block is None else self.block.field_id

    def until(
        self,
        document_date: date | None,
        fields: Mapping[FieldId, object],
        added: datetime,
        zone: ZoneInfo,
    ) -> date | None:
        """The day a document with these values is kept until: `KEPT_FOR_GOOD` for "never" (or
        a day beyond the calendar); None if it lacks the base date. `zone`: the time zone of
        `TZ`, in which the base `added` is a day."""
        if self.block is None:
            return KEPT_FOR_GOOD
        base = self.block.base_of(document_date, fields, added, zone)
        if base is None:
            return None
        reached = self.block.reached(base)
        if reached is None:  # beyond the calendar: later than any day, or earlier
            shift = self.block.shift
            return KEPT_FOR_GOOD if shift is not None and shift.count > 0 else None
        return reached


@dataclass(frozen=True)
class RetentionSource:
    """A type, type group or tag with a period that holds for a document."""

    origin: RetentionOrigin
    id: UUID
    period: RetentionPeriod


class Retainable(Protocol):
    """What of a document its retention date is computed from (`retained`): a `Document`, or
    its `RetentionBasis`."""

    @property
    def document_type_id(self) -> DocumentTypeId | None: ...

    @property
    def tag_ids(self) -> Collection[TagId]: ...

    @property
    def document_date(self) -> date | None: ...

    @property
    def fields(self) -> Mapping[FieldId, object]: ...

    @property
    def created_at(self) -> datetime: ...


@dataclass(frozen=True)
class RetentionBasis:
    """What a document's retention date is computed from, read without the document
    (`DocumentRepository.retention_bases`): its type, tags and document date, the values of the
    fields periods count from, when it came in; and what the outlook of a period asks besides:
    whether it is done (`Document.done`) and whether a person set its date."""

    id: DocumentId
    document_type_id: DocumentTypeId | None
    tag_ids: frozenset[TagId]
    document_date: date | None
    fields: Mapping[FieldId, FieldValue]
    created_at: datetime
    done: bool
    by_hand: bool


def sources(
    document_type: DocumentType | None,
    tag_ids: Iterable[TagId],
    tree: TagTree,
) -> list[RetentionSource]:
    """The periods that hold for a document of `document_type` with the tags `tag_ids`: the
    type's, those of its groups and of its document tags, each group or tag without one taking
    the nearest above it; each source once, in that order."""
    found: dict[tuple[RetentionOrigin, UUID], RetentionSource] = {}
    if document_type is not None:
        if document_type.retention is not None:
            source = RetentionSource(
                RetentionOrigin.DOCUMENT_TYPE, document_type.id, document_type.retention
            )
            found[(source.origin, source.id)] = source
        for group in sorted(document_type.group_ids):
            _add(found, RetentionOrigin.DOCUMENT_TYPE_GROUP, held_by(tree, group))
    for tag in sorted(tag_ids):
        if tag in tree and tree.get(tag).scope is TagScope.DOCUMENT:
            _add(found, RetentionOrigin.TAG, held_by(tree, tag))
    return list(found.values())


def held_by(tree: TagTree, id: TagId) -> Tag | None:
    """The tag whose period holds for `id`: it, or the nearest above it with one; None if none
    has one (or `id` does not exist)."""
    if id not in tree:
        return None
    for tag in [tree.get(id), *tree.ancestors(id)]:  # its parent first
        if tag.retention is not None:
            return tag
    return None


def _add(
    found: dict[tuple[RetentionOrigin, UUID], RetentionSource],
    origin: RetentionOrigin,
    tag: Tag | None,
) -> None:
    if tag is not None and tag.retention is not None:
        found.setdefault((origin, tag.id), RetentionSource(origin, tag.id, tag.retention))


def retained(
    candidates: Iterable[RetentionSource],
    document_date: date | None,
    fields: Mapping[FieldId, object],
    added: datetime,
    zone: ZoneInfo,
) -> Retention | None:
    """The retention date the sources give a document with these values: the latest of them,
    of equal ones the first source; None if none gives one."""
    best: Retention | None = None
    for source in candidates:
        until = source.period.until(document_date, fields, added, zone)
        if until is not None and (best is None or until > best.until):
            best = Retention(until=until, origin=source.origin, source_id=source.id)
    return best


# --- JSON -------------------------------------------------------------------------------------


def period_to_json(period: RetentionPeriod) -> JsonObject:
    """`{"never": true}`, or the block as the trigger `date` writes it (`rules_json`)."""
    if period.block is None:
        return {"never": True}
    return date_trigger_to_json(period.block)


def period_from_json(data: JsonValue, where: str = "retention") -> RetentionPeriod:
    """ValidationError, naming the place, if `data` is no period."""
    object_ = require_object(data, where)
    if "never" in object_:
        if object_ != {"never": True}:
            raise ValidationError(f"{where}: 'never' stands alone and is true")
        return RetentionPeriod.never()
    block = date_trigger_from_json(object_, where)
    try:
        return RetentionPeriod(block)
    except ValidationError as error:
        raise ValidationError(f"{where}.base: {error}") from None
