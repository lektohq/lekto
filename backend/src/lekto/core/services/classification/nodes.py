"""The nodes that understand a document: the language model's signal, the judge and the
fields node.

A node that asks the language model checks the answer's structure and asks once more if it
does not fit; a second unfit answer fails the node (red). An unreachable model raises, so the
pipeline retries the node. Every value is then checked against facts (`FieldCheck`): the
confidence comes from what the text shows, what the master data holds and what the other
signals say, never from the model's own judgement. Values that pass are applied to the
document; uncertain ones are only proposed, and the node is uncertain (the document waits in
the inbox).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-classification.md`.
"""

import asyncio
import json
import logging
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import MappingProxyType
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import (
    CHECKS,
    DOCUMENT_DATE,
    PERSON_PUBLIC,
    PERSON_STRENGTH,
    PERSON_USER,
    PERSONS,
    TITLE,
    FieldCheck,
    checks_of,
    checks_to_json,
    field_key,
    node_reasons,
)
from lekto.core.domain.document_facts import ReadFact, quote_reason
from lekto.core.domain.documents import UNSET, Document, DocumentChanges, Unset
from lekto.core.domain.errors import (
    ImagesRefusedError,
    LanguageModelError,
    NotFoundError,
    UnprocessableDocumentError,
    ValidationError,
)
from lekto.core.domain.evidence import (
    DocumentText,
    read_amount,
    read_date,
    read_number,
    read_period,
    truth_value,
)
from lekto.core.domain.exchanges import TOKENS, ModelCall, SentImage, retry_note, tokens_of
from lekto.core.domain.facts import Strength
from lekto.core.domain.fields import (
    FieldDefinition,
    FieldType,
    FieldValue,
    Money,
    Url,
    field_from_json,
    field_to_json,
)
from lekto.core.domain.holders import ReadHolder
from lekto.core.domain.identifiers import (
    MODEL_HOLDER_KINDS,
    Key,
    identifiers_in,
)
from lekto.core.domain.ids import ContactId, DocumentId, FieldId, SpaceId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue, as_list
from lekto.core.domain.labels import LabelCheck, LabelOutcome, check_label
from lekto.core.domain.locations import Location
from lekto.core.domain.master_data import Contact, DocumentType, Tag
from lekto.core.domain.names import match_key, mentions, named_share
from lekto.core.domain.periods import Period, PeriodKind, local_day
from lekto.core.domain.pipeline import (
    ENDPOINT,
    MODEL,
    MODEL_RUN,
    TRIGGER,
    TRIGGER_TYPE,
    Node,
    NodeResult,
    NodeRun,
    NodeUnavailableError,
    Outcome,
    ProcessingHistory,
)
from lekto.core.domain.reading import (
    OcrOutput,
    PageReading,
    ReadWord,
    reading_from_json,
    surroundings,
    value_on_pages,
    value_words,
    words_at,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.tasks import TaskKind
from lekto.core.domain.text import Shortened, shorten
from lekto.core.domain.validation import name_key
from lekto.core.domain.verdict import (
    Thresholds,
    judge_contact,
    judge_space,
    judge_tags,
    judge_topic,
    judge_type,
    named_persons,
    recipient_persons,
)
from lekto.core.ports.clock import Clock
from lekto.core.ports.llm import (
    LanguageModel,
    PageImage,
    StructuredAnswer,
    StructuredRequest,
)
from lekto.core.ports.locator import TextLocator
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.pages import PageRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._rejudge import rejudged
from lekto.core.services._spaces import SpaceCandidates, space_candidates
from lekto.core.services.classification.answers import (
    AnswerError,
    Proposal,
    ProposeAnswer,
    StoredProposal,
    extract_schema,
    facts_schema,
    field_keys,
    key_ids,
    parse_extract,
    parse_facts,
    parse_holders,
    parse_propose,
    propose_schema,
    read_fact_to_json,
    read_holder_to_json,
)
from lekto.core.services.classification.external import (
    Answered,
    ExternalCall,
    ListedSpace,
    ModelCallContext,
    by_webhook,
    extract_context,
    model_call_state,
    proposal_of,
    propose_context,
    values_of,
)
from lekto.core.services.classification.inputs import FIELDS, SPACES, ids_by_key, text_input
from lekto.core.services.classification.kept_facts import READ_FACTS, TextFacts, keep_facts
from lekto.core.services.classification.prompts import (
    EXTRACT_PROMPT,
    EXTRACT_SCHEMA,
    FACT_KINDS,
    FACTS_PROMPT,
    FACTS_SCHEMA,
    IMAGES_PROMPT,
    PROPOSE_PROMPT,
    PROPOSE_SCHEMA,
    Listed,
    document_marker,
    document_message,
    extract_task,
    facts_task,
    listed_name,
    propose_task,
    system_prompt,
)
from lekto.core.services.classification.signals import (
    ABSTAINED,
    FACTS_ERROR,
    FACTS_INPUT,
    MODEL_FACTS,
    MODEL_HOLDERS,
    PROPOSAL,
    abstained,
    abstained_reason,
    model_proposal,
    signals_of,
    with_read_identifiers,
)
from lekto.core.services.exchanges import keep_calls, kept_calls
from lekto.core.services.nodes import ARCHIVE_FILE, work_directory
from lekto.core.services.objects import (
    archive_key,
    load_layout,
    load_text,
    page_key,
    reading_key,
)
from lekto.core.services.pipeline import MetadataResult
from lekto.core.services.profiles import matching_persons
from lekto.core.services.rules.running import given_before_reading
from lekto.core.services.tasks.desk import TaskDesk
from lekto.core.services.titles import has_machine_title

log = logging.getLogger(__name__)

_RAW_LENGTH = 4000  # characters of an unfit answer kept in the log
_EARLIEST = date(1900, 1, 1)
_LATEST_AHEAD = timedelta(days=366)

JUDGE = "judge"
"""`model_version` of the judge's entry when the language model gave nothing."""

ATTEMPTS = 2
"""How often a node asks the language model the same question: once more after an unfit
answer."""
MOST_MODEL_CALLS = 2 * ATTEMPTS
"""The most requests to the language model one node makes in a row: the proposal and the facts
of `signal_llm`, each `ATTEMPTS` times; how long a worker holds a node's job follows from
it (`node_lease` of the composition)."""


_NO_WORDS: Mapping[int, tuple[ReadWord, ...]] = MappingProxyType({})

MAX_CONTACTS = 20
"""Contacts a prompt lists, those the text names most
(`.knowledge/architecture/contacts-and-aliases.md`)."""


@dataclass(frozen=True, kw_only=True)
class ClassificationPolicy:
    """Texts longer than `input_budget` characters are shortened; at most `max_tags` tags and
    `max_contacts` contacts (those the text names most) are listed in a prompt.
    `default_currency`: the currency of an amount in a text that shows none. `poor_reading`:
    the share of unsure (content) words from which a value's place counts as poorly read
    (`Surroundings.poor`, `PageReading.poor`). `naming_language`: the English name of the
    language a new document type is named in when none is listed (`prompts.propose_rules`),
    that of `LEKTO_LOCALE_CODE`. `page_images`: of how many of the document's first pages
    the images go with its text (`LEKTO_LLM_PAGE_IMAGES`). All but `max_contacts` are
    configuration: the composition sets them from the settings, whose defaults are the one
    source. How well a name must match is the judge's (`verdict.Thresholds`)."""

    input_budget: int
    max_tags: int
    max_contacts: int = MAX_CONTACTS
    default_currency: str
    poor_reading: float
    naming_language: str
    page_images: int


IMAGES = "images"
"""The input key of the page images a node's requests carry: the version of their rule and each
image's page and size."""
IMAGES_REFUSED = "images_refused"
"""The output key of why the endpoint refused the page images; the requests went without."""


@dataclass
class _Images:
    """The page images a node's requests carry, the same in each; once the endpoint refused
    them (`refused`, its error), none in the node's further ones."""

    images: tuple[PageImage, ...] = ()
    refused: str | None = None

    def logged(self) -> JsonObject:
        """What the input of the node says of them; nothing without images."""
        if not self.images:
            return {}
        pages: list[JsonValue] = [_sent(image).to_json() for image in self.images]
        return {IMAGES: {"prompt": IMAGES_PROMPT, "pages": pages}}

    def told(self, result: NodeResult) -> NodeResult:
        """`result` with why the requests went without images, if the endpoint refused them."""
        if self.refused is None:
            return result
        return replace(
            result,
            reasons=(*result.reasons, because(ReasonCode.PAGE_IMAGES_REFUSED, detail=self.refused)),
            output=result.output | {IMAGES_REFUSED: self.refused},
        )


def _sent(image: PageImage) -> SentImage:
    return SentImage(page=image.page, width=image.width, height=image.height)


class _UnfitAnswerError(Exception):
    """The model answered twice with something that does not fit the schema."""

    def __init__(self, errors: list[str], answers: list[StructuredAnswer]) -> None:
        super().__init__(errors[-1])
        self.errors = errors
        self.answers = answers


async def _document_text(store: ObjectStore, id: DocumentId) -> str:
    return await load_text(store, id)


async def _locate_quotes(
    store: ObjectStore, locator: TextLocator | None, document: Document, checks: list[FieldCheck]
) -> list[FieldCheck]:
    """Each quote's page and boxes in the archive PDF. Without a locator, an archive or a
    readable PDF the checks stay as they are; the places are not part of the check."""
    quotes = sorted({(check.evidence or "").strip() for check in checks} - {""})
    if locator is None or not quotes:
        return checks
    async with work_directory() as work:
        archive = work / ARCHIVE_FILE
        try:
            await store.download(archive_key(document.id), archive)
            places = await locator.locate(archive, quotes)
        except Exception as error:
            log.warning(
                "the quotes were not located: %s",
                error,
                exc_info=not isinstance(error, (NotFoundError, UnprocessableDocumentError)),
                extra={"document_id": str(document.id)},
            )
            return checks
    found = dict(zip(quotes, places, strict=True))
    return [
        replace(check, locations=found.get((check.evidence or "").strip(), ())) for check in checks
    ]


class _ModelStep:
    """A node that asks the language model (`_ask`); without one (None) the node decides what
    it does. `pages` makes the images of the document's first pages that go with its text
    (`ClassificationPolicy.page_images`); without it none go."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        store: ObjectStore,
        model: LanguageModel | None,
        clock: Clock,
        policy: ClassificationPolicy,
        pages: PageRenderer | None = None,
    ) -> None:
        self._uow = uow
        self._store = store
        self._model = model
        self._clock = clock
        self._policy = policy
        self._pages = pages

    async def _page_images(self, document: Document) -> _Images:
        """The images of the document's first pages as they go to the model; none before the
        pages node rendered them. A page image that cannot be had ends them with a warning:
        the requests go with those before it."""
        count = min(self._policy.page_images, document.page_count or 0)
        images: list[PageImage] = []
        for number in range(1, count + 1 if self._pages is not None else 1):
            assert self._pages is not None
            try:
                image = await self._store.get(page_key(document.id, number))
                images.append(await self._pages.model_image(image, page=number))
            except (NotFoundError, UnprocessableDocumentError) as error:
                log.warning(
                    "the image of page %d does not go to the model: %s",
                    number,
                    error,
                    extra={"document_id": str(document.id)},
                )
                break
        return _Images(tuple(images))

    async def _complete(
        self, document: Document, request: StructuredRequest, images: _Images
    ) -> tuple[StructuredRequest, StructuredAnswer]:
        """The request about `document` as sent, with the page images and their rule, and the
        model's answer; where the endpoint refuses the images, the same request without them
        (once for the node: `images` forgets them)."""
        assert self._model is not None
        sent = replace(
            request, system=system_prompt(images=bool(images.images)), images=images.images
        )
        try:
            return sent, await self._model.complete(sent)
        except ImagesRefusedError as error:
            log.warning(
                "the endpoint refused the page images: %s",
                error,
                extra={"document_id": str(document.id)},
            )
            images.images, images.refused = (), str(error)
        sent = replace(request, system=system_prompt(images=False), images=())
        return sent, await self._model.complete(sent)

    async def _ask[T](
        self,
        document: Document,
        node: Node,
        sent: Shortened,
        task: str,
        schema: JsonObject,
        name: str,
        parse: Callable[[str], T],
        *,
        images: _Images,
        calls: list[ModelCall] | None = None,
        request: str = "",
    ) -> tuple[T, list[StructuredAnswer]]:
        """The parsed answer and all answers; once more after an unfit one, with the note what
        was wrong after the task (the call begins as the first did). What was sent and received
        is kept beside the document (`exchanges_key`), also when the node fails; `calls`: those
        of the node's run before, kept with these, and `request` names this further request
        about the document (`ModelCall.request`). `images`: the page images that go with the
        document's text (`_page_images`)."""
        assert self._model is not None
        answers: list[StructuredAnswer] = []
        kept: list[ModelCall] = calls if calls is not None else []
        errors: list[str] = []
        text = document_message(sent)
        retry: str | None = None
        try:
            for _ in range(ATTEMPTS):
                asked, answer = await self._complete(
                    document,
                    StructuredRequest(
                        system="",
                        document=text,
                        task=task,
                        schema=schema,
                        schema_name=name,
                        retry=retry,
                    ),
                    images,
                )
                answers.append(answer)
                kept.append(
                    ModelCall(
                        system=asked.system,
                        document=text,
                        task=task,
                        retry=retry,
                        request=request,
                        images=tuple(_sent(image) for image in asked.images),
                        answer=answer.content,
                        model=answer.model,
                        usage=answer.usage,
                    )
                )
                try:
                    return parse(answer.content), answers
                except AnswerError as error:
                    errors.append(str(error))
                    retry = retry_note(str(error))
            raise _UnfitAnswerError(errors, answers)
        finally:
            if kept:
                await keep_calls(self._store, document, node, kept)

    def _input(self, document: Document, text: str, sent: Shortened, prompt: str) -> JsonObject:
        assert self._model is not None
        return text_input(document, text, sent=len(sent.text), truncated=sent.omitted > 0) | {
            "prompt": prompt,
            MODEL: self._model.model,
            ENDPOINT: self._model.endpoint,
        }

    def _unfit(self, error: _UnfitAnswerError, input: JsonObject) -> NodeResult:
        return NodeResult(
            outcome=Outcome.FAILED,
            reasons=(because(ReasonCode.ANSWER_UNFIT, detail=str(error)),),
            model_version=_model_version(error.answers[-1]),
            input=input,
            output={
                "attempts": len(error.answers),
                "errors": list(error.errors),
                "answers": [answer.content[:_RAW_LENGTH] for answer in error.answers],
            },
        )


@dataclass(frozen=True)
class _Offer:
    """What the language model is offered to choose from, and how many there were."""

    contacts: int
    candidates: int
    types: int
    tags: int
    listed_tags: int
    topic_names: list[str]
    keys: dict[str, FieldDefinition]
    typed: list[tuple[Listed, list[tuple[str, FieldDefinition]]]]
    general: list[tuple[str, FieldDefinition]]
    tag_names: list[str]
    listed_contacts: list[Listed]
    spaces: dict[str, ListedSpace]
    schema: JsonObject


class LlmSignal(_ModelStep):
    """The language model's proposal (`signal_llm`): one request for the sender and the
    recipient, the type, the topic (among those of the contacts listed), tags, date, a title
    and the language, the values of the fields of the type it chooses and of the global ones,
    and, with two spaces or more to choose from (`SpaceCandidates`), the space. Without a model
    it abstains; two unfit answers fail it. It checks nothing: the judge and the fields node
    do.

    A webhook that serves as the model call `propose` (`external`) answers instead of the
    model: the node sends it the context and waits for its answer, which counts as the
    model's; without one it fails."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        store: ObjectStore,
        model: LanguageModel | None,
        clock: Clock,
        policy: ClassificationPolicy,
        *,
        zone: ZoneInfo,
        desk: TaskDesk | None = None,
        pages: PageRenderer | None = None,
    ) -> None:
        """`zone` (`TZ`): of the day the document came in; `desk`: places the tasks of a model
        call a webhook takes over; without it, none does (the evaluation). `pages`: the page
        images go with the text (`_ModelStep`)."""
        super().__init__(uow, store, model, clock, policy, pages)
        self._zone = zone
        self._desk = desk

    async def run(self, document: Document) -> NodeResult | ExternalCall | ModelFactsResult:
        outside = await model_call_state(self._uow, self._desk, document, TaskKind.PROPOSE)
        if outside is None and self._model is None:
            return abstained(because(ReasonCode.NO_LANGUAGE_MODEL))
        text = await _document_text(self._store, document.id)
        if outside is not None:

            async def context() -> ModelCallContext:
                offer = await self._offer(document, text)
                found = await asyncio.to_thread(identifiers_in, text)
                return propose_context(
                    document,
                    text,
                    zone=self._zone,
                    contacts=offer.listed_contacts,
                    document_types=offer.typed,
                    general=offer.general,
                    tags=offer.tag_names,
                    spaces=offer.spaces,
                    schema=offer.schema,
                    language=self._policy.naming_language,
                    numbers=_holder_numbers(found),
                )

            called = await by_webhook(
                outside, self._store, document, Node.SIGNAL_LLM, text, context, proposal_of
            )
            if not isinstance(called, Answered):
                return called
            proposed = called.read
            named = _named(proposed.answer, await self._offer(document, text))
            output: JsonObject = {
                "attempts": 1,
                "answer": proposed.answer.raw,
                PROPOSAL: StoredProposal.of(named, proposed.fields, proposed.spaces).to_json(),
            }
            if proposed.facts is not None:  # a consumer may leave the facts out
                output[MODEL_FACTS] = [read_fact_to_json(fact) for fact in proposed.facts]
                output[MODEL_HOLDERS] = [
                    read_holder_to_json(holder) for holder in proposed.holders or ()
                ]
            answered = NodeResult(
                outcome=Outcome.OK,
                model_version=outside.model_version,
                input=called.input,
                output=output,
            )
            # Without facts (None) the model's facts of an earlier answer go.
            return ModelFactsResult(
                answered, await TextFacts.read(text), proposed.facts, proposed.holders
            )
        offer = await self._offer(document, text)
        sent = shorten(text, self._policy.input_budget)
        images = await self._page_images(document)
        input = (
            self._input(document, text, sent, PROPOSE_PROMPT)
            | images.logged()
            | {
                "contacts": offer.contacts,
                "contacts_listed": offer.candidates,
                "document_types": offer.types,
                "tags": offer.tags,
                "tags_listed": offer.listed_tags,
                "topics_listed": len(offer.topic_names),
                FIELDS: ids_by_key(offer.keys),
                SPACES: ids_by_key(offer.spaces),
            }
        )
        try:
            calls: list[ModelCall] = []
            answer, answers = await self._ask(
                document,
                Node.SIGNAL_LLM,
                sent,
                propose_task(
                    offer.listed_contacts,
                    offer.typed,
                    offer.general,
                    offer.tag_names,
                    [(key, space.prompt_label) for key, space in offer.spaces.items()],
                    language=self._policy.naming_language,
                    marker=document_marker(sent),
                ),
                offer.schema,
                PROPOSE_SCHEMA,
                lambda content: parse_propose(content, list(offer.keys), list(offer.spaces)),
                calls=calls,
                images=images,
            )
        except _UnfitAnswerError as error:
            return images.told(self._unfit(error, input))
        chosen = {key: space.id for key, space in offer.spaces.items()}
        facts = await self._facts(document, sent, calls, images)
        output = _answered(answers, answer.raw) | facts.output
        output[TOKENS] = [
            *tokens_of(item.usage for item in answers),
            *tokens_of((item.usage for item in facts.answers), request=FACTS_SCHEMA),
        ]
        result = images.told(
            NodeResult(
                outcome=Outcome.OK,
                model_version=_model_version(answers[-1]),
                input=input | {FACTS_INPUT: FACTS_PROMPT},
                output=output
                | {
                    PROPOSAL: StoredProposal.of(
                        _named(answer, offer), key_ids(offer.keys), chosen
                    ).to_json()
                },
            )
        )
        made = ModelFactsResult(result, await TextFacts.read(text), facts.read, facts.told)
        if facts.outage:
            # Asked again like the proposal is, the node runs anew; after the last attempt
            # the proposal stands without the facts (`.knowledge/closed/facts-task-kind.md`).
            raise NodeUnavailableError(made)
        return made

    async def _offer(self, document: Document, text: str) -> _Offer:
        """What the model may choose from for `document`: the contacts its text names, the
        types with their fields, the tags and topics, the spaces, and the schema of the
        answer."""
        async with self._uow() as uow:
            contacts = await uow.contacts.list_all()
            types = sorted(
                await uow.document_types.list_all(), key=lambda item: sort_key(item.name)
            )
            # Only the tags and topics the classification sets.
            tree = TagTree.of(await uow.tags.list_all())
            tags = sorted(tree.targets(), key=lambda item: sort_key(item.name))
            topics = {item.id: item.name for item in tree.topic_targets()}
            definitions = sorted(
                (item for item in await uow.fields.list_all() if item.is_read),
                key=lambda item: item.name,
            )
            spaces = _listed_spaces(await space_candidates(uow, document.uploaded_by))
        facts = await asyncio.to_thread(DocumentText.read, text)
        listed = await asyncio.to_thread(_listed_tags, tags, facts, self._policy.max_tags)
        candidates = await asyncio.to_thread(
            _listed_contacts, contacts, facts, self._policy.max_contacts
        )
        # The topics of each contact listed: the answer names one of the sender's.
        enabled = {
            contact.id: tuple(
                sorted((topics[id] for id in contact.topic_ids if id in topics), key=sort_key)
            )
            for contact in candidates
        }
        topic_names = sorted({name for names in enabled.values() for name in names}, key=sort_key)
        keys = field_keys(definitions)
        key_of = {definition.id: key for key, definition in keys.items()}
        typed = [
            (
                Listed(kind.name, description=kind.description),
                [
                    (key_of[definition.id], definition)
                    for definition in definitions
                    if not definition.is_global and definition.applies_to(kind.id)
                ],
            )
            for kind in types
        ]
        general = [(key_of[item.id], item) for item in definitions if item.is_global]
        tag_names = [item.name for item in listed]
        listed_contacts = [
            Listed(item.name, aliases=tuple(item.aliases), topics=enabled[item.id])
            for item in candidates
        ]
        schema = propose_schema(
            [item.name for item in types],
            tag_names,
            list(keys),
            topic_names,
            list(spaces),
        )
        return _Offer(
            contacts=len(contacts),
            candidates=len(candidates),
            types=len(types),
            tags=len(tags),
            listed_tags=len(listed),
            topic_names=topic_names,
            keys=keys,
            typed=typed,
            general=general,
            tag_names=tag_names,
            listed_contacts=listed_contacts,
            spaces=spaces,
            schema=schema,
        )

    async def _facts(
        self, document: Document, sent: Shortened, calls: list[ModelCall], images: _Images
    ) -> _Facts:
        """The facts the model reads, and whose the IBANs the patterns read in the text sent are
        (`facts-4`): a second request that begins as the first (system prompt and document).
        What goes wrong is in the output and never fails the signal; a model that cannot be
        reached is an `outage`, for the node to be run again (the proposal stands without facts
        after the last attempt)."""
        found = await asyncio.to_thread(identifiers_in, sent.text)
        numbers = _holder_numbers(found)
        try:
            (read, told), answers = await self._ask(
                document,
                Node.SIGNAL_LLM,
                sent,
                facts_task(marker=document_marker(sent), numbers=numbers),
                facts_schema([kind.value for kind in FACT_KINDS]),
                FACTS_SCHEMA,
                lambda content: (parse_facts(content), parse_holders(content)),
                calls=calls,
                request=FACTS_SCHEMA,
                images=images,
            )
        except _UnfitAnswerError as error:
            return _Facts({FACTS_ERROR: str(error)}, error.answers)
        except LanguageModelError as error:
            log.warning(
                "the language model read no facts: %s",
                error,
                extra={"document_id": str(document.id)},
            )
            return _Facts({FACTS_ERROR: str(error)}, [], outage=True)
        output: JsonObject = {
            MODEL_FACTS: [read_fact_to_json(fact) for fact in read],
            MODEL_HOLDERS: [read_holder_to_json(holder) for holder in told],
        }
        return _Facts(output, answers, read, told)


@dataclass(frozen=True)
class _Facts:
    """What the facts call brought: the output's part, the answers, the facts and the holders
    (None: it read none), and whether the model could not be reached (`outage`)."""

    output: JsonObject
    answers: list[StructuredAnswer]
    read: list[ReadFact] | None = None
    told: list[ReadHolder] | None = None
    outage: bool = False


def _named(answer: ProposeAnswer, offer: _Offer) -> ProposeAnswer:
    """The answer with its sender and its document type by their listed names, where it copied
    more of a line of the lists than the name (`listed_name`); `raw` stays what was answered."""
    sender = answer.sender
    if isinstance(sender.value, str):
        sender = replace(sender, value=listed_name(sender.value, offer.listed_contacts))
    kind = answer.document_type
    if kind is not None:
        kind = listed_name(kind, (listed for listed, _ in offer.typed))
    return replace(answer, sender=sender, document_type=kind)


def _holder_numbers(found: Iterable[Key]) -> list[Key]:
    """The numbers among `found` the model tells the holder of (`MODEL_HOLDER_KINDS`)."""
    return sorted(key for key in found if key[0] in MODEL_HOLDER_KINDS)


def _listed_spaces(candidates: SpaceCandidates | None) -> dict[str, ListedSpace]:
    """The spaces for the prompt by key (`s1`, ...), with their labels: the uploader's own
    personal space first (with what the uploader wrote about it), then the shared ones with
    their descriptions, then the personal spaces of the other users by their user only. None
    with fewer than two: nothing to choose."""
    if candidates is None or len(candidates.spaces) < 2:
        return {}
    own = candidates.personal
    shared = sorted(
        (space for space in candidates.spaces.values() if space.personal_of is None),
        key=lambda space: sort_key(space.name),
    )
    others = sorted(
        (
            space
            for space in candidates.spaces.values()
            if space.personal_of is not None and space.id != own
        ),
        key=lambda space: sort_key(candidates.label(space.id)),
    )
    described = candidates.spaces[own].description if own in candidates.spaces else None
    labels = [ListedSpace(own, "own personal space of the uploader", described or None)]
    labels += [ListedSpace(space.id, space.name, space.description or None) for space in shared]
    labels += [ListedSpace(space.id, candidates.label(space.id)) for space in others]
    return {f"s{number}": item for number, item in enumerate(labels, start=1)}


@dataclass(frozen=True)
class ModelFactsResult:
    """The language model's proposal, and the facts it read and the holders it told: kept with
    the facts of the patterns and codes when the result is recorded (`kept_facts`; None: it read
    none, the facts of an earlier answer go)."""

    result: NodeResult
    text: TextFacts
    read: list[ReadFact] | None
    told: list[ReadHolder] | None = None

    async def apply(self, uow: UnitOfWork, document: Document, now: datetime) -> NodeResult:
        report = await keep_facts(uow, document.id, self.text, self.read, told=self.told)
        if report is None:
            return self.result
        return replace(self.result, output=self.result.output | {READ_FACTS: report})


type Persons = dict[UserId, Strength]


class JudgeNode:
    """The judge (`judge`): contact, document type, topic and tags from the signals' proposals
    by the rules of `domain.verdict`, and the document date the model read, checked against the
    text. What is green is applied; tags are added. A document the model answered for, but no
    signal recognised anything in, fails (red); without the model's proposal the judge is
    uncertain. With two spaces or more to choose from (`SpaceCandidates`) it judges the space
    too (`judge_space`): a space that shows the document to no one new and keeps it with its
    uploader it moves it to; one that shows it to others, one its uploader would not see and
    another user's personal space (a hand-over) it suggests (uncertain)."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        store: ObjectStore,
        clock: Clock,
        policy: ClassificationPolicy,
        *,
        thresholds: Thresholds,
        zone: ZoneInfo,
        locator: TextLocator | None = None,
    ) -> None:
        """`thresholds`: those of the judge, from the same settings as `policy`; `zone` (`TZ`):
        in which today is counted, which a date may lie only so far after; `locator`: find each
        quote on the pages of the archive PDF (`FieldCheck.locations`)."""
        self._uow = uow
        self._store = store
        self._clock = clock
        self._policy = policy
        self._thresholds = thresholds
        self._zone = zone
        self._locator = locator

    async def run(self, document: Document) -> NodeResult | MetadataResult:
        async with self._uow() as uow:
            log = await uow.processing_log.list_for(document.id)
            contacts = await uow.contacts.list_all()
            types = await uow.document_types.list_all()
            tags = await uow.tags.list_all()
            # Both signals stored theirs by now: the facts the model read count here too.
            kept = await uow.document_facts.of_document(document.id)
            candidates = await space_candidates(uow, document.uploaded_by)
            current = await uow.spaces.find(document.space_id)
            matched = await matching_persons(uow) if candidates is not None else []
        people = [(person.user_id, person.names) for person in matched]
        # By display name alone: whom the recipient names by what anyone may know.
        shown = [
            (person.user_id, (person.display_name,)) for person in matched if person.display_name
        ]
        entries = ProcessingHistory(log).signals()
        signals = signals_of(entries)
        proposal = model_proposal(entries)
        text = await _document_text(self._store, document.id)
        read = await asyncio.to_thread(with_read_identifiers, signals.facts, kept, contacts, text)
        signals = replace(signals, facts=read)
        facts = await asyncio.to_thread(DocumentText.read, text)
        if proposal is None:
            silent = entries.get(Node.SIGNAL_LLM)
            why = (None if silent is None else abstained_reason(silent.result.output)) or because(
                ReasonCode.SIGNAL_DID_NOT_RUN
            )
            date_check = FieldCheck(
                field=DOCUMENT_DATE,
                outcome=Outcome.UNCERTAIN,
                confidence=0,
                reasons=(because(ReasonCode.DATE_NONE_FROM_MODEL, why=why.to_json()),),
            )
        else:
            date_check = _check_date(
                DOCUMENT_DATE,
                proposal.document_date,
                facts,
                self._today(),
                local_day(document.created_at, self._zone),
            )
        # The persons the document names: the facts' and the model's recipient (only names
        # are matched here; the facts matched the rest of the profiles).
        recipient = signals.model.recipient if signals.model is not None else None
        thresholds = self._thresholds

        def judged() -> tuple[FieldCheck, FieldCheck, FieldCheck, FieldCheck, Persons, Persons]:
            contact = judge_contact(signals, contacts, thresholds)
            return (
                contact,
                judge_type(signals, types, thresholds),
                judge_topic(signals, contact, contacts, tags, thresholds),
                judge_tags(signals, tags, thresholds),
                recipient_persons(recipient, people, thresholds),
                recipient_persons(recipient, shown, thresholds),
            )

        contact, kind, topic, tagged, named, addressed = await asyncio.to_thread(judged)
        active = {person.user_id for person in matched}
        persons = named_persons(
            {  # facts of an earlier run may name a user deactivated since
                user: strength
                for user, strength in (signals.facts.persons if signals.facts else {}).items()
                if user in active
            },
            named,
        )
        public = named_persons(
            {user: Strength.WEAK for user in (signals.facts.public if signals.facts else ())},
            addressed,
        )
        space = (
            None
            if candidates is None or current is None or len(candidates.spaces) < 2
            else judge_space(
                signals,
                candidates.choice(current, locked=document.space_confirmed_at is not None),
                self._thresholds,
                persons,
                frozenset(user for user in addressed if user in active),
            )
        )
        model_entry = entries.get(Node.SIGNAL_LLM)
        llm_input = model_entry.result.input if model_entry is not None else {}
        input: JsonObject = {key: llm_input[key] for key in MODEL_RUN if key in llm_input}
        input["signals"] = {
            node.value: (
                "abstained" if ABSTAINED in entry.result.output else entry.result.model_version
            )
            for node, entry in sorted(entries.items())
        }
        model_version = (
            model_entry.result.model_version
            if model_entry is not None and proposal is not None
            else JUDGE
        )
        recognised = contact.candidates or kind.candidates or date_check.value
        if proposal is not None and not (recognised or date_check.suggestion):
            # The model answered, and no signal recognised anything: red. Without its proposal
            # the judge is uncertain, and a person classifies.
            return NodeResult(
                outcome=Outcome.FAILED,
                reasons=(because(ReasonCode.NOTHING_RECOGNISED),),
                model_version=model_version,
                input=input,
                output={CHECKS: checks_to_json([contact, kind, topic, tagged, date_check])},
            )
        contact, kind, topic, tagged, date_check = await _locate_quotes(
            self._store, self._locator, document, [contact, kind, topic, tagged, date_check]
        )
        reading = await _ocr_reading(self._store, document, log, [date_check])
        date_check = _readable(
            date_check, reading, self._policy.poor_reading, _date_shown(date_check.value)
        )
        # A new version of the original keeps what a person confirmed (`_kept`).
        contact = _kept(contact, document, _id_json(document.contact_id))
        kind = _kept(kind, document, _id_json(document.document_type_id))
        topic = _kept(topic, document, _id_json(document.topic_id))
        date_check = _kept(
            date_check,
            document,
            None if document.document_date is None else document.document_date.isoformat(),
        )
        tagged = _kept_tags(tagged, document)
        checks = [contact, kind, topic, tagged, date_check, *([space] if space else [])]
        # A topic set is one of the contact's; a contact set that does not enable the
        # document's topic clears it (`checked_changes`).
        changes = DocumentChanges(
            contact_id=_applied(contact, lambda value: ContactId(UUID(value))),
            document_type_id=_applied(kind, lambda value: _by_id(types, value).id),
            topic_id=_applied(topic, lambda value: _by_id(tags, value).id),
            document_date=_applied(date_check, date.fromisoformat),
        )
        # Tags are added: those the document has (set by its owner) stay.
        add_tags = frozenset(_by_id(tags, value).id for value in as_list(tagged.value) if tagged.ok)
        uncertain = [check for check in checks if not check.ok]
        output: JsonObject = {CHECKS: checks_to_json(checks)}
        if space is not None and persons:
            output[PERSONS] = _persons_json(persons, public)
        result = NodeResult(
            outcome=Outcome.UNCERTAIN if uncertain else Outcome.OK,
            reasons=node_reasons(uncertain),
            confidence=min(check.confidence for check in checks),
            model_version=model_version,
            input=input,
            output=output,
        )
        moved = _applied(space, lambda value: SpaceId(UUID(value))) if space else UNSET
        target = None if isinstance(moved, Unset) or moved == document.space_id else moved
        return MetadataResult(result, changes, add_tags, space=target)

    def _today(self) -> date:
        return local_day(self._clock.now(), self._zone)


