"""What the adapters that speak HTTP over httpx2 share: the client itself, the one place that
makes one (`async_client`, `sync_client`, `client_options`), the text of a failure (without the
URL), a shortened excerpt of a service's error message, the host and port of an endpoint, a
response's JSON object or the provider's error, a streamed body read with a limit, the protocols
of OpenAI-compatible endpoints (`openai`) and of Anthropic's Messages API (`anthropic`), and what
the adapters of model endpoints share (`model_api`).

Why it is built so: `.knowledge/architecture/security-baseline.md`.
"""

import ssl
from collections.abc import Mapping
from typing import Any, Final, TypedDict
from urllib.parse import urlsplit

import httpx2

EXCERPT = 300
"""Characters of a service's error message kept in an error."""
CONNECT_TIMEOUT = 5.0
"""Seconds to connect, within a request's limit."""
NO_ANSWER: Final = (TimeoutError, httpx2.ReadTimeout, httpx2.WriteTimeout, httpx2.PoolTimeout)
"""What ends a request whose time ran out, but for `ConnectTimeout`: there no connection came in
the time for it, long before the time for the answer was over (`describe_failure`)."""


class CertificatesError(httpx2.TransportError):
    """No client can be made: the file `SSL_CERT_FILE` names is missing or holds no certificate.
    An error of httpx2, so a caller treats it as any other failed request."""


class ClientOptions(TypedDict):
    trust_env: bool
    verify: ssl.SSLContext
    follow_redirects: bool
    timeout: httpx2.Timeout


def client_options(
    timeout: float, *, proxy: bool, connect: float = CONNECT_TIMEOUT
) -> ClientOptions:
    """What every client is made with, also one that a library makes on top of httpx2: no
    redirects, `timeout` seconds for each step of a request, connecting at most `connect` of
    them, trusting the system's certificates or those of `SSL_CERT_FILE` or `SSL_CERT_DIR`.
    `proxy`: whether it goes through the proxy the environment names (`HTTP_PROXY`,
    `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY`); each client says so itself: there is no default."""
    try:
        # Made here, as httpx2 reads the variables only with `trust_env`.
        certificates = httpx2.create_ssl_context()
    except OSError as failure:  # `ssl.SSLError` among them
        raise CertificatesError("the certificates of SSL_CERT_FILE cannot be read") from failure
    return {
        "trust_env": proxy,
        "verify": certificates,
        "follow_redirects": False,
        "timeout": httpx2.Timeout(timeout, connect=min(connect, timeout)),
    }


def async_client(
    timeout: float,
    transport: httpx2.AsyncBaseTransport | None,
    *,
    proxy: bool,
    connect: float = CONNECT_TIMEOUT,
    base_url: str = "",
    headers: Mapping[str, str] | None = None,
) -> httpx2.AsyncClient:
    """A client with `client_options`. `transport` replaces the network in tests."""
    return httpx2.AsyncClient(
        transport=transport,
        base_url=base_url,
        headers=headers,
        **client_options(timeout, proxy=proxy, connect=connect),
    )


def sync_client(
    timeout: float,
    transport: httpx2.BaseTransport | None,
    *,
    proxy: bool,
    connect: float = CONNECT_TIMEOUT,
) -> httpx2.Client:
    """As `async_client`, for code that runs without an event loop."""
    return httpx2.Client(
        transport=transport, **client_options(timeout, proxy=proxy, connect=connect)
    )


def excerpt(text: str) -> str:
    """`text` on one line, at most `EXCERPT` characters."""
    return " ".join(text.split())[:EXCERPT]


def describe_failure(failure: httpx2.HTTPError) -> str:
    """The kind of failure of a request, for an error or the log: certificates, TLS, time,
    connection, redirects, or the exception's name."""
    if isinstance(failure, CertificatesError):
        return str(failure)
    cause: BaseException | None = failure
    while cause is not None:
        if isinstance(cause, ssl.SSLCertVerificationError):
            return "the TLS certificate was not accepted"
        if isinstance(cause, ssl.SSLError):
            return "TLS handshake failed"
        cause = cause.__cause__ or cause.__context__
    if isinstance(failure, httpx2.ConnectTimeout):
        return "no connection in time"
    if isinstance(failure, httpx2.TimeoutException):
        return "no answer in time"
    if isinstance(failure, httpx2.ConnectError):
        return "cannot connect"
    if isinstance(failure, httpx2.TooManyRedirects):
        return "too many redirects"
    return f"request failed: {type(failure).__name__}"


def failure_text(failure: httpx2.HTTPError, service: str | None = None) -> str:
    """The text of a failed request, the same for every client: that `service` cannot be reached,
    and the kind of failure (`describe_failure`); the kind alone where the error already stands
    beside the service's name. Nothing of the request or the exception's message, which may hold
    an address or a secret."""
    kind = describe_failure(failure)
    return kind if service is None else f"cannot reach {service}: {kind}"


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
