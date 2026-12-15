"""Rule definitions as JSON, as they are stored and as the API takes them
(`definition_to_json`, `definition_from_json`). Reading names the place of what does not fit
(`actions[0].type: unknown action 'delete'`); values in conditions and actions keep their JSON
form (see `rules`).
"""

from collections.abc import Mapping
from enum import StrEnum

from lekto.core.domain.condition_tree import group_from_json as tree_from_json
from lekto.core.domain.condition_tree import group_to_json as tree_to_json
from lekto.core.domain.date_trigger import Bound, DateBase, DateTrigger
from lekto.core.domain.dates import MAX_SHIFT, End, Shift, Unit
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
    WebhookId,
)
from lekto.core.domain.json_value import JsonObject, JsonValue, require_object, require_uuid
from lekto.core.domain.rules import (
    DEFAULT_PRIORITY,
    DEFAULT_TRIGGERS,
    Action,
    AddTags,
    AskWebhook,
    Condition,
    ConditionField,
    ForceReview,
    Group,
    Hide,
    Missing,
    MoveToTrash,
    Notify,
    Operator,
    Recipients,
    RemoveTags,
    RuleDefinition,
    SendWebhook,
    SetContact,
    SetDocumentType,
    SetField,
    SetResubmission,
    SetSpace,
    SetTitle,
    SetTopic,
    StepCondition,
    Trigger,
)


def definition_to_json(definition: RuleDefinition) -> JsonObject:
    """`date` only for a rule with the trigger `date`."""
    data: JsonObject = {
        "name": definition.name,
        "priority": definition.priority,
        "triggers": _strings(sorted(trigger.value for trigger in definition.triggers)),
        "conditions": None
        if definition.conditions is None
        else group_to_json(definition.conditions),
        "actions": [action_to_json(action) for action in definition.actions],
    }
    if definition.date is not None:
        data["date"] = date_trigger_to_json(definition.date)
    return data


def date_trigger_to_json(trigger: DateTrigger) -> JsonObject:
    """`{"base", "field_id", "bound", "shift": {"count", "unit"}, "end_of"}`, each but `base`
    null where it is not given."""
    return {
        "base": trigger.base.value,
        "field_id": None if trigger.field_id is None else str(trigger.field_id),
        "bound": None if trigger.bound is None else trigger.bound.value,
        "shift": None
        if trigger.shift is None
        else {"count": trigger.shift.count, "unit": trigger.shift.unit.value},
        "end_of": None if trigger.end_of is None else trigger.end_of.value,
    }


def date_trigger_from_json(data: JsonValue, where: str = "date") -> DateTrigger:
    """ValidationError, naming the place, if `data` is no trigger `date`."""
    object_ = require_object(data, where)
    _only(object_, {"base", "field_id", "bound", "shift", "end_of"}, where)
    field_id = object_.get("field_id")
    bound = object_.get("bound")
    end = object_.get("end_of")
    shift = object_.get("shift")
    try:
        return DateTrigger(
            base=_enum(DateBase, object_.get("base"), f"{where}.base"),
            field_id=None if field_id is None else FieldId(require_uuid(field_id, "field_id")),
            bound=None if bound is None else _enum(Bound, bound, f"{where}.bound"),
            shift=None if shift is None else _shift(shift, f"{where}.shift"),
            end_of=None if end is None else _enum(End, end, f"{where}.end_of"),
        )
    except ValidationError as error:
        if str(error).startswith(where):
            raise
        raise ValidationError(f"{where}: {error}") from None


def _shift(data: JsonValue, where: str) -> Shift:
    object_ = require_object(data, where)
    _only(object_, {"count", "unit"}, where)
    count = object_.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or abs(count) > MAX_SHIFT:
        raise ValidationError(f"{where}.count: a whole number from -{MAX_SHIFT} to {MAX_SHIFT}")
    return Shift(count, _enum(Unit, object_.get("unit"), f"{where}.unit"))


def group_to_json(group: Group[Condition]) -> JsonObject:
    return tree_to_json(group, condition_to_json)


def condition_to_json(condition: Condition) -> JsonObject:
    data: JsonObject = {"field": condition.field.value, "op": condition.op.value}
    if condition.field_id is not None:
        data["field_id"] = str(condition.field_id)
    if condition.path is not None:
        data["path"] = condition.path
    if condition.value is not None:
        data["value"] = condition.value
    if condition.case_sensitive:
        data["case_sensitive"] = True
    if condition.fact_kind is not None:
        data["fact_kind"] = condition.fact_kind.value
    return data


