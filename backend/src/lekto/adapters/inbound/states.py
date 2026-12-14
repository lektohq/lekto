"""Whether a filter of documents takes the hidden ones, as REST and MCP take it: not (the
default, as everywhere a person browses or counts), only those, or both."""

from __future__ import annotations

from enum import StrEnum


class HiddenFilter(StrEnum):
    """The hidden documents in a filter: left out (`false`), only they (`true`), or both
    (`any`)."""

    FALSE = "false"
    TRUE = "true"
    ANY = "any"

    @property
    def hidden(self) -> bool | None:
        """As `DocumentFilter.hidden` takes it."""
        return {HiddenFilter.FALSE: False, HiddenFilter.TRUE: True}.get(self)

    @classmethod
    def of(cls, hidden: bool | None) -> HiddenFilter:
        """The value for `DocumentFilter.hidden`."""
        if hidden is None:
            return cls.ANY
        return cls.TRUE if hidden else cls.FALSE
