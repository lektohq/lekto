"""What templates and webhook bodies see of a document: its values with the names resolved, as
the document is now."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Self
from zoneinfo import ZoneInfo

from lekto.core.domain.codes import Code
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import MissingValueError, ValidationError
from lekto.core.domain.fields import FieldDefinition, field_to_json
from lekto.core.domain.ids import ContactId, DocumentTypeId, EventId, RuleId, SpaceId, TagId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.links import DOCUMENT, Links
from lekto.core.domain.master_data import Contact, DocumentType
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import edits_in_reach
from lekto.core.domain.spaces import Space, space_label
from lekto.core.domain.templates import (
    DOCUMENT_ID,
    EVENT,
    EVENT_VALUES,
    LANE,
    LINK,
    RULE,
    RULE_VALUES,
    TemplateValue,
    template_values,
)
from lekto.core.domain.webhooks import Webhook, rendered_body, webhook_timestamp
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import user_labels


@dataclass
class Names:
    """The master data a document names, each read once: for one run over documents within one
    unit of work (`load`)."""

    uow: UnitOfWork
    types: Mapping[DocumentTypeId, DocumentType]
    spaces: Mapping[SpaceId, Space]
    people: Mapping[UserId, str]
    tags: Mapping[TagId, str]
    _contacts: dict[ContactId, Contact | None] = field(default_factory=dict)

    @classmethod
    async def load(cls, uow: UnitOfWork) -> Self:
        return cls(
            uow,
            types={item.id: item for item in await uow.document_types.list_all()},
            spaces={item.id: item for item in await uow.spaces.list_all()},
            people=await user_labels(uow),
            tags={item.id: item.name for item in await uow.tags.list_all()},
        )

    async def contact(self, id: ContactId | None) -> Contact | None:
        if id is None:
            return None
        if id not in self._contacts:
            self._contacts[id] = await self.uow.contacts.find(id)
        return self._contacts[id]

    def type(self, id: DocumentTypeId | None) -> DocumentType | None:
        return None if id is None else self.types.get(id)

    def person(self, id: UserId | None) -> str | None:
        return None if id is None else self.people.get(id)

    def tag(self, id: TagId | None) -> str | None:
        return None if id is None else self.tags.get(id)

    def tags_of(self, ids: Iterable[TagId]) -> list[str]:
        return [self.tags[id] for id in ids if id in self.tags]

    def space(self, id: SpaceId) -> str | None:
        """The space as a person reads it (`spaces.space_label`)."""
        space = self.spaces.get(id)
        return None if space is None else space_label(space, self.people)


async def document_values(
    names: Names,
    document: Document,
    document_type: DocumentTypeId | None,
    fields: Iterable[FieldDefinition],
    codes: Iterable[Code] = (),
    *,
    zone: ZoneInfo,
    editor: bool,
    facts: bool = True,
) -> dict[str, TemplateValue]:
    """The values a template sees of `document` as it is (`templates.template_values`), its
    facts too (`codes`: those on its pages, for `facts.girocode`), but not without `facts`;
    without `editor` as who only reads it sees them, without its resubmission."""
    contact = await names.contact(document.contact_id)
    kind = names.type(document_type)
    kept = await names.uow.document_facts.of_document(document.id) if facts else ()
    return template_values(
        document,
        zone=zone,
        editor=editor,
        contact=None if contact is None else contact.name,
        document_type=None if kind is None else kind.name,
        space=names.space(document.space_id),
        uploaded_by=names.person(document.uploaded_by),
        tags=names.tags_of(document.tag_ids),
        document_date=document.document_date,
        fields=[(item, document.fields.get(item.id)) for item in fields],
        contact_groups=names.tags_of(contact.group_ids if contact else ()),
        document_type_groups=names.tags_of(kind.group_ids if kind else ()),
        topic=names.tag(document.topic_id),
        kept_facts=kept,
        codes=codes,
    )


def document_link(links: Links | None, document: Document) -> str | None:
    """Where a person opens the document in the web UI; None without `LEKTO_PUBLIC_URL`."""
    return None if links is None else links.ui_absolute(DOCUMENT.format(id=document.id))


def event_values(
    event_id: EventId, type: str, occurred_at: datetime, details: JsonObject | None = None
) -> dict[str, TemplateValue]:
    """`event` as a webhook's template sees it, with what it says beyond its document
    (`details`: `event.date` and `event.day` of `document.date_reached`)."""
    event: dict[str, TemplateValue] = dict(
        zip(EVENT_VALUES, (str(event_id), type, webhook_timestamp(occurred_at)), strict=True)
    )
    for key, value in (details or {}).items():
        if isinstance(value, str):
            event[key] = value
    return {EVENT: event}


def rule_named(id: RuleId, name: str) -> JsonObject:
    """The rule that sends or asks, as a webhook's body names it."""
    return dict(zip(RULE_VALUES, (str(id), name), strict=True))


