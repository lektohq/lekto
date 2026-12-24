"""The httpx2 sender against a receiver on the loopback interface: the contracts, and what the
contract cannot say (the headers it adds, certificate errors).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import socket
import ssl
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import httpx2
import pytest

from lekto import __version__
from lekto.adapters.outbound.webhooks import HttpWebhookSender
from lekto.adapters.outbound.webhooks.sender import UNRESOLVED
from lekto.composition.container import USER_AGENT
from lekto.core.ports.webhook_sender import WebhookRequest, WebhookSender
from tests.certificates import authority
from tests.contracts.webhook_sender import Receiver, WebhookSenderContract, request
from tests.webhook_receiver import LocalReceiver


class TestHttpWebhookSender(WebhookSenderContract):
    @pytest.fixture
    def sender(self) -> WebhookSender:
        return HttpWebhookSender(user_agent=f"Lekto/{__version__}")

    @pytest.fixture
    async def receiver(self) -> AsyncIterator[Receiver]:
        async with LocalReceiver() as receiver:
            yield receiver

    async def test_sends_a_post_with_a_user_agent(
        self, sender: WebhookSender, receiver: LocalReceiver
    ) -> None:
        await sender.send(request(f"{receiver.url}/status/200"))
        sent = receiver.received[-1]
        assert sent.method == "POST"
        assert sent.headers["user-agent"] == f"Lekto/{__version__}"

    async def test_the_timeout_covers_the_whole_exchange(
        self, sender: WebhookSender, receiver: LocalReceiver
    ) -> None:
        response = await sender.send(request(f"{receiver.url}/trickle", timeout=0.3))
        assert response.error == "no answer within 0.3 seconds"
        assert response.status_code is None
        assert response.duration_ms < 10_000

    async def test_a_receiver_that_never_answers_runs_into_the_timeout(
        self, sender: WebhookSender, receiver: LocalReceiver
    ) -> None:
        response = await sender.send(request(f"{receiver.url}/slow", timeout=0.3))
        assert response.error == "no answer within 0.3 seconds"
        assert response.duration_ms < 10_000

    async def test_a_certificate_of_nobody_s_trust_is_named_without_the_url(
        self, sender: WebhookSender, tmp_path: Path
    ) -> None:
        certificate = authority(tmp_path / "own.crt", key_path=tmp_path / "own.key")
        tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        tls.load_cert_chain(certificate, tmp_path / "own.key")
        async with LocalReceiver(tls=tls) as receiver:
            response = await sender.send(request(f"{receiver.url}/hooks/token"))
        assert response.status_code is None
        assert response.error == "the TLS certificate was not accepted"
        assert receiver.received == []

    async def test_an_unusable_address_is_an_error_too(self, sender: WebhookSender) -> None:
        response = await sender.send(
            WebhookRequest(
                url="http://[::1:99999/x",
                headers={},
                body=b"{}",
                timeout=timedelta(seconds=1),
                private=True,
            )
        )
        assert response.status_code is None
        assert response.error


class _Network:
    """A name server and a network that record what the sender asks and where it connects."""

    def __init__(self, names: dict[str, list[str]], *, failure: OSError | None = None) -> None:
        self.names = names
        self.failure = failure
        self.sent: list[httpx2.Request] = []

    async def resolve(self, host: str) -> list[str]:
        if host not in self.names:
            raise self.failure or OSError(f"{host} resolves to no address")
        return self.names[host]

    def transport(self) -> httpx2.MockTransport:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request)
            return httpx2.Response(204)

        return httpx2.MockTransport(answer)


def _sender(network: _Network) -> HttpWebhookSender:
    return HttpWebhookSender(
        user_agent=USER_AGENT, transport=network.transport(), resolver=network.resolve
    )


async def test_a_public_target_is_reached_at_the_address_that_was_checked() -> None:
    network = _Network({"hooks.example.org": ["93.184.216.34", "2606:2800:220:1::"]})
    response = await _sender(network).send(
        request("https://hooks.example.org:8443/in", private=False)
    )
    assert (response.status_code, response.refused) == (204, False)
    (sent,) = network.sent
    assert sent.url.host == "93.184.216.34" and sent.url.port == 8443
    assert sent.headers["host"] == "hooks.example.org:8443"
    assert sent.extensions["sni_hostname"] == "hooks.example.org"


@pytest.mark.parametrize(
    ("url", "names"),
    [
        ("http://hooks.example.org/in", {"hooks.example.org": ["93.184.216.34", "10.0.0.5"]}),
        ("http://ollama:11434/api/pull", {"ollama": ["172.18.0.4"]}),
        ("http://192.168.178.1/", {}),
        ("http://[::ffff:127.0.0.1]/", {}),
    ],
)
async def test_a_target_with_an_address_that_is_not_public_is_refused(
    url: str, names: dict[str, list[str]]
) -> None:
    network = _Network(names)
    response = await _sender(network).send(request(url, private=False))
    assert (response.status_code, response.refused) == (None, True)
    assert response.error and "ollama" not in response.error
    assert network.sent == []


@pytest.mark.parametrize(
    "failure",
    [
        None,  # the resolver found no address
        socket.gaierror(socket.EAI_NONAME, "Name or service not known"),
    ],
)
async def test_a_name_that_does_not_resolve_is_refused_like_one_in_the_own_network(
    failure: OSError | None,
) -> None:
    """With the same error as a name of the own network."""
    network = _Network({}, failure=failure)
    response = await _sender(network).send(request("https://hooks.example.org/in", private=False))
    refused = await _sender(_Network({"ollama": ["127.128.129.23"]})).send(
        request("http://ollama:11434/api/pull", private=False)
    )
    assert (response.status_code, response.refused, response.error) == (
        None,
        True,
        refused.error,
    )
    assert network.sent == []


async def test_a_name_server_that_does_not_answer_for_now_is_a_failure_tried_again() -> None:
    """Not a refusal."""
    network = _Network(
        {}, failure=socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
    )
    response = await _sender(network).send(request("https://hooks.example.org/in", private=False))
    assert (response.status_code, response.refused, response.error) == (None, False, UNRESOLVED)
    assert network.sent == []


async def test_with_leave_the_own_network_is_reached_as_the_url_says() -> None:
    network = _Network({})
    response = await _sender(network).send(request("http://ollama:11434/api/tags"))
    assert response.status_code == 204
    (sent,) = network.sent
    assert sent.url.host == "ollama"
