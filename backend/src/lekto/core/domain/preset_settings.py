"""The settings of each kind of thing in a preset (`presets`), with the keys of the REST API and
names for ids (`preset_names`): written from what is here (`export`) and read into what the
services take (`read`, `Values`).

Reading is lenient: a key a kind does not know or a value that does not fit is left out with
its reason (`Skipped`), the rest is read; a value fits when the domain would save it, each
checked on its own as saving checks it (how settings fit together is the services' to check). A
name too long leaves the thing out (`Refused`). A rule's definition (`priority`, `triggers`, `date`,
`conditions`, `actions`) and a lens's `filter` are read as a whole: what of them does not fit
leaves the thing out (`Refused`), since a rule without a condition would act on more.

Every thing may carry a `description`; of a kind that keeps none here (tags, rules, lenses,
webhooks) it only tells what the thing is for, in the catalog, and is not taken.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import partial
from typing import Any, get_args
from uuid import UUID

from lekto.core.domain.appearance import checked_color, checked_icon
from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import (
    MAX_FIELD_TEMPLATE,
    FieldDefinition,
    FieldType,
    checked_choices,
    checked_position,
)
from lekto.core.domain.filters import Without, conditions_from_json, conditions_to_json
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
)
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.lenses import (
    MAX_CARD_FIELDS,
    Grouping,
    Layout,
    Lens,
    LensFilter,
    LensSort,
    RelativePeriod,
    checked_query,
)
from lekto.core.domain.lenses import MAX_NAME_LENGTH as MAX_LENS_NAME
from lekto.core.domain.master_data import (
    Assignment,
    DocumentType,
    Tag,
    TagScope,
    check_tag_assignment,
    check_tag_retention,
    checked_description,
    checked_groups,
    checked_title_pattern,
)
from lekto.core.domain.preset_names import Shape, Translate, from_preset, to_preset
from lekto.core.domain.presets import MEMBERS, TAG_KINDS, PresetKind
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.retention_periods import RetentionPeriod, period_from_json, period_to_json
from lekto.core.domain.rules import (
    DEFAULT_PRIORITY,
    DEFAULT_TRIGGERS,
    Action,
    Rule,
    RuleDefinition,
    RuleScope,
)
from lekto.core.domain.rules_json import definition_from_json, definition_to_json
from lekto.core.domain.templates import FIELD
from lekto.core.domain.validation import MAX_NAME, require_name
from lekto.core.domain.webhooks import (
    DEFAULT_OPEN_TASKS,
    MAX_BODY_TEMPLATE,
    BodyFormat,
    Webhook,
    validate_event_types,
    validate_header_names,
    validate_open_tasks,
)
from lekto.core.domain.webhooks import MAX_NAME_LENGTH as MAX_WEBHOOK_NAME

type Values = dict[str, Any]
"""What the services take for a thing, by their parameters' names: for a rule `definition`,
`scope` and `space`; for a lens the parts of its `LensChanges`; for a webhook `headers` the
names only."""

RULE_DEFINITION = ("priority", "triggers", "date", "conditions", "actions")
"""The keys of a rule read as a whole."""
DESCRIPTION = "description"
"""What a thing is for: a setting of types and fields, of the others only for the catalog."""


@dataclass(frozen=True)
class Skipped:
    """A setting left out: `setting` its key, `reason` why."""

    setting: str
    reason: Reason


@dataclass(frozen=True)
class Read:
    """A thing's settings read: those taken (`settings`, as written), those left out
    (`skipped`); `refused` the reason the thing cannot be taken at all."""

    settings: JsonObject
    skipped: tuple[Skipped, ...] = ()
    refused: Reason | None = None


def keys(kind: PresetKind) -> tuple[str, ...]:
    """The settings of `kind` in a preset, in the order an export writes them."""
    return tuple(_RENAMES.get(key, key) for key in _spec(kind).keys)


def members(kind: PresetKind) -> frozenset[str]:
    """The settings of `kind` that are sets of names (`presets.MEMBERS`): the same when the
    preset's are among these, and joined when overwritten."""
    return MEMBERS.get(kind, frozenset())


