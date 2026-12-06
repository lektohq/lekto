"""Regular expressions of rules, with a time limit.

Patterns come from users and run against whole document texts. A search stops after the
configured time limit; a pattern too large to compile is refused. First adapter: the `regex`
package.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`.
"""

from typing import Protocol


class PatternMatcher(Protocol):
    def validate(self, pattern: str) -> None:
        """ValidationError if `pattern` is no pattern this matcher can run: one it cannot read,
        or one too large to compile (`pattern_too_large`)."""
        ...

    async def search(self, pattern: str, text: str, *, case_sensitive: bool) -> bool:
        """Whether `pattern` occurs anywhere in `text`. PatternTimeoutError if the search takes
        longer than the configured limit; ValidationError if `validate` refuses the pattern."""
        ...

    async def find(
        self, pattern: str, text: str, *, case_sensitive: bool, limit: int
    ) -> tuple[tuple[int, int], ...]:
        """Where `pattern` occurs in `text`: the first `limit` matches as start and end
        (exclusive), in order, none empty. The same time limit and errors as `search`, for the
        whole search."""
        ...
