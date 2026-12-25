"""Contacts, document types, tags, topics and fields by name: the tools take names, not IDs, and
give names. A name matches regardless of case; an unknown one is an error that names similar
ones (`.knowledge/architecture/lekto-reasons-inbound.md`)."""

import difflib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel

from lekto.adapters.inbound.context import ApiContext
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
    short_id,
)
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.rights import Actor
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space
from lekto.core.domain.spaces import space_label as space_label
from lekto.core.domain.users import SeenUser
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import DocumentFilter, each_tag

SIMILAR = 3
"""Names an error suggests at most."""
FORMER_ACCOUNT = "a former account"
"""How the tools name a person whose account is gone (deleted before users stayed deleted)."""
OTHER_SPACE = "a space you are no member of"
"""How the tools name a space the caller does not read (a rule may file a document through it)."""
_CONTAINED = 3
"""Characters a name has at least to be suggested for standing in the one asked for or it."""


@dataclass(frozen=True)
class Names:
    """The names of contacts, document types, tags and fields (visible to every user); those of
    spaces only where a tool needs them (`with_spaces`)."""

    contacts: dict[UUID, str]
    document_types: dict[UUID, str]
    tags: dict[UUID, str]
    fields: dict[FieldId, FieldDefinition]
    topics: dict[UUID, str]
    groups: dict[UUID, str] = field(default_factory=dict)  # of contacts and of types
    spaces: dict[UUID, str] = field(default_factory=dict)

    @classmethod
    async def load(cls, context: ApiContext, user: Actor) -> Names:
        master = context.services.master_data
        tags = await master.list_tags(user)

        def of(*scopes: TagScope) -> dict[UUID, str]:
            return {tag.id: tag.name for tag in tags if tag.scope in scopes}

        return cls(
            contacts={c.id: c.name for c in await master.list_contacts(user)},
            document_types={t.id: t.name for t in await master.list_document_types(user)},
            tags=of(TagScope.DOCUMENT),
            fields={a.id: a for a in await master.list_fields(user)},
            topics=of(TagScope.TOPIC),
            groups=of(TagScope.CONTACT, TagScope.DOCUMENT_TYPE),
        )

    async def with_spaces(self, context: ApiContext, user: Actor) -> Names:
        """These names, and how the caller reads the spaces a document may go to: theirs
        (`space_label`), and every other person's personal space by that person's name (a
        hand-over)."""
        people = {
            person.id: person.label for person in await context.services.users.list_users(user)
        }
        spaces: dict[UUID, str] = {
            space: people[holder]
            for holder, space in (await context.services.users.personal_spaces(user)).items()
            if holder in people
        }
        theirs = await context.services.spaces.list_spaces(user)
        labels = await member_labels(context, user, theirs)
        spaces.update({space.id: space_label(space, labels) for space in theirs})
        return replace(self, spaces=spaces)

    def contact(self, id: UUID | None) -> str | None:
        return None if id is None else self.contacts.get(id, str(id))

    def document_type(self, id: UUID | None) -> str | None:
        return None if id is None else self.document_types.get(id, str(id))

    def topic(self, id: UUID | None) -> str | None:
        return None if id is None else self.topics.get(id, str(id))

    def space(self, id: SpaceId) -> str:
        """Needs `with_spaces`."""
        return self.spaces.get(id, OTHER_SPACE)

    def tag_names(self, ids: Iterable[UUID]) -> list[str]:
        return sorted((self.tags.get(i, str(i)) for i in ids), key=sort_key)

    def field_name(self, id: FieldId) -> str:
        definition = self.fields.get(id)
        return str(id) if definition is None else definition.name

    # --- name to id, for input

    def narrowed(
        self,
        filter: DocumentFilter,
        *,
        contact: str | None,
        document_type: str | None,
        tags: Iterable[str] | None,
        topics: Iterable[str] | None,
    ) -> DocumentFilter:
        """`filter` with those given in place of its own: the documents of the contact and the
        type, with all of the tags and one of the topics."""
        given: dict[str, Any] = {}
        if contact is not None:
            given["contacts"] = frozenset({self.find_contact(contact)})
        if document_type is not None:
            given["document_types"] = frozenset({self.find_document_type(document_type)})
        if tags:
            given["tags"] = each_tag(self.find_tag(tag) for tag in tags)
        if topics:
            given["topics"] = frozenset(self.find_topic(topic) for topic in topics)
        return replace(filter, **given)

    def find_contact(self, name: str) -> ContactId:
        return ContactId(find("contact", name, self.contacts))

    def find_document_type(self, name: str) -> DocumentTypeId:
        return DocumentTypeId(find("document type", name, self.document_types))

    def find_tag(self, name: str) -> TagId:
        return TagId(find("tag", name, self.tags))

    def find_topic(self, name: str) -> TagId:
        return TagId(find("topic", name, self.topics))

    def find_field(self, name: str) -> FieldDefinition:
        by_name: dict[UUID, str] = {id: definition.name for id, definition in self.fields.items()}
        return self.fields[FieldId(find("field", name, by_name))]