def action_to_json(action: Action) -> JsonObject:
    match action:
        case SetSpace(space_id=space):
            return {"type": action.type, "space_id": str(space)}
        case SetContact(contact_id=contact):
            return {"type": action.type, "contact_id": str(contact)}
        case SetDocumentType(document_type_id=document_type):
            return {"type": action.type, "document_type_id": str(document_type)}
        case SetTopic(topic_id=topic):
            return {"type": action.type, "topic_id": str(topic)}
        case SetTitle(template=template):
            return {"type": action.type, "template": template}
        case AddTags(tag_ids=tags) | RemoveTags(tag_ids=tags):
            return {"type": action.type, "tag_ids": _strings(sorted(str(tag) for tag in tags))}
        case SetField(field_id=field, value=value):
            return {"type": action.type, "field_id": str(field), "value": value}
        case ForceReview(reason=reason):
            return {"type": action.type, "reason": reason}
        case SendWebhook(webhook_id=webhook):
            return {"type": action.type, "webhook_id": str(webhook)}
        case Notify():
            return {
                "type": action.type,
                "recipients": action.recipients.value,
                "user_ids": _strings(sorted(str(user) for user in action.user_ids)),
                "title": action.title,
                "text": action.text,
            }
        case SetResubmission(date=block, note=note):
            return {"type": action.type, "date": date_trigger_to_json(block), "note": note}
        case Hide() | MoveToTrash():
            return {"type": action.type}
        case AskWebhook():
            return {
                "type": action.type,
                "name": action.name,
                "webhook_id": str(action.webhook_id),
                "timeout_seconds": action.timeout_seconds,
                "missing": action.missing.value,
            }
        case StepCondition(conditions=group):
            return {
                "type": action.type,
                "conditions": None if group is None else group_to_json(group),
            }


def definition_from_json(data: JsonValue) -> RuleDefinition:
    """ValidationError, naming the place, if `data` is no valid definition."""
    object_ = require_object(data, "rule")
    _only(object_, {"name", "priority", "triggers", "conditions", "actions", "date"}, "rule")
    triggers = object_.get("triggers", sorted(trigger.value for trigger in DEFAULT_TRIGGERS))
    if not isinstance(triggers, list):
        raise ValidationError("triggers: expected a list")
    actions = object_.get("actions")
    if not isinstance(actions, list):
        raise ValidationError("actions: expected a list")
    priority = object_.get("priority", DEFAULT_PRIORITY)
    if not isinstance(priority, int):
        raise ValidationError("priority: expected a whole number")
    name = object_.get("name")
    if not isinstance(name, str):
        raise ValidationError("name: expected text")
    # `null`: an update dropped every condition (`RuleDefinition.conditions`).
    dropped = "conditions" in object_ and object_["conditions"] is None
    date = object_.get("date")
    return RuleDefinition(
        name=name,
        priority=priority,
        triggers=frozenset(_enum(Trigger, item, "triggers") for item in triggers),
        date=None if date is None else date_trigger_from_json(date),
        conditions=None if dropped else group_from_json(object_.get("conditions"), "conditions"),
        actions=tuple(
            action_from_json(item, f"actions[{index}]") for index, item in enumerate(actions)
        ),
    )


def group_from_json(data: JsonValue, where: str = "conditions") -> Group[Condition]:
    return tree_from_json(data, condition_from_json, where)


def condition_from_json(data: JsonValue, where: str = "condition") -> Condition:
    object_ = require_object(data, where)
    _only(
        object_,
        {"field", "op", "value", "field_id", "case_sensitive", "path", "fact_kind"},
        where,
    )
    fact_kind = object_.get("fact_kind")
    field_id = object_.get("field_id")
    path = object_.get("path")
    if path is not None and not isinstance(path, str):
        raise ValidationError(f"{where}.path: expected text")
    case_sensitive = object_.get("case_sensitive", False)
    if not isinstance(case_sensitive, bool):
        raise ValidationError(f"{where}.case_sensitive: expected true or false")
    try:
        return Condition(
            field=_enum(ConditionField, object_.get("field"), f"{where}.field"),
            op=_enum(Operator, object_.get("op"), f"{where}.op"),
            value=object_.get("value"),
            field_id=None if field_id is None else FieldId(require_uuid(field_id, "field_id")),
            case_sensitive=case_sensitive,
            path=path,
            fact_kind=None
            if fact_kind is None
            else _enum(IdentifierKind, fact_kind, f"{where}.fact_kind"),
        )
    except ValidationError as error:
        raise ValidationError(f"{where}: {error}") from None


