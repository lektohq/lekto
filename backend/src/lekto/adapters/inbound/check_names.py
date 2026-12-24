"""The checks of a document for people to read, as MCP and the evaluation give them: a custom
field by its name, and names for the ids in a value."""

from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from lekto.core.domain.classification import CheckField, field_id_of
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import SpaceId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.sorting import sort_key


class NameBook(Protocol):
    """The names of the master data, by id."""

    @property
    def contacts(self) -> Mapping[Any, str]: ...

    @property
    def document_types(self) -> Mapping[Any, str]: ...

    @property
    def topics(self) -> Mapping[Any, str]: ...

    @property
    def tags(self) -> Mapping[Any, str]: ...

    @property
    def fields(self) -> Mapping[Any, FieldDefinition]: ...

    def space(self, id: SpaceId) -> str: ...


def check_label(field: str, names: NameBook) -> str:
    """What a check is about: a custom field by its name, any other as it is (`contact`)."""
    id = field_id_of(field)
    if id is None:
        return field
    definition = names.fields.get(id)
    return str(id) if definition is None else definition.name


def named_value(field: str, value: JsonValue, names: NameBook) -> JsonValue:
    """The value of a check on `field` with names for ids, one that is gone as it is: a value or
    suggestion, or what a rule changed (one tag)."""
    match field, value:
        case CheckField.CONTACT, str():
            return names.contacts.get(UUID(value), value)
        case CheckField.DOCUMENT_TYPE, str():
            return names.document_types.get(UUID(value), value)
        case CheckField.TOPIC, str():
            return names.topics.get(UUID(value), value)
        case CheckField.SPACE, str():
            return names.space(SpaceId(UUID(value)))
        case CheckField.TAGS, str():
            return names.tags.get(UUID(value), value)
        case CheckField.TAGS, list():
            tags = [names.tags.get(UUID(str(item)), str(item)) for item in value]
            tags.sort(key=sort_key)
            return list[JsonValue](tags)
    return value
