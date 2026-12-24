"""The values a template sees: plain data, nested in mappings and lists. A value a document
does not have is left out, not given as None: the template tests it with `{% if %}` or
`| default`, and writing it is a missing value (`MissingValueError`).

Why it is built so: `.knowledge/architecture/templates.md`.
"""

import dataclasses
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

from lekto.core.domain.codes import Code, giro_code
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    person_only,
    public,
    reading_order,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.fields import FieldDefinition, FieldValue, Money, Url
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.periods import Period, local_day
from lekto.core.domain.resubmission import RESUBMISSION, RESUBMISSION_NOTE
from lekto.core.domain.sorting import sort_key

type TemplateValue = (
    str
    | int
    | bool
    | Decimal
    | date
    | Money
    | Period
    | Sequence[TemplateValue]
    | Mapping[str, TemplateValue]
)

type Render = Callable[[str, Mapping[str, TemplateValue]], str]
"""A template renderer's `render` (the port `TemplateRenderer`), as the rule planner takes it."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Given:
    """What a template can use, one attribute per name; `field.<key>` names a field
    (`FieldDefinition.key`). None: the document does not have it."""

    title: TemplateValue | None
    filename: TemplateValue | None
    original_filename: TemplateValue | None
    contact: TemplateValue | None
    document_type: TemplateValue | None
    document_date: TemplateValue | None
    added: TemplateValue | None
    tags: TemplateValue | None
    topic: TemplateValue | None
    contact_groups: TemplateValue | None
    document_type_groups: TemplateValue | None
    space: TemplateValue | None
    uploaded_by: TemplateValue | None
    channel: TemplateValue | None
    pages: TemplateValue | None
    field: TemplateValue | None
    facts: TemplateValue | None
    fact_list: TemplateValue | None
    resubmission: TemplateValue | None
    resubmission_note: TemplateValue | None
    retain_until: TemplateValue | None
    hidden: TemplateValue | None


NAMES = tuple(item.name for item in dataclasses.fields(_Given))
FIELD = "field"
FACTS = "facts"
FACT_LIST = "fact_list"
EVENT = "event"
RULE = "rule"
TASK = "task"
STEPS = "steps"
TRIGGER = "trigger"
TRIGGER_VALUES = ("date", "day", "reached")
"""What a rule's templates see of the day a rule with the trigger `date` ran for (`TRIGGER`):
`trigger.date` (the base by name), `trigger.day` (the base date), `trigger.reached` (the day
reached; `date_trigger.DateTrigger.values`)."""
DOCUMENT_ID = "document_id"
LANE = "lane"
LINK = "link"
EVENT_VALUES = ("id", "type", "occurred_at")
"""What `event` holds, besides what an event says beyond its document."""
RULE_VALUES = ("id", "name")
"""What `rule` holds."""
TASK_VALUES = ("id", "callback", "token", "deadline")
"""What `task` holds."""
WEBHOOK_NAMES = (*NAMES, EVENT, DOCUMENT_ID, LANE, LINK, RULE, TASK, STEPS)
"""What the template of a webhook's body sees besides a rule's values: the event (`event.type`,
`event.id`, `event.occurred_at`), the document's id, lane and link into the web UI, the rule
that sends or asks (`rule.id`, `rule.name`; only then), and for a task (`domain.tasks`) the task
(`task.id`, `task.callback`, `task.token`, `task.deadline`) and what the rule's steps before
brought (`steps.<name>`)."""


class TemplatePurpose(StrEnum):
    """Who a template is for: it says what the template sees, and what its text is."""

    RULE = "rule"  # a rule's action or a title pattern: the document's values, `steps`, `trigger`
    # A webhook's body: the event, the document's id, lane and link too; it must make JSON.
    WEBHOOK = "webhook"
    # A template field: what every reader sees of the document, and of other documents.
    FIELD = "field"


EDITORS_ONLY = (RESUBMISSION, RESUBMISSION_NOTE)
"""The values only the document's editors see (`template_values` without `editor`): a webhook
of someone who only reads it lacks them, so does the template preview of a reader, and a
template field, whose value every reader reads, never sees them."""


def template_values(
    document: Document,
    *,
    zone: ZoneInfo,
    editor: bool,
    contact: str | None,
    document_type: str | None,
    space: str | None,
    uploaded_by: str | None,
    tags: Iterable[str],
    document_date: date | None,
    fields: Iterable[tuple[FieldDefinition, FieldValue | None]],
    contact_groups: Iterable[str] = (),
    document_type_groups: Iterable[str] = (),
    topic: str | None = None,
    kept_facts: Iterable[DocumentFact] = (),
    codes: Iterable[Code] = (),
) -> dict[str, TemplateValue]:
    """The values of `document` as a template sees them, the names already resolved (as rules
    leave them); what the document does not have is left out. `zone` (`TZ`): of the day it came
    in (`added`). `tags`: those set (not their
    ancestors); `topic`: its name (not its path); `contact_groups`, `document_type_groups`: the
    groups the contact and the type are in (not their ancestors). Lists are sorted by name.
    The facts (`kept_facts`, `codes`) as `facts` and `fact_list` (`facts_values`). Its
    resubmission as `resubmission` (the day) and `resubmission_note`; its retention date as
    `retain_until` (left out when it is kept for good, as without one); `hidden` true while it
    is hidden. Without `editor`, as who only reads the document sees it: without what only its
    editors see (`EDITORS_ONLY`)."""

    def ordered(items: Iterable[str]) -> list[TemplateValue]:
        return [*sorted(items, key=sort_key)]

    given = _Given(
        title=document.title,
        filename=document.file_title,
        original_filename=document.original_filename,
        contact=contact,
        document_type=document_type,
        document_date=document_date,
        added=local_day(document.created_at, zone),
        tags=ordered(tags),
        topic=topic,
        contact_groups=ordered(contact_groups),
        document_type_groups=ordered(document_type_groups),
        space=space,
        uploaded_by=uploaded_by,
        channel=document.channel.value,
        pages=document.page_count,
        field={
            definition.key: field_template_value(value)
            for definition, value in fields
            if value is not None
        },
        **facts_values(kept_facts, codes),
        resubmission=document.resubmission_day,
        resubmission_note=None
        if document.resubmission is None or not document.resubmission.note
        else document.resubmission.note,
        retain_until=None
        if document.retention is None or document.retention.kept_for_good
        else document.retain_until,
        hidden=True if document.hidden is not None else None,
    )
    shown = NAMES if editor else [name for name in NAMES if name not in EDITORS_ONLY]
    return {name: value for name in shown if (value := getattr(given, name)) is not None}


_ORIGINS = (FactOrigin.PERSON, FactOrigin.MODEL, FactOrigin.PATTERN, FactOrigin.CODE)


def facts_values(
    kept_facts: Iterable[DocumentFact], codes: Iterable[Code] = ()
) -> dict[str, TemplateValue | None]:
    """What templates see of the document's facts (`.knowledge/decisions/2026-10-25-facts.md`,
    decision 13), none a person rejected and none of a person's (`private`):

    - `facts.<kind>`: the first value of the kind as the text reads, as the text writes it on
      one line (`DocumentFact.shown`, `{{ facts.invoice_number }}`);
    - `facts.girocode`: the first GiroCode on the pages, `name`, `iban`, `bic`, `amount`,
      `purpose` (`{{ facts.girocode.amount }}`);
    - `fact_list`: every fact with `kind`, `value` (normalised), `written` and `origin` (a
      person, the model, the patterns or a code, the first of these it has).

    None where there is nothing."""
    shown = sorted(public(kept_facts), key=reading_order)
    facts: dict[str, TemplateValue] = {}
    for fact in shown:
        facts.setdefault(fact.kind.value, fact.shown)
    giro = next((found for code in codes if (found := giro_code(code.text)) is not None), None)
    if giro is not None:
        payment: dict[str, TemplateValue] = {"name": giro.name, "iban": giro.iban}
        for name, value in (("bic", giro.bic), ("amount", giro.amount), ("purpose", giro.purpose)):
            if value is not None:
                payment[name] = value
        facts["girocode"] = payment
    listed: list[TemplateValue] = [
        {
            "kind": fact.kind.value,
            "value": fact.value,
            "written": fact.shown,
            "origin": next(origin for origin in _ORIGINS if origin in fact.origins).value,
        }
        for fact in shown
    ]
    return {"facts": facts or None, "fact_list": listed or None}


def field_template_value(value: FieldValue) -> TemplateValue:
    """A field's value as a template sees it."""
    return value.value if isinstance(value, Url) else value


