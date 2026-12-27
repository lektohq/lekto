"""Fields Lekto computes from a template (`assignment: template`): what a template reads, the
order in which the template fields of a document are computed, the cycles a template must not
close, and the computing itself (`.knowledge/plans/template-fields.md`).

A template field's template sees what a rule's template sees (`templates.NAMES`, without
`steps`), and of other documents: `series.previous`, the document before in the document's
series, and `related.<type>`, the newest related document of the type whose key is `<type>`
(`template_key` of its name), `related_list.<type>` all of them, the newest first. Each of those
as `template_values` show a document, without its facts. Which other documents count is the
services' (who reads them). Every reader of the document reads its value, so it sees, of the
document and of the others, only what they see: never what only editors see
(`templates.EDITORS_ONLY`), and a template naming it is refused (`unknown_reads`).

Template fields may read each other: those of one document are computed in the order of what
they read (`computing_order`). A template field that reads itself, through other fields or
through related documents, is a cycle (`cycle`); one that reads its own field on
`series.previous` (a running sum) is none: the document before is another one."""

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from lekto.core.domain.classification import field_key
from lekto.core.domain.errors import MissingValueError, ValidationError
from lekto.core.domain.fields import (
    FieldDefinition,
    FieldValue,
    Writing,
    field_order,
    field_to_json,
    read_written,
    template_key,
)
from lekto.core.domain.ids import DocumentTypeId, FieldId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.templates import (
    EDITORS_ONLY,
    FIELD,
    NAMES,
    Render,
    TemplateValue,
    field_template_value,
    unknown_values,
)

SERIES = "series"
PREVIOUS = "previous"
RELATED = "related"
RELATED_LIST = "related_list"
TEMPLATE_FIELD_NAMES = (
    *(name for name in NAMES if name not in EDITORS_ONLY),
    SERIES,
    RELATED,
    RELATED_LIST,
)
"""What a template field's template sees."""
_PICK = re.compile(r"\d+|first|last")
"""One document of `related_list.<type>`: by its index or the first or last."""

_KEY = re.compile(r"(?<!\w)(?<!previous\.)field(?:\.(?P<key>\w+)|\[(['\"])(?P<quoted>\w+)\2\])")
"""A field named in a template, on the document itself or another one (`related.x.field.y`,
`item.field.y` in a loop), not on `series.previous`."""


@dataclass(frozen=True)
class Reads:
    """What a template field's template reads: `own`, the fields of the document itself;
    `types`, the keys of the types of related documents; `keys`, every field it names, on the
    document itself or on related ones (as written, also in loops); `series`, whether it reads
    the document before in the series."""

    own: frozenset[str]
    types: frozenset[str]
    keys: frozenset[str]
    series: bool

    @property
    def others(self) -> bool:
        """Whether it reads other documents than its own."""
        return self.series or bool(self.types)


def other_paths(values: Mapping[str, TemplateValue]) -> dict[str, str]:
    """For each value of other documents among `values` (`series.previous.title`,
    `related.rechnung.field.betrag`), the template that writes it; a list joined. Not
    `related_list`: a list of documents no template writes as a whole."""
    found: dict[str, str] = {}

    def walk(prefix: str, value: TemplateValue) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                walk(f"{prefix}.{key}", item)
        elif isinstance(value, Sequence) and not isinstance(value, str):
            found[prefix] = f"{{{{ {prefix} | join: ', ' }}}}"
        else:
            found[prefix] = f"{{{{ {prefix} }}}}"

    for name in (SERIES, RELATED):
        if name in values:
            walk(name, values[name])
    return found


def every_other(type_keys: Collection[str]) -> Reads:
    """What a template reading every other document would read: the series and the related
    documents of each type (`type_keys`), for a preview that shows them all."""
    return Reads(own=frozenset(), types=frozenset(type_keys), keys=frozenset(), series=True)


def reads(template: str, paths: Iterable[str]) -> Reads:
    """What `template` reads, from the paths it uses (`TemplateRenderer.check`)."""
    own: set[str] = set()
    types: set[str] = set()
    series = False
    for path in paths:
        name, _, rest = path.partition(".")
        head = rest.partition(".")[0]
        if name == FIELD and head:
            own.add(head)
        elif name in (RELATED, RELATED_LIST) and head:
            types.add(head)
        elif name == SERIES:
            series = True
    keys = {found.group("key") or found.group("quoted") for found in _KEY.finditer(template)}
    return Reads(frozenset(own), frozenset(types), frozenset(keys), series)


