"""Anthropic's Messages API (`POST /messages`) over httpx2, directly or through a gateway that
serves it.

The base URL includes the version path (`https://api.anthropic.com/v1`); `/messages` is appended
(`http_client.anthropic`). The key goes as a bearer token, with the API version `2026-10-21`.

- One client per adapter keeps its connections; the composition closes it (`aclose`).
- `timeout` limits a whole request, from sending to the last byte of the answer.
- The request in a fixed form (the port): the system prompt in `system`; then, as the person's
  messages (`user`), the document, the task, the schema (`SCHEMA_MESSAGE`) and, after an answer
  that did not fit, the note to answer again. Page images go in the document's message after its
  text, as image blocks. The last block of the document's message carries the one cache mark
  (`ephemeral`): the calls about one document read system prompt and document from the cache.
- No `temperature`, `top_p` or `seed` (the API version takes none) and no `output_config.format`:
  the schema stands in its message. `effort` goes in `output_config` only where it is set;
  `max_tokens` is `MAX_TOKENS`.
- The answer is the text of its `text` blocks, past `thinking`. One cut off at `max_tokens` is
  returned as it is: the core finds it does not fit and asks once more. A refusal of the model
  (`stop_reason` `refusal`) raises LanguageModelError with its category.
- A request with images that the endpoint refuses in the words of `http_client.model_api`, or
  finds too large (HTTP 413), raises ImagesRefusedError; the core asks again without them.
- The body is made in a thread. No retries of its own: failures raise, and the pipeline's retry
  policy repeats the node.
- Neither the API key nor document content is logged; errors carry the HTTP status and a short
  excerpt of the provider's message.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-model-apis.md`.
"""

import asyncio
import json
from typing import Any, Literal

import httpx2

from lekto.adapters.outbound.http_client import ProtocolError, endpoint_of
from lekto.adapters.outbound.http_client.anthropic import (
    answer_text,
    headers,
    image_block,
    marked,
    messages_url,
    refusal,
)
from lekto.adapters.outbound.http_client.model_api import JsonClient, json_body, refuses_images
from lekto.core.domain.errors import ImagesRefusedError, LanguageModelError
from lekto.core.ports.llm import (
    SCHEMA_MESSAGE,
    LanguageModel,
    StructuredAnswer,
    StructuredRequest,
)

type Effort = Literal["low", "medium", "high", "xhigh", "max"]

MAX_TOKENS = 16_000
"""Of an answer, thinking included."""


class AnthropicLanguageModel(LanguageModel):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        effort: Effort | None = None,
        timeout: float,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """`effort` None leaves it to the model; `timeout` in seconds. The composition takes them
        from the settings. `transport` replaces the network in tests."""
        self._model = model
        self._effort = effort
        self._endpoint = endpoint_of(base_url)
        self._client = JsonClient(
            messages_url(base_url), headers(api_key), timeout, transport, LanguageModelError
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
        refused = refusal(data)
        if refused is not None:
            raise LanguageModelError(refused)
        try:
            content = answer_text(data)
        except ProtocolError:
            raise LanguageModelError("the language model sent an unusable response") from None
        usage = data.get("usage")
        return StructuredAnswer(
            content=content,
            model=str(data.get("model") or self._model),
            usage=usage if isinstance(usage, dict) else {},
        )

    def _body(self, request: StructuredRequest) -> bytes:
        """The body of the request for `request` (blocking)."""
        body: dict[str, Any] = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "system": request.system,
            "messages": _messages(request),
        }
        if self._effort is not None:
            body["output_config"] = {"effort": self._effort}
        return json_body(body)


def _messages(request: StructuredRequest) -> list[dict[str, Any]]:
    document: list[dict[str, Any]] = [
        {"type": "text", "text": request.document},
        *(image_block(image.media_type, image.data) for image in request.images),
    ]
    document[-1] = marked(document[-1])
    schema = json.dumps(request.schema, ensure_ascii=False, separators=(",", ":"))
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": document},
        {"role": "user", "content": request.task},
        {"role": "user", "content": SCHEMA_MESSAGE + schema},
    ]
    if request.retry is not None:
        messages.append({"role": "user", "content": request.retry})
    return messages
