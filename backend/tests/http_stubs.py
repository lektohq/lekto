"""Counterparts of the HTTP clients that answer always alike, as transports of httpx2: what a
test of a client puts in the place of the network."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from typing import Any

import httpx2


def answering(
    status: int = 200, seen: list[httpx2.Request] | None = None, **answer: Any
) -> httpx2.MockTransport:
    """Answers every request with `status` and `answer` (`json=`, `text=`, `content=` or
    `headers=` of `httpx2.Response`); keeps the requests in `seen`."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return httpx2.Response(status, **answer)

    return httpx2.MockTransport(handle)


def answering_in_turn(responses: Sequence[httpx2.Response]) -> httpx2.MockTransport:
    """Answers with one response after the other; a request too many fails."""
    left: Iterator[httpx2.Response] = iter(responses)
    return httpx2.MockTransport(lambda _: next(left))


def _raising(failure: Callable[[httpx2.Request], httpx2.HTTPError]) -> httpx2.MockTransport:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise failure(request)

    return httpx2.MockTransport(handle)


def unreachable() -> httpx2.MockTransport:
    """No connection comes about."""
    return _raising(lambda request: httpx2.ConnectError("refused", request=request))


def silent() -> httpx2.MockTransport:
    """The connection stands, and no answer comes in time."""
    return _raising(lambda request: httpx2.ReadTimeout("slow", request=request))


def trickling(pause: float = 0.02) -> httpx2.MockTransport:
    """An answer without an end, a byte every `pause` seconds: no single wait is long."""

    async def body() -> AsyncIterator[bytes]:
        while True:
            yield b" "
            await asyncio.sleep(pause)

    return httpx2.MockTransport(lambda _: httpx2.Response(200, content=body()))
