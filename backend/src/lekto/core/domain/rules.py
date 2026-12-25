"""Rules: data that tags, files and checks documents.

A rule has a scope, triggers, a tree of conditions and actions:

- Scope: a global rule is made by an admin and acts on every document. A space rule belongs
  to a space, is made by its editors and acts on the documents in that space. Both have all
  actions; a rule files only into spaces whoever saved it last may file into, or hands a
  document over into another user's personal space (`rule_planner`).
- Triggers: a document arriving (`ingest`, the pipeline node `apply_rules`), a document being
  changed by a person (`change`), and a date of the document being reached (`date`, with its
  `DateTrigger`; `.knowledge/plans/date-trigger.md`).
- Conditions: groups of `all` (and) or `any` (or), each may be negated; a condition is field,
  operator and value.
- Actions: set space, contact, type, topic, title or a field, add or remove tags, force a
  review, send a webhook (a notification through a webhook of whoever saved the rule), notify,
  set the resubmission, hide the document or lay it in the trash.
- Steps (`.knowledge/decisions/2026-10-25-webhooks-and-tasks.md`): the actions are
  an ordered, linear sequence that may hold two more kinds: asking a webhook (`AskWebhook`, a task
  whose answer the steps after it see as `steps.<name>`) and a condition (`StepCondition`: if it
  does not hold, the rule ends there; the steps before it count). Each rule works on its own copy of
  the document and sees what its own steps before set; the rules are combined at the end.

The definition (name, priority, triggers, conditions, actions) is versioned: every change makes
a new version; old versions stay readable, the processing log refers to them. Enabling and
disabling make no version.

Definitions are stored as JSON (`rules_json`). Values in conditions and actions keep their
JSON form (field values as `field_to_json` writes them) and are read with the field
definitions where needed (`check_fields`). A stored definition is read as a valid one: it checks
itself as it is built. A limit tightened here comes with a revision that turns the stored rows
into what the limit allows.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import ClassVar, Literal, Self
from uuid import UUID

from lekto.core.domain.classification import field_key
from lekto.core.domain.condition_tree import MAX_CONDITIONS as MAX_CONDITIONS
from lekto.core.domain.condition_tree import MAX_DEPTH as MAX_DEPTH
from lekto.core.domain.condition_tree import Group as Group
from lekto.core.domain.condition_tree import GroupMode as GroupMode
from lekto.core.domain.condition_tree import check_limits, condition_places
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.documents import Channel
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import (
    FLOAT_REFUSED,
    FieldDefinition,
    FieldType,
    FieldValue,
    Writing,
    field_from_input,
    field_from_json,
    read_written,
    require_known_currency,
)
from lekto.core.domain.identifiers import IdentifierKind, normalise_identifier
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    RuleApplicationId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    WebhookId,
    new_id,
)
from lekto.core.domain.json_value import (
    JsonValue,
    as_date,
    as_decimal,
    at_place,
    require_date,
    require_uuid,
)
from lekto.core.domain.mail_traits import MAIL_OPERATORS, check_mail_value
from lekto.core.domain.master_data import DocumentType, TagScope
from lekto.core.domain.progress import Progress
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.tasks import DEFAULT_TIMEOUT, validate_timeout
from lekto.core.domain.text_match import MAX_PATH_TEXT, PATH_OPERATORS, check_pattern
from lekto.core.domain.validation import require_name, require_utc

DEFAULT_PRIORITY = 100
MIN_PRIORITY = 0
MAX_PRIORITY = 1000
MAX_ACTIONS = 20
MAX_TEXT = 500
MAX_RECIPIENTS = 20
"""The persons a rule notifies by name, at most (`Notify`)."""
NOTICE_TITLE = 100
NOTICE_TEXT = 300
"""Characters of a notification's title and text as a rule writes them (`Notify`), at most: a
notification is short, and its message must fit the push service's (4 KB)."""
MAX_PATTERN = 200
MAX_LIST = 100


MAIL_PREFIX = "mail_"
"""A document rule's condition on the mail the document came with: the prefix and the name of
the mail's trait (`mail_traits.MAIL_OPERATORS`), `mail_subject`."""


FOLDER_PREFIX = "folder_"
"""The same of a condition on the intake folder it came from: `folder_subfolder`."""


def mail_trait(field: ConditionField) -> str:
    """The mail's trait a condition field looks at: `subject` of `mail_subject`."""
    return field.value.removeprefix(MAIL_PREFIX)


def folder_trait(field: ConditionField) -> str:
    """What of the file in the intake folder a condition field looks at (`PathFacts.paths`):
    `subfolder` of `folder_subfolder`."""
    return field.value.removeprefix(FOLDER_PREFIX)


TEXT_TARGET = "text"
"""What a `matches` condition on the document's text runs against (`Condition.target`)."""


class RuleScope(StrEnum):
    GLOBAL = "global"
    SPACE = "space"


class Trigger(StrEnum):
    INGEST = "ingest"  # the pipeline node `apply_rules`
    CHANGE = "change"  # a person changed the document's metadata
    DATE = "date"  # a date of the document is reached (`RuleDefinition.date`)


DEFAULT_TRIGGERS = frozenset({Trigger.INGEST, Trigger.CHANGE})
"""The triggers of a rule that names none."""


class ConditionField(StrEnum):
    STEP = "step"  # what an earlier step brought (`steps.<path>`), in a condition step only
    CONTACT = "contact"
    CONTACT_GROUP = "contact_group"  # the groups of the document's contact
    DOCUMENT_TYPE = "document_type"
    DOCUMENT_TYPE_GROUP = "document_type_group"  # the groups of the document's type
    TOPIC = "topic"  # the document's topic: a topic given matches the ones below it too
    TAGS = "tags"
    CHANNEL = "channel"
    TEXT = "text"
    FIELD = "field"
    DOCUMENT_DATE = "document_date"
    FACT = "fact"  # a fact of the document, of `fact_kind`
    RELATION = "relation"  # a document it refers to: any, or of one of the types
    # The mail the document came with (`mail_origins`): its mailbox, sender, recipients, subject.
    MAIL_MAILBOX = "mail_mailbox"
    MAIL_SENDER = "mail_sender"
    MAIL_RECIPIENT = "mail_recipient"  # To or Cc
    MAIL_TO = "mail_to"
    MAIL_CC = "mail_cc"
    MAIL_SUBJECT = "mail_subject"
    MAIL_IMPORTANCE = "mail_importance"  # high, normal or low (`mail_traits`)
    MAIL_KEYWORD = "mail_keyword"  # an IMAP keyword the mail had on the server
    MAIL_FLAG = "mail_flag"  # flagged, in a colour
    # The intake folder the document came from (`folder_origins`): the folder, the subfolder the
    # file lay in below it, and the file's name.
    FOLDER = "folder"
    FOLDER_SUBFOLDER = "folder_subfolder"
    FOLDER_FILENAME = "folder_filename"
    RESUBMISSION = "resubmission"  # the day of the document's resubmission
    RETENTION = "retention"  # its retention date; kept for good is set and after every day
    HIDDEN = "hidden"  # whether it is hidden: `is` true or false


