"""JSON-compatible values for log entries and job payloads, and reading them back: what a value
holds of the expected type, None (or nothing) for anything else. The `require_` readers are for
input that must fit: a ValidationError that names the place otherwise.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-domain.md`.
"""

import json
import math
import re
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, TypeGuard
from uuid import UUID

from lekto.core.domain.errors import ValidationError

type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None
type JsonObject = dict[str, JsonValue]


class Written(str):
    """A JSON number `loads` kept as its text (`inexact_as_text`): text to who reads a number as
    written, a number to who asks whether a value is a text (`is_text`). `plain` makes it a
    text like any other."""

    __slots__ = ()


def loads(text: str | bytes, *, inexact_as_text: bool = False) -> Any:
    """`json.loads` for what someone else wrote: a document nested deeper than the parser goes
    is a ValueError like any that is no JSON, not a RecursionError; so is a number that is not
    finite (`NaN`, `Infinity`, `1e999`). `inexact_as_text`: a number a float does not hold
    exactly stays its text, as written (`12345678901234567.25`, a `Written`); any other is
    read as without it (`84.20` a float, `12345678901234567` an int)."""
    number = _finite_or_written if inexact_as_text else _finite
    try:
        return json.loads(text, parse_constant=_not_finite, parse_float=number)
    except RecursionError:
        raise ValueError("the JSON is nested too deeply") from None


def compact_json(value: object) -> str:
    """`value` as JSON without spaces, every character as it is; ValueError for a number that is
    not finite."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


MAX_OBJECTS = 100
"""Beginnings of JSON objects `objects_in` tries at most."""


@dataclass(frozen=True)
class Found:
    """A JSON object in a text, from `start` to `end` (characters); `value` None where a "{"
    begins none (one cut off), `end` then right after it."""

    start: int
    end: int
    value: dict[str, Any] | None


def objects_in(text: str) -> list[Found]:
    """The JSON objects `text` holds one after the other, with words before, between or after
    them: what a model writes that corrects itself (`{…} Wait — corrected answer: {…}`). A "{"
    that begins none (one cut off) is found without a value, followed by the objects within it.
    ValueError as `loads` for one nested too deeply, and for more than `MAX_OBJECTS` beginnings;
    numbers as `loads` reads them."""
    decoder = json.JSONDecoder(parse_constant=_not_finite, parse_float=_finite)
    found: list[Found] = []
    at = text.find("{")
    while at >= 0:
        if len(found) == MAX_OBJECTS:
            raise ValueError(f"more than {MAX_OBJECTS} JSON objects")
        try:
            value, end = decoder.raw_decode(text, at)
        except RecursionError:
            raise ValueError("the JSON is nested too deeply") from None
        except ValueError:
            found.append(Found(at, at + 1, None))
            at = text.find("{", at + 1)
            continue
        found.append(Found(at, end, value))  # an object: it begins with "{"
        at = text.find("{", end)
    return found


def _not_finite(name: str) -> float:
    raise ValueError(f"{name} is no JSON number")


def _finite(written: str) -> float:
    number = float(written)
    if not math.isfinite(number):
        raise ValueError(f"{written} is too large a number")
    return number


def _finite_or_written(written: str) -> float | Written:
    number = _finite(written)
    try:
        exact = Decimal(written) == Decimal(repr(number))
    except InvalidOperation:  # an exponent beyond what a decimal takes
        return Written(written)
    return number if exact else Written(written)


def is_text(value: object) -> TypeGuard[str]:
    """Whether `value` is a text; a number kept as its text (`Written`) is a number."""
    return isinstance(value, str) and not isinstance(value, Written)


def plain(value: JsonValue) -> JsonValue:
    """A copy of `value` with every number kept as its text (`Written`) as a text like any
    other; as deep as `loads` reads."""
    copies: list[list[JsonValue] | JsonObject] = []
    top = _plain(value, copies)
    while copies:
        within = copies.pop()
        if isinstance(within, list):
            within[:] = [_plain(item, copies) for item in within]
        else:
            within.update({key: _plain(item, copies) for key, item in within.items()})
    return top


def _plain(value: JsonValue, copies: list[list[JsonValue] | JsonObject]) -> JsonValue:
    """`value` for `plain`: a list or an object as a copy, noted in `copies` for its items."""
    if isinstance(value, Written):
        return str(value)
    if isinstance(value, list):
        items = list(value)
        copies.append(items)
        return items
    if isinstance(value, dict):
        entries = dict(value)
        copies.append(entries)
        return entries
    return value


def same_json(first: JsonValue, second: JsonValue) -> bool:
    """Whether two JSON values are the same: an object's keys in any order, but `true` is not
    `1` and `1` not `1.0`."""
    return _canonical(first) == _canonical(second)


def _canonical(value: JsonValue) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def as_text(value: JsonValue) -> str | None:
    """A text; a number kept as its text (`Written`) is none."""
    return value if is_text(value) else None


def as_int(value: JsonValue) -> int | None:
    """A whole number; a truth value is none."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def as_number(value: JsonValue) -> float | None:
    """A whole or decimal number as a float; a truth value is none."""
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


