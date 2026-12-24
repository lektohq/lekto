"""What a template gives for a document as it is now, before the template is saved: that of a rule
or a title pattern, of a webhook's body, or of a template field (`templates.TemplatePurpose`)."""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lekto.core.domain.codes import Code
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import MissingValueError, ValidationError
from lekto.core.domain.fields import (
    MAX_FIELD_TEMPLATE,
    FieldDefinition,
    FieldType,
    FieldValue,
    read_written,
)
from lekto.core.domain.ids import DocumentId, DocumentTypeId, EventId, FieldId, new_id
from lekto.core.domain.links import Links
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import can_edit_document
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import MAX_TEXT
from lekto.core.domain.template_fields import (
    every_other,
    other_paths,
    reads,
    type_keys,
    unknown_reads,
)
from lekto.core.domain.templates import (
    NAMES,
    STEPS,
    TRIGGER,
    WEBHOOK_NAMES,
    TemplatePurpose,
    TemplateValue,
    unknown_values,
    writing_templates,
)
from lekto.core.domain.webhooks import MAX_BODY_TEMPLATE, TEST_EVENT, rendered_body
from lekto.core.ports.clock import Clock
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, readable_document
from lekto.core.services._template_fields import other_documents
from lekto.core.services._templates import Names, document_values, event_values, webhook_values
from lekto.core.services.objects import load_codes
from lekto.core.services.rules.management import trigger_paths, unknown_trigger

_LIMITS = {
    TemplatePurpose.RULE: MAX_TEXT,
    TemplatePurpose.WEBHOOK: MAX_BODY_TEMPLATE,
    TemplatePurpose.FIELD: MAX_FIELD_TEMPLATE,
}


@dataclass(frozen=True)
class TemplatePreview:
    """What a template gives for a document: the values it uses, the rendered text
    (whitespace collapsed, as in a title; a webhook's body as it is), or the missing value or
    the error that stops it.
    `values`: what the document has, each value as a template writes it (by its path, such as
    `field.la_brutto`); None without a document.
    `read`: for a field's template, the value the rendered text gives the field; `unreadable` if
    it gives none (the action would set nothing).
    `undated`: the `missing` value is one of `trigger`, as the document lacks the date the
    trigger `date` counts from (the rule never reaches it by that date)."""

    used: tuple[str, ...] = ()
    rendered: str | None = None
    missing: str | None = None
    error: str | None = None
    error_reason: Reason | None = None
    values: Mapping[str, str] | None = None
    read: FieldValue | None = None
    unreadable: bool = False
    undated: bool = False


@dataclass(frozen=True, kw_only=True)
class _Sight:
    """What the template is checked against and rendered with: the document (None: none given),
    its values and each as a template writes it, the keys of the fields and of the types it may
    name, and the field that takes what it gives."""

    document: Document | None
    values: dict[str, TemplateValue] | None
    written: dict[str, str] | None
    fields: Collection[str]
    types: Collection[str]
    target: FieldDefinition | None


