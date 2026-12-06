"""ASGI middleware of the API (`.knowledge/architecture/lekto-reasons-rest.md`).

Paths given to them may name a segment `{id}`: it stands for one segment of any value."""

import re
from collections.abc import Collection, Mapping, Sequence

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from lekto.adapters.inbound.rest.problems import PRIVATE_HEADERS, problem
from lekto.adapters.inbound.schemas import ReasonOut
from lekto.core.domain.media_types import EML, PDF
from lekto.core.domain.reasons import ReasonCode, because


class RequestTooLargeError(HTTPException):
    """The request body exceeds the limit (413), also while FastAPI reads a body."""

    def __init__(self, limit: int) -> None:
        self.reason = because(ReasonCode.BODY_TOO_LARGE, max=limit)
        super().__init__(413, self.reason.text)


def _pattern(path: str) -> re.Pattern[str]:
    return re.compile(
        "/".join(r"[^/]+" if part == "{id}" else re.escape(part) for part in path.split("/"))
    )


class LimitRequestBody:
    """Bounds request bodies: by `Content-Length` before anything is read, and by the bytes
    received otherwise. Routes in `exempt` (method, path) have limits of their own, such as the
    uploads; routes in `limits` a smaller one than `limit`, such as the public sign-in."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        exempt: Collection[tuple[str, str]],
        limits: Mapping[tuple[str, str], int] | None = None,
    ) -> None:
        self._app = app
        self._limit = limit
        self._exempt = [(method, _pattern(path)) for method, path in exempt]
        self._limits = [
            (method, _pattern(path), size) for (method, path), size in (limits or {}).items()
        ]

    def _exempted(self, method: str, path: str) -> bool:
        return any(method == wanted and pattern.fullmatch(path) for wanted, pattern in self._exempt)

    def _limit_of(self, method: str, path: str) -> int:
        for wanted, pattern, size in self._limits:
            if method == wanted and pattern.fullmatch(path):
                return size
        return self._limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._exempted(scope["method"], scope["path"]):
            await self._app(scope, receive, send)
            return
        limit = self._limit_of(scope["method"], scope["path"])
        headers = dict(scope["headers"])
        length = headers.get(b"content-length", b"").decode("latin-1")
        if length.isdigit() and int(length) > limit:
            error = RequestTooLargeError(limit)
            await problem(413, error.detail, reason=ReasonOut.of(error.reason))(
                scope, receive, send
            )
            return
        received = 0

        async def limited() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestTooLargeError(limit)
            return message

        await self._app(scope, limited, send)


class NoStore:
    """Marks every answer below `prefix` `Cache-Control: no-store`,
    `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`, also errors and
    redirects. `public` names the paths below the prefix that are not personal (health, the API
    description): they are only `nosniff`.
    On `cacheable` paths, a successful answer keeps the `Cache-Control` its route gives (a logo
    with its version in the URL); every other answer there is marked as well."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        prefix: str,
        public: Sequence[str] = (),
        cacheable: Sequence[str] = (),
    ) -> None:
        self._app = app
        self._prefix = prefix.rstrip("/")
        self._public = tuple(public)
        self._cacheable = [_pattern(path) for path in cacheable]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not (
            path == self._prefix or path.startswith(self._prefix + "/")
        ):
            await self._app(scope, receive, send)
            return
        if path in self._public:  # not personal, but not to be sniffed either

            async def unsniffed(message: Message) -> None:
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["X-Content-Type-Options"] = "nosniff"
                await send(message)

            await self._app(scope, receive, unsniffed)
            return
        cacheable = scope["method"] in ("GET", "HEAD") and any(
            pattern.fullmatch(path) for pattern in self._cacheable
        )

        async def marked(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                kept = cacheable and message["status"] == 200 and "cache-control" in headers
                for name, value in PRIVATE_HEADERS.items():
                    if name != "Cache-Control" or not kept:
                        headers[name] = value
            await send(message)

        await self._app(scope, receive, marked)


FILES = (PDF, "application/octet-stream", "image/*", EML)
"""The media types of the files Lekto sends as they are (a document's original, its archive
PDF, a page, a logo): never compressed."""

COMPRESS_FROM = 1024
"""Bytes from which an answer is compressed."""


class Compress:
    """gzip for the answers that shrink: the files of the web UI and the JSON of the API, for a
    client that accepts it.

    Not compressed: the paths in `plain` (the sign-in and the session, whose answers carry the
    CSRF token), the files Lekto sends as they are (`FILES`), event streams and partial answers
    (Starlette's own exclusions), and anything below `COMPRESS_FROM`."""

    def __init__(self, app: ASGIApp, *, plain: Sequence[str]) -> None:
        self._app = app
        self._plain = tuple(plain)
        # Level 6, zlib's default.
        self._gzip = GZipMiddleware(
            app,
            minimum_size=COMPRESS_FROM,
            compresslevel=6,
            exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, *FILES),
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not scope["path"].startswith(self._plain):
            await self._gzip(scope, receive, send)
        else:
            await self._app(scope, receive, send)
