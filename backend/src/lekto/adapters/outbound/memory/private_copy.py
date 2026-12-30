"""A private copy of what the in-memory adapters store and hand out: what can change is copied,
what cannot is shared with the original.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

import copy
import dataclasses
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import Enum
from pathlib import PurePath
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

_UNCHANGING: frozenset[type] = frozenset({
    type(None), bool, int, float, complex, str, bytes,
    UUID, datetime, date, time, timedelta, timezone, Decimal, ZoneInfo,
})  # fmt: skip
"""The classes whose values never change."""

_WAYS: dict[type, Callable[[Any], Any]] = {}
"""How the values of every other class met so far are copied (`_way_of`)."""


def private[T](value: T) -> T:
    """A copy of `value` that shares with it only what cannot change: plain values, enum
    members, paths, and the tuples, frozen sets and frozen dataclasses that hold nothing else.
    Lists, dicts, sets and the other dataclasses are built anew, down to their parts; a value of
    any other class goes through `copy.deepcopy`. `value` is a tree: something it holds twice
    is two things in the copy."""
    copied: T = _private(value)
    return copied


def _private(value: Any) -> Any:
    kind = value.__class__
    if kind in _UNCHANGING:
        return value
    if kind is list:
        return [_private(item) for item in value]
    if kind is dict:
        return {_private(key): _private(item) for key, item in value.items()}
    if kind is tuple or kind is frozenset:
        items = [_private(item) for item in value]
        for item, copied in zip(value, items, strict=True):
            if copied is not item:
                return kind(items)
        return value
    if kind is set:
        return {_private(item) for item in value}
    way = _WAYS.get(kind)
    if way is None:
        way = _WAYS[kind] = _way_of(kind)
    return way(value)


def _way_of(kind: type) -> Callable[[Any], Any]:
    """How the values of the class `kind` are copied."""
    if issubclass(kind, Enum | PurePath):
        return _itself
    if _keeps_its_state_in_its_dict(kind):
        return _of_dataclass(kind)
    return copy.deepcopy


def _itself(value: Any) -> Any:
    return value


def _keeps_its_state_in_its_dict(kind: type) -> bool:
    """Whether `kind` is a dataclass whose instances `copy.deepcopy` would build anew from their
    `__dict__` alone: no slots, and no way of its own to be copied or pickled."""
    return (
        dataclasses.is_dataclass(kind)
        and not any(vars(base).get("__slots__") for base in kind.__mro__)
        and kind.__reduce_ex__ is object.__reduce_ex__
        and kind.__reduce__ is object.__reduce__
        and kind.__getstate__ is object.__getstate__
        and not any(hasattr(kind, name) for name in ("__deepcopy__", "__setstate__"))
    )


def _of_dataclass(kind: type) -> Callable[[Any], Any]:
    """The copy of an instance of the dataclass `kind`: all it holds, fields or not; a frozen
    one that holds nothing that can change is itself."""
    frozen: bool = kind.__dataclass_params__.frozen  # type: ignore[attr-defined]

    def copied(value: Any) -> Any:
        unchanged = frozen
        state = {}
        for name, held in value.__dict__.items():
            state[name] = mine = _private(held)
            if mine is not held:
                unchanged = False
        if unchanged:
            return value
        made: Any = object.__new__(kind)
        made.__dict__.update(state)
        return made

    return copied