class TemplatePreviewService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        templates: TemplateRenderer,
        *,
        links: Links | None = None,
        store: ObjectStore | None = None,
        zone: ZoneInfo,
        language: str,
    ) -> None:
        """`links` (`LEKTO_PUBLIC_URL`): the link to a document a webhook's template sees;
        `store`: where the codes on its pages are (`facts.girocode`); `zone` (`TZ`): the day a
        document came in; `language`: in which a base of the trigger `date` that is no field is
        named (`trigger.date`)."""
        self._uow = uow
        self._clock = clock
        self._templates = templates
        self._links = links
        self._store = store
        self._zone = zone
        self._language = language

    async def preview(
        self,
        actor: Actor,
        template: str,
        *,
        purpose: TemplatePurpose = TemplatePurpose.RULE,
        document: DocumentId | None = None,
        document_type: DocumentTypeId | None = None,
        field: FieldId | None = None,
        data_type: FieldType | None = None,
        date: DateTrigger | None = None,
    ) -> TemplatePreview:
        """`template` checked (syntax, values; the fields of `document_type`, or of the
        document's type, else all) and rendered with a document the caller may read, as it
        is, with the document's values whatever the template. Nothing is stored. What only the
        document's editors see (`templates.EDITORS_ONLY`, `trigger` of the date
        `resubmission`) is missing for a caller who only reads it.

        `purpose` says what it sees and how it is rendered (`TemplatePurpose`).

        `field`: what the template renders is read as the field's type has it (`read`,
        `unreadable`), with a document or, using no value, without: the field a rule's action
        sets, or the template field itself. `data_type`: that of a template field not saved yet.

        `date`: the trigger `date` of the rule whose template it is (saved or not): it sees
        `trigger` as when the document's date reaches its day; `undated` where the document has
        no such date and a value of `trigger` is missing. Without it, `trigger` is unknown."""
        limit = _LIMITS[purpose]
        if len(template) > limit:
            return TemplatePreview(error=f"the template has more than {limit} characters")
        date = date if purpose is TemplatePurpose.RULE else None
        # Read before the transaction; used only for a document the actor may read.
        codes: tuple[Code, ...] = ()
        if document is not None and self._store is not None and "fact" in template:
            codes = await load_codes(self._store, document) or ()
        async with self._uow() as uow:
            sight = await self._look(
                uow,
                actor,
                template,
                purpose,
                document,
                document_type,
                field,
                data_type,
                date,
                codes,
            )
        written = sight.written
        try:
            used = self._templates.check(template)
        except ValidationError as invalid:
            return TemplatePreview(error=str(invalid), values=written)
        paths = tuple(sorted(used))
        unknown = _unknown(purpose, used, sight, date)
        if unknown:
            reason = because(ReasonCode.TEMPLATE_UNKNOWN_VALUE, value=unknown[0])
            return TemplatePreview(
                used=paths, error=reason.text, error_reason=reason, values=written
            )
        if sight.values is None and (sight.target is None or used):
            return TemplatePreview(used=paths)
        values = sight.values or {}
        try:
            text, rendered = self._render(purpose, template, values)
        except MissingValueError as missing:
            undated = (
                date is not None
                and sight.document is not None
                and missing.path.split(".")[0] == TRIGGER
                and TRIGGER not in values
            )
            return TemplatePreview(
                used=paths, missing=missing.path, values=written, undated=undated
            )
        except (ValidationError, ValueError) as invalid:
            return TemplatePreview(used=paths, error=str(invalid), values=written)
        if sight.target is None or not rendered:
            return TemplatePreview(used=paths, rendered=rendered, values=written)
        came = None if sight.document is None else sight.document.created_at
        read = read_written(
            sight.target,
            text,
            self._templates.writing,
            received=None if came is None else local_day(came, self._zone),
        )
        return TemplatePreview(
            used=paths,
            rendered=rendered,
            values=written,
            read=read,
            unreadable=read is None,
        )

    async def _look(
        self,
        uow: UnitOfWork,
        actor: Actor,
        template: str,
        purpose: TemplatePurpose,
        document: DocumentId | None,
        document_type: DocumentTypeId | None,
        field: FieldId | None,
        data_type: FieldType | None,
        date: DateTrigger | None,
        codes: Iterable[Code],
    ) -> _Sight:
        """What the template sees (`_Sight`), as `preview` says."""
        user = await load_actor(uow, actor)
        found, editor = None, False
        if document is not None:
            found, space = await readable_document(uow, user, document)
            editor = can_edit_document(user, found, space)
        kind = document_type or (None if found is None else found.document_type_id)
        if kind is not None:
            await uow.document_types.get(kind)
        fields = await uow.fields.list_all()
        applying = [item for item in fields if kind is None or item.applies_to(kind)]
        names = await Names.load(uow)
        types = type_keys({id: item.name for id, item in names.types.items()}).values()
        values: dict[str, TemplateValue] | None = None
        written: dict[str, str] | None = None
        if found is not None:
            values = await self._values(names, purpose, found, kind, applying, codes, editor)
            if date is not None and (editor or date.base is not DateBase.RESUBMISSION):
                values |= self._trigger(date, found, fields)
            written = self._written(writing_templates(values), values)
            if purpose is TemplatePurpose.FIELD:
                # Every other document it may read, for the values shown with it.
                others = await other_documents(
                    names,
                    found,
                    [reads(template, self._paths(template)), every_other(types)],
                    {item.id: item for item in fields},
                    zone=self._zone,
                )
                values |= others
                written |= self._written(other_paths(others), values)
        return _Sight(
            document=found,
            values=values,
            written=written,
            fields={item.key for item in applying},
            types=set(types),
            target=await self._target(uow, purpose, field, data_type),
        )

    async def _values(
        self,
        names: Names,
        purpose: TemplatePurpose,
        document: Document,
        kind: DocumentTypeId | None,
        fields: Iterable[FieldDefinition],
        codes: Iterable[Code],
        editor: bool,
    ) -> dict[str, TemplateValue]:
        """The document's own values. Who only reads it (without `editor`) sees no resubmission,
        nor does a template field."""
        if purpose is TemplatePurpose.WEBHOOK:
            return await webhook_values(
                names, document, self._links, codes, zone=self._zone, editor=editor
            )
        editor = editor and purpose is not TemplatePurpose.FIELD
        return await document_values(
            names, document, kind, fields, codes, zone=self._zone, editor=editor
        )

    async def _target(
        self,
        uow: UnitOfWork,
        purpose: TemplatePurpose,
        field: FieldId | None,
        data_type: FieldType | None,
    ) -> FieldDefinition | None:
        """The field that takes what the template renders; None for a text (a webhook's body)."""
        if purpose is TemplatePurpose.WEBHOOK:
            return None
        if field is not None:
            return await uow.fields.get(field)
        if purpose is TemplatePurpose.RULE or data_type is None:
            return None
        return FieldDefinition.create(name="preview", data_type=data_type, now=self._clock.now())

    def _render(
        self, purpose: TemplatePurpose, template: str, values: Mapping[str, TemplateValue]
    ) -> tuple[str, str]:
        """The text the template gives, and as it is shown: a webhook's body as it is (it must
        make JSON), else with its whitespace collapsed."""
        if purpose is TemplatePurpose.WEBHOOK:
            event = event_values(EventId(new_id()), TEST_EVENT, self._clock.now())
            text = self._templates.render(template, {**values, **event})
            rendered_body(text)
            return text, text
        text = self._templates.render(template, values)
        return text, " ".join(text.split())

    def _trigger(
        self, date: DateTrigger, document: Document, fields: Iterable[FieldDefinition]
    ) -> dict[str, TemplateValue]:
        """What the templates of a rule with `date` see of `document` as `trigger`: its base
        date and the day it reaches; nothing where it has no such date."""
        day = date.day_of(document, self._zone)
        if day is None:
            return {}
        definitions = {field.id: field for field in fields}
        return {TRIGGER: date.trigger_values(*day, definitions, self._language)}

    def _paths(self, template: str) -> frozenset[str]:
        """The values `template` uses; none if it is no template (the check says so later)."""
        try:
            return self._templates.check(template)
        except ValidationError:
            return frozenset()

    def _written(
        self, templates: Mapping[str, str], values: Mapping[str, TemplateValue]
    ) -> dict[str, str]:
        """Each of `templates` (by path) rendered with `values`, those that write something."""
        written: dict[str, str] = {}
        for path, template in templates.items():
            try:
                written[path] = self._templates.render(template, values)
            except MissingValueError, ValidationError:
                continue
        return written


def _unknown(
    purpose: TemplatePurpose, used: frozenset[str], sight: _Sight, date: DateTrigger | None
) -> list[str]:
    """The values among `used` a template of `purpose` never has."""
    match purpose:
        case TemplatePurpose.FIELD:
            return unknown_reads(used, sight.fields, sight.types)
        case TemplatePurpose.WEBHOOK:
            return unknown_values(used, sight.fields, WEBHOOK_NAMES)
        case TemplatePurpose.RULE:
            # It may write what a step before it asks for, and the day a date reached; the former
            # the preview never knows, so such a value is missing here, the latter only with the
            # trigger (`date`): without it `trigger` is unknown, as when saving, and with it a
            # part that is none of the trigger's.
            trigger = trigger_paths(used)
            unknown = unknown_values(used - trigger, sight.fields, (*NAMES, STEPS))
            return unknown + unknown_trigger(trigger, date)
