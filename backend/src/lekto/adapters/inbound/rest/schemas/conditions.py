"""The conditions of a document filter (`filters` in the domain), as the API takes and gives
them: a tree as the rules have it, and its reference for addresses (`conditions` of
`GET /documents`), never its values (`.knowledge/architecture/no-plain-data-in-urls.md`).

A reference is the tree sealed for one user (`RefCipher`, compressed): only who made it opens
it, and nothing is stored."""

import base64
import json
import zlib
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.rest.schemas import groups
from lekto.adapters.inbound.schemas import MoneyValue, PeriodValue, RequestBody
from lekto.core.domain.condition_tree import MAX_CONDITIONS, MAX_DEPTH, Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.filters import (
    MAX_LENS_DEPTH,
    FilterCondition,
    FilterField,
    FilterOp,
    conditions_from_json,
    conditions_to_json,
)
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import UserId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rules import MAX_LIST
from lekto.core.ports.identity import DecryptionError, RefCipher

MAX_CONDITIONS_REF = 8000
"""Characters of a reference to conditions at most, as an address carries it: conditions that
seal into a longer one are refused (`conditions_ref`)."""


class FilterConditionSchema(BaseModel):
    """`field` `op` `value`, as a rule's condition (`ConditionSchema`) on what the rows of the
    filter do not have: field (by its type: number, amount, date: `is`, `gt`, `lt`; text and
    link: `is`, `in`, `contains`; choice: `is`, `in`; boolean: `is`; period: `is`,
    `overlaps`, `gt`, `lt`; each also `present`, `missing`), fact (`is`, `in`, `present`,
    `missing`), relation, channel, the mail a document came with (`mail_…`) and the intake
    folder (`folder…`). No regular expression and no pattern of paths (`matches`), not the
    text: the search finds words. And a lens of the caller's own: `is` (its documents) or
    `is_not` (the others), its id the value; lenses within lenses at most
    `MAX_LENS_DEPTH` deep."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "field": "field",
                    "op": "gt",
                    "field_id": "01999d5e-5555-7c1e-b6a3-2f4d5e6f7a8b",
                    "value": {"amount": "100.00", "currency": "EUR"},
                },
                {"field": "mail_sender", "op": "ends_with", "value": "@example.org"},
                {"field": "lens", "op": "is_not", "value": "01999d5e-6666-7c1e-b6a3-2f4d5e6f7a8b"},
            ]
        },
    )

    field: FilterField
    op: FilterOp
    value: (
        str
        | bool
        | int
        | float
        | MoneyValue
        | PeriodValue
        | Annotated[list[str], Field(max_length=MAX_LIST)]
        | Annotated[list[str | bool | int | float], Field(max_length=MAX_LIST)]
        | None
    ) = Field(
        default=None,
        description=(
            "None for `present` and `missing`, a list for `in`, otherwise one value: an id "
            "(of a lens too), a channel, a text, a date `YYYY-MM-DD` (also for `gt` and `lt` "
            "of a period field) or a field value as in `fields` of a document."
        ),
    )
    field_id: UUID | None = Field(default=None, description="Only when `field` is `field`.")
    fact_kind: IdentifierKind | None = Field(
        default=None, description="Only when `field` is `fact`: the kind of the facts."
    )


FilterAllGroup = groups.AllGroup[FilterConditionSchema]
FilterAnyGroup = groups.AnyGroup[FilterConditionSchema]
groups.resolve(FilterAllGroup, FilterAnyGroup, condition=FilterConditionSchema)

type FilterConditions = FilterAllGroup | FilterAnyGroup


def conditions_domain(body: FilterAllGroup | FilterAnyGroup) -> Group[FilterCondition]:
    """The tree of the body; ValidationError (422), naming the place, for one a filter does
    not take."""
    data: JsonValue = body.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    return conditions_from_json(data)


def conditions_out(group: Group[FilterCondition]) -> FilterAllGroup | FilterAnyGroup:
    data = conditions_to_json(group)
    if "all" in data:
        return FilterAllGroup.model_validate(data)
    return FilterAnyGroup.model_validate(data)


CONDITIONS_HELP = (
    f"Nested at most {MAX_DEPTH} deep, at most {MAX_CONDITIONS} conditions, those of the "
    f"lenses they name counted in; lenses within lenses at most {MAX_LENS_DEPTH} deep."
)


class ConditionsIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "conditions": {
                        "all": [
                            {"field": "mail_sender", "op": "ends_with", "value": "@example.org"},
                            {
                                "any": [
                                    {"field": "fact", "op": "present", "fact_kind": "iban"},
                                    {
                                        "field": "lens",
                                        "op": "is_not",
                                        "value": "01999d5e-6666-7c1e-b6a3-2f4d5e6f7a8b",
                                    },
                                ]
                            },
                        ]
                    }
                }
            ]
        },
    )

    conditions: FilterAllGroup | FilterAnyGroup = Field(description=CONDITIONS_HELP)


class ConditionsOut(BaseModel):
    conditions: FilterAllGroup | FilterAnyGroup
    ref: str = Field(
        description=(
            "The conditions' reference for addresses (`conditions` of `GET /documents`): "
            "only the caller opens it; the same conditions give the same one while the "
            "instance's secret key stays."
        )
    )


def _context(user: UserId) -> str:
    return f"conditions:{user}"


def seal_conditions(refs: RefCipher, user: UserId, group: Group[FilterCondition]) -> str:
    """The reference to `group` for `user`: its JSON, compressed, sealed."""
    text = json.dumps(conditions_to_json(group), separators=(",", ":"), sort_keys=True)
    packed = base64.urlsafe_b64encode(zlib.compress(text.encode(), 9)).decode()
    return refs.seal(packed, context=_context(user))


def conditions_ref(refs: RefCipher, user: UserId, group: Group[FilterCondition]) -> str:
    """The reference to `group` for `user` (`seal_conditions`); ValidationError (422,
    `conditions_too_long`) where it is longer than `MAX_CONDITIONS_REF`: no address of the API
    would take it."""
    ref = seal_conditions(refs, user, group)
    if len(ref) > MAX_CONDITIONS_REF:
        raise ValidationError(because(ReasonCode.CONDITIONS_TOO_LONG))
    return ref


def open_conditions(refs: RefCipher, user: UserId, ref: str) -> Group[FilterCondition]:
    """The conditions `ref` names for `user`; ValidationError (422) for a reference that names
    none, or another user's."""
    try:
        packed = refs.open(ref, context=_context(user))
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(packed)))
    except DecryptionError, ValueError, zlib.error:
        raise ValidationError(because(ReasonCode.REF_UNKNOWN)) from None
    return conditions_from_json(data)