def export(kind: PresetKind, item: object, translate: Translate) -> JsonObject:
    """Every setting of `item` (of `kind`), names for ids; `translate` gives the name of an id
    (None: gone, left out)."""
    spec = _spec(kind)
    return _sorted(to_preset(spec.write(spec.values(item)), spec.shape, translate, tag_kind=kind))


def written(kind: PresetKind, settings: JsonObject) -> JsonObject:
    """`settings` without those as a new thing of `kind` has them: what an export writes."""
    blank = _spec(kind).defaults(kind)
    return {
        key: value
        for key, value in settings.items()
        if key in _spec(kind).always or key not in blank or blank[key] != value
    }


def read(
    kind: PresetKind,
    name: str,
    settings: JsonObject,
    translate: Translate,
    line: int,
    lines: Mapping[str, int] | None = None,
) -> Read:
    """The settings of a thing of `kind` taken and left out, each read on its own (a rule's
    definition and a lens's filter as a whole). `translate` gives the id a name stands for;
    `line` is where the thing starts, `lines` where each setting does (for the reasons)."""
    lines = lines or {}
    spec = _spec(kind)
    known = set(keys(kind))
    taken: JsonObject = {}
    skipped: list[Skipped] = []
    unit = {key: value for key, value in settings.items() if key in spec.unit}
    try:
        require_name(name, max_length=_NAME_LENGTHS.get(kind, MAX_NAME))
        if unit or spec.unit_needed:
            spec.read(from_preset(unit, spec.shape, translate, tag_kind=kind), name)
    except ValidationError as error:
        return Read(
            {},
            refused=because(
                ReasonCode.PRESET_UNREADABLE,
                line=line,
                kind=kind.thing,
                name=name,
                detail=str(error),
            ),
        )
    taken.update(unit)
    for key, value in settings.items():
        if key in spec.unit:
            continue
        if key == DESCRIPTION and key not in known:  # for the catalog only
            if not isinstance(value, str):
                skipped.append(
                    Skipped(
                        key,
                        because(
                            ReasonCode.PRESET_SETTING_UNREADABLE,
                            line=lines.get(key, line),
                            setting=key,
                            detail=f"{key}: expected text",
                        ),
                    )
                )
            continue
        if key not in known:
            skipped.append(
                Skipped(
                    key,
                    because(
                        ReasonCode.PRESET_SETTING_UNKNOWN,
                        line=lines.get(key, line),
                        setting=key,
                        kind=kind.thing,
                    ),
                )
            )
            continue
        try:
            spec.read(from_preset({key: value}, spec.shape, translate, tag_kind=kind), name)
        except ValidationError as error:
            skipped.append(
                Skipped(
                    key,
                    because(
                        ReasonCode.PRESET_SETTING_UNREADABLE,
                        line=lines.get(key, line),
                        setting=key,
                        detail=str(error),
                    ),
                )
            )
            continue
        taken[key] = value
    return Read(taken, tuple(skipped))


def values(kind: PresetKind, name: str, settings: JsonObject, translate: Translate) -> Values:
    """What the services take for `settings` as `read` took them; `translate` gives the id a
    name stands for. ValidationError for a setting `read` would leave out."""
    spec = _spec(kind)
    return spec.read(from_preset(settings, spec.shape, translate, tag_kind=kind), name)


def canonical(
    kind: PresetKind, name: str, settings: JsonObject, inward: Translate, outward: Translate
) -> JsonObject:
    """`settings` as an export writes them: read with `inward`, written with `outward` (the
    names of the ids `inward` gave); only the keys given. ValidationError as `values`."""
    spec = _spec(kind)
    read_ = spec.read(from_preset(settings, spec.shape, inward, tag_kind=kind), name)
    data = to_preset(spec.write(read_), spec.shape, outward, tag_kind=kind)
    given = set(settings)
    if given & spec.unit:
        given |= spec.unit
    return _sorted({key: value for key, value in data.items() if key in given})


_TEMPLATES: Mapping[PresetKind, str] = {
    PresetKind.DOCUMENT_TYPE: "title_pattern",
    PresetKind.FIELD: "template",
    PresetKind.WEBHOOK: "body_template",
}
_ACTION_TEMPLATES: Mapping[str, tuple[str, ...]] = {
    action.type: action.TEMPLATES for action in get_args(Action.__value__) if action.TEMPLATES
}
"""The keys of the templates in a rule action's JSON, by the action's type."""


