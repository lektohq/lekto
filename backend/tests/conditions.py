"""Conditions, groups of them and rule definitions, as the tests of every layer write them."""

from collections.abc import Iterable

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.date_trigger import DateTrigger
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import ContactId, FieldId, TagId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.rules import (
    DEFAULT_PRIORITY,
    Action,
    Condition,
    ConditionField,
    Operator,
    RuleDefinition,
    Trigger,
)


def cond(
    field: ConditionField,
    op: Operator,
    value: JsonValue = None,
    *,
    field_id: FieldId | None = None,
    case_sensitive: bool = False,
    path: str | None = None,
    fact_kind: IdentifierKind | None = None,
) -> Condition:
    return Condition(
        field=field,
        op=op,
        value=value,
        field_id=field_id,
        case_sensitive=case_sensitive,
        path=path,
        fact_kind=fact_kind,
    )


def all_[C](*items: C | Group[C], negate: bool = False) -> Group[C]:
    return Group(mode="all", items=items, negate=negate)


def any_[C](*items: C | Group[C], negate: bool = False) -> Group[C]:
    return Group(mode="any", items=items, negate=negate)


def contact_is(contact: ContactId) -> Condition:
    return cond(ConditionField.CONTACT, Operator.IS, str(contact))


def has_tag(tag: TagId) -> Condition:
    return cond(ConditionField.TAGS, Operator.CONTAINS, str(tag))


def text_matches(pattern: str) -> Condition:
    return cond(ConditionField.TEXT, Operator.MATCHES, pattern)


# The documents of the tests come through the API unless a test says otherwise.
IS_API = cond(ConditionField.CHANNEL, Operator.IS, "api")
IS_WEB = cond(ConditionField.CHANNEL, Operator.IS, "web")
ALWAYS = all_(IS_API)


def definition(
    name: str,
    conditions: Condition | Group[Condition],
    *actions: Action,
    triggers: Iterable[Trigger] | None = None,
    priority: int = DEFAULT_PRIORITY,
    date: DateTrigger | None = None,
) -> RuleDefinition:
    """Without `triggers`: on the day of `date`, or on arrival and change without one."""
    if triggers is None:
        triggers = (Trigger.INGEST, Trigger.CHANGE) if date is None else (Trigger.DATE,)
    return RuleDefinition(
        name=name,
        conditions=conditions if isinstance(conditions, Group) else all_(conditions),
        actions=actions,
        triggers=frozenset(triggers),
        priority=priority,
        date=date,
    )