def _persons_json(
    persons: Mapping[UserId, Strength], public: Mapping[UserId, Strength]
) -> JsonValue:
    """The persons the judge weighed for the space, by id with the strength of the evidence
    (ids only, as the facts keep them), and `public` the strength of the evidence anyone may
    know (their display name in the text or as the recipient): the log shows another user
    only by that (`_access.readable_log`)."""
    return [
        {
            PERSON_USER: str(user),
            PERSON_STRENGTH: strength.value,
            **({PERSON_PUBLIC: public[user].value} if user in public else {}),
        }
        for user, strength in sorted(
            persons.items(), key=lambda item: (-item[1].rank, str(item[0]))
        )
    ]


@dataclass(frozen=True)
class FilledFields:
    """The fields read beside processing (`FieldsNode.fill`): the result with their checks, and
    the values that are sure."""

    result: NodeResult
    values: Mapping[FieldId, Any]

    def only(self, fields: Collection[FieldId]) -> FilledFields | None:
        """What was read of `fields`; None if nothing was."""
        names = {field_key(id) for id in fields}
        checks = [check for check in checks_of(self.result) if check.field in names]
        if not checks:
            return None
        uncertain = [check for check in checks if not check.ok]
        result = replace(
            self.result,
            outcome=Outcome.UNCERTAIN if uncertain else Outcome.OK,
            reasons=node_reasons(uncertain),
            confidence=min(check.confidence for check in checks),
            output=self.result.output | {CHECKS: checks_to_json(checks)},
        )
        return FilledFields(
            result, {id: value for id, value in self.values.items() if id in fields}
        )