def templates(kind: PresetKind, settings: JsonObject) -> list[tuple[str, str]]:
    """The templates among `settings` as a preset writes them, each with its setting: a type's
    title pattern, a field's template, a webhook's body; in a rule's actions a title, a field's
    value given as text, a review's reason, a notification's title and text, a resubmission's
    note."""
    found: list[tuple[str, str]] = []
    setting = _TEMPLATES.get(kind)
    if setting is not None and isinstance(text := settings.get(setting), str) and text:
        found.append((setting, text))
    actions = settings.get("actions")
    if kind is PresetKind.RULE and isinstance(actions, list):
        for action in actions:
            if not isinstance(action, dict):
                continue
            for name in _ACTION_TEMPLATES.get(str(action.get("type")), ()):
                if isinstance(text := action.get(name), str) and text:
                    found.append(("actions", text))
    return found


def template_field_keys(paths: Iterable[str]) -> list[str]:
    """The keys of the fields among the values a template uses (`field.<key>`), sorted."""
    return sorted({path.split(".")[1] for path in paths if path.startswith(f"{FIELD}.")})


_NAME_SETS = frozenset({"groups", "document_types", "required_document_types"})


def _sorted(data: JsonObject) -> JsonObject:
    """The sets of names in `data` sorted by name, as people read them."""
    return {
        key: sorted(value, key=lambda item: str(item).casefold())
        if key in _NAME_SETS and isinstance(value, list)
        else value
        for key, value in data.items()
    }


# --- kinds ------------------------------------------------------------------------------------


class _Spec:
    """A kind's settings: `keys` in the JSON of the API (ids), `values` what an item has,
    `read` that JSON into what the services take (only the keys given), `write` back."""

    shape: Shape
    keys: tuple[str, ...]
    unit: frozenset[str] = frozenset()
    unit_needed: bool = False
    always: frozenset[str] = frozenset()

    def values(self, item: Any) -> Values:
        raise NotImplementedError

    def read(self, data: JsonObject, name: str) -> Values:
        raise NotImplementedError

    def write(self, values: Values) -> JsonObject:
        raise NotImplementedError

    def defaults(self, kind: PresetKind) -> JsonObject:
        raise NotImplementedError


@dataclass(frozen=True)
class _Key:
    """A setting: `read` from its JSON (ValidationError), `write` into it."""

    read: Callable[[JsonValue, str], Any]
    write: Callable[[Any], JsonValue] = lambda value: value


class _Simple(_Spec):
    """A kind whose settings are read each on its own, the services taking them as they are."""

    table: Mapping[str, _Key]
    blank: JsonObject

    def __init__(
        self,
        shape: Shape,
        table: Mapping[str, _Key],
        blank: JsonObject,
        *,
        always: frozenset[str] = frozenset(),
        get: Callable[[Any], Values],
    ) -> None:
        self.shape = shape
        self.table = table
        self.keys = tuple(table)
        self.blank = blank
        self.always = always
        self._get = get

    def values(self, item: Any) -> Values:
        return self._get(item)

    def read(self, data: JsonObject, name: str) -> Values:
        return {
            key: self.table[key].read(value, key)
            for key, value in data.items()
            if key in self.table
        }

    def write(self, values: Values) -> JsonObject:
        return {key: self.table[key].write(value) for key, value in values.items()}

    def defaults(self, kind: PresetKind) -> JsonObject:
        return dict(self.blank)


class _Tags(_Simple):
    def defaults(self, kind: PresetKind) -> JsonObject:
        scope = kind.scope or TagScope.DOCUMENT
        return {**self.blank, "assignment": scope.assignment.value, "shown": scope.shown}