def unknown_reads(
    paths: Iterable[str], field_keys: Collection[str], type_keys: Collection[str]
) -> list[str]:
    """The paths of a template field's template that name nothing it can read: what
    `templates.unknown_values` finds among `TEMPLATE_FIELD_NAMES`, a type that is not among
    `type_keys` (`related.<type>`), of the series anything but `series.previous`, and what
    only editors see of another document (`related.<type>.resubmission`). Loops and
    assignments hide what they read; there the value is missing."""
    unknown: list[str] = []
    plain: list[str] = []
    for path in sorted(paths):
        name, _, rest = path.partition(".")
        head = rest.partition(".")[0]
        if name in (RELATED, RELATED_LIST):
            if head not in type_keys or _read_of_other(path) in EDITORS_ONLY:
                unknown.append(path)
        elif name == SERIES:
            if head != PREVIOUS or _read_of_other(path) in EDITORS_ONLY:
                unknown.append(path)
        else:
            plain.append(path)
    return sorted([*unknown, *unknown_values(plain, field_keys, TEMPLATE_FIELD_NAMES)])


def _read_of_other(path: str) -> str | None:
    """The value `path` reads of another document: `<value>` of `related.<type>.<value>`,
    `related_list.<type>[0].<value>` (or `.first`, `.last`) and `series.previous.<value>`;
    None for the document as a whole."""
    parts = re.findall(r"[^.\[\]]+", path)
    if parts[0] == RELATED_LIST and len(parts) > 2 and _PICK.fullmatch(parts[2]):
        del parts[2]
    return parts[2] if len(parts) > 2 else None


def type_keys(names: Mapping[DocumentTypeId, str]) -> dict[DocumentTypeId, str]:
    """The key of each document type in templates (`related.<key>`), by its name."""
    return {id: template_key(name) for id, name in names.items()}


def _applies_to_any(
    field: FieldDefinition, types: Collection[str], keys: Mapping[DocumentTypeId, str]
) -> bool:
    if field.document_type_ids is None:
        return True
    return any(keys.get(type_id) in types for type_id in field.document_type_ids)


def _edges(
    fields: Sequence[FieldDefinition],
    reading: Mapping[FieldId, Reads],
    keys: Mapping[DocumentTypeId, str],
    *,
    across: bool,
) -> dict[FieldId, list[FieldId]]:
    """For each template field, the template fields it reads: on its own document, and with
    `across` on related ones."""
    computed = sorted((item for item in fields if item.is_computed), key=field_order)
    by_key = {item.key: item for item in computed}
    edges: dict[FieldId, list[FieldId]] = {}
    for field in computed:
        read = reading[field.id]
        targets = [by_key[key].id for key in sorted(read.own) if key in by_key]
        if across and read.types:
            targets += [
                other.id
                for other in computed
                if other.key in read.keys
                and _applies_to_any(other, read.types, keys)
                and other.id not in targets
            ]
        edges[field.id] = targets
    return edges


def cycle(
    fields: Sequence[FieldDefinition],
    reading: Mapping[FieldId, Reads],
    keys: Mapping[DocumentTypeId, str],
) -> list[FieldDefinition] | None:
    """The template fields of a cycle, in its order, if `fields` close one: a template field
    reads itself, through other fields of its document or through related documents; None if
    none does. `reading`: what each template field reads; `keys`: the key of each type."""
    edges = _edges(fields, reading, keys, across=True)
    by_id = {item.id: item for item in fields}
    done: set[FieldId] = set()
    for start in edges:
        path: list[FieldId] = []
        on_path: set[FieldId] = set()
        stack: list[tuple[FieldId, int]] = [(start, 0)]
        while stack:
            node, index = stack.pop()
            if index == 0:
                if node in on_path:
                    return [by_id[id] for id in path[path.index(node) :]]
                if node in done:
                    continue
                path.append(node)
                on_path.add(node)
            targets = edges.get(node, [])
            if index < len(targets):
                stack.append((node, index + 1))
                stack.append((targets[index], 0))
            else:
                path.pop()
                on_path.discard(node)
                done.add(node)
    return None


def computing_order(
    fields: Sequence[FieldDefinition], reading: Mapping[FieldId, Reads]
) -> list[FieldDefinition]:
    """The template fields among `fields` in the order they are computed on one document: one
    after the fields it reads there, else by position and name (`field_order`). Without cycles
    (`cycle`): a field of one left over comes last."""
    edges = _edges(fields, reading, {}, across=False)
    by_id = {item.id: item for item in fields}
    ordered: list[FieldDefinition] = []
    placed: set[FieldId] = set()
    waiting = list(edges)
    while waiting:
        ready = [id for id in waiting if all(t in placed or t == id for t in edges[id])]
        if not ready:
            ready = waiting[:1]
        for id in ready:
            ordered.append(by_id[id])
            placed.add(id)
        waiting = [id for id in waiting if id not in placed]
    return ordered


