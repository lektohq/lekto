"""A filter's conditions (`DocumentFilter.checks`) as one criterion on the documents table.

Each condition becomes a criterion that is never NULL (`EXISTS`, a column that is never NULL),
so a negated group holds exactly where its items do not. A lens is its filter's criteria
inline, on the same row (`Within`); where its result is turned around, NULL counts as false
first. What the core compared already (`Check.holders`) is a set of ids: one array on Postgres,
one JSON text on SQLite, however many.
"""

import json
from collections.abc import Callable, Collection
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    ColumnElement,
    Date,
    Float,
    Text,
    and_,
    bindparam,
    cast,
    exists,
    false,
    func,
    not_,
    or_,
    true,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.compiler import SQLCompiler
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.types import Uuid

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.spaces import visible_to
from lekto.adapters.outbound.sql.tables import ValueKind
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.document_facts import FactState
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldValue, Money
from lekto.core.domain.ids import DocumentId, SpaceId, UserId
from lekto.core.domain.json_value import require_date
from lekto.core.domain.periods import Period
from lekto.core.domain.relations import RelationState
from lekto.core.domain.rules import Condition, ConditionField, Operator, condition_value
from lekto.core.ports.repository import Check, DocumentFilter, Within

type Criteria = Callable[[DocumentFilter], list[ColumnElement[bool]]]
"""The criteria of a filter on the documents table (`documents._matching`)."""


def checks_criterion(
    group: Group[Check | Within], user: UserId | None, criteria: Criteria
) -> ColumnElement[bool]:
    """The tree as one criterion; `user`: whose documents a relation may refer to (None:
    anyone's)."""
    return _group(group, user, criteria, flipped=False)


def _group(
    group: Group[Check | Within], user: UserId | None, criteria: Criteria, *, flipped: bool
) -> ColumnElement[bool]:
    """`flipped`: whether the result is turned around an odd number of times above."""
    inner = flipped != group.negate
    parts = [
        _group(item, user, criteria, flipped=inner)
        if isinstance(item, Group)
        else _within(item, criteria, flipped=inner)
        if isinstance(item, Within)
        else _check(item, user)
        for item in group.items
    ]
    joined = and_(*parts) if group.mode == "all" else or_(*parts)
    return not_(joined) if group.negate else joined


def _within(item: Within, criteria: Criteria, *, flipped: bool) -> ColumnElement[bool]:
    if item.filter is None:
        return false() if item.inside else true()
    whole = and_(true(), *criteria(item.filter))
    if flipped == item.inside:  # turned around: NULL must count as false before
        whole = func.coalesce(whole, false())
    return whole if item.inside else not_(whole)


def _check(check: Check, user: UserId | None) -> ColumnElement[bool]:
    condition = check.condition
    if check.holders is not None:
        return among(t.documents.c.id, check.holders)
    match condition.field:
        case ConditionField.FIELD:
            return _field(condition, check.field)
        case ConditionField.FACT:
            return _fact(condition)
        case ConditionField.RELATION:
            return _relation(condition, user)
        case ConditionField.CHANNEL:
            return t.documents.c.channel.in_([str(value) for value in condition.values])
        case ConditionField.RESUBMISSION:
            return _dated(t.documents.c.resubmission_on, condition, check.spaces)
        case ConditionField.RETENTION:
            return _dated(t.documents.c.retain_until, condition, None)
        case ConditionField.MAIL_MAILBOX:
            return _origin(t.mail_origins.c.mailbox_id, condition)
        case ConditionField.FOLDER:
            return _origin(t.folder_origins.c.folder_id, condition)
        case ConditionField.MAIL_IMPORTANCE:
            return _of_mail(t.mail_origins.c.importance == str(condition.value))
        case ConditionField.MAIL_FLAG:
            mails = t.mail_origins
            flag = mails.c.flag
            wanted: ColumnElement[bool]
            match condition.op:
                case Operator.PRESENT:
                    wanted = flag.is_not(None)
                case Operator.MISSING:
                    wanted = flag.is_(None)
                case _:
                    wanted = flag == str(condition.value)
            # Marks not known (keywords NULL): no condition on them holds.
            return _of_mail(mails.c.keywords.is_not(None), wanted)
    raise ValueError(f"the core compares {condition.field} itself (`compares_text`)")