class FieldsNode(_ModelStep):
    """The fields that apply to the document (those of its type and the global ones) and its
    title.

    The language model's signal gave the values of the global fields and of the fields of the
    type it chose; if the judge decided on that type, they are taken over (of a type it
    proposed as new, made or renamed since, those it gave), else (or for a document from
    before the signals) the fields it did not give are asked for. A required field the
    document does not show is uncertain, an optional one stays empty; a value given must pass
    its check either way. Without a model nothing reads the missing ones: the same holds, the
    required ones say why. Judging again (`services._rejudge`) has neither the model nor a
    webhook read them: the same holds. A field set by hand is never asked for and keeps its
    value (the rules node checks that a required one has one).

    The title is the model's proposal, as long as the document's title is still the file name
    or the one set here before. A type's title pattern is a rule (`rules.title_rule`): it sets
    the title when the rules run.

    A webhook that serves as the model call `extract` (`external`) reads the missing fields
    instead of the model: the node sends it the context and waits for its answer, which
    counts as the model's; without one it fails."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        store: ObjectStore,
        model: LanguageModel | None,
        clock: Clock,
        policy: ClassificationPolicy,
        *,
        zone: ZoneInfo,
        locator: TextLocator | None = None,
        desk: TaskDesk | None = None,
        pages: PageRenderer | None = None,
    ) -> None:
        """`zone` (`TZ`): in which today is counted (as for `JudgeNode`); `locator`: find each
        quote on the pages of the archive PDF (`FieldCheck.locations`); `desk`: places the
        tasks of a model call a webhook takes over (none without it); `pages`: the page images
        go with the text (`_ModelStep`)."""
        super().__init__(uow, store, model, clock, policy, pages)
        self._zone = zone
        self._locator = locator
        self._desk = desk

    async def run(self, document: Document) -> NodeResult | MetadataResult | ExternalCall:
        read = await self._read(document)
        assert read is not None, "only a reading beside processing may read nothing"
        return read

    async def fill(
        self, document: Document, fields: Collection[FieldId]
    ) -> NodeResult | FilledFields | None:
        """Read only `fields` of a document whose processing is done: they came with another
        type (`services.filling`). None where nothing reads them: there is no language model, or
        a webhook serves as the model call, whose answers only a running node waits for. The
        title is left as it is."""
        read = await self._read(document, only=frozenset(fields))
        assert not isinstance(read, ExternalCall), "it asks no webhook"
        if isinstance(read, MetadataResult):
            return FilledFields(read.result, read.changes.fields)
        return read

    async def _read(
        self, document: Document, *, only: frozenset[FieldId] | None = None
    ) -> NodeResult | MetadataResult | ExternalCall | None:
        """What the node reads of `document`; `only`: these fields, and nothing else (`fill`)."""
        async with self._uow() as uow:
            log = await uow.processing_log.list_for(document.id)
            definitions = sorted(
                (
                    item
                    for item in await uow.fields.list_all()
                    if item.applies_to(document.document_type_id)
                    and (only is None or item.id in only)
                ),
                key=lambda item: item.name,
            )
            document_type = (
                None
                if document.document_type_id is None
                else await uow.document_types.find(document.document_type_id)
            )
        entries = ProcessingHistory(log).signals()
        proposal = model_proposal(entries)
        given = _taken_over(proposal, definitions, document_type)
        missing = [item for item in definitions if item.is_read and item.id not in given]
        # Judging again calls no model (`services._rejudge`): what the model's answer did not
        # give stays unread.
        again = only is None and rejudged(log, document.processing.run)
        answers: list[StructuredAnswer] = []
        text = (
            await _document_text(self._store, document.id)
            if any(item.is_read for item in definitions)
            else ""
        )
        taken_over = len(given)
        input: JsonObject = {"taken_over": taken_over}
        if only is not None:
            input[TRIGGER] = TRIGGER_TYPE
        unread: set[FieldId] = set()
        outside = (
            await model_call_state(self._uow, self._desk, document, TaskKind.EXTRACT)
            if missing and not again
            else None
        )
        if only is not None and missing and (outside is not None or self._model is None):
            definitions = [item for item in definitions if item.id in given]
            missing, outside = [], None
        if only is not None and not definitions:
            return None
        external: str | None = None  # what answered, if a webhook did
        images = _Images()
        if outside is not None:

            async def context() -> ModelCallContext:
                name = None if document_type is None else document_type.name
                return extract_context(document, text, name, field_keys(missing), zone=self._zone)

            called = await by_webhook(
                outside, self._store, document, Node.FIELDS, text, context, values_of
            )
            if not isinstance(called, Answered):
                if isinstance(called, NodeResult):  # what was taken over is input too
                    return replace(called, input=input | called.input)
                return called
            input |= called.input
            read = called.read
            external = outside.model_version
            # A field defined after the request went was not asked for: nothing read it.
            given |= {
                item.id: read.get(item.id, Proposal(value=None, evidence=None)) for item in missing
            }
        elif missing and again:
            # Nothing read them: an optional field stays empty, a required one is open.
            given |= {item.id: Proposal(value=None, evidence=None) for item in missing}
        elif missing and self._model is None:
            # Nothing read them either; the required ones say that no model does.
            unread = {item.id for item in missing}
            given |= {item.id: Proposal(value=None, evidence=None) for item in missing}
        elif missing:
            keys = field_keys(missing)
            sent = shorten(text, self._policy.input_budget)
            images = await self._page_images(document)
            input |= self._input(document, text, sent, EXTRACT_PROMPT) | images.logged()
            input |= {FIELDS: ids_by_key(keys)}
            try:
                proposals, answers = await self._ask(
                    document,
                    Node.FIELDS,
                    sent,
                    extract_task(
                        None if document_type is None else document_type.name,
                        keys,
                        marker=document_marker(sent),
                    ),
                    extract_schema(keys),
                    EXTRACT_SCHEMA,
                    lambda content: parse_extract(content, list(keys)),
                    images=images,
                    # Read beside processing: the calls of the run stay with these.
                    calls=None
                    if only is None
                    else await kept_calls(self._store, document, Node.FIELDS),
                    request="" if only is None else TRIGGER_TYPE,
                )
            except _UnfitAnswerError as error:
                return images.told(self._unfit(error, input))
            given |= {keys[key].id: value for key, value in proposals.items()}
        checks = await self._checked(document, log, definitions, given, unread, text, proposal)
        # What a person entered on the confirmation before is decided (`_entered`), and a new
        # version of the original keeps what they confirmed (`_kept`); a field set by hand is
        # never read, its value stays anyway.
        entered = (
            given_before_reading(log, document.processing.run) if only is None else frozenset[str]()
        )
        held = {id: field_to_json(value) for id, value in document.fields.items()}
        checks = [
            check
            if not definition.is_read
            else _entered(check, held.get(definition.id))
            if check.field in entered
            else _kept(check, document, held.get(definition.id))
            for check, definition in zip(checks, definitions, strict=True)
        ]
        values: dict[FieldId, object] = {}
        for check, definition in zip(checks, definitions, strict=True):
            if check.ok and check.value is not None:
                values[definition.id] = field_from_json(definition, check.value)
        title = None if only is not None else _title(document, proposal, log)
        changes = DocumentChanges(fields=values)
        if title is not None and title.value is not None:
            changes = replace(changes, title=str(title.value))
        raw: JsonObject = {str(id): value.to_json() for id, value in given.items()}
        all_checks = [*checks, *([title] if title is not None else [])]
        model_version = (
            external
            or (_model_version(answers[-1]) if answers else None)
            or (entries[Node.SIGNAL_LLM].result.model_version if taken_over else None)
        )
        uncertain = [check for check in all_checks if not check.ok]
        result = images.told(
            NodeResult(
                outcome=Outcome.UNCERTAIN if uncertain else Outcome.OK,
                reasons=node_reasons(uncertain),
                confidence=min((check.confidence for check in checks), default=1.0),
                model_version=model_version,
                input=input,
                output=_answered(answers, {"fields": raw})
                | ({"attempts": 1} if external else {})
                | {CHECKS: checks_to_json(all_checks)},
            )
        )
        return MetadataResult(result, changes)

    async def _checked(
        self,
        document: Document,
        log: Sequence[NodeRun],
        definitions: Sequence[FieldDefinition],
        given: Mapping[FieldId, Proposal],
        unread: set[FieldId],
        text: str,
        proposal: StoredProposal | None,
    ) -> list[FieldCheck]:
        """The check of each field's value: against the text and its rules, where its quote
        stands, how well its page was read, and its label."""
        facts = await asyncio.to_thread(DocumentText.read, text)
        language = _text_value(proposal.language) if proposal else None
        checks = [
            _check_field(
                definition,
                given[definition.id],
                facts,
                local_day(self._clock.now(), self._zone),
                document.document_date,
                required=definition.is_required_for(document.document_type_id),
                language=language,
                default_currency=self._policy.default_currency,
                received=local_day(document.created_at, self._zone),
            )
            if definition.is_read
            else _set_by_hand(definition)
            for definition in definitions
        ]
        checks = [
            replace(
                check,
                reasons=(because(ReasonCode.FIELD_NOT_READ_NO_MODEL, field=definition.name),),
            )
            if definition.id in unread and not check.ok
            else check
            for check, definition in zip(checks, definitions, strict=True)
        ]
        checks = await _locate_quotes(self._store, self._locator, document, checks)
        reading = await _ocr_reading(self._store, document, log, checks)
        checks = [
            _readable(
                check,
                reading,
                self._policy.poor_reading,
                _field_shown(definition, check.value),
                definition.name,
            )
            if definition.data_type in _LITERAL
            else check
            for check, definition in zip(checks, definitions, strict=True)
        ]
        return await _labelled(self._store, document, checks, definitions, given)


def _taken_over(
    proposal: StoredProposal | None,
    definitions: Sequence[FieldDefinition],
    document_type: DocumentType | None,
) -> dict[FieldId, Proposal]:
    """The values of the language model's proposal for the fields it was asked for: every
    global field, and the type's own when it proposed the type the document has. Of a type it
    proposed as new (`new_document_type`) that the document has, made or renamed since
    (`services._rejudge`), the values it gave: it was asked for no others of it."""
    given: dict[FieldId, Proposal] = {}
    if proposal is None:
        return given
    name = None if document_type is None else document_type.name
    same_type = name is not None and _same_name(proposal.document_type, name)
    named_new = name is not None and _same_name(proposal.new_document_type, name)
    for definition in definitions:
        if not definition.is_read:
            continue
        if definition.is_global or same_type:
            given[definition.id] = proposal.fields.get(
                definition.id, Proposal(value=None, evidence=None)
            )
        elif named_new and definition.id in proposal.fields:
            given[definition.id] = proposal.fields[definition.id]
    return given


def _title(
    document: Document, proposal: StoredProposal | None, log: Sequence[NodeRun]
) -> FieldCheck | None:
    """The title check: the model's title; None if the document has a title of its own (a
    person's or a rule's), or the model gave none. A type's title pattern is a rule
    (`rules.title_rule`): it replaces this title when the rules run. In a new version's run
    the machine's title a person confirmed stays, as any value (`_kept`)."""
    if not has_machine_title(document, log):
        return None
    proposed = _text_value(proposal.title) if proposal else None
    if not proposed:
        return None
    check = FieldCheck(
        field=TITLE, outcome=Outcome.OK, confidence=1, proposed=proposed, value=proposed
    )
    return _kept(check, document, document.title)


