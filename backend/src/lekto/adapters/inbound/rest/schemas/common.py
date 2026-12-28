"""Pieces more than one area of the API uses. Why it is built so:
`.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Annotated, ClassVar, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, field_validator
from pydantic_core import PydanticCustomError

from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.validation import MAX_NAME

Name = Annotated[str, Field(min_length=1, max_length=MAX_NAME, examples=["ACME Energy"])]

Secret = Annotated[str, WithJsonSchema({"type": "string", "format": "password"})]
"""A secret Lekto gives out (a token, a signing secret): text in the answer, marked as a password
in the OpenAPI document, as the passwords of requests are."""


class NameIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"name": "ACME Energy"}]},
    )

    name: Name


SENT_AS_FILE = object()
"""The value of a text field of a form that came as a file (`FormFields`)."""


class FormFields(BaseModel):
    """The text fields of a multipart form: no field it does not know (`extra="forbid"`), as a
    JSON body (`RequestBody`). The form's field names, their OpenAPI schema (`form_schema`) and
    size limits (`LIMITS`) are taken from here (`rest.upload`)."""

    model_config = ConfigDict(extra="forbid")

    LIMITS: ClassVar[Mapping[str, int]] = {}
    """Bytes a field may have; the others up to 1 KiB (`read_uploads`)."""

    @field_validator("*", mode="before")
    @classmethod
    def _no_file(cls, value: object) -> object:
        if value is SENT_AS_FILE:
            raise PydanticCustomError("string_type", "Input should be a text field, not a file")
        return value

    @classmethod
    def form_schema(cls) -> dict[str, JsonObject]:
        """The OpenAPI schema of each field (`form_body`): text, as a form sends it."""
        schemas: dict[str, JsonObject] = {}
        for name, field in cls.model_fields.items():
            extra = field.json_schema_extra
            assert extra is None or isinstance(extra, dict)
            schemas[name] = {"type": "string", **(extra or {}), "description": field.description}
        return schemas


class NoFields(FormFields):
    """The form of a file alone, without text fields."""


class NamedOut(ResponseBody):
    """Something by its id and its name."""

    id: UUID
    name: str


class IdentifierKeyOut(ResponseBody):
    """An identifier by its kind and its value."""

    kind: IdentifierKind
    value: str = Field(description="Normalised, as Lekto compares it.")

    @classmethod
    def of(cls, key: tuple[IdentifierKind, str] | None) -> Self | None:
        return None if key is None else cls(kind=key[0], value=key[1])


def following_offset(offset: int, count: int, total: int) -> int | None:
    """The `offset` of the page after one of `count` items from `offset` among `total`; None on
    the last page."""
    end = offset + count
    return end if count and end < total else None


def ms(value: timedelta) -> float:
    """A duration in milliseconds, to a tenth."""
    return round(value.total_seconds() * 1000, 1)


def each_once[T](items: list[T], key: Callable[[T], object], what: str) -> list[T]:
    """`items` unchanged, if no two share their `key`; else the error a validator raises
    ("each field once")."""
    if len({key(item) for item in items}) != len(items):
        raise ValueError(f"each {what} once")
    return items
