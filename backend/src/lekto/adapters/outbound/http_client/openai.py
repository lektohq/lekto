"""The parts of the OpenAI API that the language model, the embeddings and the vision language
model (in OCRmyPDF's process) share: the URLs below the base URL (which includes the version
path), the key as a bearer token, and the content of a chat answer."""

from typing import Any

from lekto.adapters.outbound.http_client import ProtocolError


def chat_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/chat/completions"


def embeddings_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/embeddings"


def auth_headers(api_key: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def answer_content(data: dict[str, Any]) -> str:
    """The text of the first choice of a chat answer (empty if it has none); ProtocolError if
    the answer has no choice with a message."""
    try:
        content = data["choices"][0]["message"].get("content")
    except KeyError, IndexError, TypeError, AttributeError:
        raise ProtocolError("unusable response") from None
    return content if isinstance(content, str) else ""