def _text_value(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _same_name(proposed: str | None, name: str) -> bool:
    return proposed is not None and name_key(proposed) == name_key(name)


# --- checks -----------------------------------------------------------------------------------


def _check_date(
    field: str, proposal: Proposal, facts: DocumentText, today: date, received: date | None
) -> FieldCheck:
    """A date as the model gives it; `received`, the day the document came in, picks the
    reading of a two-digit year the text does not decide (`read_date`)."""
    common = _common(field, proposal)
    if proposal.value is None:
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(because(ReasonCode.DATE_NONE),),
            **common,
        )
    value = (
        read_date(proposal.value, facts, received=received)
        if isinstance(proposal.value, str)
        else None
    )
    if value is None:
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(because(ReasonCode.NOT_A_DATE, value=_raw(proposal.value)),),
            **common,
        )
    common["quote_shows_value"] = _quoted(proposal, lambda quote: quote.has_date(value))
    if not _EARLIEST <= value <= today + _LATEST_AHEAD:
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(because(ReasonCode.DATE_IMPLAUSIBLE, date=value.isoformat()),),
            **common,
        )
    return _verified(
        common,
        value.isoformat(),
        proposal,
        facts,
        facts.has_date(value),
        because(ReasonCode.DATE_NOT_IN_TEXT),
        literal=True,
    )


