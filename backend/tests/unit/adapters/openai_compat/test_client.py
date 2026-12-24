"""The OpenAI-compatible adapter against a simulated endpoint: the contracts, the requests it
sends and how it handles errors. No network.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import base64
import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx2
import pytest

from lekto.adapters.outbound.http_client import endpoint_of
from lekto.adapters.outbound.openai_compat import (
    OpenAiCompatEmbeddings,
    OpenAiCompatLanguageModel,
    client,
)
from lekto.core.domain.errors import EmbeddingsError, LanguageModelError
from lekto.core.ports.llm import SCHEMA_MESSAGE
from tests.builders import DEFAULT_SETTINGS
from tests.contracts.language_model import (
    PAGE,
    REQUEST,
    LanguageModelContract,
    RemoteEmbeddingsContract,
)
from tests.http_stubs import answering

BASE_URL = "http://ollama:11434/v1"
NO_IMAGES = "Invalid content type. image_url is only supported by certain models."
"""How OpenAI refuses an image for a model that takes none."""


class SimulatedEndpoint:
    """Answers chat completions with `content` and embeddings with hash vectors; records
    every request. `images` False: its model takes none, and a chat completion with an image
    is refused in OpenAI's words."""

    def __init__(self, content: str = '{"answer": "ok"}', *, images: bool = True) -> None:
        self.content = content
        self.images = images
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        if not self.images and any(
            isinstance(message["content"], list) for message in body.get("messages", [])
        ):
            return httpx2.Response(400, json={"error": {"message": NO_IMAGES}})
        if request.url.path.endswith("/chat/completions"):
            return httpx2.Response(
                200,
                json={
                    "model": body["model"] + ":latest",
                    "system_fingerprint": "fp_ollama",
                    "choices": [{"message": {"role": "assistant", "content": self.content}}],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 5,
                        "total_tokens": 17,
                        "eval_duration": 41000000,
                    },
                },
            )
        if request.url.path.endswith("/embeddings"):
            data = [
                {"index": index, "embedding": _vector(text)}
                for index, text in reversed(list(enumerate(body["input"])))
            ]
            return httpx2.Response(200, json={"model": body["model"], "data": data})
        return httpx2.Response(404, json={"error": "not found"})

    @property
    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def body(self, index: int = -1) -> Any:
        return json.loads(self.requests[index].content)


def _vector(text: str) -> list[float]:
    return [byte / 255 for byte in hashlib.sha256(text.encode()).digest()[:8]]


def language_model(
    transport: httpx2.AsyncBaseTransport, **options: Any
) -> OpenAiCompatLanguageModel:
    arguments: dict[str, Any] = {
        "temperature": DEFAULT_SETTINGS.llm_temperature,
        "timeout": DEFAULT_SETTINGS.llm_timeout.total_seconds(),
        "response_format": DEFAULT_SETTINGS.llm_response_format,
        **options,
    }
    return OpenAiCompatLanguageModel(
        base_url=BASE_URL, model="qwen3", transport=transport, **arguments
    )


def embeddings_for(transport: httpx2.AsyncBaseTransport, **options: Any) -> OpenAiCompatEmbeddings:
    arguments: dict[str, Any] = {
        "timeout": DEFAULT_SETTINGS.embedding_timeout.total_seconds(),
        **options,
    }
    return OpenAiCompatEmbeddings(
        base_url=BASE_URL, model="bge-m3", transport=transport, **arguments
    )


@pytest.fixture
def endpoint() -> SimulatedEndpoint:
    return SimulatedEndpoint()


@pytest.fixture(name="language_model")
def language_model_fixture(endpoint: SimulatedEndpoint) -> OpenAiCompatLanguageModel:
    return language_model(endpoint.transport)


@pytest.fixture
def failing_language_model() -> OpenAiCompatLanguageModel:
    return language_model(answering(503))


@pytest.fixture
def imageless_language_model() -> OpenAiCompatLanguageModel:
    return language_model(SimulatedEndpoint(images=False).transport)


@pytest.fixture
def embeddings(endpoint: SimulatedEndpoint) -> OpenAiCompatEmbeddings:
    return embeddings_for(endpoint.transport)


@pytest.fixture
def failing_embeddings() -> OpenAiCompatEmbeddings:
    return embeddings_for(answering(503))


class TestOpenAiCompatLanguageModel(LanguageModelContract):
    pass


class TestOpenAiCompatEmbeddings(RemoteEmbeddingsContract):
    pass


async def test_sends_a_strict_json_schema_request(endpoint: SimulatedEndpoint) -> None:
    model = language_model(endpoint.transport, api_key="sk-secret", seed=7)
    answer = await model.complete(REQUEST)

    request = endpoint.requests[0]
    assert str(request.url) == BASE_URL + "/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-secret"
    body = endpoint.body()
    assert body["model"] == "qwen3"
    # The fixed form: system, document, task.
    assert body["messages"] == [
        {"role": "system", "content": REQUEST.system},
        {"role": "user", "content": REQUEST.document},
        {"role": "user", "content": REQUEST.task},
    ]
    assert body["temperature"] == 0
    assert body["seed"] == 7
    assert body["stream"] is False
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "contract", "schema": REQUEST.schema, "strict": True},
    }
    assert answer.model == "qwen3:latest"
    assert answer.fingerprint == "fp_ollama"
    # The whole report, also what only some endpoints send (here a duration of Ollama).
    assert answer.usage == {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "total_tokens": 17,
        "eval_duration": 41000000,
    }


