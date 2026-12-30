"""The private copy of the in-memory adapters: equal to a deep copy, and sharing with the
original only what cannot change.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

import copy
import dataclasses
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from lekto.adapters.outbound.memory.private_copy import private
from lekto.core.domain.ids import JobId, new_id
from lekto.core.domain.jobs import Job, JobStatus
from tests import builders
from tests.contracts.rules import global_rule

CHANGING = (list, dict, set)


def _held(value: Any) -> Iterator[Any]:
    """`value` and all it holds, down to plain values."""
    yield value
    if isinstance(value, dict):
        parts: list[Any] = [*value, *value.values()]
    elif isinstance(value, list | tuple | set | frozenset):
        parts = list(value)
    elif dataclasses.is_dataclass(value):
        parts = list(vars(value).values())
    else:
        parts = []
    for part in parts:
        yield from _held(part)


def _can_change(value: Any) -> bool:
    if isinstance(value, CHANGING):
        return True
    params: Any = getattr(value, "__dataclass_params__", None)
    return params is not None and not params.frozen


def _rows() -> list[Any]:
    """Rows as the adapters hold them: a document the pipeline went through, its owner, a
    rule and a job with a payload."""
    owner = builders.user()
    space = builders.space(owner)
    job = Job(
        id=JobId(new_id()),
        kind="pipeline",
        payload={"document": "d", "nodes": ["ocr", {"again": True}]},
        dedup_key=None,
        status=JobStatus.QUEUED,
        attempts=0,
        run_at=builders.NOW,
    )
    return [builders.processed(owner, space), owner, space, global_rule(owner), job]


def test_the_copy_equals_a_deep_copy_and_shares_nothing_that_can_change() -> None:
    for row in _rows():
        made = private(row)
        assert made == copy.deepcopy(row)
        assert vars(made).keys() == vars(row).keys()
        mine = {id(part) for part in _held(made) if _can_change(part)}
        theirs = {id(part) for part in _held(row) if _can_change(part)}
        assert mine and theirs
        assert not mine & theirs, type(row).__name__


def test_what_cannot_change_is_the_original_s() -> None:
    @dataclass(frozen=True)
    class Fixed:
        name: str
        parts: tuple[int, ...] = (1, 2)
        kinds: frozenset[str] = frozenset({"a"})

    class Colour(Enum):
        RED = "red"

    fixed = Fixed("a")
    row = {"fixed": fixed, "colour": Colour.RED, "path": Path("/data"), "pair": (fixed, 1)}
    made = private(row)
    assert made == row and made is not row
    for name in row:
        assert made[name] is row[name], name


def test_a_frozen_dataclass_that_holds_what_can_change_is_copied() -> None:
    @dataclass(frozen=True)
    class Holder:
        items: list[int]
        nested: tuple[list[int], ...] = ()
        some: frozenset[tuple[int, ...]] = frozenset()

    holder = Holder([1], ([2],), frozenset({(3,)}))
    made = private(holder)
    assert made == holder and made is not holder
    assert made.items is not holder.items
    assert made.nested is not holder.nested and made.nested[0] is not holder.nested[0]
    assert made.some is holder.some  # nothing in it can change


def test_what_a_dataclass_holds_beside_its_fields_comes_along() -> None:
    @dataclass
    class Row:
        name: str
        seen: list[str] = field(default_factory=list, init=False)

    row = Row("a")
    row.seen.append("x")
    vars(row)["cached"] = ["y"]
    made = private(row)
    assert (made.name, made.seen, vars(made)["cached"]) == ("a", ["x"], ["y"])
    assert made.seen is not row.seen and vars(made)["cached"] is not vars(row)["cached"]


def test_any_other_class_is_copied_as_copy_deepcopy_does() -> None:
    class Own:
        def __init__(self) -> None:
            self.items = [1]

        def __deepcopy__(self, memo: dict[int, Any]) -> Own:
            made = Own()
            made.items = [*self.items, 0]  # tells that this ran
            return made

    @dataclass(slots=True)
    class Slotted:
        items: list[int]

    @dataclass
    class Pickled:
        items: list[int]

        def __getstate__(self) -> dict[str, Any]:
            return {"items": [*self.items, 0]}

    own, slotted, pickled, raw = Own(), Slotted([1]), Pickled([1]), bytearray(b"a")
    made: list[Any] = private([own, slotted, pickled, raw])
    assert made[0].items == [1, 0]
    assert made[1] == slotted and made[1].items is not slotted.items
    assert made[2].items == [1, 0]
    assert made[3] == raw and made[3] is not raw