def _set_by_hand(definition: FieldDefinition) -> FieldCheck:
    """A field set by hand is never read: its value stays as the document has it. Whether a
    required one has a value is checked after the rules, which may set it (`ApplyRulesNode`)."""
    return FieldCheck(
        field=field_key(definition.id),
        outcome=Outcome.OK,
        confidence=1,
        reasons=(because(ReasonCode.FIELD_SET_BY_HAND, field=definition.name),),
    )


def _check_field(
    definition: FieldDefinition,
    proposal: Proposal,
    facts: DocumentText,
    today: date,
    document_date: date | None,
    *,
    required: bool,
    language: str | None = None,
    default_currency: str | None = None,
    received: date | None = None,
) -> FieldCheck:
    """A required field must be found, an optional one may stay empty; a value given must
    pass the checks either way. A date equal to the document date is only suggested."""
    field = field_key(definition.id)
    common = _common(field, proposal)
    if proposal.value is None:
        if not required:
            return FieldCheck(outcome=Outcome.OK, confidence=1, **common)
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(because(ReasonCode.FIELD_NOT_FOUND, field=definition.name),),
            **common,
        )
    if definition.data_type is FieldType.PERIOD:
        return _check_period(definition, proposal, facts, today, document_date, received)
    if definition.data_type is FieldType.DATE:
        check = _check_date(field, proposal, facts, today, received)
        if check.ok and document_date is not None and check.value == document_date.isoformat():
            check = check.suggested((because(ReasonCode.SAME_AS_DOCUMENT_DATE),))
        if check.ok:
            return check
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=check.confidence,
            reasons=_about(check.reasons, definition.name),
            suggestion=check.suggestion,
            quote_shows_value=check.quote_shows_value,
            **common,
        )
    try:
        value = _parse_value(
            definition, proposal.value, facts, language, default_currency, received
        )
    except ValidationError:
        invalid = because(
            ReasonCode.VALUE_INVALID,
            value=_raw(proposal.value),
            field=definition.name,
            type=definition.data_type.value,
        )
        return FieldCheck(outcome=Outcome.UNCERTAIN, confidence=0, reasons=(invalid,), **common)
    common["quote_shows_value"] = _quoted(proposal, lambda quote: _literally(value, quote))
    shown, unshown = _shown(definition, value, proposal, facts, default_currency)
    literal = definition.data_type in _LITERAL
    check = _verified(
        common, field_to_json(value), proposal, facts, shown, unshown, literal=literal
    )
    if check.ok:
        return check
    return FieldCheck(
        outcome=Outcome.UNCERTAIN,
        confidence=check.confidence,
        reasons=_about(check.reasons, definition.name),
        suggestion=check.suggestion,
        **common,
    )


