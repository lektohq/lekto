"""The images of a document's first pages in the requests to the language model
(`LEKTO_LLM_PAGE_IMAGES`): after the text, with their rule in the system prompt, kept with the
calls; without them the requests stay as they were, and where the endpoint refuses them the
node asks again without
(`.knowledge/decisions/2026-12-04-vlm-read-and-page-images.md`)."""

import json
import logging

import pytest

from lekto.adapters.outbound.memory import FakeLanguageModel, FakePageRenderer
from lekto.adapters.outbound.memory.language_model import NO_IMAGES
from lekto.adapters.outbound.memory.processing import FAKE_JPEG, FAKE_WEBP
from lekto.core.domain.documents import Document
from lekto.core.domain.exchanges import SentImage, exchanges_from_json
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.llm import StructuredRequest
from lekto.core.ports.pages import PAGE_MEDIA_TYPE
from lekto.core.services.classification import nodes
from lekto.core.services.classification.nodes import IMAGES, IMAGES_REFUSED, FieldsNode
from lekto.core.services.classification.prompts import (
    FACTS_SCHEMA,
    IMAGES_PROMPT,
    SYSTEM,
    SYSTEM_WITH_IMAGES,
)
from lekto.core.services.objects import exchanges_key, page_key
from lekto.core.services.pipeline import MetadataResult
from tests.unit.services.classification_support import (
    INVOICE,
    ModelSignal,
    document_with,
    extraction,
    model,
    policy_with,
    proposal,
    seed,
)
from tests.unit.services.support import World

# An A4 page of 1200 x 1697 pixels at no more than 1.15 megapixels.
SCALED = {"width": 901, "height": 1275}


async def with_pages(world: World, document: Document, count: int, stored: int) -> Document:
    """`document` with `count` pages, of which the pages node stored the first `stored`."""
    document.page_count = count
    async with world.uow() as uow:
        await uow.documents.update(document)
        await uow.commit()
    for number in range(1, stored + 1):
        await world.object_store.put(
            page_key(document.id, number), FAKE_WEBP, content_type=PAGE_MEDIA_TYPE
        )
    return document


def signal(world: World, fake: FakeLanguageModel, images: int) -> ModelSignal:
    return ModelSignal(
        world.uow,
        world.object_store,
        fake,
        world.clock,
        policy_with(page_images=images),
        zone=world.zone,
        pages=FakePageRenderer(),
    )


def refusing(answer: JsonObject) -> FakeLanguageModel:
    """A model that takes no images; it answers without them."""

    def respond(request: StructuredRequest) -> JsonObject | str:
        return {"facts": []} if request.schema_name == FACTS_SCHEMA else answer

    return FakeLanguageModel(respond, takes_images=False)


async def test_without_page_images_the_requests_stay_as_they_were(world: World) -> None:
    await seed(world)
    document = await with_pages(world, await document_with(world), count=3, stored=3)
    fake = model(proposal())
    result = await signal(world, fake, images=0).run(document)
    assert result.outcome is Outcome.OK
    assert [(request.system, request.images) for request in fake.requests] == [(SYSTEM, ())] * 2
    assert IMAGES not in result.input


async def test_the_first_pages_go_after_the_text_in_every_request(world: World) -> None:
    await seed(world)
    document = await with_pages(world, await document_with(world), count=3, stored=3)
    fake = model(proposal())
    result = await signal(world, fake, images=2).run(document)
    assert result.outcome is Outcome.OK
    propose, facts = fake.requests
    for request in (propose, facts):
        assert request.system == SYSTEM_WITH_IMAGES
        assert [image.data for image in request.images] == [FAKE_JPEG + b"1", FAKE_JPEG + b"2"]
    # Both requests begin alike: the endpoint may cache the document with its images.
    assert (propose.document, propose.images) == (facts.document, facts.images)
    pages = [{"page": 1, **SCALED}, {"page": 2, **SCALED}]
    assert result.input[IMAGES] == {"prompt": IMAGES_PROMPT, "pages": pages}
    stored = await world.object_store.get(exchanges_key(document.id, Node.SIGNAL_LLM))
    (run,) = exchanges_from_json(json.loads(stored))
    for call in run.calls:
        assert call.system == SYSTEM_WITH_IMAGES
        assert call.images == tuple(SentImage(**page) for page in pages)