class Operator(StrEnum):
    IS = "is"  # for a topic: it, or one below it
    IN = "in"  # is one of; for tags, groups and topics: has one of (or one below it)
    CONTAINS = "contains"  # for tags and groups: has this one (or one below it)
    MATCHES = "matches"  # regular expression; a pattern of paths on a path (`PATH_FIELDS`)
    GT = "gt"  # for a period: starts after the date
    LT = "lt"  # for a period: ends before the date
    OVERLAPS = "overlaps"  # a period shares a day with the given one
    PRESENT = "present"
    MISSING = "missing"
    STARTS_WITH = "starts_with"  # text, regardless of case
    ENDS_WITH = "ends_with"


_REFERENCE_OPERATORS = frozenset({Operator.IS, Operator.IN, Operator.PRESENT, Operator.MISSING})
_TAG_OPERATORS = frozenset({Operator.CONTAINS, Operator.IN, Operator.PRESENT, Operator.MISSING})
_DATE_OPERATORS = frozenset(
    {Operator.IS, Operator.GT, Operator.LT, Operator.PRESENT, Operator.MISSING}
)
DATE_FIELDS = frozenset(
    {ConditionField.DOCUMENT_DATE, ConditionField.RESUBMISSION, ConditionField.RETENTION}
)
"""The conditions on a date of the document, compared alike."""
MAIL_FIELDS = frozenset(
    {
        ConditionField.MAIL_MAILBOX,
        ConditionField.MAIL_SENDER,
        ConditionField.MAIL_RECIPIENT,
        ConditionField.MAIL_TO,
        ConditionField.MAIL_CC,
        ConditionField.MAIL_SUBJECT,
        ConditionField.MAIL_IMPORTANCE,
        ConditionField.MAIL_KEYWORD,
        ConditionField.MAIL_FLAG,
    }
)
"""The conditions on the mail a document came with (none: it came otherwise)."""
PATH_FIELDS = frozenset({ConditionField.FOLDER_SUBFOLDER, ConditionField.FOLDER_FILENAME})
"""The conditions on a path: `matches` takes a pattern of paths there (`text_match`), no regular
expression."""
FOLDER_FIELDS = frozenset({ConditionField.FOLDER, *PATH_FIELDS})
"""The conditions on the intake folder a document came from (none: it came otherwise)."""
_FIELD_OPERATORS: dict[ConditionField, frozenset[Operator]] = (
    {
        ConditionField.STEP: frozenset(
            {
                Operator.IS,
                Operator.IN,
                Operator.CONTAINS,
                Operator.GT,
                Operator.LT,
                Operator.PRESENT,
                Operator.MISSING,
            }
        ),
        ConditionField.CONTACT: _REFERENCE_OPERATORS,
        ConditionField.CONTACT_GROUP: _TAG_OPERATORS,
        ConditionField.DOCUMENT_TYPE: _REFERENCE_OPERATORS,
        ConditionField.DOCUMENT_TYPE_GROUP: _TAG_OPERATORS,
        ConditionField.TOPIC: _REFERENCE_OPERATORS,
        ConditionField.TAGS: _TAG_OPERATORS,
        ConditionField.CHANNEL: frozenset({Operator.IS, Operator.IN}),
        ConditionField.TEXT: frozenset({Operator.CONTAINS, Operator.MATCHES}),
        ConditionField.DOCUMENT_DATE: _DATE_OPERATORS,
        ConditionField.FACT: frozenset(
            {Operator.IS, Operator.IN, Operator.MATCHES, Operator.PRESENT, Operator.MISSING}
        ),
        ConditionField.RELATION: _REFERENCE_OPERATORS,
        ConditionField.RESUBMISSION: _DATE_OPERATORS,
        ConditionField.RETENTION: _DATE_OPERATORS,
        ConditionField.HIDDEN: frozenset({Operator.IS}),
        ConditionField.MAIL_MAILBOX: _REFERENCE_OPERATORS,
        ConditionField.FOLDER: _REFERENCE_OPERATORS,
    }
    | {field: frozenset(Operator(op) for op in PATH_OPERATORS) for field in PATH_FIELDS}
    | {
        ConditionField(f"{MAIL_PREFIX}{name}"): frozenset(Operator(op) for op in ops)
        for name, ops in MAIL_OPERATORS.items()
    }
)
TAG_FIELDS: dict[ConditionField, TagScope] = {
    ConditionField.TAGS: TagScope.DOCUMENT,
    ConditionField.CONTACT_GROUP: TagScope.CONTACT,
    ConditionField.DOCUMENT_TYPE_GROUP: TagScope.DOCUMENT_TYPE,
    ConditionField.TOPIC: TagScope.TOPIC,
}
"""The conditions on tags (a topic is one), and the scope of the tags each names."""
ID_FIELDS = frozenset(
    {
        ConditionField.CONTACT,
        ConditionField.DOCUMENT_TYPE,
        ConditionField.RELATION,
        ConditionField.MAIL_MAILBOX,
        ConditionField.FOLDER,
        *TAG_FIELDS,
    }
)
"""The conditions whose values are ids."""
_ORDERED = frozenset({Operator.IS, Operator.GT, Operator.LT, Operator.PRESENT, Operator.MISSING})
FIELD_TYPE_OPERATORS: dict[FieldType, frozenset[Operator]] = {
    FieldType.TEXT: frozenset(
        {
            Operator.IS,
            Operator.IN,
            Operator.CONTAINS,
            Operator.MATCHES,
            Operator.PRESENT,
            Operator.MISSING,
        }
    ),
    FieldType.LINK: frozenset(
        {
            Operator.IS,
            Operator.IN,
            Operator.CONTAINS,
            Operator.MATCHES,
            Operator.PRESENT,
            Operator.MISSING,
        }
    ),
    FieldType.NUMBER: _ORDERED,
    FieldType.AMOUNT: _ORDERED,
    FieldType.DATE: _ORDERED,
    FieldType.BOOLEAN: frozenset({Operator.IS, Operator.PRESENT, Operator.MISSING}),
    FieldType.CHOICE: frozenset({Operator.IS, Operator.IN, Operator.PRESENT, Operator.MISSING}),
    FieldType.PERIOD: frozenset(
        {
            Operator.IS,
            Operator.OVERLAPS,
            Operator.GT,
            Operator.LT,
            Operator.PRESENT,
            Operator.MISSING,
        }
    ),
}