_SHORTEST_EVIDENCE = 4  # characters of a quoted passage that alone backs a yes/no or choice
# Values written as such: their quoted passage must show them (`_verified`), and a poorly
# read place does not back them (`_readable`).
_LITERAL = frozenset(
    {
        FieldType.TEXT,
        FieldType.NUMBER,
        FieldType.AMOUNT,
        FieldType.DATE,
        FieldType.LINK,
        FieldType.PERIOD,
    }
)


_TWO_DAYS = re.compile(r"\s*\d{4}-\d{2}-\d{2}\s*/\s*\d{4}-\d{2}-\d{2}\s*")
"""A period as text, by its first and last day."""


def _check_period(
    definition: FieldDefinition,
    proposal: Proposal,
    facts: DocumentText,
    today: date,
    document_date: date | None,
    received: date | None = None,
) -> FieldCheck:
    """A period as the model gives it, by its first and last day (`_read_period`). Its quoted
    passage must show it. Only suggested are one in words, one without a year (it takes that of
    the document date) and a single day equal to the document date."""
    common = _common(field_key(definition.id), proposal)
    read = _read_period(proposal.value, document_date, received)
    if read is None:
        not_a_period = because(ReasonCode.NOT_A_PERIOD, value=_raw(proposal.value))
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(not_a_period.about(definition.name),),
            **common,
        )
    period, yearless, in_words = read
    evidence = (proposal.evidence or "").strip()
    shows: bool | None = None
    if evidence:
        quote = DocumentText(evidence)
        shows = quote.has_period(period)
        if not shows and document_date is not None and quote.has_period(period, document_date):
            shows, yearless = True, True
    common["quote_shows_value"] = shows
    if not (period.start >= _EARLIEST and period.end <= today + _LATEST_AHEAD):
        implausible = because(ReasonCode.PERIOD_IMPLAUSIBLE, period=str(period))
        return FieldCheck(
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(implausible.about(definition.name),),
            **common,
        )
    in_text = facts.has_period(period, document_date if yearless else None)
    check = _verified(
        common,
        field_to_json(period),
        proposal,
        facts,
        in_text,
        because(ReasonCode.PERIOD_NOT_IN_TEXT),
        literal=True,
    )
    if check.ok and yearless:
        reasons: tuple[Reason, ...] = (because(ReasonCode.PERIOD_NO_YEAR),)
    elif check.ok and period.kind is PeriodKind.DAY and period.start == document_date:
        reasons = (because(ReasonCode.SAME_DAY_AS_DOCUMENT_DATE),)
    elif check.ok and in_words:
        reasons = (because(ReasonCode.PERIOD_IN_WORDS),)
    elif check.ok:
        return check
    else:
        reasons = check.reasons
    return check.suggested(_about(reasons, definition.name))


