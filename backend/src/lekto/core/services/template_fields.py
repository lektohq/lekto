"""Template fields computed outside processing (`_template_fields`): the jobs that compute a
document's template fields and those of the documents that read it, the event subscriber that
queues them, computing a field anew on every document, and what switching a field to a template
would change.

Processing computes a document's template fields itself (`rules.nodes`), and so does a person's
change (`documents`); afterwards each change of a document computes it again and follows it to
the documents that read it, by job: those related to it, and the one after it in its series.
Only a changed value is written (`document.updated`; no rule runs); it follows on in turn. A
document still in processing is left to it."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import field_key
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.events import (
    DocumentEvent,
    DocumentMoved,
    DocumentRestored,
    DocumentTrashed,
    DocumentUpdated,
    DomainEvent,
    LaneChanged,
)
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import DocumentId, FieldId, SpaceId, UserId
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.pipeline import TEMPLATE_FIELDS, NodeRun
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.template_fields import CAUSE, CHANGED, EMPTY, SOURCE, VALUES, Cause
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import field_definitions, load_actor, require_right
from lekto.core.services._jobs import LEASE, JobRunner, payload_document
from lekto.core.services._pages import document_pages
from lekto.core.services._template_fields import (
    COMPUTE_JOB,
    FOLLOW_JOB,
    RECOMPUTE_JOB,
    check_templates,
    compute_document,
    computed_for,
    dependents,
    has_template_fields,
    log_computed,
    payload_cause,
    queue_compute,
    queue_follow,
    queue_recompute,
    reading,
)
from lekto.core.services._templates import Names
from lekto.core.services.rules.running import values_of_person

log = logging.getLogger(__name__)

SUBSCRIBER = "fields.template"
"""The event bus subscriber that follows a changed document to what reads it."""
_RETRY = RetryPolicy(max_attempts=5, delay=timedelta(minutes=1))
MAX_PREVIEW = 2000
"""The documents with a value whose new value switching a field to a template computes for its
numbers; more are counted, not computed."""

COMPUTED_SHOWN = 20
"""The latest values of a template field shown at most (`computed_values`)."""
_COMPUTED_LOOKED_AT = 500
"""The latest log entries of computed template fields looked at for them."""

_FOLLOWED = (DocumentUpdated, DocumentMoved, DocumentTrashed, DocumentRestored)
"""The events of a change of a document that template fields may read; a lane set ends
processing (`LaneChanged`)."""


@dataclass(frozen=True)
class SwitchPreview:
    """What switching a field to a template would change, before the job replaces its values:
    of the documents that have a value (`documents`), the first `checked` computed, how many
    of those change (`changed`), become empty (`emptied`) and had their value from a person
    (`by_person`)."""

    documents: int
    checked: int
    changed: int
    emptied: int
    by_person: int


@dataclass(frozen=True)
class ComputedValue:
    """A value Lekto computed for a template field, from the document's log: `value` as the
    field's JSON (None: it became empty, `empty` says why), when (`at`) and why (`cause`;
    with `Cause.CHANGE` what the person changed, with `Cause.FOLLOW` the document followed,
    `source`, if the caller may read it)."""

    document: Document
    value: JsonValue
    at: datetime
    cause: Cause
    changed: tuple[str, ...]
    source: Document | None
    empty: Reason | None


class TemplateFieldsService:
    job_kinds = (COMPUTE_JOB, FOLLOW_JOB, RECOMPUTE_JOB)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        templates: TemplateRenderer,
        *,
        pipeline_version: str,
        zone: ZoneInfo,
        lease: timedelta = LEASE,
    ) -> None:
        """`pipeline_version`: in the log entries of what it computes; `zone` (`TZ`): of the day
        a document came in."""
        self._uow = uow
        self._clock = clock
        self._templates = templates
        self._version = pipeline_version
        self._zone = zone
        self._lease = lease
        self._jobs = JobRunner(uow, clock)

    # --- the admins' actions -------------------------------------------------------------------

    async def recompute(self, actor: Actor, id: FieldId) -> int:
        """`manage:fields`: compute the template field anew on every document it applies to, by
        job (`RECOMPUTE_JOB`); how many documents that are, of all users with `admin:count_all`,
        else within the caller's reach. ValidationError for a field that is not computed."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_FIELDS)
            definition = await uow.fields.get(id)
            if not definition.is_computed:
                raise ValidationError(
                    because(ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS, name=definition.name)
                )
            counted = None if user.may(TokenRight.ADMIN_COUNT_ALL) else user.id
            count = await uow.documents.count(_of_types(definition), counted)
            await queue_recompute(uow, self._clock.now(), field=id, cause=Cause.RECOMPUTE)
            await uow.commit()
        return count

    async def preview_switch(self, actor: Actor, id: FieldId, template: str) -> SwitchPreview:
        """`manage:fields`: what switching the field to `template` would change in the values it
        has (`SwitchPreview`), nothing stored: in the documents of all users with
        `admin:count_all`, else in those within the caller's reach. ValidationError for a
        template the field cannot have (as `MasterDataService.change_field` checks it)."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_FIELDS)
            definitions = dict(await field_definitions(uow))
            current = definitions.get(id)
            if current is None:
                raise NotFoundError("field", id)
            switched = replace(current, assignment=Assignment.TEMPLATE, template=template)
            definitions[id] = switched
            await check_templates(uow, self._templates, definitions, switched)
            values = await uow.documents.field_values(id)
            if not user.may(TokenRight.ADMIN_COUNT_ALL):
                values = await _within_reach(uow, user.id, values)
            documents = await uow.documents.find_many(list(values)[:MAX_PREVIEW])
            names = await Names.load(uow)
            changed = emptied = by_person = 0
            for document in documents.values():
                computed = await computed_for(
                    uow, self._templates, document, definitions, zone=self._zone, names=names
                )
                value = None if computed is None else computed.values.get(id)
                if value is None:
                    emptied += 1
                elif value != values[document.id]:
                    changed += 1
                if await _by_person(uow, document, current):
                    by_person += 1
        return SwitchPreview(len(values), len(documents), changed, emptied, by_person)

    async def computed_values(self, actor: Actor, id: FieldId) -> tuple[ComputedValue, ...]:
        """The values Lekto computed last for the field `id`, each document's latest, on
        documents within the caller's reach: the newest first, at most `COMPUTED_SHOWN`.
        NotFoundError for a field that does not exist."""
        key = field_key(id)
        async with self._uow() as uow:
            await load_actor(uow, actor)
            await uow.fields.get(id)
            entries = await uow.processing_log.newest(TEMPLATE_FIELDS, limit=_COMPUTED_LOOKED_AT)
            latest: dict[DocumentId, NodeRun] = {}
            for entry in entries:
                values = entry.result.output.get(VALUES)
                if isinstance(values, dict) and key in values:
                    latest.setdefault(entry.document_id, entry)
            sources = {
                source for entry in latest.values() if (source := _source(entry)) is not None
            }
            hexes = frozenset(item.hex for item in [*latest, *sources])
            readable = (
                await uow.documents.query_visible(
                    actor.id, DocumentFilter(ids=hexes), limit=len(hexes)
                )
                if hexes
                else []
            )
        documents = {document.id: document for document in readable}
        found: list[ComputedValue] = []
        for document_id, entry in latest.items():
            document = documents.get(document_id)
            if document is None:
                continue
            output, input = entry.result.output, entry.result.input
            values, empty = output[VALUES], output.get(EMPTY)
            assert isinstance(values, dict)
            reason = empty.get(key) if isinstance(empty, dict) else None
            changed = input.get(CHANGED)
            source = _source(entry)
            found.append(
                ComputedValue(
                    document=document,
                    value=values[key],
                    at=entry.started_at,
                    cause=Cause(str(input.get(CAUSE, Cause.FOLLOW.value))),
                    changed=tuple(str(name) for name in changed)
                    if isinstance(changed, list)
                    else (),
                    source=None if source is None else documents.get(source),
                    empty=_reason(reason),
                )
            )
            if len(found) == COMPUTED_SHOWN:
                break
        return tuple(found)

    # --- the event subscriber ------------------------------------------------------------------

    async def on_event(self, event: DomainEvent) -> None:
        """The event bus subscriber: a change of a document that template fields may read
        queues `FOLLOW_JOB` for it, if any field is computed; not while it is in processing
        (the lane it ends in follows), unless it went to the trash."""
        if not isinstance(event, DocumentEvent):
            return
        if isinstance(event, LaneChanged):
            if event.new is None:
                return
        elif not isinstance(event, _FOLLOWED):
            return
        async with self._uow() as uow:
            if not await has_template_fields(uow):
                return
            document = await uow.documents.find_with_trash(event.document_id)
            if document is None:
                return
            if document.lane is None and not isinstance(event, DocumentTrashed):
                return
            await queue_follow(uow, event.document_id, self._clock.now())
            await uow.commit()

    # --- the jobs ------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Run the most overdue job of `job_kinds`; False if none was due."""
        return await self._jobs.run_next(self.job_kinds, self._lease, self._run)

    async def _run(self, job: Job) -> None:
        if job.kind == RECOMPUTE_JOB:
            await self._recompute(job)
            return
        try:
            document_id = payload_document(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return

        follow = job.kind == FOLLOW_JOB
        try:
            cause, source = (Cause.UPDATE, None) if follow else payload_cause(job.payload)
        except ValueError as error:
            await self._jobs.invalid(job, error)
            return

        async def store() -> None:
            async with self._uow() as uow:
                now = self._clock.now()
                result = await self._compute(
                    uow, document_id, now, cause, source=source, follow=follow
                )
                await uow.jobs.complete(job, now=now, result=result)
                await uow.commit()

        try:
            await self._jobs.storing(job, store)
        except Exception as error:
            await self._jobs.failed(
                job, error, _RETRY, "computing template fields failed", document_id=str(document_id)
            )

    async def _compute(
        self,
        uow: UnitOfWork,
        id: DocumentId,
        now: datetime,
        cause: Cause,
        *,
        source: DocumentId | None,
        follow: bool,
    ) -> JsonObject:
        """Compute the document's template fields for `cause` and store and log what changed;
        with `follow`, queue `COMPUTE_JOB` for the documents that read it. One in the trash is
        not computed, but followed (they no longer see it); one still in processing is left to
        it."""
        document = await uow.documents.find_with_trash(id)
        if document is None:
            return {}
        trashed = await uow.documents.find_in_trash(id) is not None
        if document.lane is None and not trashed:
            return {"processing": True}
        definitions = await field_definitions(uow)
        changed = False
        if not trashed:
            before = dict(document.fields)
            computed = await compute_document(
                uow, self._templates, document, now, zone=self._zone, definitions=definitions
            )
            events = document.pull_events()
            changed = computed is not None and bool(events)
            if changed:
                await uow.documents.update(document)
                await uow.outbox.add(events)
                await log_computed(
                    uow,
                    document,
                    computed,
                    before,
                    cause,
                    version=self._version,
                    now=now,
                    source=source,
                )
        result: JsonObject = {"changed": changed}
        if follow:
            following = await dependents(uow, self._templates, document, definitions)
            for other in following:
                await queue_compute(uow, other, now, Cause.FOLLOW, source=document.id)
            result["followed"] = len(following)
        return result

    async def _recompute(self, job: Job) -> None:
        """Queue `COMPUTE_JOB` for every document of a field's types (`field`), or, the members
        of a space changed (`space`), of the types of the template fields that read other
        documents: what they see of them may change. Oldest first, so that a series computes in
        its order."""
        try:
            field, space, cause = _recompute_payload(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            async with self._uow() as uow:
                definitions = await field_definitions(uow)
            wanted = _wanted(self._templates, definitions, field)
            documents: list[Document] = []
            for filter in wanted:
                async for page in document_pages(self._uow, filter):
                    documents += page
            ordered = sorted(dict((item.id, item) for item in documents).values(), key=_oldest)
            async with self._uow() as uow:
                now = self._clock.now()
                for index, document in enumerate(ordered):
                    # Due at once, one after the other: the claim goes by when they are due.
                    due = now - timedelta(microseconds=len(ordered) - index)
                    await queue_compute(uow, document.id, due, cause)
                result: JsonObject = {"documents": len(ordered)}
                if space is not None:
                    result["space"] = str(space)
                await uow.jobs.complete(job, now=now, result=result)
                await uow.commit()
        except Exception as error:
            await self._jobs.failed(job, error, _RETRY, "computing a template field anew failed")


def _of_types(definition: FieldDefinition) -> DocumentFilter:
    types = definition.document_type_ids
    return DocumentFilter(document_types=None if types is None else frozenset(types))


async def _within_reach[V](
    uow: UnitOfWork, user: UserId, values: Mapping[DocumentId, V]
) -> dict[DocumentId, V]:
    """`values` of the documents within `user`'s reach, in their order: their ids checked by
    the database (`matching_ids`), however many, without reading the documents."""
    if not values:
        return {}
    kept = await uow.documents.matching_ids(DocumentFilter(), user, values.keys())
    return {id: value for id, value in values.items() if id in kept}


def _wanted(
    templates: TemplateRenderer,
    definitions: Mapping[FieldId, FieldDefinition],
    field: FieldId | None,
) -> list[DocumentFilter]:
    """The documents to compute anew: those of the field's types, or (no field: the members of
    a space changed) of the types of every template field that reads other documents."""
    if field is not None:
        definition = definitions.get(field)
        return [] if definition is None or not definition.is_computed else [_of_types(definition)]
    computed = [item for item in definitions.values() if item.is_computed]
    read = reading(templates, computed)
    others = [item for item in computed if read[item.id].others]
    if any(item.document_type_ids is None for item in others):
        return [DocumentFilter()]
    return [_of_types(item) for item in others]


def _oldest(document: Document) -> tuple[bool, str, datetime]:
    dated = document.document_date
    return (dated is None, "" if dated is None else dated.isoformat(), document.created_at)


def _reason(data: JsonValue) -> Reason | None:
    """Why a computed field is empty, from the log; none for one a newer version wrote."""
    if data is None:
        return None
    try:
        return Reason.from_json(data)
    except ValidationError:
        return None


def _source(entry: NodeRun) -> DocumentId | None:
    """The document whose change a `TEMPLATE_FIELDS` entry followed, if any."""
    source = entry.result.input.get(SOURCE)
    try:
        return None if source is None else DocumentId(UUID(str(source)))
    except ValueError:
        return None


def _recompute_payload(payload: JsonObject) -> tuple[FieldId | None, SpaceId | None, Cause]:
    """The field or the space of a `RECOMPUTE_JOB`, and why."""
    if "field" in payload:
        cause = Cause(str(payload.get(CAUSE, Cause.TEMPLATE.value)))
        return FieldId(UUID(str(payload["field"]))), None, cause
    return None, SpaceId(UUID(str(payload["space"]))), Cause.SPACE


async def _by_person(uow: UnitOfWork, document: Document, field: FieldDefinition) -> bool:
    """Whether a person gave the document its value of `field`: of a field set by hand any
    value, of one the model reads one a person corrected or entered; of a template field
    none."""
    if field.is_computed:
        return False
    if field.assignment is Assignment.MANUAL:
        return True
    log = await uow.processing_log.list_for(document.id)
    return field_key(field.id) in values_of_person(log, document)