# --- conditions -------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Condition:
    """Field, operator and value. `value` is None for `present` and `missing`, a list for
    `in`, otherwise one value. `field_id` names the field of a `field` condition, `path` what
    a `step` condition looks at (`accounting.paid`: the answer of the step `accounting`, its
    key `paid`); `case_sensitive` applies to `matches` only. A `fact` condition looks at the
    document's facts of `fact_kind` (none a person rejected); `is` and `in` compare their
    values as Lekto compares them (written as they stand in a text, kept normalised), `matches`
    runs against each value as the text writes it. A `relation`
    condition looks at the documents it refers to (set relations, not suggestions): `present`
    and `missing` at any, `is` and `in` at their document types."""

    field: ConditionField
    op: Operator
    value: JsonValue = None
    field_id: FieldId | None = None
    case_sensitive: bool = False
    path: str | None = None
    fact_kind: IdentifierKind | None = None

    def __post_init__(self) -> None:
        if (self.field is ConditionField.FACT) != (self.fact_kind is not None):
            raise ValidationError("fact_kind is given exactly for fact conditions")
        if (self.field is ConditionField.FIELD) != (self.field_id is not None):
            raise ValidationError("field_id is given exactly for field conditions")
        if (self.field is ConditionField.STEP) != (self.path is not None):
            raise ValidationError("path is given exactly for step conditions")
        if self.path is not None:
            object.__setattr__(self, "path", validate_step_path(self.path))
        if self.field is not ConditionField.FIELD and self.op not in _FIELD_OPERATORS[self.field]:
            raise ValidationError(f"operator '{self.op}' does not apply to {self.field}")
        if self.case_sensitive and not self.regex:
            raise ValidationError("case_sensitive applies to a regular expression only")
        if self.op in (Operator.PRESENT, Operator.MISSING):
            if self.value is not None:
                raise ValidationError(f"'{self.op}' takes no value")
            return
        if self.op is Operator.IN:
            if not isinstance(self.value, list) or not self.value:
                raise ValidationError("'in' takes a non-empty list")
            if len(self.value) > MAX_LIST:
                raise ValidationError(f"'in' takes at most {MAX_LIST} values")
            items = self.value
        else:
            if self.value is None or isinstance(self.value, list):
                raise ValidationError(f"'{self.op}' takes one value")
            items = [self.value]
        for item in items:
            self._check_value(item)
        if self.field in ID_FIELDS:
            # Every id in one spelling.
            ids = [str(require_uuid(item, self.field.value)) for item in items]
            object.__setattr__(self, "value", ids if self.op is Operator.IN else ids[0])
        if self.field is ConditionField.FACT and self.op in (Operator.IS, Operator.IN):
            # As Lekto compares the values of their kind.
            assert self.fact_kind is not None
            kind = self.fact_kind
            values = [normalise_identifier(kind, str(item)) for item in items]
            object.__setattr__(self, "value", values if self.op is Operator.IN else values[0])

    def _check_value(self, value: JsonValue) -> None:
        match self.field:
            case id_field if id_field in ID_FIELDS:
                require_uuid(value, self.field.value)
            case ConditionField.CHANNEL:
                if not isinstance(value, str) or value not in {
                    channel.value for channel in Channel
                }:
                    raise ValidationError(f"unknown channel {value!r}")
            case ConditionField.TEXT:
                # A pattern is checked by the pattern matcher that runs it (`check_patterns`).
                _text(value, MAX_PATTERN if self.op is Operator.MATCHES else MAX_TEXT)
            case date_field if date_field in DATE_FIELDS:
                require_date(value, self.field.value)
            case ConditionField.HIDDEN:
                if not isinstance(value, bool):
                    raise ValidationError("hidden: true or false")
            case ConditionField.FIELD:
                # Checked against the definition by `check_fields`; here only patterns.
                if self.op is Operator.MATCHES:
                    _text(value, MAX_PATTERN)
                elif self.op is Operator.CONTAINS:
                    _text(value, MAX_TEXT)
            case ConditionField.STEP:
                _step_value(self.op, value)
            case ConditionField.FACT:
                _text(value, MAX_PATTERN if self.op is Operator.MATCHES else MAX_TEXT)
            case field if field in MAIL_FIELDS and field is not ConditionField.MAIL_MAILBOX:
                check_mail_value(mail_trait(field), value, label=field.value)
            case field if field in PATH_FIELDS:
                _text(value, MAX_PATH_TEXT)
                if self.op is Operator.MATCHES:
                    check_pattern(str(value), label=field.value)

    @property
    def regex(self) -> bool:
        """Whether it runs a regular expression: `matches`, but on a path a pattern of paths."""
        return self.op is Operator.MATCHES and self.field not in PATH_FIELDS

    @property
    def target(self) -> str:
        """What a `matches` condition runs against: `text`, a field's id, or the facts
        (`fact:<kind>`)."""
        if self.field is ConditionField.FACT:
            assert self.fact_kind is not None
            return f"fact:{self.fact_kind.value}"
        return TEXT_TARGET if self.field_id is None else str(self.field_id)

    @property
    def values(self) -> list[JsonValue]:
        if self.op is Operator.IN:
            assert isinstance(self.value, list)
            return list(self.value)
        return [] if self.value is None else [self.value]


MAX_STEP_NAME = 50
STEP_NAME = re.compile(rf"[a-z][a-z0-9_]{{0,{MAX_STEP_NAME - 1}}}")
"""A step's name: what the steps after it write as `steps.<name>`; at most `MAX_STEP_NAME`
characters."""
_STEP_KEY = re.compile(r"[A-Za-z0-9_-]{1,100}")
MAX_STEP_PATH = 200


def validate_step_path(path: str) -> str:
    """`<step>.<key>.<key>…`: a step's name, then keys of its answer (a number for an item of
    a list). ValidationError otherwise."""
    name, *keys = path.split(".")
    if (
        len(path) > MAX_STEP_PATH
        or not STEP_NAME.fullmatch(name)
        or not all(_STEP_KEY.fullmatch(key) for key in keys)
    ):
        raise ValidationError(
            f"path {path!r}: a step's name (small letters, digits, _), then keys, "
            f"separated by dots, at most {MAX_STEP_PATH} characters"
        )
    return path


def _step_value(op: Operator, value: JsonValue) -> None:
    """What a step condition compares with: a text (a number as one, `84.20`), a JSON number or
    true/false; `gt` and `lt` a number or a date (`YYYY-MM-DD`)."""
    if isinstance(value, bool):
        if op in (Operator.GT, Operator.LT, Operator.CONTAINS):
            raise ValidationError(f"'{op}' does not compare with true or false")
        return
    if isinstance(value, int | float):
        if as_decimal(value) is None:
            raise ValidationError("a number is finite")
        return
    if not isinstance(value, str):
        raise ValidationError("a step condition compares with a text, a number or true/false")
    _text(value, MAX_TEXT)
    if op in (Operator.GT, Operator.LT) and as_decimal(value) is None and as_date(value) is None:
        raise ValidationError(
            f"'{op}' compares with a number (`84.20`) or a date (YYYY-MM-DD), got {value!r}"
        )


