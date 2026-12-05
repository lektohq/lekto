"""OpenAI-compatible chat completions and embeddings over httpx2.

Works with Ollama (`http://host:11434/v1`) and cloud providers that follow the OpenAI API. The
base URL includes the version path; `/chat/completions` and `/embeddings` are appended
(`http_client.openai`).

- One client per adapter keeps its connections; the composition closes it (`aclose`).
- `timeout` limits a whole request, from sending to the last byte of the answer.
- Messages in a fixed form (the port): `messages[0]` the system prompt, `messages[1]` the
  document, `messages[2]` the task, as the person's (`user`); after an answer that did not fit,
  the note to answer again last. Page images go in the document's message after its text, as
  parts of it (`image_url` with a data URL); without them the message is its text alone, as
  before.
- An endpoint whose model takes no images answers a request with them with an error that names
  them, each provider in its own words (`_REFUSES_IMAGES`): OpenAI "image_url is only supported
  by certain models", Groq "messages.1.content … must be a string", vLLM "is not a multimodal
  model", llama.cpp "image input is not supported" (load an `mmproj`), Ollama "does not support
  images", "missing data required for image input" or "model does not support multimodal
  requests" (seen through LiteLLM, which passes the provider's words on in a 400). It raises
  ImagesRefusedError, so that the core asks again without them. Only these words count: any
  other error stays the endpoint's, also one that names a model with "vision" in its name (a
  provider with words of its own gets them here).
- A request with images that the endpoint, or a proxy before it, finds too large (HTTP 413)
  counts as refused in the same way (Tobi, 04.12.2026): the images made it large (nginx takes
  1 MB unless set otherwise), and every document would fail on it. Without images a 413 is
  the endpoint's error like any other.
- No cache marks: a proxy sets them (LiteLLM's `cache_control_injection_points` by role or
  index), Ollama and Groq cache a shared beginning themselves.
- Structured output: `response_format` `json_schema` (strict) by default; `json_object` for
  providers that only promise JSON, with the schema as a message after the task (the answer
  must have its form; some providers put a `json_schema` before the system prompt, so a schema
  that differs from call to call shares no beginning). The answer is not checked here (see the
  port).
- The body of a chat request is made in a thread: the base64 of its page images and its JSON
  are megabytes with ten of them, and a node sends them with each of its calls.
- No retries of its own: failures raise, and the pipeline's retry policy repeats the node.
- Neither the API key nor document content is logged; errors carry the HTTP status and a short
  excerpt of the provider's message.
"""

import asyncio
import base64
import json
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal

import httpx2

from lekto.adapters.outbound.http_client import endpoint_of
from lekto.adapters.outbound.http_client.openai import (
    ProtocolError,
    answer_content,
    auth_headers,
    chat_url,
    embeddings_url,
    response_object,
)
from lekto.core.domain.errors import EmbeddingsError, ImagesRefusedError, LanguageModelError
from lekto.core.ports.embeddings import EmbeddingResult, Embeddings
from lekto.core.ports.llm import LanguageModel, PageImage, StructuredAnswer, StructuredRequest

log = logging.getLogger(__name__)

type ResponseFormat = Literal["json_schema", "json_object"]

SCHEMA_MESSAGE = "The answer is one JSON object with this JSON Schema:\n"
"""Before the schema, in a message of its own, where the endpoint only promises JSON."""