async def test_json_object_format_and_no_key(endpoint: SimulatedEndpoint) -> None:
    model = language_model(endpoint.transport, response_format="json_object", temperature=0.3)
    await model.complete(REQUEST)

    assert "authorization" not in endpoint.requests[0].headers
    body = endpoint.body()
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == 0.3
    assert "seed" not in body
    # The schema follows the task: the calls about a document still begin alike.
    schema = json.dumps(REQUEST.schema, ensure_ascii=False, separators=(",", ":"))
    assert [message["content"] for message in body["messages"]] == [
        REQUEST.system,
        REQUEST.document,
        REQUEST.task,
        SCHEMA_MESSAGE + schema,
    ]


async def test_a_note_to_answer_again_comes_last(endpoint: SimulatedEndpoint) -> None:
    again = replace(REQUEST, retry="Your previous answer was not valid.")
    await language_model(endpoint.transport).complete(again)
    await language_model(endpoint.transport, response_format="json_object").complete(again)

    first, second = (json.loads(request.content)["messages"] for request in endpoint.requests)
    assert first[:3] == second[:3]  # system, document, task
    assert first[3:] == [{"role": "user", "content": again.retry}]
    assert second[4:] == [{"role": "user", "content": again.retry}]


async def test_page_images_go_after_the_document_s_text(endpoint: SimulatedEndpoint) -> None:
    second = replace(PAGE, page=2, data=b"\xff\xd8\xff two")
    await language_model(endpoint.transport).complete(replace(REQUEST, images=(PAGE, second)))

    system, document, task = endpoint.body()["messages"]
    assert (system["content"], task["content"]) == (REQUEST.system, REQUEST.task)
    url = "data:image/jpeg;base64,"
    assert document == {
        "role": "user",
        "content": [
            {"type": "text", "text": REQUEST.document},
            {"type": "image_url", "image_url": {"url": url + base64.b64encode(PAGE.data).decode()}},
            {"type": "image_url", "image_url": {"url": url + "/9j/IHR3bw=="}},
        ],
    }


async def test_the_body_of_a_request_is_made_outside_the_event_loop(
    endpoint: SimulatedEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The base64 of the images and the JSON of megabytes are no work for the loop
    # (`.knowledge/process/review-error-classes.md`).
    threads: list[int] = []

    def recorded[**P, T](real: Callable[P, T]) -> Callable[P, T]:
        def record(*args: P.args, **kwargs: P.kwargs) -> T:
            threads.append(threading.get_ident())
            return real(*args, **kwargs)

        return record

    monkeypatch.setattr(client, "_data_url", recorded(client._data_url))
    monkeypatch.setattr(client, "_json", recorded(client._json))
    await language_model(endpoint.transport).complete(replace(REQUEST, images=(PAGE,)))

    assert len(threads) == 2 and threading.get_ident() not in threads
    # The body is the JSON the HTTP client made of it before, and says so.
    (request,) = endpoint.requests
    assert request.headers["Content-Type"] == "application/json"
    assert request.content == httpx2.Request("POST", BASE_URL, json=endpoint.body()).content


async def test_without_a_temperature_the_endpoint_chooses(endpoint: SimulatedEndpoint) -> None:
    await language_model(endpoint.transport, temperature=None).complete(REQUEST)

    assert "temperature" not in endpoint.body()


async def test_the_answer_is_returned_unchecked(endpoint: SimulatedEndpoint) -> None:
    endpoint.content = "not json at all"
    answer = await language_model(endpoint.transport).complete(REQUEST)
    assert answer.content == "not json at all"


async def test_a_missing_content_is_empty_text() -> None:
    message = {"role": "assistant", "content": None, "refusal": "no"}
    answer = await language_model(answering(json={"choices": [{"message": message}]})).complete(
        REQUEST
    )
    assert answer.content == ""
    assert answer.model == "qwen3"
    assert answer.fingerprint is None


async def test_an_answer_without_a_choice_is_unusable() -> None:
    with pytest.raises(LanguageModelError, match="unusable response"):
        await language_model(answering(json={"choices": []})).complete(REQUEST)


async def test_embeddings_request_and_order(endpoint: SimulatedEndpoint) -> None:
    result = await embeddings_for(endpoint.transport, api_key="sk-e").embed(["a", "b"])

    request = endpoint.requests[0]
    assert str(request.url) == BASE_URL + "/embeddings"
    assert request.headers["authorization"] == "Bearer sk-e"
    assert endpoint.body() == {"model": "bge-m3", "input": ["a", "b"]}
    assert result.vectors == [tuple(_vector("a")), tuple(_vector("b"))]


async def test_no_texts_send_no_request(endpoint: SimulatedEndpoint) -> None:
    assert (await embeddings_for(endpoint.transport).embed([])).vectors == []
    assert endpoint.requests == []


@pytest.mark.parametrize(
    "data",
    [
        [{"index": 0, "embedding": [0.1]}],
        [{"index": 0, "embedding": [0.1]}, {"index": 1, "embedding": [0.1, 0.2]}],
        [{"index": 0, "embedding": []}, {"index": 1, "embedding": []}],
        [{"embedding": [0.1]}, {"embedding": [0.2]}],
    ],
)
async def test_unusable_embeddings_are_refused(data: list[dict[str, Any]]) -> None:
    with pytest.raises(EmbeddingsError):
        await embeddings_for(answering(json={"data": data})).embed(["a", "b"])


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://ollama:11434/v1", "ollama:11434"),
        ("https://user:pw@api.example.com/v1", "api.example.com"),
        ("http://[::1]:11434/v1", "[::1]:11434"),
    ],
)
def test_endpoint_names_host_and_port(url: str, expected: str) -> None:
    assert endpoint_of(url) == expected
