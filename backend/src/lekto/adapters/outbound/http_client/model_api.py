"""What the adapters of model endpoints share (`openai_compat`, `anthropic`): the POST of a JSON
body with a time limit for the whole request (`JsonClient`), the bytes of such a body
(`json_body`), what an answer says of itself (`model_of`, `usage_of`), a language model's
answer to a request (`structured_answer`), and whether an error answer to a request with page
images refuses them (`refuses_images`).

An endpoint whose model takes no images answers a request with them with an error that names
them, each provider in its own words (`REFUSES_IMAGES`): OpenAI "image_url is only supported by
certain models", Groq "messages.1.content … must be a string", vLLM "is not a multimodal model",
llama.cpp "image input is not supported" (load an `mmproj`), Ollama "does not support images",
"missing data required for image input" or "model does not support multimodal requests" (seen
through LiteLLM, which passes the provider's words on in a 400). Only these words count: any
other error stays the endpoint's, also one that names a model with "vision" in its name (a
provider with words of its own gets them here). A request with images that the endpoint, or a
proxy before it, finds too large (HTTP 413) counts as refused in the same way; without images a
413 is the endpoint's error like any other.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-model-apis.md`.
"""

import asyncio
import json
import re
from collections.abc import Callable, Mapping
from typing import Any

import httpx2

from lekto.adapters.outbound.http_client import (
    ProtocolError,
    async_client,
    endpoint_of,
    failure_text,
    response_object,
)
from lekto.core.domain.errors import ImagesRefusedError, LanguageModelError
from lekto.core.ports.llm import SCHEMA_MESSAGE, StructuredAnswer, StructuredRequest

REFUSES_IMAGES = re.compile(
    r"^HTTP [45]\d\d: .*(?:"
    r"image_url is only supported"  # OpenAI
    r"|messages\.1\.content\W+value must be a string"  # Groq
    r"|is not a multimodal model"  # vLLM
    r"|image input is not supported"  # llama.cpp
    r"|does not support images"  # Ollama
    r"|required for image input"  # Ollama
    r"|does not support multimodal"  # Ollama through LiteLLM
    r")",
    re.IGNORECASE | re.DOTALL,
)
"""An error answer to a request with images that refuses them, in the words of the module
docstring; a word like "image" or "vision" alone does not count."""

_TOO_LARGE = re.compile(r"^HTTP 413\b")
"""An error answer to a request the endpoint, or a proxy before it, finds too large: to one
with images a refusal of them too (module docstring)."""


def refuses_images(error: str) -> bool:
    """Whether an error answer to a request with images refuses them: in the endpoint's own
    words, or as too large."""
    return bool(REFUSES_IMAGES.match(error) or _TOO_LARGE.match(error))


def json_body(body: dict[str, Any]) -> bytes:
    """`body` as the JSON of a request, in the bytes the HTTP client makes of it."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def model_of(data: dict[str, Any], configured: str) -> str:
    """The model the endpoint names in its answer, else the configured one."""
    return str(data.get("model") or configured)


def usage_of(data: dict[str, Any]) -> dict[str, Any]:
    """The endpoint's usage report as it sent it; empty if it sent none."""
    usage = data.get("usage")
    return usage if isinstance(usage, dict) else {}


def schema_message(request: StructuredRequest) -> str:
    """The schema of the answer as a message of its own (`SCHEMA_MESSAGE`)."""
    return SCHEMA_MESSAGE + json.dumps(request.schema, ensure_ascii=False, separators=(",", ":"))


class JsonClient:
    """POSTs a JSON body (`json_body`) to one URL of an endpoint, with `headers`, and returns the
    JSON object of the answer; `error` for anything else, with the HTTP status and the provider's
    message, never the key. `timeout` limits the whole request, from connecting (at most
    `CONNECT_TIMEOUT`) to the last byte of the answer. It goes through the environment's proxy."""

    def __init__(
        self,
        url: str,
        headers: Mapping[str, str],
        timeout: float,
        transport: httpx2.AsyncBaseTransport | None,
        error: type[Exception],
    ) -> None:
        self._url = url
        self._timeout = timeout
        self._error = error
        self._client = async_client(
            timeout,
            transport,
            proxy=True,
            headers={"Content-Type": "application/json", **headers},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def post(self, body: bytes) -> dict[str, Any]:
        try:
            async with asyncio.timeout(self._timeout):
                response = await self._client.post(self._url, content=body)
        except httpx2.ConnectTimeout as failure:  # long before `timeout`
            raise self._error(failure_text(failure, endpoint_of(self._url))) from None
        except TimeoutError, httpx2.TimeoutException:
            raise self._error(f"no answer within {self._timeout:g} seconds") from None
        except httpx2.HTTPError as failure:
            raise self._error(failure_text(failure, endpoint_of(self._url))) from None
        try:
            return response_object(response)
        except ProtocolError as problem:
            raise self._error(str(problem)) from None


async def structured_answer(
    client: JsonClient,
    body: bytes,
    request: StructuredRequest,
    *,
    model: str,
    text_of: Callable[[dict[str, Any]], str],
) -> StructuredAnswer:
    """The answer of the language model behind `client` to `body`, the form of `request` its API
    takes; `text_of` reads the model's text from it (ProtocolError where it has none). Raises as
    the port says (`LanguageModel.complete`); `client` raises LanguageModelError."""
    try:
        data = await client.post(body)
    except LanguageModelError as error:
        if request.images and refuses_images(str(error)):
            raise ImagesRefusedError(str(error)) from None
        raise
    try:
        content = text_of(data)
    except ProtocolError:
        raise LanguageModelError("the language model sent an unusable response") from None
    fingerprint = data.get("system_fingerprint")
    return StructuredAnswer(
        content=content,
        model=model_of(data, model),
        fingerprint=fingerprint if isinstance(fingerprint, str) and fingerprint else None,
        usage=usage_of(data),
    )
