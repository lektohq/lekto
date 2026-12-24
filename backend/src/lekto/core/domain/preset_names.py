"""Names for ids, and back, in the JSON a preset holds (`presets`): a key `<x>_id` becomes `<x>`
and `<x>_ids` the plural, each id the name of what it refers to (`space_id` becomes `space`,
`tag_ids` becomes `tags`); a condition's `field_id` becomes `field_name` (its `field` says what
it looks at), and its `value` names what the field refers to.

`to_preset` and `from_preset` walk the shapes they know (a rule's definition, its conditions,
actions and date, a retention period, a lens's filter) and nothing else: a webhook's body or a
template is text and stays as it is. A name or id they meet is handed to the caller's
`Translate`; `to_preset` leaves out what it gives None for (gone meanwhile).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.lenses import LISTED_IDS
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.rules import ConditionField

type Translate = Callable[[PresetKind, str], str | None]
"""An id of the kind to its name (`to_preset`; None: gone), or a name to the id it stands for
(`from_preset`)."""

type Shape = Literal[
    "rule",
    "conditions",
    "date",
    "retention",
    "lens_filter",
    "lens",
    "document_type",
    "tag",
    "field",
    "webhook",
]
"""What a JSON object is: the shapes the walk knows."""


@dataclass(frozen=True)
class _Ref:
    id_key: str
    name_key: str
    kind: PresetKind
    many: bool = False


def _refs(*refs: _Ref) -> Mapping[str, _Ref]:
    return {ref.id_key: ref for ref in refs}


_ACTION = _refs(
    _Ref("space_id", "space", PresetKind.SPACE),
    _Ref("contact_id", "contact", PresetKind.CONTACT),
    _Ref("document_type_id", "document_type", PresetKind.DOCUMENT_TYPE),
    _Ref("topic_id", "topic", PresetKind.TOPIC),
    _Ref("tag_ids", "tags", PresetKind.TAG, many=True),
    _Ref("field_id", "field", PresetKind.FIELD),
    _Ref("webhook_id", "webhook", PresetKind.WEBHOOK),
    _Ref("user_ids", "users", PresetKind.USER, many=True),
)
_DATE = _refs(_Ref("field_id", "field", PresetKind.FIELD))
_CONDITION = _refs(_Ref("field_id", "field_name", PresetKind.FIELD))
_LENS_FILTER = _refs(
    *(
        _Ref(f"{no}{kind}_ids", f"{no}{kind}s", kind, many=True)
        for no in ("", "not_")
        for kind in (PresetKind(name.removesuffix("_ids")) for name in LISTED_IDS)
    ),
    _Ref("field_id", "field", PresetKind.FIELD),
)
_LENS = _refs(
    _Ref("sort_field_id", "sort_field", PresetKind.FIELD),
    _Ref("card_field_ids", "card_fields", PresetKind.FIELD, many=True),
    _Ref("due_field_id", "due_field", PresetKind.FIELD),
)
_DOCUMENT_TYPE = _refs(_Ref("group_ids", "groups", PresetKind.DOCUMENT_TYPE_GROUP, many=True))
_FIELD = _refs(
    _Ref("document_type_ids", "document_types", PresetKind.DOCUMENT_TYPE, many=True),
    _Ref(
        "required_document_type_ids", "required_document_types", PresetKind.DOCUMENT_TYPE, many=True
    ),
)
_RULE = _refs(_Ref("space_id", "space", PresetKind.SPACE))
_PARENT = _Ref("parent_id", "parent", PresetKind.TAG)

NAME_KEYS: Mapping[str, str] = {
    ref.id_key: ref.name_key
    for refs in (_LENS, _DOCUMENT_TYPE, _FIELD, _RULE, _refs(_PARENT))
    for ref in refs.values()
}
"""The settings of a thing that name others by id, with what a preset calls them."""

VALUE_KINDS: Mapping[str, PresetKind] = {
    ConditionField.CONTACT.value: PresetKind.CONTACT,
    ConditionField.DOCUMENT_TYPE.value: PresetKind.DOCUMENT_TYPE,
    ConditionField.RELATION.value: PresetKind.DOCUMENT_TYPE,
    ConditionField.TAGS.value: PresetKind.TAG,
    ConditionField.CONTACT_GROUP.value: PresetKind.CONTACT_GROUP,
    ConditionField.DOCUMENT_TYPE_GROUP.value: PresetKind.DOCUMENT_TYPE_GROUP,
    ConditionField.TOPIC.value: PresetKind.TOPIC,
    ConditionField.MAIL_MAILBOX.value: PresetKind.MAILBOX,
    ConditionField.FOLDER.value: PresetKind.FOLDER,
    "lens": PresetKind.LENS,
}
"""What the value of a condition on the field names."""


def to_preset(
    data: JsonObject, shape: Shape, translate: Translate, *, tag_kind: PresetKind = PresetKind.TAG
) -> JsonObject:
    """`data` of `shape` with names for ids. `tag_kind`: the kind of a tag's parent."""
    return _Walk(translate, out=True, tag_kind=tag_kind).shape(data, shape, shape)