async def test_no_more_pages_than_the_document_has_nor_those_not_rendered(world: World) -> None:
    await seed(world)
    one = await with_pages(world, await document_with(world), count=1, stored=1)
    fake = model(proposal())
    await signal(world, fake, images=2).run(one)
    assert [image.page for image in fake.requests[0].images] == [1]

    # The pages node stored only the first of two pages: the request goes with it.
    two = await with_pages(world, await document_with(world, INVOICE + " "), count=2, stored=1)
    fake = model(proposal())
    await signal(world, fake, images=2).run(two)
    assert [image.page for image in fake.requests[0].images] == [1]

    # Before the pages node ran: none, and the rule of the images does not go either.
    none = await document_with(world, INVOICE + "  ")
    fake = model(proposal())
    await signal(world, fake, images=2).run(none)
    assert [(request.system, request.images) for request in fake.requests] == [(SYSTEM, ())] * 2


async def test_a_page_image_that_cannot_be_read_ends_them(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    await seed(world)
    document = await with_pages(world, await document_with(world), count=3, stored=3)
    await world.object_store.put(
        page_key(document.id, 2), b"no image", content_type=PAGE_MEDIA_TYPE
    )
    fake = model(proposal())
    with caplog.at_level(logging.WARNING, logger=nodes.__name__):
        result = await signal(world, fake, images=3).run(document)
    # The requests go with the page before it, not with the one after: the first pages.
    assert result.outcome is Outcome.OK
    assert [[image.page for image in request.images] for request in fake.requests] == [[1]] * 2
    assert result.input[IMAGES] == {"prompt": IMAGES_PROMPT, "pages": [{"page": 1, **SCALED}]}
    (warning,) = caplog.records
    assert warning.getMessage().startswith("the image of page 2 does not go to the model: ")
    assert warning.__dict__["document_id"] == str(document.id)


async def test_where_the_endpoint_refuses_the_images_the_node_asks_without(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    await seed(world)
    document = await with_pages(world, await document_with(world), count=2, stored=2)
    fake = refusing(proposal())
    with caplog.at_level(logging.WARNING, logger=nodes.__name__):
        result = await signal(world, fake, images=2).run(document)
    assert result.outcome is Outcome.OK
    # Once for the node, and with the document: an endpoint that takes no images says so for
    # every document.
    (warning,) = caplog.records
    assert warning.getMessage() == f"the endpoint refused the page images: {NO_IMAGES}"
    assert warning.__dict__["document_id"] == str(document.id)
    refused, propose, facts = fake.requests
    assert len(refused.images) == 2
    # The same request without them, and the facts without trying them again.
    assert (propose.system, propose.images, propose.task) == (SYSTEM, (), refused.task)
    assert (facts.system, facts.images, facts.schema_name) == (SYSTEM, (), FACTS_SCHEMA)
    assert result.reasons == (because(ReasonCode.PAGE_IMAGES_REFUSED, detail=NO_IMAGES),)
    assert result.output[IMAGES_REFUSED] == NO_IMAGES
    stored = await world.object_store.get(exchanges_key(document.id, Node.SIGNAL_LLM))
    (run,) = exchanges_from_json(json.loads(stored))
    assert [call.images for call in run.calls] == [(), ()]


async def test_the_fields_node_sends_them_too(world: World) -> None:
    seeded = await seed(world)
    document = await document_with(world, INVOICE, seeded.types["Rechnung"])
    document = await with_pages(world, document, count=1, stored=1)

    def node(fake: FakeLanguageModel) -> FieldsNode:
        policy = policy_with(page_images=1)
        pages = FakePageRenderer()
        return FieldsNode(
            world.uow, world.object_store, fake, world.clock, policy, zone=world.zone, pages=pages
        )

    fake = model(extraction())
    result = await node(fake).run(document)
    assert isinstance(result, MetadataResult)
    (request,) = fake.requests
    assert [image.page for image in request.images] == [1]
    assert result.result.input[IMAGES] == {
        "prompt": IMAGES_PROMPT,
        "pages": [{"page": 1, **SCALED}],
    }

    fake = refusing(extraction())
    result = await node(fake).run(document)
    assert isinstance(result, MetadataResult)
    assert [len(request.images) for request in fake.requests] == [1, 0]
    told: NodeResult = result.result
    assert because(ReasonCode.PAGE_IMAGES_REFUSED, detail=NO_IMAGES) in told.reasons