def _read_period(
    raw: JsonValue, document_date: date | None, received: date | None = None
) -> tuple[Period, bool, bool] | None:
    """The period of a proposed value, whether its year was assumed, and whether it was given in
    words (`September 2026`) instead of by its first and last day: as `{start, end}`, or in the
    proposal, whose values are text, as `2026-09-01/2026-09-30`."""
    if isinstance(raw, str) and _TWO_DAYS.fullmatch(raw):
        raw = dict(zip(("start", "end"), raw.split("/"), strict=True))
    if isinstance(raw, dict) and set(raw) == {"start", "end"}:
        start, end = (
            read_date(day, received=received) if isinstance(day, str) else None
            for day in (raw["start"], raw["end"])
        )
        if start is None or end is None or end < start:
            return None
        return Period(start, end), False, False
    found = read_period(raw, document_date, received=received) if isinstance(raw, str) else None
    return None if found is None else (*found, True)


def _shown(
    definition: FieldDefinition,
    value: FieldValue,
    proposal: Proposal,
    facts: DocumentText,
    default_currency: str | None,
) -> tuple[bool, Reason]:
    """Whether the text shows the value, and why not if it does not. Yes/no and choice values
    are not written as such; for them a quoted passage of some length must be in the text. An
    amount in a text that shows no currency at all (a pay slip's bare numbers) is in the
    default currency."""
    match value:
        case Money():
            if not facts.has_number(value.amount):
                return False, because(ReasonCode.AMOUNT_NOT_IN_TEXT)
            currency = because(ReasonCode.CURRENCY_NOT_IN_TEXT, currency=value.currency)
            if not facts.currencies and default_currency is not None:
                return value.currency == default_currency, currency
            return facts.has_currency(value.currency), currency
        case Decimal():
            return facts.has_number(value), because(ReasonCode.NUMBER_NOT_IN_TEXT)
        case Url():
            return facts.contains(value.value), because(ReasonCode.LINK_NOT_IN_TEXT)
        case str() if definition.data_type is FieldType.TEXT:
            return facts.contains(value), because(ReasonCode.TEXT_NOT_IN_TEXT)
        case _:
            evidence = (proposal.evidence or "").strip()
            short = because(ReasonCode.QUOTE_TOO_SHORT if evidence else ReasonCode.QUOTE_MISSING)
            return len(evidence) >= _SHORTEST_EVIDENCE, short


def _quoted(proposal: Proposal, shows: Callable[[DocumentText], bool]) -> bool | None:
    """Whether the quoted passage itself shows the value; None without a quote."""
    evidence = (proposal.evidence or "").strip()
    return shows(DocumentText(evidence)) if evidence else None


def _literally(value: FieldValue, quote: DocumentText) -> bool:
    """Whether `quote` shows the value itself, not only what it follows from: a yes or no is
    never written as such."""
    match value:
        case Money():
            return quote.has_amount(value.amount)
        case Decimal():
            return quote.has_number(value)
        case Url():
            return quote.contains(value.value)
        case str():
            return quote.contains(value)
        case _:
            return False


@dataclass(frozen=True)
class _Reading:
    """How the OCR read the pages (`pages`), and the words Tesseract read on them by page
    (`words`; none for pages the vision language model read, or read before words were kept)."""

    pages: tuple[PageReading, ...] = ()
    words: Mapping[int, tuple[ReadWord, ...]] = _NO_WORDS


async def _ocr_reading(
    store: ObjectStore,
    document: Document,
    history: Sequence[NodeRun],
    checks: Sequence[FieldCheck],
) -> _Reading:
    """How the OCR read the pages, by its latest entry that made a text (as
    `PipelineService.reading` tells it); nothing for a document recognised before readings, or
    with text of its own. The words it kept beside the archive only where one of `checks`
    passed."""
    entry = ProcessingHistory(history).latest(Node.OCR, made=True)
    pages = () if entry is None else OcrOutput.from_json(entry.result.output).readings
    if not pages or not any(check.ok and check.value is not None for check in checks):
        return _Reading(pages)
    key = reading_key(document.id)
    try:
        data = await store.get(key)
        words = await asyncio.to_thread(lambda: reading_from_json(json.loads(data)))
    except NotFoundError:
        words = None
    except ValueError, ValidationError:
        log.warning("the words of the reading cannot be read", extra={"key": key})
        words = None
    return _Reading(pages, words or _NO_WORDS)


def _date_shown(value: JsonValue) -> Callable[[DocumentText], bool] | None:
    """How a quote shows a checked date (ISO), as the quote check reads it."""
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return lambda text: text.has_date(day)


def _field_shown(
    definition: FieldDefinition, value: JsonValue
) -> Callable[[DocumentText], bool] | None:
    """How a quote shows a checked value of `definition`, as the quote check reads it."""
    try:
        parsed = field_from_json(definition, value)
    except ValidationError:
        return None
    match parsed:
        case Period():
            period = parsed
            return lambda text: text.has_period(period)
        case date():
            day = parsed
            return lambda text: text.has_date(day)
        case _:
            return lambda text: _literally(parsed, text)


def _readable(
    check: FieldCheck,
    reading: _Reading,
    threshold: float,
    shows: Callable[[DocumentText], bool] | None,
    name: str | None = None,
) -> FieldCheck:
    """A checked value is only suggested where it was not read sure: in a poorly read place
    (counting content only), or where a word of the value itself was read unsure. The value's
    words are those in its quote's boxes that show it (`shows`); its place, the content words
    around them (`surroundings`). A quote without a place (its words not one run on the page,
    or put together by the model) leaves the value itself to be found among the words of the
    pages (`value_on_pages`), where it stands just once. Where the value's words are not found
    (no words kept, a value not written as such, or not just once), or too few words stand
    around them, the place is the page of the quote, or any recognised page if the quote was
    not found on one."""
    if not check.ok or check.value is None:
        return check
    places: list[_Place] = []
    for location in check.locations:
        words = reading.words.get(location.page, ())
        found = None if shows is None else value_words(words_at(location, words), shows)
        places.append((location, words, found))
    if not places and shows is not None and (alone := value_on_pages(reading.words, shows)):
        page, value = alone
        boxes = tuple(word.box for word in value if word.box is not None)
        if boxes:
            places.append((Location(page, boxes), reading.words[page], value))
    reason = _poorly_read(places, reading.pages, threshold)
    if reason is None:
        unsure = [word.confidence for *_, value in places for word in value or () if word.unsure]
        if not unsure:
            return check
        reason = because(ReasonCode.VALUE_READ_UNSURE, unsure=min(unsure))
    return check.suggested((reason if name is None else reason.about(name),))


_LABELLED = frozenset({FieldType.AMOUNT, FieldType.NUMBER, FieldType.DATE, FieldType.PERIOD})
"""The types whose label is checked (`.knowledge/architecture/label-check.md`)."""


async def _labelled(
    store: ObjectStore,
    document: Document,
    checks: Sequence[FieldCheck],
    definitions: Sequence[FieldDefinition],
    given: Mapping[FieldId, Proposal],
) -> list[FieldCheck]:
    """Each check of a field the model gave a value for, with its label check (`check_label`).
    A value that does not stand by its label (`apart`) is only suggested, uncertain
    (`.knowledge/closed/label-enforcement.md`); the other outcomes are recorded only. The value
    is the checked one, or else the suggestion; a type other than `_LABELLED` is not checked
    (unknown). The words of the parsed text are loaded only where a field of such a type has a
    label."""
    read = [
        definition.id in given and given[definition.id].value is not None
        for definition in definitions
    ]
    if not any(read):
        return list(checks)
    wanted = any(
        asked and definition.data_type in _LABELLED and given[definition.id].label is not None
        for asked, definition in zip(read, definitions, strict=True)
    )
    pages = await load_layout(store, document.id) if wanted else {}

    def label(check: FieldCheck, definition: FieldDefinition) -> LabelCheck:
        text = given[definition.id].label
        if definition.data_type not in _LABELLED:
            return LabelCheck(text, LabelOutcome.UNKNOWN)
        value = check.value if check.value is not None else check.suggestion
        shows = None if value is None else _field_shown(definition, value)
        return check_label(text, pages, check.locations, shows)

    def labelled(check: FieldCheck, definition: FieldDefinition) -> FieldCheck:
        found = label(check, definition)
        check = replace(check, label=found)
        if found.outcome is not LabelOutcome.APART or not check.ok or check.value is None:
            return check
        apart = because(ReasonCode.LABEL_APART, label=found.text or "")
        return check.suggested((apart.about(definition.name),))

    def all_labelled() -> list[FieldCheck]:
        return [
            labelled(check, definition) if asked else check
            for check, definition, asked in zip(checks, definitions, read, strict=True)
        ]

    try:
        return await asyncio.to_thread(all_labelled)
    except Exception:  # a failure of the check must not fail the node
        log.warning(
            "the labels were not checked", exc_info=True, extra={"document_id": str(document.id)}
        )
        return list(checks)