class _Rules(_Spec):
    shape: Shape = "rule"
    keys = (*RULE_DEFINITION, "scope", "space_id")
    unit = frozenset(RULE_DEFINITION)
    unit_needed = True

    def values(self, item: Rule) -> Values:
        return {"definition": item.definition, "scope": item.scope, "space": item.space_id}

    def read(self, data: JsonObject, name: str) -> Values:
        found: Values = {}
        definition = {key: value for key, value in data.items() if key in self.unit}
        if definition or set(data) <= self.unit:
            found["definition"] = definition_from_json({**definition, "name": name})
        if "scope" in data:
            found["scope"] = _enum(RuleScope)(data["scope"], "scope")
        if "space_id" in data:
            found["space"] = _id_or_none(SpaceId)(data["space_id"], "space")
        return found

    def write(self, values: Values) -> JsonObject:
        data: JsonObject = {}
        definition: RuleDefinition | None = values.get("definition")
        if definition is not None:
            written_ = definition_to_json(definition)
            del written_["name"]
            data.update(written_)
            data.setdefault("date", None)
        if "scope" in values:
            data["scope"] = values["scope"].value
        if "space" in values:
            space = values["space"]
            data["space_id"] = None if space is None else str(space)
        return data

    def defaults(self, kind: PresetKind) -> JsonObject:
        return {
            "priority": DEFAULT_PRIORITY,
            "triggers": [trigger.value for trigger in sorted(DEFAULT_TRIGGERS)],
            "date": None,
            "conditions": None,
            "space": None,
        }


class _Lenses(_Spec):
    shape: Shape = "lens"
    keys = (
        "filter",
        "query",
        "sort",
        "sort_field_id",
        "grouping",
        "layout",
        "card_field_ids",
        "due_field_id",
    )
    unit = frozenset({"filter"})

    def values(self, item: Lens) -> Values:
        return {
            "filter": item.filter,
            "query": item.query,
            "sort": item.sort,
            "sort_field_id": item.sort_field_id,
            "grouping": item.grouping,
            "layout": item.layout,
            "card_field_ids": item.card_field_ids,
            "due_field_id": item.due_field_id,
        }

    def read(self, data: JsonObject, name: str) -> Values:
        found: Values = {}
        for key, value in data.items():
            match key:
                case "filter":
                    found[key] = lens_filter_from_json(value)
                    found[key].check_values()
                case "query":
                    found[key] = _text_or_none(value, key)
                    checked_query(found[key])
                case "sort":
                    found[key] = None if value is None else _enum(LensSort)(value, key)
                case "sort_field_id" | "due_field_id":
                    found[key] = _id_or_none(FieldId)(value, key)
                case "grouping":
                    found[key] = _enum(Grouping)(value, key)
                case "layout":
                    found[key] = _enum(Layout)(value, key)
                case "card_field_ids":
                    found[key] = _ids(FieldId)(value, key)
                    if len(found[key]) > MAX_CARD_FIELDS:
                        raise ValidationError(f"{key}: at most {MAX_CARD_FIELDS}")
        return found

    def write(self, values: Values) -> JsonObject:
        data: JsonObject = {}
        for key, value in values.items():
            match key:
                case "filter":
                    data[key] = lens_filter_to_json(value)
                case "sort" | "grouping" | "layout":
                    data[key] = None if value is None else value.value
                case "sort_field_id" | "due_field_id":
                    data[key] = None if value is None else str(value)
                case "card_field_ids":
                    data[key] = [str(id) for id in value]
                case _:
                    data[key] = value
        return data

    def defaults(self, kind: PresetKind) -> JsonObject:
        return {
            "filter": {},
            "query": None,
            "sort": None,
            "sort_field": None,
            "grouping": Grouping.NONE.value,
            "layout": Layout.GRID.value,
            "card_fields": [],
            "due_field": None,
        }


# --- readers ----------------------------------------------------------------------------------


