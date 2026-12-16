"""The parts of Anthropic's Messages API that the language model and the vision language model
(in OCRmyPDF's process) share: the URL below the base URL (which includes the version path), the
headers of the API version and of the key as a bearer token, a block of an image, the mark that
lets the endpoint cache a prompt's beginning, and the text of an answer or why the model refused.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-model-apis.md`.
"""

import base64
from typing import Any

from lekto.adapters.outbound.http_client import ProtocolError

VERSION = "2026-10-21"
"""The API version (`anthropic-version`): it takes no `temperature`, `top_p` or `top_k`."""


def messages_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/messages"


def headers(api_key: str | None) -> dict[str, str]:
    """The API version, and the key as a bearer token if there is one."""
    found = {"anthropic-version": VERSION}
    if api_key:
        found["Authorization"] = f"Bearer {api_key}"
    return found


def image_block(media_type: str, data: bytes) -> dict[str, Any]:
    """A content block of an image of `media_type`, its bytes in base64."""
    encoded = base64.b64encode(data).decode("ascii")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": encoded},
    }


def marked(block: dict[str, Any]) -> dict[str, Any]:
    """`block` with the mark up to which the endpoint caches the prompt for five minutes
    (`ephemeral`)."""
    return block | {"cache_control": {"type": "ephemeral"}}


def refusal(data: dict[str, Any]) -> str | None:
    """Why the model refused to answer (`stop_reason` `refusal`), with the category its
    classifier names if any; None if it answered."""
    if data.get("stop_reason") != "refusal":
        return None
    details = data.get("stop_details")
    category = details.get("category") if isinstance(details, dict) else None
    return (
        f"the model refused to answer ({category})" if category else "the model refused to answer"
    )


def answer_text(data: dict[str, Any]) -> str:
    """The text of an answer: its `text` blocks, past `thinking` and any other (empty if it has
    none); ProtocolError if the answer has no list of blocks."""
    blocks = data.get("content")
    if not isinstance(blocks, list):
        raise ProtocolError("unusable response")
    return "".join(
        block["text"]
        for block in blocks
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    )