# --- actions ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Step:
    """What every action has: the templates it carries (Liquid, `domain.templates`)."""

    TEMPLATES: ClassVar[tuple[str, ...]] = ()
    """The fields that take a template, by their name, which is their key in JSON too."""

    def templates(self) -> list[str]:
        """The templates of the action, an empty one and a value that is no text left out."""
        texts = (getattr(self, name) for name in self.TEMPLATES)
        return [text for text in texts if isinstance(text, str) and text]

    def with_templates(self, write: Callable[[str], str]) -> Self:
        """The action with each of its `templates` as `write` gives it."""
        return replace(
            self,
            **{
                name: write(text)
                for name in self.TEMPLATES
                if isinstance(text := getattr(self, name), str) and text
            },
        )


@dataclass(frozen=True)
class SetSpace(_Step):
    space_id: SpaceId
    type: Literal["set_space"] = "set_space"


@dataclass(frozen=True)
class SetContact(_Step):
    contact_id: ContactId
    type: Literal["set_contact"] = "set_contact"


@dataclass(frozen=True)
class SetDocumentType(_Step):
    document_type_id: DocumentTypeId
    type: Literal["set_document_type"] = "set_document_type"


@dataclass(frozen=True)
class SetTopic(_Step):
    """The topic, if the document's contact (as the rules leave it) enables it."""

    topic_id: TagId
    type: Literal["set_topic"] = "set_topic"


@dataclass(frozen=True)
class SetTitle(_Step):
    """The title from a template (Liquid, `domain.templates`): `{{ contact }} {{ document_date
    | date: '%Y-%m' }}`. Its syntax and values are checked where the rule is saved."""

    TEMPLATES = ("template",)

    template: str
    type: Literal["set_title"] = "set_title"

    def __post_init__(self) -> None:
        _text(self.template, MAX_TEXT)


@dataclass(frozen=True)
class AddTags(_Step):
    tag_ids: frozenset[TagId]
    type: Literal["add_tags"] = "add_tags"

    def __post_init__(self) -> None:
        _tag_list(self.tag_ids)


@dataclass(frozen=True)
class RemoveTags(_Step):
    tag_ids: frozenset[TagId]
    type: Literal["remove_tags"] = "remove_tags"

    def __post_init__(self) -> None:
        _tag_list(self.tag_ids)


@dataclass(frozen=True)
class SetField(_Step):
    """`value`: text is a template for any type, as the title's; what it renders is read as the
    field's type has it (`fields.read_written`), and what cannot be read sets nothing. Other
    values are fixed, in the JSON form of the field's type (`field_to_json`): an amount or a
    period as an object, yes or no as a boolean, a number as a JSON number. A fixed value that is
    text in its JSON form (`"12.50"`, `"2026-03-12"`, a choice, a link) is a template that writes
    itself and reads as it is."""

    TEMPLATES = ("value",)

    field_id: FieldId
    value: JsonValue
    type: Literal["set_field"] = "set_field"

    def __post_init__(self) -> None:
        if self.value is None:
            raise ValidationError("set_field needs a value")

    def with_templates(self, write: Callable[[str], str]) -> Self:
        """A text without markup is a fixed value and stays."""
        if TEMPLATE_MARKUP.search(str(self.value)) is None:
            return self
        return super().with_templates(write)


@dataclass(frozen=True)
class ForceReview(_Step):
    """The document waits in the inbox with this reason (when it arrives), a template as the
    title's; the review holds even where the reason cannot be rendered."""

    TEMPLATES = ("reason",)

    reason: str
    type: Literal["force_review"] = "force_review"

    def __post_init__(self) -> None:
        _text(self.reason, MAX_TEXT)


class Missing(StrEnum):
    """What a step that asks does without an answer (none in time, an error, an invalid
    one)."""

    RED = "red"  # the node fails: no rule acts
    YELLOW = "yellow"  # the rule ends here, its steps before count; the document waits
    CONTINUE = "continue"  # `steps.<name>` is missing, the rule goes on


@dataclass(frozen=True)
class AskWebhook(_Step):
    """Ask through the webhook (of whoever saved the rule) and wait for the answer: a task
    (`domain.tasks`). The steps after it see the answer as `steps.<name>`. `timeout_seconds`:
    the time to answer from sending; `missing`: what the rule does without an answer. Only on
    arrival."""

    name: str
    webhook_id: WebhookId
    timeout_seconds: int = int(DEFAULT_TIMEOUT.total_seconds())
    missing: Missing = Missing.RED
    type: Literal["ask_webhook"] = "ask_webhook"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not STEP_NAME.fullmatch(self.name):
            raise ValidationError(
                f"name {self.name!r}: small letters, digits and _, beginning with a letter, "
                f"at most {MAX_STEP_NAME}"
            )
        if isinstance(self.timeout_seconds, bool) or not isinstance(self.timeout_seconds, int):
            raise ValidationError("timeout_seconds: a whole number")
        validate_timeout(timedelta(seconds=self.timeout_seconds))
        object.__setattr__(self, "missing", Missing(self.missing))

    @property
    def timeout(self) -> timedelta:
        return timedelta(seconds=self.timeout_seconds)


@dataclass(frozen=True)
class StepCondition(_Step):
    """The rule goes on only if the conditions hold, on the document as the rule's steps before
    left it and on `steps` (`ConditionField.STEP`); otherwise it ends here, and its steps
    before count.

    `conditions` None: an update dropped every condition of the step of a saved version, as of
    a rule's head (`RuleDefinition.conditions`): it lets no document through."""

    conditions: Group[Condition] | None
    type: Literal["condition"] = "condition"


@dataclass(frozen=True)
class SendWebhook(_Step):
    """A notification through the webhook (`webhooks.Webhook`, of whoever saved the rule) about
    the document as the rules leave it: on arrival when the document is filed, on a change once
    it is stored. Its owner must be able to read the document."""

    webhook_id: WebhookId
    type: Literal["send_webhook"] = "send_webhook"


class Recipients(StrEnum):
    """Whom a rule notifies (`Notify`)."""

    EDITORS = "editors"  # the editors of the space the document lies in then
    USERS = "users"  # the persons the rule names