_PLAIN_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def as_decimal(value: object) -> Decimal | None:
    """A number as a decimal: a JSON number, or a text that writes one plainly (`84.20`). One
    read as a float is exact up to 15 digits; a truth value is none."""
    if isinstance(value, str):
        return Decimal(value) if _PLAIN_NUMBER.fullmatch(value) else None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = Decimal(repr(value))
    return number if number.is_finite() else None


def as_bool(value: JsonValue) -> bool | None:
    return value if isinstance(value, bool) else None


def as_list(value: JsonValue) -> list[JsonValue]:
    """A list; empty for anything else."""
    return value if isinstance(value, list) else []


def as_texts(value: JsonValue) -> tuple[str, ...]:
    """The texts of a list; empty for anything else."""
    return tuple(item for item in as_list(value) if is_text(item))


def as_object(value: JsonValue) -> JsonObject | None:
    return value if isinstance(value, dict) else None


def as_date(value: JsonValue) -> date | None:
    """A date as ISO 8601 text (YYYY-MM-DD)."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def as_uuid(value: JsonValue) -> UUID | None:
    """An id as text."""
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


@contextmanager
def at_place(place: str) -> Iterator[None]:
    """Prefix the message of a ValidationError with `place`."""
    try:
        yield
    except ValidationError as error:
        raise ValidationError(f"{place}: {error}") from None


def require_object(value: JsonValue, where: str) -> JsonObject:
    found = as_object(value)
    if found is None:
        raise ValidationError(f"{where}: expected an object")
    return found


def require_date(value: JsonValue, where: str) -> date:
    found = as_date(value)
    if found is None:
        raise ValidationError(f"{where}: {value!r} is no date (YYYY-MM-DD)")
    return found


def require_uuid(value: JsonValue, where: str) -> UUID:
    found = as_uuid(value)
    if found is None:
        raise ValidationError(f"{where}: {value!r} is no id")
    return found


def optional_uuid(value: JsonValue, where: str) -> UUID | None:
    return None if value is None else require_uuid(value, where)


def require_text(value: JsonValue, where: str) -> str:
    found = as_text(value)
    if found is None:
        raise ValidationError(f"{where}: expected text")
    return found


def require_bool(value: JsonValue, where: str) -> bool:
    found = as_bool(value)
    if found is None:
        raise ValidationError(f"{where}: expected true or false")
    return found


def require_int(value: JsonValue, where: str) -> int:
    found = as_int(value)
    if found is None:
        raise ValidationError(f"{where}: expected a whole number")
    return found


def require_list(value: JsonValue, where: str) -> list[JsonValue]:
    if not isinstance(value, list):
        raise ValidationError(f"{where}: expected a list")
    return value


def require_texts(value: JsonValue, where: str) -> tuple[str, ...]:
    found = as_texts(value)
    if not isinstance(value, list) or len(found) != len(value):
        raise ValidationError(f"{where}: expected a list of texts")
    return found


def require_member[E: StrEnum](kind: type[E], value: JsonValue, where: str) -> E:
    """The member of `kind` that `value` names."""
    try:
        return kind(str(value))
    except ValueError:
        allowed = ", ".join(item.value for item in kind)
        raise ValidationError(f"{where}: one of {allowed}, not {value!r}") from None


def require_known(value: Mapping[str, JsonValue], keys: Collection[str], where: str) -> None:
    """No key of an object is another than `keys`."""
    unknown = sorted(set(value) - set(keys))
    if unknown:
        raise ValidationError(f"{where}: unknown key '{unknown[0]}'")
