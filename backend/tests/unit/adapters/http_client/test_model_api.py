"""What the clients of the models share (`model_api`): the request, how its failures read, and
which errors refuse the images of a request.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

from typing import Any

import httpx2
import pytest

from lekto.adapters.outbound.http_client.model_api import (
    JsonClient,
    refuses_images,
    structured_answer,
)
from lekto.core.domain.errors import ImagesRefusedError, LanguageModelError
from lekto.core.ports.llm import StructuredAnswer, StructuredRequest
from tests.contracts.language_model import REQUEST, WITH_IMAGES
from tests.http_stubs import answering, silent, trickling, unreachable

URL = "https://model.example/v1/answers"
KEY = "sk-secret"


def client(transport: httpx2.AsyncBaseTransport, *, timeout: float = 30) -> JsonClient:
    headers = {"Authorization": f"Bearer {KEY}"}
    return JsonClient(URL, headers, timeout, transport, LanguageModelError)


async def test_posts_the_body_as_json_with_its_headers_and_returns_the_object() -> None:
    seen: list[httpx2.Request] = []
    assert await client(answering(seen=seen, json={"ok": True})).post(b'{"a":1}') == {"ok": True}
    (request,) = seen
    assert (request.method, str(request.url), request.content) == ("POST", URL, b'{"a":1}')
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize(
    ("status", "answer", "message"),
    [
        (400, {"json": {"error": {"message": "no such model"}}}, "HTTP 400: no such model"),
        (500, {"text": "boom\n  boom"}, "HTTP 500: boom boom"),
        (200, {"text": "<html>"}, "the response is not JSON"),
        (200, {"json": [1]}, "the response is not a JSON object"),
    ],
)
async def test_an_answer_it_cannot_use_is_the_client_s_error(
    status: int, answer: dict[str, Any], message: str
) -> None:
    with pytest.raises(LanguageModelError, match=f"^{message}$"):
        await client(answering(status, **answer)).post(b"{}")


async def test_an_endpoint_that_is_not_there_or_does_not_answer() -> None:
    with pytest.raises(LanguageModelError, match=r"^cannot reach model\.example: cannot connect$"):
        await client(unreachable()).post(b"{}")
    with pytest.raises(LanguageModelError, match=r"^no answer within 2\.5 seconds$"):
        await client(silent(), timeout=2.5).post(b"{}")


async def test_the_timeout_limits_the_whole_request() -> None:
    """Not each socket operation: an endpoint that trickles its answer still runs out."""
    asking = client(trickling(), timeout=0.05)
    with pytest.raises(LanguageModelError, match=r"^no answer within 0\.05 seconds$"):
        await asking.post(b"{}")
    await asking.aclose()


async def test_an_error_does_not_show_the_key() -> None:
    with pytest.raises(LanguageModelError) as raised:
        await client(answering(401, json={"error": {"message": "invalid key"}})).post(b"{}")
    assert KEY not in str(raised.value)


# --- the images of a request ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "message"),
    [
        # What endpoints answer when their model takes no images, as their projects report it;
        # the last is Ollama's through LiteLLM.
        (400, "Invalid content type. image_url is only supported by certain models."),
        (
            400,
            "'messages.1' : for 'role:user' the following must be satisfied"
            "[('messages.1.content' : value must be a string)]",
        ),
        (400, "Qwen3ForCausalLM is not a multimodal model"),
        (500, "image input is not supported - hint: you may need to provide the mmproj"),
        (400, "model does not support images"),
        (500, "this model is missing data required for image input"),
        (
            400,
            'litellm.BadRequestError: OllamaException - {"error":"Multimodal data provided, but '
            "model does not support multimodal requests.\"} LiteLLM: model group 'ollama/qwen3:8b' "
            "failed with the error above. No fallback was attempted.",
        ),
        # Too large: the endpoint's words, and a proxy's page.
        (413, "Request exceeds the maximum allowed number of bytes."),
        (413, "<html><head><title>413 Request Entity Too Large</title></head></html>"),
    ],
)
def test_an_error_that_refuses_the_images(status: int, message: str) -> None:
    assert refuses_images(f"HTTP {status}: {message}")


@pytest.mark.parametrize(
    ("status", "message"),
    [
        # Although their words look like it: a model with "vision" or "image" in its name, a
        # text that must be a string elsewhere in the request.
        (503, "overloaded"),
        (429, "Rate limit reached for model `llama-3.2-90b-vision-preview`. Please try again."),
        (404, 'model "llama3.2-vision" not found, try pulling it first'),
        (401, "Incorrect API key provided for deployment qwen-image-understanding"),
        (503, "No deployments available: model group 'gpt-4-vision' is overloaded"),
        (400, "Invalid schema for response_format 'answer': 'name' must be a string"),
        (400, "'messages.3.content' : value must be a string"),
        (400, "This model's maximum context length is 8192 tokens, images included."),
        (400, "temperature: Extra inputs are not permitted"),
        (400, "This model does not support the effort parameter."),
        (429, "Number of request tokens has exceeded your per-minute rate limit"),
        (529, "Overloaded"),
    ],
)
def test_an_error_that_is_none_of_the_images(status: int, message: str) -> None:
    assert not refuses_images(f"HTTP {status}: {message}")


async def asked(request: StructuredRequest, message: str) -> StructuredAnswer:
    transport = answering(400, json={"error": {"message": message}})
    return await structured_answer(client(transport), b"{}", request, model="m", text_of=str)


async def test_only_a_request_with_images_has_them_refused() -> None:
    """Without images such an error is the endpoint's like any other."""
    with pytest.raises(ImagesRefusedError, match=r"^HTTP 400: model does not support images$"):
        await asked(WITH_IMAGES, "model does not support images")
    for request, message in (
        (REQUEST, "model does not support images"),
        (WITH_IMAGES, "out of memory"),
    ):
        with pytest.raises(LanguageModelError, match=f"^HTTP 400: {message}$") as raised:
            await asked(request, message)
        assert not isinstance(raised.value, ImagesRefusedError)