@dataclass(frozen=True)
class Computed:
    """What computing the template fields of a document gave: each one's value (None: empty)
    and, for an empty one, why (`because`, with the field's name)."""

    values: dict[FieldId, FieldValue | None]
    empty: dict[FieldId, Reason]


class Cause(StrEnum):
    """Why Lekto computed a document's template fields, in its log (`pipeline.TEMPLATE_FIELDS`,
    `computed_entry`)."""

    INTAKE = "intake"
    """Processing computed them, before its rules and after them."""
    CHANGE = "change"
    """A person changed the document, or Lekto read the fields of its new type (`CHANGED`:
    what)."""
    UPDATE = "update"
    """The document changed otherwise: moved, restored, by a rule applied on request or an
    action on many documents."""
    FOLLOW = "follow"
    """A document they read changed (`SOURCE`)."""
    TEMPLATE = "template"
    """A template field was saved: a new one, a changed template, a field switched to one."""
    RECOMPUTE = "recompute"
    """An admin computed a field anew."""
    SPACE = "space"
    """The members of a space changed, and so who reads the documents they read."""


CAUSE = "cause"
SOURCE = "source"
CHANGED = "changed"
"""Keys of the input of a `TEMPLATE_FIELDS` entry: the `Cause`, the document whose change it
followed, what the person changed (field keys and the names of `templates.NAMES`)."""
VALUES = "values"
EMPTY = "empty"
"""Keys of its output: the values written (by field key, null: empty) and, for an empty one,
why (`Reason.to_json`)."""


def computed_entry(
    computed: Computed,
    fields: Mapping[FieldId, FieldValue],
    ids: Iterable[FieldId],
) -> JsonObject:
    """The output of a `TEMPLATE_FIELDS` entry for the template fields `ids` among `computed`:
    their values as the document has them now (`fields`) and why an empty one is empty."""
    values: dict[str, JsonValue] = {}
    empty: dict[str, JsonValue] = {}
    for id in ids:
        value = fields.get(id)
        values[field_key(id)] = None if value is None else field_to_json(value)
        if value is None and id in computed.empty:
            empty[field_key(id)] = computed.empty[id].to_json()
    output: JsonObject = {VALUES: values}
    if empty:
        output[EMPTY] = empty
    return output


def compute(
    fields: Sequence[FieldDefinition],
    reading: Mapping[FieldId, Reads],
    document_type: DocumentTypeId | None,
    values: Mapping[str, TemplateValue],
    render: Render,
    writing: Writing,
    *,
    received: date | None = None,
) -> Computed:
    """Compute the template fields among `fields` that apply to `document_type`, in their
    order, from `values` (what the template sees of the document, `TEMPLATE_FIELD_NAMES`): each
    sees the values computed before it. A template that misses a value, fails or writes what
    the field cannot read (`fields.read_written`) leaves its field empty, and says why."""
    applying = [item for item in fields if item.applies_to(document_type)]
    own: dict[str, TemplateValue] = dict(_mapping(values.get(FIELD)))
    computed: dict[FieldId, FieldValue | None] = {}
    empty: dict[FieldId, Reason] = {}
    for field in computing_order(applying, reading):
        assert field.template is not None
        value: FieldValue | None = None
        why: Reason | None = None
        try:
            text = render(field.template, {**values, FIELD: own})
        except MissingValueError as missing:
            why = because(ReasonCode.TEMPLATE_FIELD_MISSING, field=field.name, value=missing.path)
        except ValidationError as error:
            why = because(ReasonCode.TEMPLATE_FIELD_FAILED, field=field.name, error=str(error))
        else:
            value = read_written(field, text, writing, received=received)
            if value is None:
                wrote = " ".join(text.split())
                said = (
                    f"its template wrote {wrote!r:.80}, no {field.data_type}"
                    if wrote
                    else "its template wrote nothing"
                )
                why = because(ReasonCode.TEMPLATE_FIELD_FAILED, field=field.name, error=said)
        computed[field.id] = value
        if value is None:
            own.pop(field.key, None)
            assert why is not None
            empty[field.id] = why
        else:
            own[field.key] = field_template_value(value)
    return Computed(computed, empty)


def _mapping(value: TemplateValue | None) -> Mapping[str, TemplateValue]:
    return value if isinstance(value, Mapping) else {}