@dataclass(frozen=True)
class Notify(_Step):
    """A notification on the devices of the editors of the document's space or of the persons
    `user_ids` names (web push, the kind `rule`): `title` and `text` are templates, as the
    title's, written at most `NOTICE_TITLE` and `NOTICE_TEXT` long. It goes as a webhook's
    request goes (`SendWebhook`): on arrival when the document is filed, otherwise once the run is
    stored; only to whoever may read the document then."""

    TEMPLATES = ("title", "text")

    title: str
    text: str = ""
    recipients: Recipients = Recipients.EDITORS
    user_ids: frozenset[UserId] = frozenset()
    type: Literal["notify"] = "notify"

    def __post_init__(self) -> None:
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValidationError("notify needs a title")
        _text(self.title, MAX_TEXT)
        if not isinstance(self.text, str) or len(self.text) > MAX_TEXT:
            raise ValidationError(f"text: at most {MAX_TEXT} characters")
        object.__setattr__(self, "recipients", Recipients(self.recipients))
        named = self.recipients is Recipients.USERS
        if named != bool(self.user_ids):
            raise ValidationError("user_ids are given exactly with the recipients 'users'")
        if len(self.user_ids) > MAX_RECIPIENTS:
            raise ValidationError(f"a rule notifies at most {MAX_RECIPIENTS} persons by name")


@dataclass(frozen=True)
class SetResubmission(_Step):
    """Set the document's resubmission (`domain.resubmission`): the day of `date`, a block of
    the trigger `date` whose base may also be the day of the run (`DateBase.RUN_DAY`), and the
    note, a template as the title's. A day before today becomes today; a resubmission a person
    set stays."""

    TEMPLATES = ("note",)

    date: DateTrigger
    note: str = ""
    type: Literal["set_resubmission"] = "set_resubmission"

    def __post_init__(self) -> None:
        if not isinstance(self.note, str) or len(self.note) > MAX_TEXT:
            raise ValidationError(f"note: at most {MAX_TEXT} characters")


@dataclass(frozen=True)
class Hide(_Step):
    """Hide the document (`domain.hiding`): on arrival when it is filed, as a webhook's request
    goes (`SendWebhook`), otherwise once the run is stored."""

    type: Literal["hide"] = "hide"


@dataclass(frozen=True)
class MoveToTrash(_Step):
    """Lay the document in the trash (`TrashReason.RULE`), when `Hide` would hide it. The last
    step of a rule; the other rules of the same run still act, those of a space it was filed
    into on the way do not."""

    type: Literal["trash"] = "trash"


type Action = (
    SetSpace
    | SetContact
    | SetDocumentType
    | SetTopic
    | SetTitle
    | AddTags
    | RemoveTags
    | SetField
    | ForceReview
    | SendWebhook
    | Notify
    | SetResubmission
    | Hide
    | MoveToTrash
    | AskWebhook
    | StepCondition
)
"""A rule's step: an action, asking a webhook or a condition."""

# --- definition -------------------------------------------------------------------------------


@dataclass(frozen=True)
class References:
    """What a definition refers to; the caller checks that it exists. `tags`: of every scope
    (groups in the conditions on them too); `tag_scopes` the scope each must have."""

    contacts: frozenset[ContactId] = frozenset()
    document_types: frozenset[DocumentTypeId] = frozenset()
    tags: frozenset[TagId] = frozenset()
    fields: frozenset[FieldId] = frozenset()
    spaces: frozenset[SpaceId] = frozenset()
    tag_scopes: tuple[tuple[TagId, TagScope], ...] = ()
    webhooks: frozenset[WebhookId] = frozenset()
    users: frozenset[UserId] = frozenset()


