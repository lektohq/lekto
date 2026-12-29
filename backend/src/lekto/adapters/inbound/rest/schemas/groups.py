"""The tree of conditions of every kind of rule, as the API takes and gives it: a group of `all`
(and) or `any` (or) of its items, each a condition or a group again, `not` turning the result
around (`condition_tree` in the domain). One pair of models for every kind: the kind gives the
condition (`C`); the document rules have `AllGroup[ConditionSchema]`, the mail rules
`AllGroup[MailConditionBody]`, which OpenAPI names `AllGroup_ConditionSchema_`,
`AllGroup_MailConditionBody_` and the items `GroupItems_…_`. The two models refer to each
other through the items, a type alias evaluated late. Why it is built so:
`.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from lekto.core.domain.condition_tree import MAX_CONDITIONS, MAX_DEPTH
from lekto.core.domain.json_value import JsonObject, JsonValue


class AllGroup[C: BaseModel](BaseModel):
    """All items hold (and); `not` turns the result around."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_serialization_defaults_required=True,  # an answer always says `not`
    )

    all: GroupItems[C]
    negate: bool = Field(default=False, alias="not")


class AnyGroup[C: BaseModel](BaseModel):
    """At least one item holds (or); `not` turns the result around."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_serialization_defaults_required=True,  # an answer always says `not`
    )

    any: GroupItems[C]
    negate: bool = Field(default=False, alias="not")


type GroupItems[C: BaseModel] = Annotated[
    list[C | AllGroup[C] | AnyGroup[C]], Field(min_length=1, max_length=MAX_CONDITIONS)
]
"""The items of a group: conditions of the kind, and groups again."""

AllGroup.model_rebuild()
AnyGroup.model_rebuild()


TREE_HELP = (
    "A tree as a document rule's: a group of `all` or `any`, `not` turns it around; its items "
    f"are conditions or groups again, nested at most {MAX_DEPTH} deep, at most {MAX_CONDITIONS} "
    "conditions."
)
"""How the rules of the intake channels describe their conditions."""


def tree_json(group: BaseModel) -> JsonValue:
    """The tree of a request in the JSON form that `conditions_from_json` of its kind reads."""
    data: JsonValue = group.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    return data


def group_of[A: BaseModel, O: BaseModel](data: JsonObject, every: type[A], some: type[O]) -> A | O:
    """The tree in the form that `conditions_to_json` of its kind gives, as the kind's models:
    `every` for a group of `all`, `some` for one of `any`."""
    return every.model_validate(data) if "all" in data else some.model_validate(data)


def resolve(*models: type[BaseModel], condition: type[BaseModel]) -> None:
    """Resolve the references of a kind's two group models, made in the kind's module, to each
    other and to its `condition`."""
    namespace = {
        "AllGroup": AllGroup,
        "AnyGroup": AnyGroup,
        "GroupItems": GroupItems,
        condition.__name__: condition,
    }
    for model in models:
        model.model_rebuild(_types_namespace=namespace)