def _text_or_none(value: JsonValue, where: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValidationError(f"{where}: expected text")
    return value


def _text(value: JsonValue, where: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{where}: expected text")
    return value


def _bool(value: JsonValue, where: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationError(f"{where}: expected true or false")
    return value


def _bool_or_none(value: JsonValue, where: str) -> bool | None:
    return None if value is None else _bool(value, where)


def _int(value: JsonValue, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{where}: expected a whole number")
    return value


def _texts(value: JsonValue, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValidationError(f"{where}: expected a list of texts")
    return tuple(str(item) for item in value)


def _uuid(value: JsonValue, where: str) -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise ValidationError(f"{where}: {value!r} is no id") from None


def _ids[I: UUID](kind: Callable[[UUID], I]) -> Callable[[JsonValue, str], tuple[I, ...]]:
    def read_(value: JsonValue, where: str) -> tuple[I, ...]:
        if not isinstance(value, list):
            raise ValidationError(f"{where}: expected a list")
        return tuple(dict.fromkeys(kind(_uuid(item, where)) for item in value))

    return read_


def _ids_or_none[I: UUID](
    kind: Callable[[UUID], I],
) -> Callable[[JsonValue, str], tuple[I, ...] | None]:
    def read_(value: JsonValue, where: str) -> tuple[I, ...] | None:
        return None if value is None else _ids(kind)(value, where)

    return read_


def _id_or_none[I: UUID](kind: Callable[[UUID], I]) -> Callable[[JsonValue, str], I | None]:
    def read_(value: JsonValue, where: str) -> I | None:
        return None if value is None else kind(_uuid(value, where))

    return read_


def _enum[E: StrEnum](kind: type[E]) -> Callable[[JsonValue, str], E]:
    def read_(value: JsonValue, where: str) -> E:
        try:
            return kind(str(value))
        except ValueError:
            allowed = ", ".join(item.value for item in kind)
            raise ValidationError(f"{where}: one of {allowed}, not {value!r}") from None

    return read_


def _retention(value: JsonValue, where: str) -> RetentionPeriod | None:
    return None if value is None else period_from_json(value, where)


def _write_retention(value: RetentionPeriod | None) -> JsonValue:
    return None if value is None else period_to_json(value)


def _write_ids(value: tuple[UUID, ...] | frozenset[UUID] | None) -> JsonValue:
    return None if value is None else [str(id) for id in sorted(value)]


def _write_id(value: UUID | None) -> JsonValue:
    return None if value is None else str(value)


def _write_enum(value: StrEnum | None) -> JsonValue:
    return None if value is None else value.value


def _checked[T](
    read: Callable[[JsonValue, str], T], check: Callable[[T], object]
) -> Callable[[JsonValue, str], T]:
    """`read`, then `check` what it read as the domain does when it saves it (ValidationError);
    the value as read."""

    def read_(value: JsonValue, where: str) -> T:
        found = read(value, where)
        check(found)
        return found

    return read_


def _at_most(limit: int) -> Callable[[str | None], None]:
    def check(text: str | None) -> None:
        if text is not None and len(text) > limit:
            raise ValidationError(because(ReasonCode.INPUT_TOO_LONG, max=limit))

    return check


_TEXT = _Key(_text_or_none)
_DESCRIPTION = _Key(_checked(_text_or_none, checked_description))
_ICON = _Key(_checked(_text_or_none, checked_icon))
_RETENTION = _Key(_retention, _write_retention)
_NAME_LENGTHS: Mapping[PresetKind, int] = {
    PresetKind.WEBHOOK: MAX_WEBHOOK_NAME,
    PresetKind.LENS: MAX_LENS_NAME,
}


# --- the lens's filter ------------------------------------------------------------------------

_FILTER_LISTS = {
    "contact_ids": ContactId,
    "document_type_ids": DocumentTypeId,
    "contact_group_ids": TagId,
    "document_type_group_ids": TagId,
    "topic_ids": TagId,
    "tag_ids": TagId,
    "space_ids": SpaceId,
}
_FILTER_KEYS = frozenset(
    {
        *_FILTER_LISTS,
        *(f"not_{key}" for key in _FILTER_LISTS),
        "field_id",
        "field_from",
        "field_to",
        "document_date_from",
        "document_date_to",
        "document_period",
        "facts",
        "without",
        "in_inbox",
        "hidden",
        "expired",
        "resubmission",
        "conditions",
    }
)
_HIDDEN: Mapping[bool | None, str] = {False: "false", True: "true", None: "any"}


def lens_filter_to_json(filter: LensFilter) -> JsonObject:
    """The filter with the keys of the API's lens (`LensFilterBody`), a fact with its value;
    only what it sets (no empty list, no null, `hidden` only other than `false`)."""
    data: JsonObject = {}
    for key in _FILTER_LISTS:
        data[key] = [str(id) for id in getattr(filter, key)]
        data[f"not_{key}"] = [str(id) for id in getattr(filter, f"not_{key}")]
    data.update(
        {
            "field_id": _write_id(filter.field_id),
            "field_from": _day_json(filter.field_from),
            "field_to": _day_json(filter.field_to),
            "document_date_from": _day_json(filter.date_from),
            "document_date_to": _day_json(filter.date_to),
            "document_period": _write_enum(filter.relative_period),
            "facts": [{"kind": item.kind.value, "value": item.value} for item in filter.facts],
            "without": [item.value for item in filter.without],
            "in_inbox": filter.in_inbox,
            "hidden": _HIDDEN[filter.hidden],
            "expired": filter.expired,
            "resubmission": filter.resubmitted,
            "conditions": None
            if filter.conditions is None
            else conditions_to_json(filter.conditions),
        }
    )
    return {
        key: value
        for key, value in data.items()
        if value not in (None, []) and (key, value) != ("hidden", "false")
    }


def lens_filter_from_json(value: JsonValue) -> LensFilter:
    """As `lens_filter_to_json` writes it, each key optional; ValidationError, naming the
    place, for what does not fit."""
    if not isinstance(value, dict):
        raise ValidationError("filter: expected a mapping")
    unknown = sorted(set(value) - _FILTER_KEYS)
    if unknown:
        raise ValidationError(f"filter: unknown key '{unknown[0]}'")
    found: dict[str, Any] = {}
    for key, kind in _FILTER_LISTS.items():
        for name in (key, f"not_{key}"):
            if name in value:
                found[name] = _ids(kind)(value[name], f"filter.{name}")
    if "field_id" in value:
        found["field_id"] = _id_or_none(FieldId)(value["field_id"], "filter.field_id")
    for key, target in (
        ("field_from", "field_from"),
        ("field_to", "field_to"),
        ("document_date_from", "date_from"),
        ("document_date_to", "date_to"),
    ):
        if key in value:
            found[target] = _day(value[key], f"filter.{key}")
    if value.get("document_period") is not None:
        found["relative_period"] = _enum(RelativePeriod)(
            value["document_period"], "filter.document_period"
        )
    if "facts" in value:
        found["facts"] = _facts(value["facts"])
    if "without" in value:
        found["without"] = tuple(
            _enum(Without)(item, "filter.without") for item in _texts(value["without"], "without")
        )
    for key, target in (("in_inbox", "in_inbox"), ("expired", "expired")):
        if key in value:
            found[target] = _bool_or_none(value[key], f"filter.{key}")
    if "resubmission" in value:
        found["resubmitted"] = _bool_or_none(value["resubmission"], "filter.resubmission")
    if "hidden" in value:
        hidden = {text: state for state, text in _HIDDEN.items()}
        if value["hidden"] not in hidden:
            raise ValidationError("filter.hidden: one of false, true, any")
        found["hidden"] = hidden[str(value["hidden"])]
    if value.get("conditions") is not None:
        found["conditions"] = conditions_from_json(value["conditions"], "filter.conditions")
    return LensFilter(**found)


def _facts(value: JsonValue) -> tuple[FactCriterion, ...]:
    if not isinstance(value, list):
        raise ValidationError("filter.facts: expected a list")
    found: list[FactCriterion] = []
    for index, item in enumerate(value):
        where = f"filter.facts[{index}]"
        if not isinstance(item, dict) or set(item) - {"kind", "value"}:
            raise ValidationError(f"{where}: expected kind and value")
        found.append(
            FactCriterion(
                _enum(IdentifierKind)(item.get("kind"), f"{where}.kind"),
                _text_or_none(item.get("value"), f"{where}.value"),
            )
        )
    return tuple(found)


def _day(value: JsonValue, where: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError(f"{where}: expected a day (YYYY-MM-DD)") from None


def _day_json(value: date | None) -> JsonValue:
    return None if value is None else value.isoformat()


# --- the table --------------------------------------------------------------------------------


def _document_type(item: DocumentType) -> Values:
    return {
        "description": item.description,
        "title_pattern": item.title_pattern,
        "group_ids": tuple(item.group_ids),
        "icon": item.icon,
        "relation_target": item.relation_target,
        "retention": item.retention,
    }


def _tag(item: Tag) -> Values:
    return {
        "parent_id": item.parent_id,
        "assignment": item.assignment,
        "shown": item.shown,
        "icon": item.icon,
        "color": item.color,
        "retention": item.retention,
    }


def _field(item: FieldDefinition) -> Values:
    return {
        "data_type": item.data_type,
        "document_type_ids": None
        if item.document_type_ids is None
        else tuple(item.document_type_ids),
        "choices": item.choices,
        "required": item.required,
        "required_document_type_ids": tuple(item.required_types),
        "description": item.description,
        "assignment": item.assignment,
        "template": item.template,
        "position": item.position,
    }


def _webhook(item: Webhook) -> Values:
    return {
        "event_types": tuple(sorted(item.event_types)),
        "signed": item.encrypted_secret is not None,
        "headers": item.header_names,
        "body": item.body,
        "body_template": item.body_template,
        "max_open_tasks": item.max_open_tasks,
    }


_SPECS: Mapping[PresetKind, _Spec] = {
    PresetKind.DOCUMENT_TYPE: _Simple(
        "document_type",
        {
            "description": _DESCRIPTION,
            "title_pattern": _Key(_checked(_text_or_none, checked_title_pattern)),
            "group_ids": _Key(_checked(_ids(TagId), checked_groups), _write_ids),
            "icon": _ICON,
            "relation_target": _Key(_bool),
            "retention": _RETENTION,
        },
        {
            "description": None,
            "title_pattern": None,
            "groups": [],
            "icon": None,
            "relation_target": False,
            "retention": None,
        },
        get=_document_type,
    ),
    **{
        kind: _Tags(
            "tag",
            {
                "parent_id": _Key(_id_or_none(TagId), _write_id),
                "assignment": _Key(
                    _checked(_enum(Assignment), partial(check_tag_assignment, scope)),
                    _write_enum,
                ),
                "shown": _Key(_bool),
                "icon": _ICON,
                "color": _Key(_checked(_text_or_none, checked_color)),
                "retention": _Key(
                    _checked(_retention, partial(check_tag_retention, scope)), _write_retention
                ),
            },
            {"parent": None, "icon": None, "color": None, "retention": None},
            get=_tag,
        )
        for scope, kind in TAG_KINDS.items()
    },
    PresetKind.FIELD: _Simple(
        "field",
        {
            "data_type": _Key(_enum(FieldType), _write_enum),
            "document_type_ids": _Key(_ids_or_none(DocumentTypeId), _write_ids),
            "choices": _Key(_checked(_texts, checked_choices), list),
            "required": _Key(_bool),
            "required_document_type_ids": _Key(_ids(DocumentTypeId), _write_ids),
            "description": _DESCRIPTION,
            "assignment": _Key(_enum(Assignment), _write_enum),
            "template": _Key(_checked(_text_or_none, _at_most(MAX_FIELD_TEMPLATE))),
            "position": _Key(_checked(_int, checked_position)),
        },
        {
            "document_types": None,
            "choices": [],
            "required": False,
            "required_document_types": [],
            "description": None,
            "assignment": Assignment.AUTO.value,
            "template": None,
            "position": 0,
        },
        always=frozenset({"data_type"}),
        get=_field,
    ),
    PresetKind.WEBHOOK: _Simple(
        "webhook",
        {
            "event_types": _Key(_checked(_texts, validate_event_types), list),
            "signed": _Key(_bool),
            "headers": _Key(_checked(_texts, validate_header_names), list),
            "body": _Key(_enum(BodyFormat), _write_enum),
            "body_template": _Key(_checked(_text_or_none, _at_most(MAX_BODY_TEMPLATE))),
            "max_open_tasks": _Key(_checked(_int, validate_open_tasks)),
        },
        {
            "signed": True,
            "headers": [],
            "body": BodyFormat.THIN.value,
            "body_template": None,
            "max_open_tasks": DEFAULT_OPEN_TASKS,
        },
        always=frozenset({"event_types"}),
        get=_webhook,
    ),
    PresetKind.RULE: _Rules(),
    PresetKind.LENS: _Lenses(),
}


def _spec(kind: PresetKind) -> _Spec:
    spec = _SPECS.get(kind)
    if spec is None:
        raise ValueError(f"a preset holds no {kind}")
    return spec


_RENAMES = {
    "group_ids": "groups",
    "parent_id": "parent",
    "document_type_ids": "document_types",
    "required_document_type_ids": "required_document_types",
    "space_id": "space",
    "sort_field_id": "sort_field",
    "card_field_ids": "card_fields",
    "due_field_id": "due_field",
}
