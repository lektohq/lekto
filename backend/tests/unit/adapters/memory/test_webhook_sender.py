"""The in-memory sender passes the contract suite, with a receiver that answers by path."""

import pytest

from lekto.adapters.outbound.memory import FakeWebhookSender
from lekto.core.domain.webhooks import names_private_address
from lekto.core.ports.webhook_sender import WebhookRequest, WebhookSender
from tests.contracts.webhook_sender import Receiver, WebhookSenderContract, request
from tests.webhook_receiver import Received, default_answer

BASE = "http://receiver.test"
NOBODY = "http://nobody.test"
PRIVATE = "http://192.168.0.10"


class _Receiver:
    """Records what the fake sender was asked to send."""

    def __init__(self, sender: FakeWebhookSender) -> None:
        self._sender = sender

    url = BASE
    unreachable_url = NOBODY
    private_url = PRIVATE

    def hits(self, path: str) -> int:
        return sum(1 for r in self._sender.requests if r.url in (BASE + path, PRIVATE + path))

    def last_body(self) -> bytes:
        return self._sender.requests[-1].body

    def last_headers(self) -> dict[str, str]:
        return {name.lower(): value for name, value in self._sender.requests[-1].headers.items()}


def _answer(request: WebhookRequest) -> int | str:
    if request.url.startswith(NOBODY):
        return "cannot connect"
    path = request.url.removeprefix(BASE).removeprefix(PRIVATE)
    if path == "/slow":
        return f"no answer within {request.timeout.total_seconds():g} seconds"
    status, _ = default_answer(Received("POST", path, {}, request.body))
    return status


class TestFakeWebhookSender(WebhookSenderContract):
    @pytest.fixture
    def sender(self) -> WebhookSender:
        return FakeWebhookSender(_answer)

    @pytest.fixture
    def receiver(self, sender: WebhookSender) -> Receiver:
        assert isinstance(sender, FakeWebhookSender)
        return _Receiver(sender)


@pytest.mark.parametrize(
    ("url", "private"),
    [
        ("http://localhost./hook", True),
        ("http://hooks.localhost/hook", True),
        ("http://192.168.0.10/hook", True),
        ("http://hooks.example.org/hook", False),
        ("http://hooks.example.org./hook", False),
        ("http://93.184.216.34/hook", False),
    ],
)
async def test_it_calls_the_targets_private_that_the_domain_calls_private(
    url: str, private: bool
) -> None:
    response = await FakeWebhookSender().send(request(url, private=False))
    assert names_private_address(url) is private
    assert response.refused is private
