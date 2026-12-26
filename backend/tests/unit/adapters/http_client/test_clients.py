"""Every HTTP client of Lekto over httpx2, by one table (`CLIENTS`): which of them take the
proxy of the environment, how long each waits, that none follows a redirect by itself or
connects to an address its check refused, and that a failure reads alike in all of them."""

import ast
import json
import ssl
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import httpcore2
import httpx2
import pytest
from PIL import Image

import lekto
from lekto.adapters.outbound.anthropic import AnthropicLanguageModel
from lekto.adapters.outbound.github.presets import GitHubPresetSource
from lekto.adapters.outbound.github.releases import GitHubReleaseFeed
from lekto.adapters.outbound.http_client import CONNECT_TIMEOUT, client_options, failure_text
from lekto.adapters.outbound.logos import HttpLogoFetcher
from lekto.adapters.outbound.mail_oauth import AuthlibMailOAuth
from lekto.adapters.outbound.meilisearch import MeilisearchIndex
from lekto.adapters.outbound.ocrmypdf import vision
from lekto.adapters.outbound.ocrmypdf.vision import VisionSettings, read_page
from lekto.adapters.outbound.oidc import AuthlibOidcProvider
from lekto.adapters.outbound.openai_compat import OpenAiCompatEmbeddings, OpenAiCompatLanguageModel
from lekto.adapters.outbound.webhooks import HttpWebhookSender
from lekto.adapters.outbound.webpush.sender import WebPushSender, new_private_key
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.mail_oauth import OAuthClient, OAuthProvider
from lekto.core.domain.push import PushKind, PushMessage
from lekto.core.ports.webhook_sender import REFUSED, WebhookRequest
from tests.certificates import authority
from tests.contracts.language_model import REQUEST
from tests.contracts.push import a_device
from tests.source_files import python_files

SOURCES = Path(lekto.__file__).parent
PUBLIC, PRIVATE = "93.184.216.34", "10.0.0.7"
SECRET = "not-for-the-log"
USER_AGENT = "Lekto/test"

type Transport = httpx2.MockTransport | None
"""What stands in for the network; None: the network (`network` stands in for that)."""


# --- one request of each client ---------------------------------------------------------------


async def openai(transport: Transport) -> None:
    await OpenAiCompatLanguageModel(
        base_url=f"https://user:{SECRET}@model.example/v1",
        model="m",
        api_key=SECRET,
        temperature=0,
        timeout=300,
        response_format="json_schema",
        transport=transport,
    ).complete(REQUEST)


async def anthropic(transport: Transport) -> None:
    await AnthropicLanguageModel(
        base_url=f"https://user:{SECRET}@model.example/v1",
        model="m",
        api_key=SECRET,
        timeout=300,
        transport=transport,
    ).complete(REQUEST)


async def embeddings(transport: Transport, timeout: float = 60) -> None:
    await OpenAiCompatEmbeddings(
        base_url=f"https://user:{SECRET}@model.example/v1",
        model="m",
        api_key=SECRET,
        timeout=timeout,
        transport=transport,
    ).embed(["one"])


async def search_index(transport: Transport, scheme: str = "http") -> None:
    await MeilisearchIndex(
        url=f"{scheme}://user:{SECRET}@search.example:7700",
        api_key=SECRET,
        index="documents",
        locales=["deu"],
        timeout=30,
        task_timeout=120,
        transport=transport,
    ).check()


def _provider(transport: Transport) -> AuthlibOidcProvider:
    return AuthlibOidcProvider(
        issuer="https://idp.example",
        client_id="lekto",
        client_secret=SECRET,
        redirect_uri="https://lekto.example/callback",
        scopes=["openid"],
        username_claim="preferred_username",
        transport=transport,
    )


async def identity_provider(transport: Transport) -> None:
    await _provider(transport).authorization_url(state="s", nonce="n", code_verifier="v" * 64)


async def identity_provider_token(transport: Transport) -> None:
    """The request Authlib's client sends; the discovery before it is answered here."""
    provider = _provider(transport)
    provider._metadata = {"token_endpoint": "https://idp.example/token"}
    await provider.authenticate(code=SECRET, code_verifier="v" * 64, nonce="n")


async def mail_provider(transport: Transport) -> None:
    client = OAuthClient(
        provider=OAuthProvider.CUSTOM,
        client_id="lekto",
        authorize_url="https://login.example/authorize",
        token_url="https://login.example/token",
    )
    await AuthlibMailOAuth(transport=transport).refresh(client, secret=SECRET, refresh_token=SECRET)