@dataclass(frozen=True, kw_only=True)
class RuleDefinition:
    """The versioned content of a rule. Checked here for everything that needs no stored
    data; `check_fields` does the rest.

    `conditions` None: an update dropped every condition of a saved version (they named kinds of
    facts Lekto no longer knows), or of one of its condition steps (`StepCondition`). Such a
    version holds for no document (`conditions_dropped`); it stays readable, and no rule saves,
    applies or switches it on (`RULE_CONDITIONS_DROPPED`).

    `date`: the date the trigger `date` waits for, given exactly with it."""

    name: str
    conditions: Group[Condition] | None
    actions: tuple[Action, ...]
    priority: int = DEFAULT_PRIORITY
    triggers: frozenset[Trigger] = DEFAULT_TRIGGERS
    date: DateTrigger | None = None

    def __post_init__(self) -> None:
        name = require_name(self.name, "rule name")
        object.__setattr__(self, "name", name)
        check_priority(self.priority)
        if not self.triggers:
            raise ValidationError("a rule needs at least one trigger")
        if (Trigger.DATE in self.triggers) != (self.date is not None):
            raise ValidationError("date is given exactly with the trigger 'date'")
        if self.date is not None and self.date.base is DateBase.RUN_DAY:
            raise ValidationError("date: the trigger counts from a date of the document")
        head = [] if self.conditions is None else [self.conditions]
        check_limits([*head, *self._step_groups()])
        if any(
            condition.field is ConditionField.STEP
            for group in head
            for condition in group.conditions()
        ):
            raise ValidationError(
                "conditions: a condition on what a step brought belongs in a condition step"
            )
        if not any(not isinstance(action, StepCondition) for action in self.actions):
            raise ValidationError("a rule needs at least one action")
        if len(self.actions) > MAX_ACTIONS:
            raise ValidationError(f"a rule has at most {MAX_ACTIONS} actions")
        if self.asks and self.triggers != {Trigger.INGEST}:
            raise ValidationError("a rule that asks a webhook runs on arrival only (ingest)")
        trashing = [
            index for index, action in enumerate(self.actions) if isinstance(action, MoveToTrash)
        ]
        if trashing and trashing[0] != len(self.actions) - 1:
            raise ValidationError(f"actions[{trashing[0] + 1}]: no step comes after 'trash'")
        seen: set[str] = set()
        asked: set[str] = set()
        for index, action in enumerate(self.actions):
            key = _single_key(action)
            if key in seen:
                raise ValidationError(
                    f"actions[{index}]: an action sets the same field twice: {key}"
                )
            if key is not None:
                seen.add(key)
            if isinstance(action, AskWebhook):
                asked.add(action.name)
            elif isinstance(action, StepCondition) and action.conditions is not None:
                for condition in action.conditions.conditions():
                    if condition.path is not None and condition.path.split(".")[0] not in asked:
                        raise ValidationError(
                            f"actions[{index}]: no step before it is named "
                            f"'{condition.path.split('.')[0]}'"
                        )

    def counts_from(self, field: FieldId) -> bool:
        """Whether the rule counts a day from the field: its trigger `date`, or the day of a
        step `set_resubmission`."""
        if self.date is not None and self.date.field_id == field:
            return True
        return any(
            isinstance(action, SetResubmission) and action.date.field_id == field
            for action in self.actions
        )

    def references(self) -> References:
        contacts: set[ContactId] = set()
        types: set[DocumentTypeId] = set()
        tags: set[TagId] = set()
        fields: set[FieldId] = set()
        spaces: set[SpaceId] = set()
        webhooks: set[WebhookId] = set()
        users: set[UserId] = set()
        scopes: dict[tuple[TagId, TagScope], None] = {}
        for condition in self.all_conditions():
            match condition.field:
                case ConditionField.CONTACT:
                    contacts.update(ContactId(id) for id in _ids(condition))
                case ConditionField.DOCUMENT_TYPE | ConditionField.RELATION:
                    types.update(DocumentTypeId(id) for id in _ids(condition))
                case tag_field if tag_field in TAG_FIELDS:
                    named = [TagId(id) for id in _ids(condition)]
                    tags.update(named)
                    scopes.update(((id, TAG_FIELDS[tag_field]), None) for id in named)
                case ConditionField.FIELD:
                    assert condition.field_id is not None
                    fields.add(condition.field_id)
        for action in self.actions:
            match action:
                case SetSpace(space_id=space):
                    spaces.add(space)
                case SetContact(contact_id=contact):
                    contacts.add(contact)
                case SetDocumentType(document_type_id=document_type):
                    types.add(document_type)
                case SetTopic(topic_id=topic):
                    tags.add(topic)
                    scopes[(topic, TagScope.TOPIC)] = None
                case AddTags(tag_ids=ids) | RemoveTags(tag_ids=ids):
                    tags.update(ids)
                    scopes.update(((id, TagScope.DOCUMENT), None) for id in sorted(ids))
                case SetField(field_id=field):
                    fields.add(field)
                case SendWebhook(webhook_id=webhook) | AskWebhook(webhook_id=webhook):
                    webhooks.add(webhook)
                case Notify(user_ids=persons):
                    users.update(persons)
                case SetResubmission(date=DateTrigger(field_id=field)) if field is not None:
                    fields.add(field)
        if self.date is not None and self.date.field_id is not None:
            fields.add(self.date.field_id)
        return References(
            frozenset(contacts),
            frozenset(types),
            frozenset(tags),
            frozenset(fields),
            frozenset(spaces),
            tuple(scopes),
            frozenset(webhooks),
            frozenset(users),
        )

    @property
    def asks(self) -> tuple[AskWebhook, ...]:
        """The steps that ask a webhook, in order."""
        return tuple(action for action in self.actions if isinstance(action, AskWebhook))

    @property
    def step_conditions(self) -> tuple[StepCondition, ...]:
        return tuple(action for action in self.actions if isinstance(action, StepCondition))

    @property
    def has_steps(self) -> bool:
        """Whether the rule asks or checks between its actions (not only actions)."""
        return any(isinstance(action, AskWebhook | StepCondition) for action in self.actions)

    @property
    def conditions_dropped(self) -> bool:
        """Whether an update dropped every condition of the head or of a condition step: the
        version holds for no document."""
        return self.conditions is None or any(
            step.conditions is None for step in self.step_conditions
        )

    def all_conditions(self) -> list[Condition]:
        """The conditions of the rule's head and of its condition steps."""
        return [
            *(() if self.conditions is None else self.conditions.conditions()),
            *(item for group in self._step_groups() for item in group.conditions()),
        ]

    def _step_groups(self) -> list[Group[Condition]]:
        """The conditions of the condition steps an update left some of."""
        return [step.conditions for step in self.step_conditions if step.conditions is not None]

    @property
    def uses_codes(self) -> bool:
        """Whether the rule may need the codes on the document's pages: a template that names
        the facts (`facts.girocode`), or a step that asks a webhook (its body sees them)."""
        return bool(self.asks) or any(
            "fact" in text for action in self.actions for text in action.templates()
        )

    @property
    def uses_text(self) -> bool:
        return any(condition.field is ConditionField.TEXT for condition in self.all_conditions())

    def patterns(self) -> set[tuple[str, str, bool]]:
        """The regular expressions of the conditions: target (`Condition.target`), pattern
        and case setting."""
        return {
            (condition.target, str(condition.value), condition.case_sensitive)
            for condition in self.all_conditions()
            if condition.regex
        }

    def path_patterns(self) -> set[tuple[str, str]]:
        """The patterns of paths of the conditions (`text_match.PathMatches`): what they look at
        (`folder_trait`) and the pattern."""
        return {
            (folder_trait(condition.field), str(condition.value))
            for condition in self.all_conditions()
            if condition.op is Operator.MATCHES and condition.field in PATH_FIELDS
        }


def _ids(condition: Condition) -> list[UUID]:
    return [UUID(str(value)) for value in condition.values]


def _single_key(action: Action) -> str | None:
    """What an action sets alone (a field, a webhook it sends to, a step's name); a rule holds
    each at most once. None for an action that may repeat."""
    match action:
        case SetField(field_id=field):
            return field_key(field)
        case SendWebhook(webhook_id=webhook):
            return f"{action.type}:{webhook}"
        case AskWebhook(name=name):
            return f"step {name}"
        case AddTags() | RemoveTags() | ForceReview() | Notify() | StepCondition():
            return None
    return action.type


def title_rule(document_type: DocumentType) -> RuleDefinition:
    """The rule of a type's title pattern (`Rule.managed_by`): "document type is X → set the
    title", on arrival and on a change."""
    if document_type.title_pattern is None:
        raise ValidationError(f"'{document_type.name}' has no title pattern")
    condition = Condition(
        field=ConditionField.DOCUMENT_TYPE, op=Operator.IS, value=str(document_type.id)
    )
    return RuleDefinition(
        name=document_type.name,
        conditions=Group(mode="all", items=(condition,)),
        actions=(SetTitle(document_type.title_pattern),),
        priority=0,
        triggers=frozenset({Trigger.INGEST, Trigger.CHANGE}),
    )