def writing_templates(values: Mapping[str, TemplateValue]) -> dict[str, str]:
    """For each of the `values` (`template_values`), the template that writes it:
    `{{ contact }}`, `{{ field.la_brutto }}`, `{{ trigger.day }}`, a list joined
    (`{{ tags | join: ', ' }}`)."""
    paths: list[tuple[str, TemplateValue]] = []
    for name, value in values.items():
        if name == FIELD and isinstance(value, Mapping):
            paths.extend((f"{FIELD}.{key}", item) for key, item in value.items())
        elif name in (FACTS, TRIGGER) and isinstance(value, Mapping):
            paths.extend(_flat(name, value))
        elif name == FACT_LIST:
            continue  # no template writes the list of facts as a whole
        else:
            paths.append((name, value))
    return {
        path: (
            f"{{{{ {path} | join: ', ' }}}}"
            if isinstance(value, Sequence) and not isinstance(value, str)
            else f"{{{{ {path} }}}}"
        )
        for path, value in paths
    }


def _flat(prefix: str, values: Mapping[str, TemplateValue]) -> list[tuple[str, TemplateValue]]:
    """The paths to the values of nested mappings (`facts.girocode.amount`)."""
    paths: list[tuple[str, TemplateValue]] = []
    for key, value in values.items():
        if isinstance(value, Mapping):
            paths.extend(_flat(f"{prefix}.{key}", value))
        else:
            paths.append((f"{prefix}.{key}", value))
    return paths


