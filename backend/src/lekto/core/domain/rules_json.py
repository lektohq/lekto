"""Rule definitions as JSON, as they are stored and as the API takes them
(`definition_to_json`, `definition_from_json`). Reading names the place of what does not fit
(`actions[0].type: unknown action 'delete'`); values in conditions and actions keep their JSON
form (see `rules`).
"""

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
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    at_place,
    optional_uuid,
    require_bool,
    require_int,
    require_known,
    require_list,
    require_member,
    require_object,
    require_text,
    require_uuid,
)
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
    require_known(object_, {"base", "field_id", "bound", "shift", "end_of"}, where)
    base = require_member(DateBase, object_.get("base"), f"{where}.base")
    field_id = optional_uuid(object_.get("field_id"), f"{where}.field_id")
    bound, shift, end = (object_.get(key) for key in ("bound", "shift", "end_of"))
    block = None if shift is None else _shift(shift, f"{where}.shift")
    day = None if bound is None else require_member(Bound, bound, f"{where}.bound")
    end_of = None if end is None else require_member(End, end, f"{where}.end_of")
    with at_place(where):
        return DateTrigger(
            base=base,
            field_id=None if field_id is None else FieldId(field_id),
            bound=day,
            shift=block,
            end_of=end_of,
        )


def _shift(data: JsonValue, where: str) -> Shift:
    object_ = require_object(data, where)
    require_known(object_, {"count", "unit"}, where)
    count = object_.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or abs(count) > MAX_SHIFT:
        raise ValidationError(f"{where}.count: a whole number from -{MAX_SHIFT} to {MAX_SHIFT}")
    return Shift(count, require_member(Unit, object_.get("unit"), f"{where}.unit"))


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
    require_known(
        object_, {"name", "priority", "triggers", "conditions", "actions", "date"}, "rule"
    )
    defaults = _strings(sorted(trigger.value for trigger in DEFAULT_TRIGGERS))
    triggers = require_list(object_.get("triggers", defaults), "triggers")
    actions = require_list(object_.get("actions"), "actions")
    # `null`: an update dropped every condition (`RuleDefinition.conditions`).
    dropped = "conditions" in object_ and object_["conditions"] is None
    date = object_.get("date")
    return RuleDefinition(
        name=require_text(object_.get("name"), "name"),
        priority=require_int(object_.get("priority", DEFAULT_PRIORITY), "priority"),
        triggers=frozenset(require_member(Trigger, item, "triggers") for item in triggers),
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
    require_known(
        object_,
        {"field", "op", "value", "field_id", "case_sensitive", "path", "fact_kind"},
        where,
    )
    field = require_member(ConditionField, object_.get("field"), f"{where}.field")
    op = require_member(Operator, object_.get("op"), f"{where}.op")
    fact_kind = object_.get("fact_kind")
    if fact_kind is not None:
        fact_kind = require_member(IdentifierKind, fact_kind, f"{where}.fact_kind")
    field_id = optional_uuid(object_.get("field_id"), f"{where}.field_id")
    path = object_.get("path")
    if path is not None:
        path = require_text(path, f"{where}.path")
    case_sensitive = require_bool(object_.get("case_sensitive", False), f"{where}.case_sensitive")
    with at_place(where):
        return Condition(
            field=field,
            op=op,
            value=object_.get("value"),
            field_id=None if field_id is None else FieldId(field_id),
            case_sensitive=case_sensitive,
            path=path,
            fact_kind=fact_kind,
        )


_ACTION_KEYS: dict[str, tuple[str, ...]] = {
    "set_space": ("space_id",),
    "set_contact": ("contact_id",),
    "set_document_type": ("document_type_id",),
    "set_topic": ("topic_id",),
    "set_title": ("template",),
    "add_tags": ("tag_ids",),
    "remove_tags": ("tag_ids",),
    "set_field": ("field_id", "value"),
    "force_review": ("reason",),
    "send_webhook": ("webhook_id",),
    "notify": ("recipients", "user_ids", "title", "text"),
    "set_resubmission": ("date", "note"),
    "hide": (),
    "trash": (),
    "ask_webhook": ("name", "webhook_id", "timeout_seconds", "missing"),
    "condition": ("conditions",),
}
"""What the JSON form of each action holds beside its `type`."""


def action_from_json(data: JsonValue, where: str = "action") -> Action:
    object_ = require_object(data, where)
    kind = object_.get("type")
    if not isinstance(kind, str) or kind not in _ACTION_KEYS:
        raise ValidationError(f"{where}.type: unknown action {kind!r}")
    require_known(object_, {"type", *_ACTION_KEYS[kind]}, where)
    with at_place(where):
        match kind:
            case "set_space":
                return SetSpace(SpaceId(require_uuid(object_.get("space_id"), "space_id")))
            case "set_contact":
                return SetContact(ContactId(require_uuid(object_.get("contact_id"), "contact_id")))
            case "set_document_type":
                type_id = require_uuid(object_.get("document_type_id"), "document_type_id")
                return SetDocumentType(DocumentTypeId(type_id))
            case "set_topic":
                return SetTopic(TagId(require_uuid(object_.get("topic_id"), "topic_id")))
            case "set_title":
                return SetTitle(require_text(object_.get("template"), "template"))
            case "add_tags" | "remove_tags":
                ids = require_list(object_.get("tag_ids"), "tag_ids")
                tags = frozenset(TagId(require_uuid(item, "tag_ids")) for item in ids)
                return AddTags(tags) if kind == "add_tags" else RemoveTags(tags)
            case "set_field":
                return SetField(
                    FieldId(require_uuid(object_.get("field_id"), "field_id")),
                    object_.get("value"),
                )
            case "force_review":
                return ForceReview(require_text(object_.get("reason"), "reason"))
            case "send_webhook":
                return SendWebhook(WebhookId(require_uuid(object_.get("webhook_id"), "webhook_id")))
            case "notify":
                users = require_list(object_.get("user_ids", []), "user_ids")
                recipients = object_.get("recipients", Recipients.EDITORS.value)
                return Notify(
                    title=require_text(object_.get("title"), "title"),
                    text=require_text(object_.get("text", ""), "text"),
                    recipients=require_member(Recipients, recipients, "recipients"),
                    user_ids=frozenset(UserId(require_uuid(item, "user_ids")) for item in users),
                )
            case "set_resubmission":
                note = require_text(object_.get("note", ""), "note")
                return SetResubmission(date_trigger_from_json(object_.get("date"), "date"), note)
            case "hide":
                return Hide()
            case "trash":
                return MoveToTrash()
            case "ask_webhook":
                timeout = object_.get("timeout_seconds", AskWebhook.timeout_seconds)
                return AskWebhook(
                    name=require_text(object_.get("name"), "name"),
                    webhook_id=WebhookId(require_uuid(object_.get("webhook_id"), "webhook_id")),
                    timeout_seconds=require_int(timeout, "timeout_seconds"),
                    missing=require_member(
                        Missing, object_.get("missing", Missing.RED.value), "missing"
                    ),
                )
            case "condition":
                # `null`: an update dropped every condition of the step (`StepCondition`).
                if "conditions" in object_ and object_["conditions"] is None:
                    return StepCondition(None)
                return StepCondition(group_from_json(object_.get("conditions"), "conditions"))
    raise AssertionError(f"no reader for the action {kind!r}")


# --- helpers ----------------------------------------------------------------------------------


def _strings(items: list[str]) -> list[JsonValue]:
    return list(items)