_REFUSES_IMAGES = re.compile(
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
docstring. A word like "image" or "vision" alone says nothing: a rate limit or a missing model
names the model, and that name may hold it."""

_TOO_LARGE = re.compile(r"^HTTP 413\b")
"""An error answer to a request the endpoint, or a proxy before it, finds too large: to one
with images a refusal of them too (module docstring)."""


class OpenAiCompatLanguageModel(LanguageModel):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        temperature: float | None,
        seed: int | None = None,
        timeout: float,
        response_format: ResponseFormat,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """`temperature` None leaves it to the endpoint (some models reject one); `timeout` in
        seconds. The composition takes them from the settings. `transport` replaces the
        network in tests."""
        self._model = model
        self._temperature = temperature
        self._seed = seed
        self._format = response_format
        self._endpoint = endpoint_of(base_url)
        self._client = _Client(chat_url(base_url), api_key, timeout, transport, LanguageModelError)

    @property
    def model(self) -> str:
        return self._model

    @property
    def endpoint(self) -> str:
        return self._endpoint

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(self, request: StructuredRequest) -> StructuredAnswer:
        body = await asyncio.to_thread(self._body, request)
        try:
            data = await self._client.post(body)
        except LanguageModelError as error:
            if request.images and _refuses_images(str(error)):
                raise ImagesRefusedError(str(error)) from None
            raise
        try:
            content = answer_content(data)
        except ProtocolError:
            raise LanguageModelError("the language model sent an unusable response") from None
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        return StructuredAnswer(
            content=content,
            model=str(data.get("model") or self._model),
            fingerprint=_optional_text(data.get("system_fingerprint")),
            usage=usage,
        )

    def _body(self, request: StructuredRequest) -> bytes:
        """The body of the chat request for `request` (blocking)."""
        body: dict[str, Any] = {
            "model": self._model,
            "messages": self._messages(request),
            "stream": False,
            "response_format": self._response_format(request),
        }
        if self._temperature is not None:
            body["temperature"] = self._temperature
        if self._seed is not None:
            body["seed"] = self._seed
        return _json(body)

    def _messages(self, request: StructuredRequest) -> list[dict[str, Any]]:
        document: str | list[dict[str, Any]] = request.document
        if request.images:
            document = [
                {"type": "text", "text": request.document},
                *(
                    {"type": "image_url", "image_url": {"url": _data_url(image)}}
                    for image in request.images
                ),
            ]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": request.system},
            {"role": "user", "content": document},
            {"role": "user", "content": request.task},
        ]
        if self._format == "json_object":
            schema = json.dumps(request.schema, ensure_ascii=False, separators=(",", ":"))
            messages.append({"role": "user", "content": SCHEMA_MESSAGE + schema})
        if request.retry is not None:
            messages.append({"role": "user", "content": request.retry})
        return messages

    def _response_format(self, request: StructuredRequest) -> dict[str, Any]:
        if self._format == "json_object":
            return {"type": "json_object"}
        return {
            "type": "json_schema",
            "json_schema": {"name": request.schema_name, "schema": request.schema, "strict": True},
        }


class OpenAiCompatEmbeddings(Embeddings):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """`timeout` in seconds, from the settings. `transport` replaces the network in
        tests."""
        self._model = model
        self._client = _Client(
            embeddings_url(base_url), api_key, timeout, transport, EmbeddingsError
        )

    @property
    def model(self) -> str:
        return self._model

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(vectors=[], model=self._model)
        data = await self._client.post(_json({"model": self._model, "input": list(texts)}))
        try:
            items = sorted(data["data"], key=lambda item: int(item["index"]))
            vectors = [tuple(float(value) for value in item["embedding"]) for item in items]
        except KeyError, TypeError, ValueError:
            raise EmbeddingsError("the embedding model sent an unusable response") from None
        if [int(item["index"]) for item in items] != list(range(len(texts))):
            raise EmbeddingsError(f"expected {len(texts)} vectors, got {len(vectors)}")
        if len({len(vector) for vector in vectors}) != 1 or not vectors[0]:
            raise EmbeddingsError("the embedding model sent vectors of different length")
        return EmbeddingResult(vectors=vectors, model=str(data.get("model") or self._model))


class _Client:
    """POSTs JSON (`_json`) to one URL of an endpoint and returns the JSON object of the answer;
    `error` for anything else."""

    def __init__(
        self,
        url: str,
        api_key: str | None,
        timeout: float,
        transport: httpx2.AsyncBaseTransport | None,
        error: type[LanguageModelError] | type[EmbeddingsError],
    ) -> None:
        self._url = url
        self._timeout = timeout
        self._error = error
        self._client = httpx2.AsyncClient(
            transport=transport,
            timeout=timeout,
            headers={"Content-Type": "application/json"} | auth_headers(api_key),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def post(self, body: bytes) -> dict[str, Any]:
        try:
            async with asyncio.timeout(self._timeout):
                response = await self._client.post(self._url, content=body)
        except TimeoutError, httpx2.TimeoutException:
            raise self._error(f"no answer within {self._timeout:g} seconds") from None
        except httpx2.HTTPError as failure:
            endpoint = endpoint_of(self._url)
            raise self._error(f"cannot reach {endpoint}: {type(failure).__name__}") from None
        try:
            return response_object(response)
        except ProtocolError as problem:
            raise self._error(str(problem)) from None


def _refuses_images(error: str) -> bool:
    """Whether an error answer to a request with images refuses them: in the endpoint's own
    words, or as too large."""
    return bool(_REFUSES_IMAGES.match(error) or _TOO_LARGE.match(error))


def _json(body: dict[str, Any]) -> bytes:
    """`body` as the JSON of a request, in the bytes the HTTP client makes of it."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _data_url(image: PageImage) -> str:
    return f"data:{image.media_type};base64,{base64.b64encode(image.data).decode('ascii')}"


def _optional_text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