def from_preset(
    data: JsonObject, shape: Shape, translate: Translate, *, tag_kind: PresetKind = PresetKind.TAG
) -> JsonObject:
    """`data` of `shape` with ids for names; ValidationError, naming the place, for a value of
    the wrong kind where a name stands."""
    return _Walk(translate, out=False, tag_kind=tag_kind).shape(data, shape, shape)


class _Walk:
    def __init__(self, translate: Translate, *, out: bool, tag_kind: PresetKind) -> None:
        self._translate = translate
        self._out = out
        self._tag_kind = tag_kind

    def shape(self, data: JsonObject, shape: Shape, where: str) -> JsonObject:
        match shape:
            case "rule":
                found = self._object(data, _RULE, where)
                if isinstance(found.get("conditions"), dict):
                    found["conditions"] = self._tree(
                        _object(found["conditions"]), f"{where}.conditions"
                    )
                if isinstance(found.get("date"), dict):
                    found["date"] = self._date(_object(found["date"]), f"{where}.date")
                if isinstance(found.get("actions"), list):
                    found["actions"] = [
                        self._action(item, f"{where}.actions[{index}]")
                        if isinstance(item, dict)
                        else item
                        for index, item in enumerate(_list(found["actions"]))
                    ]
                return found
            case "conditions":
                return self._tree(data, where)
            case "date" | "retention":
                return self._date(data, where)
            case "lens_filter":
                found = self._object(data, _LENS_FILTER, where)
                if isinstance(found.get("conditions"), dict):
                    found["conditions"] = self._tree(
                        _object(found["conditions"]), f"{where}.conditions"
                    )
                return found
            case "lens":
                found = self._object(data, _LENS, where)
                if isinstance(found.get("filter"), dict):
                    found["filter"] = self.shape(
                        _object(found["filter"]), "lens_filter", f"{where}.filter"
                    )
                return found
            case "document_type":
                return self._retention(self._object(data, _DOCUMENT_TYPE, where), where)
            case "tag":
                parent = _refs(replace(_PARENT, kind=self._tag_kind))
                return self._retention(self._object(data, parent, where), where)
            case "field":
                return self._object(data, _FIELD, where)
            case "webhook":
                return dict(data)

    def _retention(self, data: JsonObject, where: str) -> JsonObject:
        if isinstance(data.get("retention"), dict):
            data["retention"] = self._date(_object(data["retention"]), f"{where}.retention")
        return data

    def _tree(self, data: JsonObject, where: str) -> JsonObject:
        found = dict(data)
        for mode in ("all", "any"):
            items = found.get(mode)
            if isinstance(items, list):
                found[mode] = [
                    self._item(item, f"{where}.{mode}[{index}]") if isinstance(item, dict) else item
                    for index, item in enumerate(items)
                ]
        return found

    def _item(self, data: JsonObject, where: str) -> JsonObject:
        if "all" in data or "any" in data:
            return self._tree(data, where)
        found = self._object(data, _CONDITION, where)
        kind = VALUE_KINDS.get(str(found.get("field")))
        value = found.get("value")
        if kind is not None and value is not None:
            if isinstance(value, list):
                found["value"] = self._many(kind, value, f"{where}.value")
            else:
                one = self._one(kind, value, f"{where}.value")
                if one is None:
                    del found["value"]
                else:
                    found["value"] = one
        return found

    def _action(self, data: JsonObject, where: str) -> JsonObject:
        found = self._object(data, _ACTION, where)
        if isinstance(found.get("date"), dict):
            found["date"] = self._date(_object(found["date"]), f"{where}.date")
        if isinstance(found.get("conditions"), dict):
            found["conditions"] = self._tree(_object(found["conditions"]), f"{where}.conditions")
        return found

    def _date(self, data: JsonObject, where: str) -> JsonObject:
        """A date trigger; written without what it leaves out (null)."""
        found = self._object(data, _DATE, where)
        if self._out:
            return {key: value for key, value in found.items() if value is not None}
        return found

    def _object(self, data: JsonObject, refs: Mapping[str, _Ref], where: str) -> JsonObject:
        """`data` with each reference of `refs` renamed and translated, in its place."""
        by_key = refs if self._out else {ref.name_key: ref for ref in refs.values()}
        found: JsonObject = {}
        for key, value in data.items():
            ref = by_key.get(key)
            if ref is None:
                found[key] = value
                continue
            target = ref.name_key if self._out else ref.id_key
            place = f"{where}.{key}"
            if value is None:
                found[target] = None
            elif ref.many:
                if not isinstance(value, list):
                    raise ValidationError(f"{place}: expected a list of names")
                found[target] = self._many(ref.kind, value, place)
            elif (one := self._one(ref.kind, value, place)) is not None:
                found[target] = one
        return found

    def _many(self, kind: PresetKind, values: list[JsonValue], where: str) -> list[JsonValue]:
        found: list[JsonValue] = []
        for index, value in enumerate(values):
            one = self._one(kind, value, f"{where}[{index}]")
            if one is not None:
                found.append(one)
        return found

    def _one(self, kind: PresetKind, value: JsonValue, where: str) -> str | None:
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"{where}: expected a name")
        return self._translate(kind, value if self._out else value.strip())


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
    return value


def _list(value: JsonValue) -> list[JsonValue]:
    assert isinstance(value, list)
    return value