class NamedDocument(BaseModel):
    """What the tools say of a document wherever they list some, with names for its ids."""

    id: str
    title: str
    contact: str | None
    document_type: str | None
    document_date: date | None

    @classmethod
    def of(cls, document: Document, names: Names, **more: Any) -> Self:
        """`more`: what the listing says beside it."""
        return cls(
            id=short_id(document.id),
            title=document.title,
            contact=names.contact(document.contact_id),
            document_type=names.document_type(document.document_type_id),
            document_date=document.document_date,
            **more,
        )


class FiledDocument(NamedDocument):
    """A document as lists and searches show it: with its lane, topic and tags."""

    lane: Lane | None
    topic: str | None
    tags: list[str]

    @classmethod
    def of(cls, document: Document, names: Names, **more: Any) -> Self:
        return super().of(
            document,
            names,
            lane=document.lane,
            topic=names.topic(document.topic_id),
            tags=names.tag_names(document.tag_ids),
            **more,
        )


def find(kind: str, name: str, names: dict[UUID, str]) -> UUID:
    wanted = name_key(name)
    for id, existing in names.items():
        if name_key(existing) == wanted:
            return id
    raise unknown_name(kind, name, names.values())


def unknown_name(kind: str, name: str, names: Iterable[str]) -> ValidationError:
    """The error for a `kind` of thing no one of `names` is of the name `name`, with similar
    ones."""
    similar = similar_names(name, names)
    hint = f"; similar: {', '.join(similar)}" if similar else ""
    return ValidationError(f"no {kind} named {name!r}{hint}")


def similar_names(name: str, names: Iterable[str]) -> list[str]:
    """Up to `SIMILAR` of `names` like `name`: those it stands in or that stand in it ("Stadtwerk"
    in "Stadtwerke Musterstadt"), then those spelt alike."""
    wanted = name_key(name)
    keyed = {name_key(existing): existing for existing in names}
    containing = sorted(
        (
            existing
            for key, existing in keyed.items()
            if min(len(key), len(wanted)) >= _CONTAINED and (wanted in key or key in wanted)
        ),
        key=sort_key,
    )
    alike = [keyed[key] for key in difflib.get_close_matches(wanted, keyed, n=SIMILAR)]
    return list(dict.fromkeys(containing + alike))[:SIMILAR]


def identifier_kind(name: str, what: str) -> IdentifierKind:
    """The kind of identifier `name` names; an error with similar ones for none, naming it a
    kind of `what` (a fact, an identifier)."""
    try:
        return IdentifierKind(name.strip().lower())
    except ValueError:
        raise unknown_name(f"kind of {what}", name, IdentifierKind) from None


def person_label(person: SeenUser) -> str:
    """How the tools name a user in what happened: a deleted one with "(deleted)"."""
    return person.label if person.deleted_at is None else f"{person.label} (deleted)"


async def people(context: ApiContext, user: Actor) -> dict[UserId, str]:
    """Every user by id as the tools name them in what happened (`person_label`)."""
    return {
        person.id: person_label(person) for person in await context.services.users.list_users(user)
    }


async def member_labels(
    context: ApiContext, user: Actor, spaces: Iterable[Space]
) -> dict[UserId, str]:
    """How the caller reads the members of `spaces`, by their ids."""
    members = await context.services.spaces.members(user, list(spaces))
    return {id: person.label for id, person in members.items()}