def check_fields(
    definition: RuleDefinition,
    definitions: Mapping[FieldId, FieldDefinition],
    writing: Writing,
    *,
    saved: bool = False,
) -> None:
    """Conditions and actions on fields fit the field's data type. ValidationError
    otherwise, naming the place; a missing field is a ValidationError too. `writing`: how the
    templates write values (`TemplateRenderer.writing`), by which text without markup is read.
    `saved`: the rule is saved now, its values are given now (`field_from_input`), and a step
    condition compares with no float, which would round a long number; a rule saved before keeps
    fitting with one, and with an amount in a currency the check of today refuses."""
    places = [
        *(() if definition.conditions is None else condition_places(definition.conditions)),
        *(
            item
            for index, step in enumerate(definition.actions)
            if isinstance(step, StepCondition) and step.conditions is not None
            for item in condition_places(step.conditions, f"actions[{index}].conditions")
        ),
    ]
    for place, condition in places:
        if saved and condition.field is ConditionField.STEP:
            with at_place(place):
                if any(isinstance(value, float) for value in condition.values):
                    raise ValidationError(FLOAT_REFUSED)
        if condition.field is not ConditionField.FIELD:
            continue
        with at_place(place):
            check_field_condition(condition, definitions, saved=saved)
    if definition.date is not None and definition.date.base is DateBase.FIELD:
        assert definition.date.field_id is not None
        with at_place("date"):
            check_date_field(definition.date, _field(definitions, definition.date.field_id))
    for index, action in enumerate(definition.actions):
        if isinstance(action, SetResubmission) and action.date.field_id is not None:
            with at_place(f"actions[{index}].date"):
                check_date_field(action.date, _field(definitions, action.date.field_id))
        if isinstance(action, SetField):
            computed = definitions.get(action.field_id)
            if computed is not None and computed.is_computed:
                # Kept with its code (`at_place` writes the place into the text only).
                raise ValidationError(because(ReasonCode.FIELD_IS_TEMPLATE, name=computed.name))
            with at_place(f"actions[{index}]"):
                field = _field(definitions, action.field_id)
                if not is_template(field, action.value):
                    (field_from_input if saved else field_from_json)(field, action.value)
                elif (
                    # Text without markup writes itself and must be readable now; a template is
                    # checked where the rule is saved.
                    not TEMPLATE_MARKUP.search(str(action.value))
                    and read_written(field, str(action.value), writing) is None
                ):
                    raise field.refusal(action.value)


def check_field_condition(
    condition: Condition, definitions: Mapping[FieldId, FieldDefinition], *, saved: bool = True
) -> None:
    """A condition on a field fits its type: the operator (`FIELD_TYPE_OPERATORS`) and the
    values; `saved` now, an amount is in a known currency. ValidationError otherwise, for a
    missing field too."""
    assert condition.field_id is not None
    field = _field(definitions, condition.field_id)
    if condition.op not in FIELD_TYPE_OPERATORS[field.data_type]:
        raise ValidationError(
            f"operator '{condition.op}' does not apply to field '{field.name}' ({field.data_type})"
        )
    if condition.op in (Operator.CONTAINS, Operator.MATCHES):
        return
    for value in condition.values:
        compared = condition_value(field, condition.op, value)
        if saved:
            require_known_currency(field, compared, value)


def check_date_field(trigger: DateTrigger, field: FieldDefinition) -> None:
    """The base field of a trigger `date` holds a date: a date field (no `bound`), or a period
    field with the day it names (`bound`). ValidationError otherwise."""
    match field.data_type:
        case FieldType.DATE if trigger.bound is None:
            return
        case FieldType.PERIOD if trigger.bound is not None:
            return
        case FieldType.PERIOD:
            raise ValidationError(f"field '{field.name}' is a period: give bound start or end")
        case FieldType.DATE:
            raise ValidationError(f"field '{field.name}' is a date: it takes no bound")
    raise ValidationError(f"field '{field.name}' ({field.data_type}) holds no date")


TEMPLATE_MARKUP = re.compile(r"\{[{%]")
"""Where Liquid begins an output or a tag."""


def is_template(field: FieldDefinition, value: JsonValue) -> bool:
    """Whether a `set_field` value for `field` is a template: text, unless it is one of a choice
    field's options as written (a fixed value, whatever it holds: `Projekt {{A}}`)."""
    if not isinstance(value, str):
        return False
    return not (field.data_type is FieldType.CHOICE and value in field.choices)


def condition_value(field: FieldDefinition, op: Operator, value: JsonValue) -> FieldValue:
    """A value a condition on `field` compares with, in the field's type; for a period's `gt`
    and `lt` a date (it starts after, it ends before). ValidationError if it does not fit."""
    if field.data_type is FieldType.PERIOD and op in (Operator.GT, Operator.LT):
        return require_date(value, field.name)
    return field_from_json(field, value)


def check_conditions_kept(definition: RuleDefinition) -> None:
    """A version whose conditions an update dropped, of its head or of a condition step
    (`RuleDefinition.conditions_dropped`), is neither saved, applied nor switched on:
    ValidationError."""
    if definition.conditions_dropped:
        raise ValidationError(because(ReasonCode.RULE_CONDITIONS_DROPPED, rule=definition.name))


def _field(definitions: Mapping[FieldId, FieldDefinition], id: FieldId) -> FieldDefinition:
    try:
        return definitions[id]
    except KeyError:
        raise ValidationError(f"field {id} does not exist") from None


# --- rule -------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RuleVersion:
    """A saved state of a rule. `space_id`: the space the rule belonged to with it (None:
    global)."""

    rule_id: RuleId
    number: int
    definition: RuleDefinition
    created_at: datetime
    created_by: UserId | None
    space_id: SpaceId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "created_at", require_utc(self.created_at, "created_at"))
        if self.number < 1:
            raise ValidationError("rule versions start at 1")


