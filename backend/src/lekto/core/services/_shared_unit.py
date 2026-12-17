"""One unit of work for several use cases: each service called with `shared(outer)` as its unit
of work works in `outer`, its commit waiting for the caller's. An import of presets creates
things with the services as a person would (rights, checks, jobs), all or nothing.
"""

from types import TracebackType
from typing import Any, Self, cast

from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory


class _Shared:
    """`outer` for a service: entering and leaving do nothing, nor does `commit` (the caller
    commits `outer`), a lock held already is held; the rest is `outer`'s."""

    def __init__(self, outer: UnitOfWork, locks: set[str]) -> None:
        self._outer = outer
        self._locks = locks

    def __getattr__(self, name: str) -> Any:
        return getattr(self._outer, name)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    async def lock(self, name: str) -> None:
        if name not in self._locks:
            self._locks.add(name)
            await self._outer.lock(name)

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


def shared(outer: UnitOfWork, *, locked: tuple[str, ...] = ()) -> UnitOfWorkFactory:
    """A factory of units of work that are `outer` (see the module). `locked`: the names
    `outer` holds a lock on already."""
    locks = set(locked)
    return lambda: cast(UnitOfWork, _Shared(outer, locks))
