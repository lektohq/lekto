"""Limits more than one inbound adapter (REST, MCP) names, and how their texts spell numbers
and sets.

The descriptions of the API take the numbers from the constants
(`.knowledge/architecture/lekto-reasons-inbound.md`).
"""

from collections.abc import Iterable
from collections.abc import Set as AbstractSet

MAX_SELECTED = 100
"""Documents the list names by id at most (`ids`): the API refuses more, the MCP server links no
more, the web UI selects no more."""

_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def in_words(number: int) -> str:
    """`number` as an English word up to ten, as digits beyond."""
    return _WORDS[number] if 0 <= number < len(_WORDS) else str(number)


def listed(values: Iterable[str]) -> str:
    """`values` (an enum or texts) in backticks, separated by commas: in their order, sorted
    where they are a set and have none."""
    ordered = sorted(values) if isinstance(values, AbstractSet) else values
    return ", ".join(f"`{value}`" for value in ordered)