@dataclass(kw_only=True)
class Rule:
    """A rule with its current version. `space_id` is None exactly for global rules.

    `disabled_reason` says why the rule was disabled automatically (e.g. a contact it refers to
    was deleted), with its code; None if a person disabled it or it is enabled. A deleted rule
    stays stored for its versions; it never runs and is not listed.

    `managed_by`: the document type whose title pattern this rule is (global, it sets the
    title). The type keeps it as the pattern says; nobody changes it otherwise.

    `dates_since`: of a rule with the trigger `date`, when it began to wait for its dates: when
    the trigger was saved as it is, or the rule was switched on since. Its window starts on that
    day (`.knowledge/plans/date-trigger.md`, decision 7): dates reached before it only the dry
    run applies. None for a rule without the trigger."""

    id: RuleId
    scope: RuleScope
    space_id: SpaceId | None
    current: RuleVersion
    created_at: datetime
    updated_at: datetime
    enabled: bool = True
    disabled_reason: Reason | None = None
    deleted_at: datetime | None = None
    managed_by: DocumentTypeId | None = None
    dates_since: datetime | None = None
    version: int = 1

    def __post_init__(self) -> None:
        if (self.scope is RuleScope.GLOBAL) != (self.space_id is None):
            raise ValidationError("global rules belong to no space, space rules to one")
        if self.managed_by is not None and self.scope is not RuleScope.GLOBAL:
            raise ValidationError("the rule of a title pattern is global")
        if self.current.rule_id != self.id:
            raise ValidationError("the current version belongs to another rule")
        if self.current.space_id != self.space_id:
            raise ValidationError("the current version names another space")
        self.created_at = require_utc(self.created_at, "created_at")
        self.updated_at = require_utc(self.updated_at, "updated_at")
        if self.dates_since is not None:
            self.dates_since = require_utc(self.dates_since, "dates_since")

    @classmethod
    def create(
        cls,
        *,
        scope: RuleScope,
        space_id: SpaceId | None,
        definition: RuleDefinition,
        by: UserId | None,
        now: datetime,
        managed_by: DocumentTypeId | None = None,
    ) -> Self:
        """`by`: its author; None for one no person made (the rule of a title pattern a field's
        new name gave)."""
        check_conditions_kept(definition)
        id = RuleId(new_id())
        return cls(
            id=id,
            scope=scope,
            space_id=space_id,
            current=RuleVersion(
                rule_id=id,
                number=1,
                definition=definition,
                created_at=now,
                created_by=by,
                space_id=space_id,
            ),
            created_at=now,
            updated_at=now,
            managed_by=managed_by,
            dates_since=None if definition.date is None else now,
        )

    @property
    def definition(self) -> RuleDefinition:
        return self.current.definition

    @property
    def is_active(self) -> bool:
        return self.enabled and self.deleted_at is None

    def reaches(self, space_id: SpaceId) -> bool:
        """Whether the rule acts on documents of the space `space_id`: a global rule on every
        space, a space rule on its own."""
        return self.scope is RuleScope.GLOBAL or self.space_id == space_id

    def change(
        self,
        definition: RuleDefinition,
        by: UserId | None,
        now: datetime,
        *,
        scope: RuleScope | None = None,
        space_id: SpaceId | None = None,
    ) -> RuleVersion:
        """A new version with `definition`, by `by`; with `scope`, the rule moves: into the
        space `space_id` or, global, into none (the rule of a title pattern stays global)."""
        self._check_not_deleted()
        check_conditions_kept(definition)
        if scope is not None:
            if (scope is RuleScope.GLOBAL) != (space_id is None):
                raise ValidationError("global rules belong to no space, space rules to one")
            if self.managed_by is not None and scope is not RuleScope.GLOBAL:
                raise ValidationError("the rule of a title pattern is global")
            self.scope, self.space_id = scope, space_id
        if definition.date is None:
            self.dates_since = None
        elif definition.date != self.definition.date:
            self.dates_since = now  # its dates are other ones from now on
        self.current = RuleVersion(
            rule_id=self.id,
            number=self.current.number + 1,
            definition=definition,
            created_at=now,
            created_by=by,
            space_id=self.space_id,
        )
        self.updated_at = require_utc(now, "updated_at")
        return self.current

    def enable(self, now: datetime) -> None:
        """Switch it on; a rule with the trigger `date` that was off waits for its dates from
        now on."""
        self._check_not_deleted()
        check_conditions_kept(self.definition)
        if not self.enabled and self.definition.date is not None:
            self.dates_since = now
        self.enabled, self.disabled_reason = True, None
        self.updated_at = require_utc(now, "updated_at")

    def disable(self, now: datetime, reason: Reason | None = None) -> None:
        self._check_not_deleted()
        self.enabled, self.disabled_reason = False, reason
        self.updated_at = require_utc(now, "updated_at")

    def delete(self, now: datetime) -> None:
        """A deleted rule is no document type's rule any more."""
        self._check_not_deleted()
        self.enabled = False
        self.managed_by = None
        self.deleted_at = self.updated_at = require_utc(now, "deleted_at")

    def _check_not_deleted(self) -> None:
        if self.deleted_at is not None:
            raise ValidationError(f"rule {self.id} is deleted")

    @property
    def order(self) -> tuple[int, int, datetime, RuleId]:
        """Sort key: higher priority first, then global before space rules, then older first."""
        return (
            -self.definition.priority,
            0 if self.scope is RuleScope.GLOBAL else 1,
            self.created_at,
            self.id,
        )


def resubmission_rules(rules: Iterable[Rule], space: SpaceId | None = None) -> list[Rule]:
    """The rules of `rules` by the date `resubmission` (`domain.resubmission`), whose reviews
    "later" ends; with `space`, only those that reach a document of it: switched on, global or
    of the space, whatever their conditions say."""
    return [
        rule
        for rule in rules
        if rule.definition.date is not None
        and rule.definition.date.base is DateBase.RESUBMISSION
        and (space is None or (rule.enabled and rule.reaches(space)))
    ]


# --- applying a rule to existing documents ----------------------------------------------------


@dataclass(kw_only=True)
class RuleApplication(Progress):
    """A person applies one version of a rule to documents they selected (in the background).

    `accept_conflicts`: documents where the rule's value replaces a different value the
    document has, without a review. `applied`: documents the rule changed;
    the rest as `Progress` counts them. `via`: the API token the person started it through,
    kept in the log entry of each document."""

    id: RuleApplicationId
    rule_id: RuleId
    rule_version: int
    user_id: UserId
    via: ViaToken | None = None
    rights: frozenset[TokenRight] | None = None  # what it was started with; None: every right
    accept_conflicts: frozenset[DocumentId] = frozenset()
    applied: int = 0

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.accept_conflicts <= set(self.documents):
            raise ValidationError("accepted conflicts must be among the selected documents")

    @classmethod
    def create(
        cls,
        *,
        rule_id: RuleId,
        rule_version: int,
        user_id: UserId,
        documents: tuple[DocumentId, ...],
        accept_conflicts: frozenset[DocumentId],
        now: datetime,
        via: ViaToken | None = None,
        rights: frozenset[TokenRight] | None = None,
    ) -> Self:
        return cls(
            id=RuleApplicationId(new_id()),
            rule_id=rule_id,
            rule_version=rule_version,
            user_id=user_id,
            documents=documents,
            via=via,
            rights=rights,
            accept_conflicts=accept_conflicts,
            created_at=now,
        )

    def record_applied(self) -> None:
        """One more document done: the rule changed it."""
        self.applied += 1
        self._next()


# --- helpers ----------------------------------------------------------------------------------


def check_priority(priority: object) -> None:
    """A rule's priority, of document and mail rules alike: a whole number from `MIN_PRIORITY`
    to `MAX_PRIORITY`."""
    if (
        isinstance(priority, bool)
        or not isinstance(priority, int)
        or not MIN_PRIORITY <= priority <= MAX_PRIORITY
    ):
        raise ValidationError(
            f"priority must be a whole number from {MIN_PRIORITY} to {MAX_PRIORITY}"
        )


def _text(value: JsonValue, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"expected non-empty text, got {value!r}")
    if len(value) > limit:
        raise ValidationError(f"text longer than {limit} characters")
    return value


def _tag_list(tags: frozenset[TagId]) -> None:
    if not tags:
        raise ValidationError("give at least one tag")
    if len(tags) > MAX_LIST:
        raise ValidationError(f"at most {MAX_LIST} tags")