type _Place = tuple[Location, Sequence[ReadWord], tuple[ReadWord, ...] | None]
"""A place of a quote, the words Tesseract read on its page and those of the value there (None
where they are not found)."""


def _poorly_read(
    places: Sequence[_Place], pages: Sequence[PageReading], threshold: float
) -> Reason | None:
    """Why a value stands in a poorly read place, at any of its quote's places; None if it
    does not. A place is the content around the value's words there, or, without them or with
    too few words around, the page; without places, any recognised page. A page whose
    surroundings were judged at one place is not judged as a whole for another place on it
    where the value's words were not found."""
    if not places:
        poor = next((page for page in pages if page.poor(threshold)), None)
        return None if poor is None else poor.describe()
    judged: set[int] = set()
    for location, words, value in places:
        around = None if value is None else surroundings(words, value)
        if around is not None:
            if around.poor():
                return around.describe()
            judged.add(location.page)
    for location, _, _ in places:
        if location.page in judged:
            continue
        poor = next(
            (page for page in pages if page.page == location.page and page.poor(threshold)), None
        )
        if poor is not None:
            return poor.describe()
    return None


def _about(reasons: Sequence[Reason], name: str) -> tuple[Reason, ...]:
    """`reasons` about the custom field `name` (`Reason.subject`)."""
    return tuple(reason.about(name) for reason in reasons)


def _raw(value: JsonValue) -> JsonValue:
    """A value as the model gave it, for a reason: text as it is, anything else as JSON text."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _common(field: str, proposal: Proposal) -> dict[str, Any]:
    return {"field": field, "proposed": proposal.value, "evidence": proposal.evidence}


def _verified(
    common: dict[str, Any],
    value: JsonValue,
    proposal: Proposal,
    facts: DocumentText,
    shown: bool,
    unshown: Reason,
    *,
    literal: bool,
) -> FieldCheck:
    """The check of a value read from the text: the quoted passage must appear in it, and the
    text must show the value (`shown`; why not: `unshown`). A `literal` value (an amount,
    number, date, text or link) also needs a quoted passage that shows it."""
    quoted = quote_reason(
        proposal.evidence, facts.contains, lambda _: bool(common["quote_shows_value"])
    )
    if quoted is not None and (literal or quoted.code is ReasonCode.QUOTE_NOT_IN_TEXT):
        reason = quoted
    elif not shown:
        reason = unshown
    else:
        return FieldCheck(outcome=Outcome.OK, confidence=1, value=value, **common)
    return FieldCheck(
        outcome=Outcome.UNCERTAIN,
        confidence=0,
        reasons=(reason,),
        suggestion=value,
        **common,
    )


# --- values -----------------------------------------------------------------------------------


def _parse_value(
    definition: FieldDefinition,
    raw: JsonValue,
    facts: DocumentText,
    language: str | None,
    default_currency: str | None = None,
    received: date | None = None,
) -> FieldValue:
    """A proposed value read leniently, as a person writes it (`2.111,68 €`, `12.03.2026`,
    `ja`; an ambiguous number the way the text shows it, else as the document's `language`
    writes it), then checked against the definition. ValidationError if it does not fit."""
    value: object = raw
    match definition.data_type:
        case FieldType.NUMBER:
            value = _number(raw, facts, language)
        case FieldType.AMOUNT if isinstance(raw, dict):
            number, currency = _number(raw.get("amount"), facts, language), raw.get("currency")
            if number is not None:
                code = currency.strip().upper() if isinstance(currency, str) else ""
                value = Money(number, code)
        case FieldType.AMOUNT if isinstance(raw, str):
            amount = read_amount(raw, facts, language=language, default=default_currency)
            value = None if amount is None else Money(*amount)
        case FieldType.DATE if isinstance(raw, str):
            value = read_date(raw, facts, received=received)
        case FieldType.BOOLEAN if isinstance(raw, str):
            truth = truth_value(raw)
            value = raw if truth is None else truth
        case FieldType.LINK if isinstance(raw, str):
            value = Url(raw.strip())
        case FieldType.TEXT | FieldType.CHOICE if isinstance(raw, str):
            value = raw.strip()
    return definition.validate(value)


def _number(raw: JsonValue, facts: DocumentText, language: str | None) -> Decimal | None:
    """A number given as JSON number or as written."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        number = Decimal(str(raw))
        return number if number.is_finite() else None
    return read_number(raw, facts, language=language) if isinstance(raw, str) else None


# --- helpers ----------------------------------------------------------------------------------


def _listed_tags(tags: Sequence[Tag], facts: DocumentText, limit: int) -> list[Tag]:
    """All tags if they fit the limit; otherwise first those named in the text."""
    if len(tags) <= limit:
        return list(tags)
    text_key = match_key(facts.raw)
    named = [tag for tag in tags if mentions(text_key, match_key(tag.name))]
    rest = [tag for tag in tags if tag not in named]
    return sorted((named + rest)[:limit], key=lambda tag: sort_key(tag.name))


def _listed_contacts(contacts: Sequence[Contact], facts: DocumentText, limit: int) -> list[Contact]:
    """The contacts whose names or aliases the text shows most (see `named_share`), at most
    `limit`; none the text does not show at all."""
    text_key = match_key(facts.raw)
    words = frozenset(text_key.split())
    scored = [
        (max(named_share(text_key, words, match_key(own)) for own in contact.names()), contact)
        for contact in contacts
    ]
    ranked = sorted(
        ((score, contact) for score, contact in scored if score > 0),
        key=lambda entry: (-entry[0], sort_key(entry[1].name)),
    )
    return [contact for _, contact in ranked[:limit]]


def _by_id[T: Contact | DocumentType | Tag](items: Sequence[T], id: JsonValue) -> T:
    return next(item for item in items if str(item.id) == id)


def _entered(check: FieldCheck, current: JsonValue | None) -> FieldCheck:
    """The check of a field a person decided on the confirmation this reading follows
    (`given_before_reading`): as sure as they are, with their value (`current`, None if they left
    it empty), whatever was read. The quote and the remarks tell of the value read; they stay
    only if it is the same."""
    if current is not None and (check.value if check.ok else check.suggestion) == current:
        return replace(check, outcome=Outcome.OK, value=current, suggestion=None, confidence=1.0)
    return FieldCheck(
        field=check.field,
        outcome=Outcome.OK,
        confidence=1.0,
        proposed=check.proposed,
        value=current,
    )


def _kept(check: FieldCheck, document: Document, current: JsonValue | None) -> FieldCheck:
    """In a run that reads a new version of the original (`Processing.new_version`), what a
    person confirmed stays: a value read the same is OK, also where its check was uncertain
    (its reasons stay, as remarks); one read differently or not at all is not applied but
    suggested, uncertain, for the inbox to decide. A value nobody confirmed, or no value, goes
    as in any run."""
    if not document.processing.new_version or document.confirmed_at is None or current is None:
        return check
    if check.ok and check.value == current:
        return check
    if not check.ok and check.suggestion == current:
        # As sure as the person who confirmed it.
        return replace(check, outcome=Outcome.OK, value=current, suggestion=None, confidence=1.0)
    return check.suggested((because(ReasonCode.NEW_VERSION_DIFFERS),))


def _kept_tags(check: FieldCheck, document: Document) -> FieldCheck:
    """As `_kept` for the tags: in a new version's run tags a person confirmed are not added
    to; tags read beyond them are suggested."""
    if not document.processing.new_version or document.confirmed_at is None:
        return check
    read = {str(item) for item in as_list(check.value)} if check.ok else set()
    if read <= {str(tag) for tag in document.tag_ids}:
        return check
    return check.suggested((because(ReasonCode.NEW_VERSION_DIFFERS),))


def _id_json(id: UUID | None) -> str | None:
    return None if id is None else str(id)


def _applied[T](check: FieldCheck, convert: Callable[[str], T]) -> T | Unset:
    if check.ok and isinstance(check.value, str):
        return convert(check.value)
    return UNSET


def _model_version(answer: StructuredAnswer) -> str:
    return f"{answer.model} ({answer.fingerprint})" if answer.fingerprint else answer.model


def _answered(answers: Sequence[StructuredAnswer], answer: JsonValue) -> JsonObject:
    """The output of a model node that got its answer: how many requests it took, the answer
    and the tokens of each request."""
    return {
        "attempts": len(answers),
        "answer": answer,
        TOKENS: tokens_of(item.usage for item in answers),
    }