def _dated(
    column: Any, condition: Condition, spaces: frozenset[SpaceId] | None
) -> ColumnElement[bool]:
    """A condition on a day of the document, as the rules compare it (`_ordered`): set or not,
    on one of the days, after or before the day; a day in a space outside `spaces` (None: any)
    counts as none. Kept for good is the latest day."""
    seen = [column.is_not(None)]
    if spaces is not None:
        seen.append(t.documents.c.space_id.in_(sorted(spaces)))
    there = and_(*seen)
    match condition.op:
        case Operator.PRESENT:
            return there
        case Operator.MISSING:
            return not_(there)
    days = [require_date(value, condition.field) for value in condition.values]
    if not days:
        return false()
    match condition.op:
        case Operator.GT:
            return and_(there, column > days[0])
        case Operator.LT:
            return and_(there, column < days[0])
    return and_(there, column.in_(days))


def _of_mail(*wanted: ColumnElement[bool]) -> ColumnElement[bool]:
    mails = t.mail_origins
    return exists().where(mails.c.document_id == t.documents.c.id, *wanted)


def _origin(column: Any, condition: Condition) -> ColumnElement[bool]:
    """A condition on the mailbox or the folder a document came from (`_reference` of the
    rules): `present` it came so, `missing` not, `is` and `in` from one of them."""
    origins = column.table
    came = exists().where(origins.c.document_id == t.documents.c.id)
    match condition.op:
        case Operator.PRESENT:
            return came
        case Operator.MISSING:
            return not_(came)
    return came.where(column.in_(_ids(condition)))


def _fact(condition: Condition) -> ColumnElement[bool]:
    """A fact of the kind, none a person rejected; `is` and `in` with one of the values (as
    the condition keeps them, normalised)."""
    facts = t.document_facts
    assert condition.fact_kind is not None
    held = exists().where(
        facts.c.document_id == t.documents.c.id,
        facts.c.kind == condition.fact_kind.value,
        facts.c.state != FactState.REJECTED.value,
    )
    match condition.op:
        case Operator.PRESENT:
            return held
        case Operator.MISSING:
            return not_(held)
    return held.where(facts.c.value.in_(sorted(str(value) for value in condition.values)))


def _relation(condition: Condition, user: UserId | None) -> ColumnElement[bool]:
    """The documents it refers to by a set relation, the direction as their dates are now
    (`relations.age`: the document date, else the day it came in; then when it came in, its
    id), in use and within `user`'s reach (`services.relations.referred_types`)."""
    documents, relations = t.documents, t.document_relations
    other = t.documents.alias("referred")
    ends = or_(
        and_(relations.c.newer_id == documents.c.id, relations.c.older_id == other.c.id),
        and_(relations.c.older_id == documents.c.id, relations.c.newer_id == other.c.id),
    )
    wanted = [
        ends,
        relations.c.state == RelationState.SET.value,
        other.c.trashed_at.is_(None),
        tuple_(_day(documents), documents.c.created_at, documents.c.id)
        > tuple_(_day(other), other.c.created_at, other.c.id),
    ]
    if user is not None:
        wanted.append(visible_to(user, other))
    if condition.op in (Operator.IS, Operator.IN):
        wanted.append(other.c.document_type_id.in_(_ids(condition)))
    referred = exists().where(*wanted)
    return not_(referred) if condition.op is Operator.MISSING else referred


def _ids(condition: Condition) -> list[UUID]:
    """The ids a condition names (as text: `Condition` keeps one spelling)."""
    return sorted(UUID(str(value)) for value in condition.values)


def _day(documents: Any) -> ColumnElement[Any]:
    """Where a document stands in time by day: its document date, else the day it came in."""
    return func.coalesce(documents.c.document_date, _UtcDay(documents.c.created_at))


def _field(condition: Condition, field: FieldDefinition | None) -> ColumnElement[bool]:
    """A condition on a field's value, as `rule_conditions.field_holds` (texts are the core's):
    by the kind of the value stored, numbers and amounts as floats on both databases."""
    if field is None:
        return false()  # the field is gone
    values = t.document_fields
    held = exists().where(values.c.document_id == t.documents.c.id, values.c.field_id == field.id)
    op = condition.op
    match op:
        case Operator.PRESENT:
            return held
        case Operator.MISSING:
            return not_(held)
    try:
        wanted = [condition_value(field, op, item) for item in condition.values]
    except ValidationError:
        return false()
    criteria = [_value(op, item) for item in wanted]
    return held.where(or_(*criteria)) if criteria else false()