async def webhook_values(
    names: Names,
    document: Document,
    links: Links | None,
    codes: Iterable[Code] = (),
    *,
    zone: ZoneInfo,
    editor: bool,
) -> dict[str, TemplateValue]:
    """The values a webhook's template sees of `document`: those of a rule's template (the fields
    of its type, `codes` for `facts.girocode`), its id, lane and link. Without `editor` (its
    owner only reads the document) no resubmission, which only editors see."""
    fields = [
        item
        for item in await names.uow.fields.list_all()
        if item.applies_to(document.document_type_id)
    ]
    values = await document_values(
        names, document, document.document_type_id, fields, codes, zone=zone, editor=editor
    )
    values[DOCUMENT_ID] = str(document.id)
    if document.lane is not None:
        values[LANE] = document.lane.value
    if (link := document_link(links, document)) is not None:
        values[LINK] = link
    return values


async def owner_values(
    names: Names,
    webhook: Webhook,
    document: Document,
    links: Links | None,
    codes: Iterable[Code] = (),
    *,
    zone: ZoneInfo,
) -> dict[str, TemplateValue]:
    """The values the template of `webhook` sees of `document` as its owner sees it
    (`webhook_values`)."""
    owner = await names.uow.users.find(webhook.owner_id)
    space = await names.uow.spaces.get(document.space_id)
    editor = owner is not None and edits_in_reach(owner, document, space)
    return await webhook_values(names, document, links, codes, zone=zone, editor=editor)


def webhook_body(
    templates: TemplateRenderer,
    webhook: Webhook,
    values: dict[str, TemplateValue],
    rule: JsonObject | None,
) -> bytes | str:
    """The body the template of `webhook` makes of `values` and of `rule`, the rule that sends or
    asks (`rule_named`); why not, if it cannot be made."""
    assert webhook.body_template is not None
    if rule is not None:
        values = {**values, RULE: {key: str(value) for key, value in rule.items()}}
    try:
        return rendered_body(templates.render(webhook.body_template, values))
    except MissingValueError as missing:
        return f"the template writes a missing value: {missing.path}"
    except (ValidationError, ValueError) as invalid:
        return str(invalid)


async def document_json(
    names: Names, document: Document, links: Links | None, *, zone: ZoneInfo
) -> JsonObject:
    """The document as a webhook's `full` body shows it: ids with names, the fields of its type
    with a value (by key, in their JSON form), its lane and link; `added` is the day in `zone`
    (`TZ`)."""
    contact = await names.contact(document.contact_id)
    kind = names.type(document.document_type_id)
    definitions = {item.id: item for item in await names.uow.fields.list_all()}

    def named(id: object, name: str | None) -> JsonValue:
        return None if id is None or name is None else {"id": str(id), "name": name}

    fields: JsonObject = {
        definitions[id].key: field_to_json(value)
        for id, value in document.fields.items()
        if id in definitions and value is not None
    }
    return {
        "id": str(document.id),
        "title": document.title,
        "original_filename": document.original_filename,
        "contact": named(document.contact_id, None if contact is None else contact.name),
        "document_type": named(document.document_type_id, None if kind is None else kind.name),
        "topic": named(document.topic_id, names.tag(document.topic_id)),
        "tags": [
            {"id": str(id), "name": names.tags[id]}
            for id in sorted(document.tag_ids, key=str)
            if id in names.tags
        ],
        "document_date": None
        if document.document_date is None
        else document.document_date.isoformat(),
        "added": local_day(document.created_at, zone).isoformat(),
        "space": named(document.space_id, names.space(document.space_id)),
        "lane": None if document.lane is None else document.lane.value,
        "channel": document.channel.value,
        "pages": document.page_count,
        "fields": fields,
        "link": document_link(links, document),
    }
