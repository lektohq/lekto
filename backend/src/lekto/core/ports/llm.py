"""Language model: one structured request, one answer.

First adapter: OpenAI-compatible API (Ollama locally, or a cloud provider). The answer is
returned as text; checking it against the schema is the core's job, because providers enforce
schemas with different reliability.

A request has a fixed form, so that calls about one document begin alike and an endpoint can
cache what they share (prompt caching; Lekto sets no cache marks, a proxy such as LiteLLM may):
the system prompt, the same for every call; the document, its text and the images of its first
pages if any (`LEKTO_LLM_PAGE_IMAGES`); the task, what this call wants; and after an answer
that did not fit, the note to answer again.
"""

import math
from dataclasses import dataclass, field
from typing import Protocol

from lekto.core.domain.json_value import JsonObject

MODEL_IMAGE_PIXELS = 1_150_000
MODEL_IMAGE_EDGE = 1568
"""Pixels, and pixels of its long edge, of a page image that goes to a model at most: what
Claude looks at, so that the service does not scale it once more. The one source for the page
images of the language model's requests and for those the vision model reads
(`ocrmypdf.vision`); `model_image_size` applies them."""


def model_image_size(width: int, height: int) -> tuple[int, int]:
    """The size at which an image of `width` by `height` pixels goes to a model: its own within
    `MODEL_IMAGE_PIXELS` and `MODEL_IMAGE_EDGE`, else scaled down to both in its proportions
    (A4 at 1200 pixels across: 901 by 1275; a receipt five times as high as wide: 313 by
    1567)."""
    factor = min(
        1.0,
        math.sqrt(MODEL_IMAGE_PIXELS / (width * height)),
        MODEL_IMAGE_EDGE / max(width, height),
    )
    if factor >= 1.0:
        return width, height
    return max(1, math.floor(width * factor)), max(1, math.floor(height * factor))


@dataclass(frozen=True, kw_only=True)
class PageImage:
    """An image of a page of the document as it goes to the model (`PageRenderer.model_image`):
    `data` encoded as `media_type`, `width` by `height` pixels."""

    page: int
    data: bytes
    media_type: str
    width: int
    height: int


@dataclass(frozen=True, kw_only=True)
class StructuredRequest:
    """The system prompt, the document and the task, each a message in this order, and the JSON
    Schema the answer must follow. `document` is the document's text in its markers, from the
    person's side, never in the system prompt (it is untrusted); `images` go in its message
    after the text, in their order. `retry`: after an answer that did not fit, what was wrong
    with it; it comes last, so the calls before share the beginning."""

    system: str
    document: str
    task: str
    schema: JsonObject
    schema_name: str  # letters, digits, `_` and `-`; some providers require a name
    retry: str | None = None
    images: tuple[PageImage, ...] = ()


@dataclass(frozen=True, kw_only=True)
class StructuredAnswer:
    content: str  # the model's text; expected to be JSON, not checked
    model: str  # the model as the endpoint reports it
    fingerprint: str | None = None  # the endpoint's system fingerprint, if any
    # The endpoint's usage report as it sent it: the token counts, and with some endpoints
    # (Ollama through OpenWebUI) durations and speeds; empty if it sent none.
    usage: JsonObject = field(default_factory=dict)


class LanguageModel(Protocol):
    @property
    def model(self) -> str:
        """The configured model name."""
        ...

    @property
    def endpoint(self) -> str:
        """Where document content is sent (host and port, no credentials), for the log."""
        ...

    async def complete(self, request: StructuredRequest) -> StructuredAnswer:
        """Ask the model. Deterministic as far as the endpoint allows (configured temperature,
        seed). LanguageModelError if the endpoint cannot be reached, times out or answers with
        an error; ImagesRefusedError if it refused the request's images."""
        ...
