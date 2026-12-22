"""Contracts of the language model and the embeddings.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

import json
from dataclasses import replace

import pytest

from lekto.core.domain import media_types
from lekto.core.domain.errors import EmbeddingsError, ImagesRefusedError, LanguageModelError
from lekto.core.domain.json_value import JsonObject
from lekto.core.ports.embeddings import Embeddings
from lekto.core.ports.llm import LanguageModel, PageImage, StructuredRequest

SCHEMA: JsonObject = {
    "type": "object",
    "properties": {"answer": {"type": ["string", "null"]}},
    "required": ["answer"],
    "additionalProperties": False,
}
REQUEST = StructuredRequest(
    system="Answer in JSON.",
    document="<doc>Hello</doc>",
    task="Say ok.",
    schema=SCHEMA,
    schema_name="contract",
)
PAGE = PageImage(page=1, data=b"\xff\xd8\xff page", media_type=media_types.JPEG, width=9, height=12)
WITH_IMAGES = replace(REQUEST, images=(PAGE, replace(PAGE, page=2, data=b"\xff\xd8\xff two")))


class LanguageModelContract:
    """Needs the fixtures `language_model`, whose endpoint answers `{"answer": "ok"}`,
    `failing_language_model`, whose endpoint fails, and `imageless_language_model`, whose
    endpoint answers alike but serves a model that takes no images."""

    async def test_answers_with_text_and_the_model(self, language_model: LanguageModel) -> None:
        answer = await language_model.complete(REQUEST)
        assert json.loads(answer.content) == {"answer": "ok"}
        assert answer.model

    async def test_answers_once_more_after_a_note(self, language_model: LanguageModel) -> None:
        again = replace(REQUEST, retry="Your previous answer was not valid. Answer again.")
        answer = await language_model.complete(again)
        assert json.loads(answer.content) == {"answer": "ok"}

    async def test_usage_is_a_json_object(self, language_model: LanguageModel) -> None:
        answer = await language_model.complete(REQUEST)
        assert isinstance(answer.usage, dict)
        json.dumps(answer.usage)

    def test_names_model_and_endpoint(self, language_model: LanguageModel) -> None:
        assert language_model.model
        assert language_model.endpoint
        assert "@" not in language_model.endpoint
        assert "/" not in language_model.endpoint

    async def test_a_failing_endpoint_raises(self, failing_language_model: LanguageModel) -> None:
        with pytest.raises(LanguageModelError):
            await failing_language_model.complete(REQUEST)

    async def test_answers_a_request_with_page_images(self, language_model: LanguageModel) -> None:
        answer = await language_model.complete(WITH_IMAGES)
        assert json.loads(answer.content) == {"answer": "ok"}

    async def test_a_model_that_takes_no_images_refuses_a_request_with_them(
        self, imageless_language_model: LanguageModel
    ) -> None:
        with pytest.raises(ImagesRefusedError):
            await imageless_language_model.complete(WITH_IMAGES)
        # The same request without them is answered.
        answer = await imageless_language_model.complete(REQUEST)
        assert json.loads(answer.content) == {"answer": "ok"}

    async def test_a_failing_endpoint_refuses_no_images(
        self, failing_language_model: LanguageModel
    ) -> None:
        # The error stays the endpoint's.
        with pytest.raises(LanguageModelError) as raised:
            await failing_language_model.complete(WITH_IMAGES)
        assert not isinstance(raised.value, ImagesRefusedError)


class EmbeddingsContract:
    """What every adapter holds. Needs the fixture `embeddings`."""

    async def test_one_vector_per_text(self, embeddings: Embeddings) -> None:
        result = await embeddings.embed(["Rechnung", "Mietvertrag", "Rechnung"])
        assert len(result.vectors) == 3
        assert len({len(vector) for vector in result.vectors}) == 1
        assert result.vectors[0]
        assert all(isinstance(value, float) for value in result.vectors[0])
        assert result.vectors[0] == result.vectors[2]
        assert result.vectors[0] != result.vectors[1]
        assert result.model

    async def test_no_texts_no_vectors(self, embeddings: Embeddings) -> None:
        result = await embeddings.embed([])
        assert result.vectors == []


class RemoteEmbeddingsContract(EmbeddingsContract):
    """What an adapter with an endpoint holds too. Needs the fixture `failing_embeddings`: an
    adapter whose endpoint answers every request with an error."""

    async def test_no_texts_make_no_call(self, failing_embeddings: Embeddings) -> None:
        result = await failing_embeddings.embed([])
        assert result.vectors == []

    async def test_a_failing_endpoint_raises(self, failing_embeddings: Embeddings) -> None:
        with pytest.raises(EmbeddingsError):
            await failing_embeddings.embed(["text"])
