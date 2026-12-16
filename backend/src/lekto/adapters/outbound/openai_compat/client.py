"""OpenAI-compatible chat completions and embeddings over httpx2.

Works with Ollama (`http://host:11434/v1`) and cloud providers that follow the OpenAI API. The
base URL includes the version path; `/chat/completions` and `/embeddings` are appended
(`http_client.openai`).

- One client per adapter keeps its connections; the composition closes it (`aclose`).
- `timeout` limits a whole request, from sending to the last byte of the answer.
- Messages in a fixed form (the port): `messages[0]` the system prompt, `messages[1]` the
  document, `messages[2]` the task, as the person's (`user`); after an answer that did not fit,
  the note to answer again last. Page images go in the document's message after its text, as
  parts of it (`image_url` with a data URL); without them the message is its text alone.
- An endpoint whose model takes no images answers a request with them with an error that names
  them, each provider in its own words (`http_client.model_api`). It raises
  ImagesRefusedError; the core asks again without them. So does a request with images that the
  endpoint, or a proxy before it, finds too large (HTTP 413).
- No cache marks.
- Structured output: `response_format` `json_schema` (strict) by default; `json_object` for
  providers that only promise JSON, with the schema as a message after the task (the answer
  must have its form). The answer is not checked here (see the port).
- The body of a chat request is made in a thread.
- No retries of its own: failures raise, and the pipeline's retry policy repeats the node.
- Neither the API key nor document content is logged; errors carry the HTTP status and a short
  excerpt of the provider's message.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-services.md`.
"""

import asyncio
import base64
import json
import logging
from collections.abc import Sequence
from typing import Any, Literal

import httpx2

from lekto.adapters.outbound.http_client import ProtocolError, endpoint_of
from lekto.adapters.outbound.http_client.model_api import JsonClient, json_body, refuses_images
from lekto.adapters.outbound.http_client.openai import (
    answer_content,
    auth_headers,
    chat_url,
    embeddings_url,
)
from lekto.core.domain.errors import EmbeddingsError, ImagesRefusedError, LanguageModelError
from lekto.core.ports.embeddings import EmbeddingResult, Embeddings
from lekto.core.ports.llm import SCHEMA_MESSAGE as SCHEMA_MESSAGE
from lekto.core.ports.llm import LanguageModel, PageImage, StructuredAnswer, StructuredRequest

log = logging.getLogger(__name__)

type ResponseFormat = Literal["json_schema", "json_object"]

_json = json_body
"""The bytes of a request's body, a name of this module so that a test can watch where it
runs."""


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
        """`temperature` None leaves it to the endpoint; `timeout` in seconds. The composition
        takes them from the settings. `transport` replaces the network in tests."""
        self._model = model
        self._temperature = temperature
        self._seed = seed
        self._format = response_format
        self._endpoint = endpoint_of(base_url)
        self._client = JsonClient(
            chat_url(base_url), auth_headers(api_key), timeout, transport, LanguageModelError
        )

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
            if request.images and refuses_images(str(error)):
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
        self._client = JsonClient(
            embeddings_url(base_url), auth_headers(api_key), timeout, transport, EmbeddingsError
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


def _data_url(image: PageImage) -> str:
    return f"data:{image.media_type};base64,{base64.b64encode(image.data).decode('ascii')}"


def _optional_text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