async def vision_model(transport: Transport) -> None:
    vision._client.cache_clear()  # one per process, which reads the environment once
    settings = VisionSettings(
        base_url=f"https://user:{SECRET}@vlm.example/v1",
        model="m",
        api_key=SECRET,
        timeout=timedelta(seconds=300),
    )
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder, "page.png")
        Image.new("L", (100, 100), 255).save(page)
        read_page(page, settings, 1, transport=transport)


async def _resolved(host: str) -> Sequence[str]:
    return [PUBLIC]


async def _resolved_inside(host: str) -> Sequence[str]:
    return [PRIVATE]


async def _webhook(transport: Transport, *, private: bool, resolver: Any = _resolved) -> str | None:
    request = WebhookRequest(
        url=f"https://hook.example/{SECRET}",
        body=b"{}",
        headers={"Authorization": SECRET},
        timeout=timedelta(seconds=10),
        private=private,
    )
    sender = HttpWebhookSender(user_agent=USER_AGENT, transport=transport, resolver=resolver)
    return (await sender.send(request)).error


async def webhook(transport: Transport) -> str | None:
    return await _webhook(transport, private=True)


async def webhook_to_public_targets(transport: Transport) -> str | None:
    return await _webhook(transport, private=False)


async def push(transport: Transport) -> str | None:
    sender = WebPushSender(
        private_key=new_private_key(),
        subject="mailto:admin@example.org",
        user_agent=USER_AGENT,
        transport=transport,
    )
    message = PushMessage(kind=PushKind.TEST, url="/ui/")
    return (await sender.send(a_device(UserId(new_id())), message)).error


async def presets(transport: Transport) -> None:
    await GitHubPresetSource(user_agent=USER_AGENT, transport=transport).files()


async def releases(transport: Transport) -> None:
    await GitHubReleaseFeed(user_agent=USER_AGENT, transport=transport).releases()


async def logos(transport: Transport, resolver: Any = _resolved) -> None:
    fetcher = HttpLogoFetcher(user_agent=USER_AGENT, transport=transport, resolver=resolver)
    await fetcher.get("https://nord.example/", {"text/html"})


# --- the table --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Client:
    ask: Callable[[Transport], Awaitable[str | None]]
    """Sends one request; raises the client's error or returns its text."""
    module: str
    """Where the client is made, below `adapters/outbound`."""
    host: str
    """What it connects to without a proxy."""
    proxy: bool
    """Whether it takes the proxy of the environment."""
    limit: float
    """Seconds for the answer's next bytes, for sending, and for a free connection."""
    connect: float
    """Seconds to connect."""


MODEL = "http_client/model_api.py"
CLIENTS = [
    Client(openai, MODEL, "model.example", True, 300, CONNECT_TIMEOUT),
    Client(anthropic, MODEL, "model.example", True, 300, CONNECT_TIMEOUT),
    Client(embeddings, MODEL, "model.example", True, 60, CONNECT_TIMEOUT),
    Client(search_index, "meilisearch/index.py", "search.example", True, 30, 30),
    Client(identity_provider, "oidc/provider.py", "idp.example", True, 10, 10),
    Client(identity_provider_token, "oidc/provider.py", "idp.example", True, 10, 10),
    Client(mail_provider, "mail_oauth/provider.py", "login.example", True, 10, 10),
    Client(vision_model, "ocrmypdf/vision.py", "vlm.example", True, 300, 300),
    Client(webhook, "webhooks/sender.py", "hook.example", False, 10, CONNECT_TIMEOUT),
    Client(webhook_to_public_targets, "webhooks/sender.py", PUBLIC, False, 10, CONNECT_TIMEOUT),
    Client(push, "webpush/sender.py", "web.push.apple.com", True, 10, CONNECT_TIMEOUT),
    Client(presets, "github/presets.py", "codeload.github.com", True, 10, CONNECT_TIMEOUT),
    Client(releases, "github/releases.py", "api.github.com", True, 15, CONNECT_TIMEOUT),
    Client(logos, "logos/fetcher.py", PUBLIC, False, 10, CONNECT_TIMEOUT),
]
LOGGED_ALONE = {"oidc/provider.py", "mail_oauth/provider.py"}
"""The clients whose reason stands in the log alone: who signs in hears that it failed."""
every_client = pytest.mark.parametrize("client", CLIENTS, ids=lambda client: client.ask.__name__)


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No proxy but those a test sets."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    return monkeypatch


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, float | None]]:
    """The connections the clients ask for, each a host with the seconds to connect; none is
    made."""
    asked: list[tuple[str, float | None]] = []

    def refuse(host: str, timeout: float | None) -> None:
        asked.append((host, timeout))
        raise httpcore2.ConnectError("refused")

    async def connect(self: Any, host: str, port: int, timeout: Any = None, **_: Any) -> Any:
        refuse(host, timeout)

    def connect_sync(self: Any, host: str, port: int, timeout: Any = None, **_: Any) -> Any:
        refuse(host, timeout)

    monkeypatch.setattr(httpcore2.AnyIOBackend, "connect_tcp", connect)
    monkeypatch.setattr(httpcore2.SyncBackend, "connect_tcp", connect_sync)
    return asked


