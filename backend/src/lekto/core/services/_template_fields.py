"""Template fields in the services (`domain.template_fields`): their templates checked when a
field is saved, what reads a field or a document type, renaming, and computing the template
fields of a document with what it sees of other documents.

Another document counts only if every reader of the document may read it: it lies in the same
space, or moving it from its space into the document's would show it to nobody more
(`Space.widens`); else the template does not see it, as if it were not there. The series is
derived over every document (not one person's reach), then the same bound holds for the one
before (`.knowledge/plans/template-fields.md`, decision 10)."""

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from zoneinfo import ZoneInfo

from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldValue
from lekto.core.domain.ids import (
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
)
from lekto.core.domain.jobs import JobKind, optional_id, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.periods import local_day
from lekto.core.domain.pipeline import (
    TEMPLATE_FIELDS,
    Lane,
    Node,
    NodeRun,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.relations import Aged, RelationState, age
from lekto.core.domain.template_fields import (
    CAUSE,
    CHANGED,
    PREVIOUS,
    RELATED,
    RELATED_LIST,
    SERIES,
    SOURCE,
    Cause,
    Computed,
    Reads,
    compute,
    computed_entry,
    cycle,
    reads,
    type_keys,
    unknown_reads,
)
from lekto.core.domain.templates import TemplateValue
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import field_definitions
from lekto.core.services._jobs import document_payload
from lekto.core.services._templates import Names, document_values
from lekto.core.services.expected import in_series, series_numbers

COMPUTE_JOB = JobKind.FIELDS_COMPUTE
"""Compute the template fields of one document (`document`), for a `Cause` (`cause`; a document
whose change it follows, `source`)."""
FOLLOW_JOB = JobKind.FIELDS_FOLLOW
"""A document changed (`document`): compute its template fields and queue `COMPUTE_JOB` for the
documents whose template fields read it."""
RECOMPUTE_JOB = JobKind.FIELDS_RECOMPUTE
"""Queue `COMPUTE_JOB` for every document of a field's types (`field`, with the `cause`), or
for the documents of a space and those related to them (`space`), whose members changed."""
_FIELD = "field"
_SPACE = "space"


async def queue_compute(
    uow: UnitOfWork,
    document: DocumentId,
    now: datetime,
    cause: Cause,
    *,
    source: DocumentId | None = None,
) -> None:
    """A `COMPUTE_JOB` for the document, once while one waits (with the cause it was queued
    for first)."""
    payload = document_payload(document) | {CAUSE: cause.value}
    if source is not None:
        payload[SOURCE] = str(source)
    await uow.jobs.enqueue(COMPUTE_JOB, payload, run_at=now, coalesce_key=f"{document}:fields")


def payload_cause(payload: JsonObject) -> tuple[Cause, DocumentId | None]:
    """The cause of a `COMPUTE_JOB` and the document it follows; a job queued before causes
    were kept follows a change."""
    source = optional_id(payload, SOURCE)
    return (
        Cause(str(payload.get(CAUSE, Cause.FOLLOW.value))),
        None if source is None else DocumentId(source),
    )


async def queue_follow(uow: UnitOfWork, document: DocumentId, now: datetime) -> None:
    """A `FOLLOW_JOB` for the document, once while one waits."""
    await uow.jobs.enqueue(
        FOLLOW_JOB, document_payload(document), run_at=now, coalesce_key=f"{document}:follow"
    )


async def queue_recompute(
    uow: UnitOfWork,
    now: datetime,
    *,
    field: FieldId | None = None,
    space: SpaceId | None = None,
    cause: Cause = Cause.TEMPLATE,
) -> None:
    """A `RECOMPUTE_JOB` for a field's documents (for `cause`) or a space's, once while one
    waits."""
    payload: JsonObject = (
        {_FIELD: str(field), CAUSE: cause.value} if field is not None else {_SPACE: str(space)}
    )
    key = f"field:{field}" if field is not None else f"space:{space}"
    await uow.jobs.enqueue(RECOMPUTE_JOB, payload, run_at=now, coalesce_key=f"{key}:recompute")


def payload_recompute(payload: JsonObject) -> tuple[FieldId | None, SpaceId | None, Cause]:
    """The field or the space of a `RECOMPUTE_JOB`, and why."""
    if _FIELD in payload:
        cause = Cause(str(payload.get(CAUSE, Cause.TEMPLATE.value)))
        return FieldId(payload_id(payload, _FIELD)), None, cause
    return None, SpaceId(payload_id(payload, _SPACE)), Cause.SPACE


MAX_SERIES = 10_000
"""The documents of one contact and type looked at for the one before in a series."""


def reading(
    templates: TemplateRenderer, definitions: Iterable[FieldDefinition]
) -> dict[FieldId, Reads]:
    """What each template field's template reads; one that no longer checks (saved before a
    rule changed) reads nothing it names."""
    found: dict[FieldId, Reads] = {}
    for definition in definitions:
        if definition.template is None:
            continue
        try:
            paths = templates.check(definition.template)
        except ValidationError:
            paths = frozenset()
        found[definition.id] = reads(definition.template, paths)
    return found


async def check_templates(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    definitions: Mapping[FieldId, FieldDefinition],
    changed: FieldDefinition,
) -> None:
    """Refuse the template of `changed` (among `definitions`, as they will be) if it is no
    template, names what a template field cannot read, or closes a cycle with the others.
    ValidationError naming what."""
    names = {item.id: item.name for item in await uow.document_types.list_all()}
    keys = type_keys(names)
    if changed.template is not None:
        paths = templates.check(changed.template)
        field_keys = {item.key for item in definitions.values()}
        unknown = unknown_reads(paths, field_keys, set(keys.values()))
        if unknown:
            raise ValidationError(because(ReasonCode.TEMPLATE_UNKNOWN_VALUE, value=unknown[0]))
    found = cycle(list(definitions.values()), reading(templates, definitions.values()), keys)
    if found:
        raise ValidationError(
            because(ReasonCode.TEMPLATE_FIELDS_CYCLE, fields=[item.name for item in found])
        )


def _named(key: str) -> str:
    return rf"(?:\.{re.escape(key)}(?!\w)|\[(['\"]){re.escape(key)}\1\])"


def field_readers(definitions: Iterable[FieldDefinition], key: str) -> list[FieldDefinition]:
    """The template fields whose template names the field `key`, on any document (as written:
    also on `series.previous`, in a loop over `related_list`), but the field itself."""
    named = re.compile(rf"(?<!\w)field{_named(key)}")
    return [
        item
        for item in definitions
        if item.template is not None and item.key != key and named.search(item.template)
    ]


def type_readers(definitions: Iterable[FieldDefinition], key: str) -> list[FieldDefinition]:
    """The template fields whose template reads the documents of the type `key` through
    `related` or `related_list`."""
    named = re.compile(rf"(?<!\w)(?:{RELATED}|{RELATED_LIST}){_named(key)}")
    return [item for item in definitions if item.template and named.search(item.template)]


def rename_field(template: str, old: str, new: str) -> str:
    """`template` with the field `old` written `new`, on any document (`field.<old>`,
    `related.x.field.<old>`, `item.field["<old>"]`); a key that only begins the same stays."""
    return re.sub(rf"(?<!\w)field{_named(old)}", f"field.{new}", template)


def rename_type(template: str, old: str, new: str) -> str:
    """`template` with the documents of the type `old` read as those of `new`
    (`related.<old>`, `related_list.<old>`)."""
    return re.sub(rf"(?<!\w)({RELATED}|{RELATED_LIST}){_named(old)}", rf"\1.{new}", template)


def _read_alike(names: Names, other: Document, document: Document) -> bool:
    """Whether every reader of `document` may read `other`."""
    if other.space_id == document.space_id:
        return True
    there, here = names.spaces.get(other.space_id), names.spaces.get(document.space_id)
    return there is not None and here is not None and not there.widens(here)


async def _series(uow: UnitOfWork, document: Document) -> list[Aged]:
    """The series of `document` (of its contact and type, and number, `expected.series_numbers`),
    oldest first (`expected.in_series`), `document` in it; over every document through processing,
    read without loading them. Empty for one that is in none (no contact, type or document
    date)."""
    contact, kind, day = document.contact_id, document.document_type_id, document.document_date
    if contact is None or kind is None or day is None:
        return []
    wanted = DocumentFilter(
        lanes=frozenset(Lane),
        dated=True,
        contacts=frozenset({contact}),
        document_types=frozenset({kind}),
    )
    aged = {item[0]: item for item in await uow.documents.ages(wanted, limit=MAX_SERIES)}
    aged[document.id] = (document.id, day, document.created_at)
    facts = await uow.document_facts.of_documents(list(aged))
    numbers = series_numbers([(id, contact, kind) for id in aged], facts)
    mine = numbers[document.id]
    return sorted((item for id, item in aged.items() if numbers[id] == mine), key=in_series)


async def previous_in_series(uow: UnitOfWork, document: Document) -> Document | None:
    """The document before `document` in its series (`_series`)."""
    series = [item[0] for item in await _series(uow, document)]
    at = series.index(document.id) if document.id in series else 0
    return await uow.documents.find(series[at - 1]) if at > 0 else None


async def next_in_series(uow: UnitOfWork, document: Document) -> DocumentId | None:
    """The document after `document` in its series (`_series`): the one whose previous it is."""
    series = [item[0] for item in await _series(uow, document)]
    at = series.index(document.id) if document.id in series else None
    return series[at + 1] if at is not None and at + 1 < len(series) else None


async def related_by_type(
    names: Names, document: Document, keys: Mapping[DocumentTypeId, str], zone: ZoneInfo
) -> dict[str, list[Document]]:
    """The documents set as related to `document`, either way, that every reader of it may read,
    by the key of their type, the newest first."""
    relations = [
        item
        for item in await names.uow.document_relations.of_document(document.id)
        if item.state is RelationState.SET
    ]
    others = await names.uow.documents.find_many([item.other(document.id) for item in relations])
    grouped: dict[str, list[Document]] = {}
    for other in others.values():
        key = None if other.document_type_id is None else keys.get(other.document_type_id)
        if key is not None and _read_alike(names, other, document):
            grouped.setdefault(key, []).append(other)
    for items in grouped.values():
        items.sort(
            key=lambda item: age((item.id, item.document_date, item.created_at), zone),
            reverse=True,
        )
    return grouped


async def other_documents(
    names: Names,
    document: Document,
    wanted: Iterable[Reads],
    definitions: Mapping[FieldId, FieldDefinition],
    *,
    zone: ZoneInfo,
) -> dict[str, TemplateValue]:
    """What templates that read `wanted` see of other documents than `document`: the one
    before it in its series (`series.previous`), the related ones by their type
    (`related.<type>`, `related_list.<type>`); those only that every reader of `document` may
    read."""
    wanted = list(wanted)
    if not any(item.others for item in wanted):
        return {}

    async def shown(other: Document) -> dict[str, TemplateValue]:
        # As its readers see it, its facts left out.
        return await document_values(
            names,
            other,
            other.document_type_id,
            definitions.values(),
            zone=zone,
            editor=False,
            facts=False,
        )

    values: dict[str, TemplateValue] = {}
    if any(item.series for item in wanted):
        previous = await previous_in_series(names.uow, document)
        if previous is not None and _read_alike(names, previous, document):
            values[SERIES] = {PREVIOUS: await shown(previous)}
    if any(item.types for item in wanted):
        keys = type_keys({id: kind.name for id, kind in names.types.items()})
        grouped = await related_by_type(names, document, keys, zone)
        if grouped:
            values[RELATED] = {key: await shown(items[0]) for key, items in grouped.items()}
            values[RELATED_LIST] = {
                key: [await shown(item) for item in items] for key, items in grouped.items()
            }
    return values


async def computed_for(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    document: Document,
    definitions: Mapping[FieldId, FieldDefinition],
    *,
    zone: ZoneInfo,
    names: Names | None = None,
) -> Computed | None:
    """What the template fields of `document` compute to (among `definitions`), the day it came
    in counted in `zone` (`TZ`), nothing written; None if none applies to it. `names`: those read
    already, over several documents."""
    applying = [
        item
        for item in definitions.values()
        if item.is_computed and item.applies_to(document.document_type_id)
    ]
    if not applying:
        return None
    read = reading(templates, applying)
    # Every reader reads what they compute: they see the document as its readers do.
    names = await Names.load(uow) if names is None else names
    values = await document_values(
        names, document, document.document_type_id, definitions.values(), zone=zone, editor=False
    )
    values |= await other_documents(names, document, read.values(), definitions, zone=zone)
    return compute(
        list(definitions.values()),
        read,
        document.document_type_id,
        values,
        templates.render,
        templates.writing,
        received=local_day(document.created_at, zone),
    )


async def compute_document(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    document: Document,
    now: datetime,
    *,
    zone: ZoneInfo,
    definitions: Mapping[FieldId, FieldDefinition] | None = None,
) -> Computed | None:
    """Compute the template fields of `document` and write those whose value changed into it
    (`document.updated`; the caller stores it); None if none applies to it."""
    definitions = definitions if definitions is not None else await field_definitions(uow)
    computed = await computed_for(uow, templates, document, definitions, zone=zone)
    if computed is None:
        return None
    changes = {
        id: value for id, value in computed.values.items() if document.fields.get(id) != value
    }
    if changes:
        document.apply_changes(DocumentChanges(fields=changes), definitions, now)
    return computed


async def follow_old_series(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    before: Document,
    after: Document,
    definitions: Mapping[FieldId, FieldDefinition],
    now: datetime,
) -> None:
    """`after` left the place in its series `before` had (another contact, type or document
    date): a `COMPUTE_JOB` for the document after it there, if a template field reads the
    series; the new place follows by `FOLLOW_JOB` (the event of the change)."""
    if (before.contact_id, before.document_type_id, before.document_date) == (
        after.contact_id,
        after.document_type_id,
        after.document_date,
    ):
        return
    computed = [
        item
        for item in definitions.values()
        if item.is_computed and item.applies_to(before.document_type_id)
    ]
    if not any(read.series for read in reading(templates, computed).values()):
        return
    following = await next_in_series(uow, before)
    if following is not None and following != after.id:
        await queue_compute(uow, following, now, Cause.FOLLOW, source=after.id)


async def log_computed(
    uow: UnitOfWork,
    document: Document,
    computed: Computed | None,
    before: Mapping[FieldId, FieldValue],
    cause: Cause,
    *,
    version: str,
    now: datetime,
    source: DocumentId | None = None,
    changed: Iterable[str] = (),
    every: bool = False,
) -> None:
    """A `TEMPLATE_FIELDS` log entry of what computing gave (`computed`) for the template
    fields whose value differs from `before` (with `every`, for all of them), if any."""
    if computed is None:
        return
    ids = [id for id in computed.values if every or before.get(id) != document.fields.get(id)]
    if not ids:
        return
    input: JsonObject = {CAUSE: cause.value}
    if source is not None:
        input[SOURCE] = str(source)
    names = sorted(set(changed))
    if names:
        input[CHANGED] = list(names)
    await uow.processing_log.append(
        NodeRun.beside(
            document.id,
            document.processing.run,
            node=Node.FIELDS,
            model_version=TEMPLATE_FIELDS,
            input=input,
            output=computed_entry(computed, document.fields, ids),
            version=version,
            now=now,
        )
    )


async def has_template_fields(uow: UnitOfWork) -> bool:
    """Whether any field is computed from its template."""
    return any(item.is_computed for item in await uow.fields.list_all())


async def queue_recompute_space(uow: UnitOfWork, space: SpaceId, now: datetime) -> None:
    """The members of `space` changed: what template fields see of other documents may change
    with them (`_Seen.counts`); a `RECOMPUTE_JOB` if any field is computed."""
    if await has_template_fields(uow):
        await queue_recompute(uow, now, space=space)


async def dependents(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    document: Document,
    definitions: Mapping[FieldId, FieldDefinition],
) -> list[DocumentId]:
    """The documents whose template fields may read `document`: those related to it whose
    template fields read related documents (of any type: its type may have changed), and the
    one after it in its series if a template field of its type reads the series."""
    computed = [item for item in definitions.values() if item.is_computed]
    if not computed:
        return []
    read = reading(templates, computed)
    found: list[DocumentId] = []
    if any(
        read[item.id].series and item.applies_to(document.document_type_id) for item in computed
    ):
        following = await next_in_series(uow, document)
        if following is not None:
            found.append(following)
    by_types = [item for item in computed if read[item.id].types]
    if by_types:
        relations = [
            item
            for item in await uow.document_relations.of_document(document.id)
            if item.state is RelationState.SET
        ]
        others = await uow.documents.find_many([item.other(document.id) for item in relations])
        found += [
            other.id
            for other in others.values()
            if other.id not in found
            and any(item.applies_to(other.document_type_id) for item in by_types)
        ]
    return found
