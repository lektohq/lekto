"""The parts of Anthropic's Messages API that the language model and the vision language model
share: URL, headers, blocks and how an answer is read."""

import base64

import pytest

from lekto.adapters.outbound.http_client import ProtocolError
from lekto.adapters.outbound.http_client.anthropic import (
    VERSION,
    answer_text,
    headers,
    image_block,
    marked,
    messages_url,
    refusal,
)


def test_the_messages_url_lies_below_the_base_url() -> None:
    assert messages_url("https://api.anthropic.com/v1") == "https://api.anthropic.com/v1/messages"
    assert (
        messages_url("http://gateway.example:4000/v1/") == "http://gateway.example:4000/v1/messages"
    )


def test_the_headers_name_the_version_and_the_key_as_a_bearer_token() -> None:
    assert VERSION == "2026-10-21"
    assert headers("sk-test") == {"anthropic-version": VERSION, "Authorization": "Bearer sk-test"}
    assert headers(None) == {"anthropic-version": VERSION}
    assert headers("") == {"anthropic-version": VERSION}


def test_an_image_block_holds_the_bytes_in_base64() -> None:
    block = image_block("image/png", b"\x89PNG")
    assert block == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw=="},
    }
    assert base64.b64decode(block["source"]["data"]) == b"\x89PNG"


def test_a_marked_block_is_a_copy_with_an_ephemeral_mark() -> None:
    block = {"type": "text", "text": "Rechnung"}
    assert marked(block) == {
        "type": "text",
        "text": "Rechnung",
        "cache_control": {"type": "ephemeral"},
    }
    assert "cache_control" not in block


def test_the_text_of_an_answer_joins_its_text_blocks_past_thinking() -> None:
    data = {
        "content": [
            {"type": "thinking", "thinking": "", "signature": "abc"},
            {"type": "text", "text": '{"answer": '},
            {"type": "text", "text": '"ok"}'},
        ]
    }
    assert answer_text(data) == '{"answer": "ok"}'
    assert answer_text({"content": [{"type": "thinking", "thinking": ""}]}) == ""


@pytest.mark.parametrize("data", [{}, {"content": "text"}, {"content": None}])
def test_an_answer_without_a_list_of_blocks_is_unusable(data: dict[str, object]) -> None:
    with pytest.raises(ProtocolError):
        answer_text(data)


def test_a_refusal_names_its_category_if_there_is_one() -> None:
    assert refusal({"stop_reason": "end_turn", "stop_details": None}) is None
    assert refusal({"stop_reason": "max_tokens"}) is None
    refused = {"stop_reason": "refusal", "stop_details": {"type": "refusal", "category": "cyber"}}
    assert refusal(refused) == "the model refused to answer (cyber)"
    unnamed = {"stop_reason": "refusal", "stop_details": {"type": "refusal", "category": None}}
    assert refusal(unnamed) == "the model refused to answer"
    assert refusal({"stop_reason": "refusal"}) == "the model refused to answer"
