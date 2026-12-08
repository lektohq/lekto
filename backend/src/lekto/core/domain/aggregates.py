"""Counting and summing over many documents (decision 7 of
`.knowledge/decisions/2026-11-01-mcp.md`, `.knowledge/decisions/2026-12-07-field-bulk-and-sums.md`).

A field's values are added up exactly, an amount per currency (amounts in different currencies
are never added), a number as it is (`add_up`): over all documents of a filter by the repository
(`sum_fields`), over documents in hand here (`aggregate`). Documents are grouped by a key of
theirs, each group with how many and its sums. By the document date's year or month, the groups
come in the order of time and undated ones last; by contact, type, topic or tag, the largest
first. A document with several tags counts in the group of each, one without a value in the
group None.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, Context, Decimal, Inexact
from enum import StrEnum
from uuid import UUID

from lekto.core.domain.documents import Document
from lekto.core.domain.fields import Money
from lekto.core.domain.ids import FieldId


@dataclass(frozen=True)
class FieldSum:
    """The sum of a field's values over documents, of an amount per currency (a number:
    `currency` None), and how many `documents` hold a value."""

    field: FieldId
    currency: str | None
    total: Decimal
    documents: int


_EXACT = Context(prec=MAX_PREC, Emax=MAX_EMAX, Emin=MIN_EMIN, traps=[Inexact])
"""A decimal context that never rounds: a sum that cannot be exact raises `Inexact`."""

type Summand = tuple[FieldId, str | None, Decimal]
"""A value to add up: its field, its currency (a number: None) and the value."""


def add_up(values: Iterable[Summand]) -> list[FieldSum]:
    """The sums of `values` by field and currency, in the order of field and currency."""
    sums: dict[tuple[FieldId, str | None], tuple[Decimal, int]] = {}
    for field, currency, value in values:
        total, documents = sums.get((field, currency), (Decimal(0), 0))
        sums[(field, currency)] = (_EXACT.add(total, value), documents + 1)
    return [
        FieldSum(field, currency, total, documents)
        for (field, currency), (total, documents) in sorted(
            sums.items(), key=lambda entry: (str(entry[0][0]), entry[0][1] or "")
        )
    ]


def summand(document: Document, field: FieldId) -> Summand | None:
    """The value of `field` on `document` to add up: an amount or a number; None for none."""
    value = document.fields.get(field)
    if isinstance(value, Money):
        return (field, value.currency, value.amount)
    if isinstance(value, Decimal):
        return (field, None, value)
    return None


class GroupBy(StrEnum):
    YEAR = "year"
    MONTH = "month"
    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    TAG = "tag"


type GroupKey = str | UUID | None
"""A year (`2025`), a month (`2025-03`), the id of a contact, type, topic or tag, or None."""


@dataclass(frozen=True)
class Group:
    key: GroupKey
    count: int
    sums: tuple[FieldSum, ...] = ()


@dataclass(frozen=True)
class Aggregate:
    """The documents counted: all of them (`total`, `sums`), and per group if grouped."""

    total: int
    sums: tuple[FieldSum, ...]
    groups: tuple[Group, ...] | None = None


def aggregate(
    documents: Iterable[Document], by: GroupBy | None, field: FieldId | None
) -> Aggregate:
    """Count `documents`, grouped `by` a key if given, adding up the amount or number `field`
    if given (`add_up`)."""
    total = 0
    summands: list[Summand] = []
    counts: dict[GroupKey, int] = defaultdict(int)
    group_summands: dict[GroupKey, list[Summand]] = defaultdict(list)
    for document in documents:
        total += 1
        value = None if field is None else summand(document, field)
        if value is not None:
            summands.append(value)
        for key in _keys(document, by) if by is not None else ():
            counts[key] += 1
            if value is not None:
                group_summands[key].append(value)
    groups = None
    if by is not None:
        groups = tuple(
            Group(key, counts[key], tuple(add_up(group_summands[key])))
            for key in _ordered(counts, by)
        )
    return Aggregate(total, tuple(add_up(summands)), groups)


def _keys(document: Document, by: GroupBy) -> tuple[GroupKey, ...]:
    dated = document.document_date
    match by:
        case GroupBy.YEAR:
            return (None if dated is None else f"{dated.year:04d}",)
        case GroupBy.MONTH:
            return (None if dated is None else f"{dated.year:04d}-{dated.month:02d}",)
        case GroupBy.CONTACT:
            return (document.contact_id,)
        case GroupBy.DOCUMENT_TYPE:
            return (document.document_type_id,)
        case GroupBy.TOPIC:
            return (document.topic_id,)
        case GroupBy.TAG:
            return tuple(sorted(document.tag_ids)) or (None,)


def _ordered(counts: dict[GroupKey, int], by: GroupBy) -> list[GroupKey]:
    if by in (GroupBy.YEAR, GroupBy.MONTH):
        return sorted(counts, key=lambda key: (key is None, str(key or "")))
    return sorted(counts, key=lambda key: (key is None, -counts[key], str(key)))