def _value(op: Operator, wanted: FieldValue) -> ColumnElement[bool]:
    """The stored value of a field compares with one value `wanted` by `op`."""
    values = t.document_fields
    kind = values.c.kind
    number = cast(values.c.value_decimal, Float)
    match wanted:
        case Period():
            start, end = values.c.value_date, values.c.value_date_end
            is_period = kind == ValueKind.PERIOD.value
            if op is Operator.OVERLAPS:
                return and_(is_period, start <= wanted.end, end >= wanted.start)
            return and_(is_period, start == wanted.start, end == wanted.end)
        case Money():
            return and_(
                kind == ValueKind.MONEY.value,
                values.c.value_currency == wanted.currency,
                _ordered(op, number, float(wanted.amount)),
            )
        case bool():
            return and_(kind == ValueKind.BOOLEAN.value, values.c.value_boolean.is_(wanted))
        case Decimal():
            return and_(kind == ValueKind.DECIMAL.value, _ordered(op, number, float(wanted)))
        case date():
            # `gt` and `lt` of a period field: it starts after, it ends before the date.
            period = kind == ValueKind.PERIOD.value
            match op:
                case Operator.GT:
                    after = values.c.value_date > wanted
                    return or_(and_(period, after), and_(kind == ValueKind.DATE.value, after))
                case Operator.LT:
                    return or_(
                        and_(period, values.c.value_date_end < wanted),
                        and_(kind == ValueKind.DATE.value, values.c.value_date < wanted),
                    )
            return and_(kind == ValueKind.DATE.value, values.c.value_date == wanted)
        case str():
            return and_(kind == ValueKind.TEXT.value, values.c.value_text == wanted)
    raise ValueError(f"the core compares {type(wanted).__name__} values itself")


def _ordered(op: Operator, column: ColumnElement[Any], wanted: float) -> ColumnElement[bool]:
    match op:
        case Operator.GT:
            return column > wanted
        case Operator.LT:
            return column < wanted
    return column == wanted


def among(column: ColumnElement[Any], ids: Collection[DocumentId]) -> ColumnElement[bool]:
    """`column` is one of `ids`, however many (`_Among`)."""
    return _Among(column, sorted(ids)) if ids else false()


class _Among(FunctionElement[bool]):
    """`column` is one of `ids`: Postgres takes them as one array, SQLite as one JSON text, so
    no number of parameters limits them. Not cached: the ids are bound as it compiles."""

    inherit_cache = False
    type = Boolean()
    name = "among"

    def __init__(self, column: ColumnElement[Any], ids: list[DocumentId]) -> None:
        super().__init__(column)
        self.ids = ids


@compiles(_Among, "postgresql")
def _among_postgres(element: _Among, compiler: SQLCompiler, **kw: Any) -> str:
    ids = bindparam(None, element.ids, type_=ARRAY(Uuid()))
    return f"{compiler.process(element.clauses, **kw)} = ANY({compiler.process(ids, **kw)})"


@compiles(_Among)
def _among_sqlite(element: _Among, compiler: SQLCompiler, **kw: Any) -> str:
    ids = bindparam(None, json.dumps([id.hex for id in element.ids]), type_=Text())
    column = compiler.process(element.clauses, **kw)
    return f"{column} IN (SELECT value FROM json_each({compiler.process(ids, **kw)}))"


class _UtcDay(FunctionElement[date]):
    """The day of a UTC timestamp: Postgres casts it in UTC, SQLite reads the text it stores
    (UTC without offset, `types.UtcDateTime`)."""

    inherit_cache = True
    type = Date()
    name = "utc_day"


@compiles(_UtcDay, "postgresql")
def _utc_day_postgres(element: _UtcDay, compiler: SQLCompiler, **kw: Any) -> str:
    return f"CAST(({compiler.process(element.clauses, **kw)} AT TIME ZONE 'UTC') AS DATE)"


@compiles(_UtcDay)
def _utc_day_sqlite(element: _UtcDay, compiler: SQLCompiler, **kw: Any) -> str:
    return f"date({compiler.process(element.clauses, **kw)})"