def action_from_json(data: JsonValue, where: str = "action") -> Action:
    object_ = require_object(data, where)
    kind = object_.get("type")
    try:
        match kind:
            case "set_space":
                _only(object_, {"type", "space_id"}, where)
                return SetSpace(SpaceId(require_uuid(object_.get("space_id"), "space_id")))
            case "set_contact":
                _only(object_, {"type", "contact_id"}, where)
                return SetContact(ContactId(require_uuid(object_.get("contact_id"), "contact_id")))
            case "set_document_type":
                _only(object_, {"type", "document_type_id"}, where)
                type_id = require_uuid(object_.get("document_type_id"), "document_type_id")
                return SetDocumentType(DocumentTypeId(type_id))
            case "set_topic":
                _only(object_, {"type", "topic_id"}, where)
                return SetTopic(TagId(require_uuid(object_.get("topic_id"), "topic_id")))
            case "set_title":
                _only(object_, {"type", "template"}, where)
                template = object_.get("template")
                if not isinstance(template, str):
                    raise ValidationError("template: expected text")
                return SetTitle(template)
            case "add_tags" | "remove_tags":
                _only(object_, {"type", "tag_ids"}, where)
                ids = object_.get("tag_ids")
                if not isinstance(ids, list):
                    raise ValidationError("tag_ids: expected a list")
                tags = frozenset(TagId(require_uuid(item, "tag_ids")) for item in ids)
                return AddTags(tags) if kind == "add_tags" else RemoveTags(tags)
            case "set_field":
                _only(object_, {"type", "field_id", "value"}, where)
                return SetField(
                    FieldId(require_uuid(object_.get("field_id"), "field_id")),
                    object_.get("value"),
                )
            case "force_review":
                _only(object_, {"type", "reason"}, where)
                reason = object_.get("reason")
                if not isinstance(reason, str):
                    raise ValidationError("reason: expected text")
                return ForceReview(reason)
            case "send_webhook":
                _only(object_, {"type", "webhook_id"}, where)
                return SendWebhook(WebhookId(require_uuid(object_.get("webhook_id"), "webhook_id")))
            case "notify":
                _only(object_, {"type", "recipients", "user_ids", "title", "text"}, where)
                title, text = object_.get("title"), object_.get("text", "")
                if not isinstance(title, str) or not isinstance(text, str):
                    raise ValidationError("title, text: expected text")
                users = object_.get("user_ids", [])
                if not isinstance(users, list):
                    raise ValidationError("user_ids: expected a list")
                recipients = object_.get("recipients", Recipients.EDITORS.value)
                if recipients not in tuple(Recipients):
                    raise ValidationError(f"recipients: {recipients!r}")
                return Notify(
                    title=title,
                    text=text,
                    recipients=Recipients(str(recipients)),
                    user_ids=frozenset(UserId(require_uuid(item, "user_ids")) for item in users),
                )
            case "set_resubmission":
                _only(object_, {"type", "date", "note"}, where)
                note = object_.get("note", "")
                if not isinstance(note, str):
                    raise ValidationError("note: expected text")
                return SetResubmission(date_trigger_from_json(object_.get("date"), "date"), note)
            case "hide":
                _only(object_, {"type"}, where)
                return Hide()
            case "trash":
                _only(object_, {"type"}, where)
                return MoveToTrash()
            case "ask_webhook":
                _only(object_, {"type", "name", "webhook_id", "timeout_seconds", "missing"}, where)
                name = object_.get("name")
                if not isinstance(name, str):
                    raise ValidationError("name: expected text")
                timeout = object_.get("timeout_seconds", AskWebhook.timeout_seconds)
                if isinstance(timeout, bool) or not isinstance(timeout, int):
                    raise ValidationError("timeout_seconds: expected a whole number")
                return AskWebhook(
                    name=name,
                    webhook_id=WebhookId(require_uuid(object_.get("webhook_id"), "webhook_id")),
                    timeout_seconds=timeout,
                    missing=_enum(Missing, object_.get("missing", Missing.RED.value), "missing"),
                )
            case "condition":
                _only(object_, {"type", "conditions"}, where)
                # `null`: an update dropped every condition of the step (`StepCondition`).
                if "conditions" in object_ and object_["conditions"] is None:
                    return StepCondition(None)
                return StepCondition(group_from_json(object_.get("conditions"), "conditions"))
    except ValidationError as error:
        raise ValidationError(f"{where}: {error}") from None
    raise ValidationError(f"{where}.type: unknown action {kind!r}")


# --- helpers ----------------------------------------------------------------------------------


def _strings(items: list[str]) -> list[JsonValue]:
    return list(items)


def _only(data: Mapping[str, JsonValue], allowed: set[str], where: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValidationError(f"{where}: unknown key '{unknown[0]}'")


def _enum[E: StrEnum](kind: type[E], value: JsonValue, where: str) -> E:
    try:
        return kind(str(value))
    except ValueError:
        raise ValidationError(f"{where}: unknown value {value!r}") from None
