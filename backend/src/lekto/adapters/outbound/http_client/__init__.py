"""What the adapters that speak HTTP over httpx2 share: describing a failure (without the URL),
a shortened excerpt of a service's error message, the host and port of an endpoint, a
response's JSON object or the provider's error, a streamed body read with a limit, the protocols
of OpenAI-compatible endpoints (`openai`) and of Anthropic's Messages API (`anthropic`), and what
the adapters of model endpoints share (`model_api`).

Why it is built so: `.knowledge/architecture/security-baseline.md`.
"""

import ssl
from typing import Any
from urllib.parse import urlsplit

import httpx2

EXCERPT = 300
"""Characters of a service's error message kept in an error."""
CONNECT_TIMEOUT = 5.0
"""Seconds to connect, within a request's limit."""


def excerpt(text: str) -> str:
    """`text` on one line, at most `EXCERPT` characters."""
    return " ".join(text.split())[:EXCERPT]


def describe_failure(failure: httpx2.HTTPError) -> str:
    """The kind of failure of a request, for an error or the log: TLS, time, connection,
    redirects, or the exception's name."""
    cause: BaseException | None = failure
    while cause is not None:
        if isinstance(cause, ssl.SSLCertVerificationError):
            return "the TLS certificate was not accepted"
        if isinstance(cause, ssl.SSLError):
            return "TLS handshake failed"
        cause = cause.__cause__ or cause.__context__
    if isinstance(failure, httpx2.TimeoutException):
        return "no answer in time"
    if isinstance(failure, httpx2.ConnectError):
        return "cannot connect"
    if isinstance(failure, httpx2.TooManyRedirects):
        return "too many redirects"
    return f"request failed: {type(failure).__name__}"


async def read_bounded(response: httpx2.Response, limit: int) -> bytes | None:
    """The body of a streamed `response`, read in chunks; None as soon as it exceeds `limit`
    bytes, the rest unread."""
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > limit:
            return None
    return bytes(body)


def endpoint_of(url: str) -> str:
    """Host and port of a URL, without credentials or path."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host:  # IPv6
        host = f"[{host}]"
    return f"{host}:{parts.port}" if parts.port else host


class ProtocolError(Exception):
    """The endpoint answered, but not with what the API promises; the message says how."""


def response_object(response: httpx2.Response) -> dict[str, Any]:
    """The JSON object of a response; ProtocolError for an error status (with the provider's
    message) or a body that is no JSON object."""
    if response.status_code >= 400:
        raise ProtocolError(f"HTTP {response.status_code}: {provider_message(response)}")
    try:
        data = response.json()
    except ValueError:
        raise ProtocolError("the response is not JSON") from None
    if not isinstance(data, dict):
        raise ProtocolError("the response is not a JSON object")
    return data


def provider_message(response: httpx2.Response) -> str:
    """The provider's error message (`{"error": {"message": ...}}` or `{"error": ...}`; Anthropic
    sends the first, with a `type` beside it), shortened; the raw body if it is not the usual
    JSON."""
    try:
        data = response.json()
        detail = data["error"]["message"] if isinstance(data["error"], dict) else data["error"]
        text = str(detail)
    except ValueError, KeyError, TypeError:
        text = response.text
    return excerpt(text) or response.reason_phrase
