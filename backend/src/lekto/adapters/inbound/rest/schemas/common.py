"""Pieces more than one area of the API uses. Why it is built so:
`.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from collections.abc import Callable
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema

from lekto.adapters.inbound.schemas import RequestBody
from lekto.core.domain.identifiers import IdentifierKind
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


class NamedOut(BaseModel):
    """Something by its id and its name."""

    id: UUID
    name: str


class IdentifierKeyOut(BaseModel):
    """An identifier by its kind and its value."""

    kind: IdentifierKind
    value: str = Field(description="Normalised, as Lekto compares it.")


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
