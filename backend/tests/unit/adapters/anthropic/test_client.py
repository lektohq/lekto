"""The adapter of Anthropic's Messages API against a simulated endpoint: the contract, the
requests it sends, how it reads answers and how it handles errors. No network.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import asyncio
import base64
import json
import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx2
import pytest

from lekto.adapters.outbound.anthropic import AnthropicLanguageModel
from lekto.adapters.outbound.http_client.model_api import json_body
from lekto.core.domain.errors import ImagesRefusedError, LanguageModelError
from lekto.core.ports.llm import SCHEMA_MESSAGE
from tests.contracts.language_model import PAGE, REQUEST, WITH_IMAGES, LanguageModelContract

BASE_URL = "https://api.anthropic.com/v1"
NO_IMAGES = (
    'litellm.BadRequestError: OllamaException - {"error":"Multimodal data provided, but model '
    "does not support multimodal requests.\"} LiteLLM: model group 'ollama/qwen3:8b' failed"
)
"""How a gateway before a model that takes no images refuses them (LiteLLM before Ollama)."""
USAGE = {
    "input_tokens": 12,
    "cache_creation_input_tokens": 1500,
    "cache_read_input_tokens": 0,
    "cache_creation": {"ephemeral_5m_input_tokens": 1500, "ephemeral_1h_input_tokens": 0},
    "output_tokens": 40,
    "output_tokens_details": {"thinking_tokens": 25},
    "service_tier": "standard",
}

type Handler = Callable[[httpx2.Request], httpx2.Response]


class SimulatedEndpoint:
    """Answers with a thinking block and `content` as text, with Anthropic's usage; records
    every request. `images` False: a gateway before a model that takes none, which refuses a
    request with an image in its words."""

    def __init__(
        self, content: str = '{"answer": "ok"}', *, images: bool = True, stop: str = "end_turn"
    ) -> None:
        self.content = content
        self.images = images
        self.stop = stop
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        if not self.images and any(
            isinstance(block, dict) and block.get("type") == "image"
            for message in body["messages"]
            for block in (message["content"] if isinstance(message["content"], list) else [])
        ):
            return httpx2.Response(400, json=_error("invalid_request_error", NO_IMAGES))
        if not request.url.path.endswith("/messages"):
            return httpx2.Response(404, json=_error("not_found_error", "Not found"))
        return httpx2.Response(
            200,
            json={
                "id": "msg_01",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": [
                    {"type": "thinking", "thinking": "", "signature": "c2ln"},
                    {"type": "text", "text": self.content},
                ],
                "stop_reason": self.stop,
                "stop_details": None,
                "usage": USAGE,
            },
        )

    @property
    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def body(self, index: int = -1) -> Any:
        return json.loads(self.requests[index].content)


def _error(kind: str, message: str) -> dict[str, Any]:
    return {"type": "error", "error": {"type": kind, "message": message}, "request_id": "req_01"}


def failing(status: int = 529, message: str = "Overloaded") -> httpx2.MockTransport:
    return httpx2.MockTransport(
        lambda request: httpx2.Response(status, json=_error("overloaded_error", message))
    )


def language_model(transport: httpx2.AsyncBaseTransport, **options: Any) -> AnthropicLanguageModel:
    arguments: dict[str, Any] = {"timeout": 120.0, **options}
    return AnthropicLanguageModel(
        base_url=BASE_URL, model="claude-sonnet-5-5", transport=transport, **arguments
    )


@pytest.fixture
def endpoint() -> SimulatedEndpoint:
    return SimulatedEndpoint()


@pytest.fixture(name="language_model")
def language_model_fixture(endpoint: SimulatedEndpoint) -> AnthropicLanguageModel:
    return language_model(endpoint.transport)


@pytest.fixture
def failing_language_model() -> AnthropicLanguageModel:
    return language_model(failing())


@pytest.fixture
def imageless_language_model() -> AnthropicLanguageModel:
    return language_model(SimulatedEndpoint(images=False).transport)


class TestAnthropicLanguageModel(LanguageModelContract):
    pass


async def test_sends_the_fixed_form_with_one_mark_on_the_document(
    endpoint: SimulatedEndpoint,
) -> None:
    answer = await language_model(endpoint.transport, api_key="sk-ant-test").complete(REQUEST)

    (request,) = endpoint.requests
    assert str(request.url) == BASE_URL + "/messages"
    assert request.headers["authorization"] == "Bearer sk-ant-test"
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert request.headers["content-type"] == "application/json"
    assert "x-api-key" not in request.headers
    schema = json.dumps(REQUEST.schema, ensure_ascii=False, separators=(",", ":"))
    # The system prompt as a field; document, task and schema as the person's messages.
    assert endpoint.body() == {
        "model": "claude-sonnet-5-5",
        "max_tokens": 16_000,
        "system": REQUEST.system,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": REQUEST.document,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
            },
            {"role": "user", "content": REQUEST.task},
            {"role": "user", "content": SCHEMA_MESSAGE + schema},
        ],
    }
    assert answer.model == "claude-sonnet-5-5"
    assert answer.fingerprint is None
    # The whole report, as it came.
    assert answer.usage == USAGE


async def test_sends_no_sampling_format_or_key_and_effort_only_where_set(
    endpoint: SimulatedEndpoint,
) -> None:
    await language_model(endpoint.transport).complete(REQUEST)
    await language_model(endpoint.transport, effort="medium").complete(REQUEST)

    unset, medium = endpoint.body(0), endpoint.body(1)
    assert "authorization" not in endpoint.requests[0].headers
    for body in (unset, medium):
        assert not {"temperature", "top_p", "top_k", "seed", "response_format", "stream"} & set(
            body
        )
    assert "output_config" not in unset
    assert medium["output_config"] == {"effort": "medium"}
    # The effort aside, the requests are the same.
    assert {key: value for key, value in medium.items() if key != "output_config"} == unset


async def test_page_images_follow_the_text_and_the_last_carries_the_mark(
    endpoint: SimulatedEndpoint,
) -> None:
    await language_model(endpoint.transport).complete(WITH_IMAGES)

    document, task, schema = endpoint.body()["messages"]
    first, second = WITH_IMAGES.images

    def image(data: bytes) -> dict[str, Any]:
        encoded = base64.b64encode(data).decode()
        return {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": encoded},
        }

    assert document == {
        "role": "user",
        "content": [
            {"type": "text", "text": WITH_IMAGES.document},
            image(first.data),
            image(second.data) | {"cache_control": {"type": "ephemeral"}},
        ],
    }
    assert (task["content"], schema["content"].startswith(SCHEMA_MESSAGE)) == (REQUEST.task, True)
    marks = json.dumps(endpoint.body()).count("cache_control")
    assert marks == 1


async def test_a_note_to_answer_again_comes_last(endpoint: SimulatedEndpoint) -> None:
    again = replace(REQUEST, retry="Your previous answer was not valid.")
    await language_model(endpoint.transport).complete(REQUEST)
    await language_model(endpoint.transport).complete(again)

    first, second = (json.loads(request.content)["messages"] for request in endpoint.requests)
    # The second call begins as the first did, up to the schema.
    assert second[:3] == first
    assert second[3:] == [{"role": "user", "content": again.retry}]


async def test_the_body_of_a_request_is_made_outside_the_event_loop(
    endpoint: SimulatedEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The base64 of the images and the JSON of megabytes are no work for the loop.
    threads: list[int] = []

    def recorded(body: dict[str, Any]) -> bytes:
        threads.append(threading.get_ident())
        return json_body(body)

    monkeypatch.setattr("lekto.adapters.outbound.anthropic.client.json_body", recorded)
    await language_model(endpoint.transport).complete(WITH_IMAGES)

    assert len(threads) == 1 and threading.get_ident() not in threads


async def test_the_answer_is_its_text_past_thinking(endpoint: SimulatedEndpoint) -> None:
    endpoint.content = "Here it is: not json at all"
    answer = await language_model(endpoint.transport).complete(REQUEST)
    assert answer.content == "Here it is: not json at all"


async def test_the_model_is_the_one_the_answer_names_else_the_one_set() -> None:
    """The model the answer names, as a gateway may route the name set to another; without
    one, the model set."""
    named: dict[str, Any] = {"model": "claude-sonnet-5-5-20261201"}

    def handle(request: httpx2.Request) -> httpx2.Response:
        content = [{"type": "text", "text": "{}"}]
        return httpx2.Response(200, json={"content": content, "stop_reason": "end_turn"} | named)

    model = language_model(httpx2.MockTransport(handle))
    assert (await model.complete(REQUEST)).model == "claude-sonnet-5-5-20261201"
    named = {}
    assert (await model.complete(REQUEST)).model == "claude-sonnet-5-5"


async def test_an_answer_cut_off_is_returned_as_it_is() -> None:
    """The core finds it does not fit and asks once more."""
    endpoint = SimulatedEndpoint('{"answer": "o', stop="max_tokens")
    answer = await language_model(endpoint.transport).complete(REQUEST)
    assert answer.content == '{"answer": "o'


async def test_an_answer_of_thinking_alone_is_empty_text() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        content = [{"type": "thinking", "thinking": "", "signature": "c2ln"}]
        return httpx2.Response(200, json={"content": content, "stop_reason": "max_tokens"})

    answer = await language_model(httpx2.MockTransport(handle)).complete(REQUEST)
    assert answer.content == ""
    assert answer.model == "claude-sonnet-5-5"
    assert answer.usage == {}


@pytest.mark.parametrize(
    ("category", "message"),
    [
        ("cyber", r"^the model refused to answer \(cyber\)$"),
        (None, r"^the model refused to answer$"),
    ],
)
async def test_a_refusal_of_the_model_is_an_error_with_its_category(
    category: str | None, message: str
) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        details = {"type": "refusal", "category": category, "explanation": "declined"}
        data = {"content": [], "stop_reason": "refusal", "stop_details": details}
        return httpx2.Response(200, json=data)

    with pytest.raises(LanguageModelError, match=message) as raised:
        await language_model(httpx2.MockTransport(handle)).complete(WITH_IMAGES)
    assert not isinstance(raised.value, ImagesRefusedError)


async def test_a_refusal_of_the_images_in_a_gateway_s_words() -> None:
    transport = SimulatedEndpoint(images=False).transport
    with pytest.raises(ImagesRefusedError, match=r"HTTP 400: litellm\.BadRequestError"):
        await language_model(transport).complete(replace(REQUEST, images=(PAGE,)))


async def test_a_request_with_images_that_is_too_large_is_refused_as_one_with_images() -> None:
    error = _error("request_too_large", "Request exceeds the maximum allowed number of bytes.")
    transport = httpx2.MockTransport(lambda request: httpx2.Response(413, json=error))
    with pytest.raises(ImagesRefusedError, match="HTTP 413: Request exceeds"):
        await language_model(transport).complete(replace(REQUEST, images=(PAGE,)))
    # Without images, the error is the endpoint's.
    with pytest.raises(LanguageModelError) as raised:
        await language_model(transport).complete(REQUEST)
    assert not isinstance(raised.value, ImagesRefusedError)


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (400, "temperature: Extra inputs are not permitted"),
        (400, "This model does not support the effort parameter."),
        (401, "invalid x-api-key"),
        (429, "Number of request tokens has exceeded your per-minute rate limit"),
        (529, "Overloaded"),
    ],
)
async def test_another_error_with_images_is_no_refusal_of_them(status: int, message: str) -> None:
    with pytest.raises(LanguageModelError, match=f"^HTTP {status}: {message}$") as raised:
        await language_model(failing(status, message)).complete(WITH_IMAGES)
    assert not isinstance(raised.value, ImagesRefusedError)


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (lambda request: httpx2.Response(500, text="boom\n  boom"), "HTTP 500: boom boom"),
        (lambda request: httpx2.Response(200, text="<html>"), "not JSON"),
        (lambda request: httpx2.Response(200, json=[1]), "not a JSON object"),
        (lambda request: httpx2.Response(200, json={"type": "message"}), "unusable response"),
    ],
)
async def test_errors_of_the_endpoint(handler: Handler, message: str) -> None:
    with pytest.raises(LanguageModelError, match=message):
        await language_model(httpx2.MockTransport(handler)).complete(REQUEST)


async def test_unreachable_and_slow_endpoints() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    def slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(
        LanguageModelError, match=r"cannot reach api\.anthropic\.com: cannot connect"
    ):
        await language_model(httpx2.MockTransport(refuse)).complete(REQUEST)
    with pytest.raises(LanguageModelError, match=r"no answer within 2\.5 seconds"):
        await language_model(httpx2.MockTransport(slow), timeout=2.5).complete(REQUEST)


async def test_the_timeout_limits_the_whole_request() -> None:
    async def trickle(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(1)
        return httpx2.Response(200, json={})

    model = language_model(httpx2.MockTransport(trickle), timeout=0.05)
    with pytest.raises(LanguageModelError, match=r"no answer within 0\.05 seconds"):
        await model.complete(REQUEST)
    await model.aclose()


async def test_errors_do_not_show_the_key() -> None:
    model = language_model(failing(401, "invalid x-api-key"), api_key="sk-ant-secret")
    with pytest.raises(LanguageModelError) as info:
        await model.complete(REQUEST)
    assert "sk-ant-secret" not in str(info.value)


def test_names_the_endpoint_without_path() -> None:
    model = language_model(httpx2.MockTransport(lambda request: httpx2.Response(500)))
    assert (model.model, model.endpoint) == ("claude-sonnet-5-5", "api.anthropic.com")