def unknown_values(
    paths: Iterable[str], field_keys: Collection[str], names: Collection[str] = NAMES
) -> list[str]:
    """The paths of a template (`TemplateRenderer.check`) that name nothing a template can
    use: an unknown name (not among `names`), a field that is not among `field_keys`, or a
    fact no document has (`facts.invoice_numbr`, `facts.tax_id`)."""
    unknown: list[str] = []
    for path in sorted(paths):
        name, _, rest = path.partition(".")
        known = name in names
        if known and name == FIELD:
            known = rest.partition(".")[0] in field_keys
        elif known and name == FACTS and rest:
            known = known_fact_path(rest)
        if not known:
            unknown.append(path)
    return unknown


GIROCODE_NAMES = ("name", "iban", "bic", "amount", "purpose")
"""What `facts.girocode` holds (`facts_values`)."""


def known_fact_path(path: str) -> bool:
    """Whether `facts.<path>` can hold a value: a kind (not a person's), `girocode` or one of
    its parts (the amount's `amount` and `currency` too)."""
    head, _, rest = path.partition(".")
    if head == "girocode":
        part, _, deeper = rest.partition(".")
        if not rest:
            return True
        if part == "amount":
            return deeper in ("", "amount", "currency")
        return part in GIROCODE_NAMES and not deeper
    kind = next((kind for kind in IdentifierKind if kind.value == head), None)
    return kind is not None and not person_only(kind) and not rest


_LIQUID = re.compile(
    r"\{%-?\s*(?P<block>raw|comment)\s*-?%\}.*?\{%-?\s*end(?P=block)\s*-?%\}"
    r"|\{\{.*?\}\}|\{%.*?%\}",
    re.DOTALL,
)
"""The parts of a template that are no text: raw blocks and comments (`block`), outputs, tags."""


def rename_field_key(template: str, old: str, new: str) -> str:
    """`template` with `field.<old>` written `field.<new>` (also `field["<old>"]`) where it names
    the value: in an output or a tag. A key that only begins the same (`field.<old>_x`), text, a
    string, a raw block and a comment stay."""
    key = re.escape(old)
    path = re.compile(
        rf"(?<![\w.]){FIELD}\s*(?:\.\s*{key}(?![\w-])|\[\s*(['\"]){key}\1\s*\])"
        r"|'[^']*'|\"[^\"]*\""
    )

    def renamed(found: re.Match[str]) -> str:
        return found[0] if found[0][0] in "'\"" else f"{FIELD}.{new}"

    def code(found: re.Match[str]) -> str:
        return found[0] if found["block"] else path.sub(renamed, found[0])

    return _LIQUID.sub(code, template)


def uses_field(paths: Iterable[str], key: str) -> bool:
    """Whether the paths a template uses (`TemplateRenderer.check`) name the field `key`."""
    return any(path == f"{FIELD}.{key}" or path.startswith(f"{FIELD}.{key}.") for path in paths)


def json_value(value: JsonValue) -> TemplateValue | None:
    """A JSON value from outside (an answer to a task) as templates see it: a fraction as a
    decimal number, objects and lists with their items; null is missing (left out)."""
    match value:
        case None:
            return None
        case bool() | int() | str():
            return value
        case float():
            return Decimal(repr(value))
        case list():
            return [item for entry in value if (item := json_value(entry)) is not None]
        case dict():
            return {
                key: item for key, entry in value.items() if (item := json_value(entry)) is not None
            }
    raise TypeError(f"not a JSON value: {value!r}")