async def error_of(
    client: Client, transport: Transport, caplog: pytest.LogCaptureFixture
) -> tuple[str, str]:
    """What the client says of a request that failed: its error's text, and everything it
    logged."""
    caplog.clear()
    with caplog.at_level("DEBUG", logger="lekto"):
        try:
            text = await client.ask(transport)
        except Exception as error:
            text = str(error)
    logged = json.dumps([record.__dict__ for record in caplog.records], default=str)
    return text or "", logged


# --- what the environment decides ---------------------------------------------------------------


@every_client
async def test_a_client_takes_the_proxy_of_the_environment_or_not(
    client: Client,
    network: list[tuple[str, float | None]],
    environment: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await error_of(client, None, caplog)
    for name in ("HTTP_PROXY", "HTTPS_PROXY"):
        environment.setenv(name, "http://proxy.example:3128")
    await error_of(client, None, caplog)
    environment.setenv("NO_PROXY", client.host)
    await error_of(client, None, caplog)
    through = "proxy.example" if client.proxy else client.host
    assert [host for host, _ in network] == [client.host, through, client.host]


class Handshake:
    """A connection that ends with its TLS handshake and keeps whose certificates it takes. The
    error comes with the call, so it stands for a stream of either kind, awaited or not."""

    def __init__(self, trusted: list[Any]) -> None:
        self._trusted = trusted

    def start_tls(self, ssl_context: ssl.SSLContext, *_: Any, **__: Any) -> Any:
        self._trusted.append([entry["subject"] for entry in ssl_context.get_ca_certs()])
        raise httpcore2.ConnectError("refused")


@every_client
async def test_every_client_takes_the_certificates_of_the_environment(
    client: Client,
    environment: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    environment.setenv("SSL_CERT_FILE", str(authority(tmp_path / "bundle.crt")))
    trusted: list[Any] = []

    async def connect(*_: Any, **__: Any) -> Handshake:
        return Handshake(trusted)

    def connect_sync(*_: Any, **__: Any) -> Handshake:
        return Handshake(trusted)

    environment.setattr(httpcore2.AnyIOBackend, "connect_tcp", connect)
    environment.setattr(httpcore2.SyncBackend, "connect_tcp", connect_sync)
    if client.ask is search_index:
        client = replace(client, ask=partial(search_index, scheme="https"))
    await error_of(client, None, caplog)
    assert trusted == [[((("commonName", "Example Root"),),)]]


@pytest.mark.parametrize("content", [None, "none\n"], ids=["missing", "no certificate"])
@every_client
async def test_certificates_that_cannot_be_read_are_an_error_of_the_client(
    client: Client,
    content: str | None,
    environment: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """As any other request that fails: with the client's own error, or, of one made as Lekto
    starts, the one that says why."""
    bundle = tmp_path / "bundle.crt"
    if content is not None:
        bundle.write_text(content)
    environment.setenv("SSL_CERT_FILE", str(bundle))
    text, logged = await error_of(client, None, caplog)
    assert "the certificates of SSL_CERT_FILE" in text + logged
    raised: Exception | None = None
    try:
        await client.ask(None)
    except Exception as error:
        raised = error
    made_at_the_start = client.module in (MODEL, "meilisearch/index.py")
    assert isinstance(raised, httpx2.HTTPError) is made_at_the_start
    assert not isinstance(raised, OSError)


# --- how long it waits --------------------------------------------------------------------------


@every_client
async def test_a_client_waits_as_long_as_the_table_says(
    client: Client, network: list[tuple[str, float | None]], caplog: pytest.LogCaptureFixture
) -> None:
    sent: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        raise httpx2.ConnectError("refused", request=request)

    await error_of(client, httpx2.MockTransport(handle), caplog)
    (request,) = sent
    assert request.extensions["timeout"] == {
        "connect": client.connect,
        "read": client.limit,
        "write": client.limit,
        "pool": client.limit,
    }
    await error_of(client, None, caplog)
    assert network == [(client.host, client.connect)]  # asked once, not again


async def test_connecting_takes_no_longer_than_the_request_may(
    network: list[tuple[str, float | None]],
) -> None:
    with pytest.raises(Exception, match="cannot reach"):
        await embeddings(None, timeout=2)
    assert network == [("model.example", 2)]
    assert client_options(2, proxy=False)["timeout"].connect == 2


@every_client
async def test_no_client_follows_a_redirect_by_itself(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    sent: list[httpx2.Request] = []

    def redirect(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(302, headers={"location": "http://127.0.0.1/"})

    await error_of(client, httpx2.MockTransport(redirect), caplog)
    assert len(sent) == 1


# --- addresses that are not public ----------------------------------------------------------------


async def test_a_client_that_checks_addresses_connects_to_none_that_is_not_public(
    network: list[tuple[str, float | None]], environment: pytest.MonkeyPatch
) -> None:
    """Nor hands the name to a proxy, which would resolve it anew."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        environment.setenv(name, "http://proxy.example:3128")
    assert await _webhook(None, private=False, resolver=_resolved_inside) == REFUSED
    with pytest.raises(Exception, match="not public"):
        await logos(None, resolver=_resolved_inside)
    assert network == []


# --- how a failure reads --------------------------------------------------------------------------


def untrusted(request: httpx2.Request) -> httpx2.Response:
    try:
        raise ssl.SSLCertVerificationError(f"certificate of {request.url} {SECRET}")
    except ssl.SSLCertVerificationError as cause:
        raise httpx2.ConnectError(str(cause), request=request) from cause


def refused(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError(f"{request.url} {SECRET}", request=request)


def no_connection(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectTimeout(f"{request.url} {SECRET}", request=request)


def refused_by_the_proxy(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ProxyError(f"407 http://user:{SECRET}@proxy.example", request=request)


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (untrusted, "the TLS certificate was not accepted"),
        (refused, "cannot connect"),
        (no_connection, "no connection in time"),
        (refused_by_the_proxy, "request failed: ProxyError"),
    ],
)
@every_client
async def test_a_failure_reads_alike_in_every_client_and_names_no_secret(
    client: Client,
    failure: Callable[[httpx2.Request], httpx2.Response],
    kind: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    text, logged = await error_of(client, httpx2.MockTransport(failure), caplog)
    assert kind in (logged if client.module in LOGGED_ALONE else text)
    assert SECRET not in text + logged


def test_the_text_names_the_service_where_it_is_given() -> None:
    failure = httpx2.ConnectError("refused")
    assert failure_text(failure, "Meilisearch") == "cannot reach Meilisearch: cannot connect"
    assert failure_text(failure) == "cannot connect"


# --- one place that makes them --------------------------------------------------------------------

MAKES_A_CLIENT = {"AsyncClient", "Client", "stream", "request"} | {
    "get", "options", "head", "post", "put", "patch", "delete"
}  # fmt: skip
"""What of httpx2 makes a client: the classes, and the functions that make one for a request."""
FACTORY = {"async_client", "sync_client", "client_options"}


def _name(call: ast.Call) -> str | None:
    return call.func.id if isinstance(call.func, ast.Name) else None


def test_only_the_factory_makes_a_client() -> None:
    """`httpx2.AsyncClient(…)` stands in `http_client` alone, once, as does `httpx2.Client(…)`;
    Authlib's client takes `**client_options(…)`. Every adapter that takes one stands in
    `CLIENTS`."""
    outbound = SOURCES / "adapters" / "outbound"
    made, imported, authlib, asked = [], [], [], set()
    for path in python_files(SOURCES, at_least=400):
        name = path.relative_to(outbound, walk_up=True).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module in ("httpx2", "httpx"):
                imported.append(f"{name}:{node.lineno}")
            if not isinstance(node, ast.Call):
                continue
            match node.func:
                case ast.Attribute(value=ast.Name(id="httpx2"), attr=attr):
                    if attr in MAKES_A_CLIENT:
                        made.append((name, attr))
            if _name(node) == "AsyncOAuth2Client":
                spread = [word.value for word in node.keywords if word.arg is None]
                authlib.append(
                    any(isinstance(v, ast.Call) and _name(v) == "client_options" for v in spread)
                )
            if _name(node) in FACTORY and name != "http_client/__init__.py":
                asked.add(name)
    assert sorted(made) == [
        ("http_client/__init__.py", "AsyncClient"),
        ("http_client/__init__.py", "Client"),
    ]
    assert imported == []
    assert authlib == [True, True]
    assert asked == {client.module for client in CLIENTS}
