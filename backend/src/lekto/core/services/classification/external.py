"""Model calls a webhook takes over (`.knowledge/architecture/model-calls-via-tasks.md`).

An admin's webhook that serves as `propose` or `extract` (`ModelCallRole`,
`serving_model_call`) replaces the language model of the configuration for that request: the
node sends a task with the context, no prompt (the consumer makes its own), and waits for the
answer ("running externally"). The answer is checked as a model's is: its structure when it
comes (`check_answer`: one that does not fit is refused with 422 and fails the task), its values
by the judge and the fields node, as the model's are. An error answer, an invalid one and none
by the deadline fail the node (red); there is no second attempt.

What goes out: the text in full, the structure (`content.json`) and the page images as signed
links (`tasks.files`), the master data the prompt would list, and the answer's JSON Schema
with the rules of the system prompt as descriptions. Lekto's guard against instructions in the
text and the budget for the text are the consumer's.

`propose` also asks for the facts the facts call of the language model reads (`facts-3`): the
kinds, roles and holders with what they mean, and the IBANs the patterns read in the text
(`numbers`). The schema asks for `facts` and `holders` like every other part; an answer
without them is taken too and keeps no facts of the model. The contract stays
`propose-ext-1`: the facts only add to it, and a consumer that goes by its name keeps working
(`.knowledge/closed/facts-task-kind.md`).
"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from lekto.core.domain.document_facts import ReadFact
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.holders import ReadHolder
from lekto.core.domain.identifiers import Key
from lekto.core.domain.ids import FieldId
from lekto.core.domain.json_value import JsonObject, JsonValue, as_object
from lekto.core.domain.pipeline import (
    MODEL,
    TRUNCATED,
    Node,
    NodeResult,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.tasks import DEFAULT_TIMEOUT, Task, TaskKind, TaskStatus
from lekto.core.domain.validation import one_line
from lekto.core.domain.webhooks import ModelCallKind, Webhook
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services.classification.answers import (
    AnswerError,
    Proposal,
    ProposeAnswer,
    described,
    extract_schema,
    facts_schema,
    parse_extract,
    parse_facts,
    parse_holders,
    parse_propose,
)
from lekto.core.services.classification.prompts import (
    EVIDENCE_RULE,
    EXTRACT_RULE,
    FACT_KINDS,
    FACT_ROLES,
    FACTS_RULE,
    HOLDERS,
    HOLDERS_RULE,
    LABEL_RULE,
    NO_INVENTION,
    VALUE_FORMS,
    WRITTEN_FORMS,
    Listed,
    propose_rules,
)
from lekto.core.services.exchanges import keep_answer, keep_request
from lekto.core.services.objects import text_key
from lekto.core.services.tasks.desk import Ask, TaskDesk, TaskRequest
from lekto.core.services.tasks.files import STRUCTURE, page_file
from lekto.core.services.tasks.settling import Delegation, end_task
from lekto.core.services.webhooks.management import serving_model_call

PROPOSE_CONTRACT = "propose-ext-1"
EXTRACT_CONTRACT = "extract-ext-1"
"""The versions of the contexts a model call sends; the processing log names them where it
names the prompt of the language model."""
CONTRACT = "contract"
"""Key of the contract in the context, in `Task.context` and in the node's input."""
EXTERNAL = "external"
"""`model_version` of a node a webhook answered for without naming what answered."""

NODES: Mapping[TaskKind, Node] = {TaskKind.PROPOSE: Node.SIGNAL_LLM, TaskKind.EXTRACT: Node.FIELDS}
_ROLES: Mapping[TaskKind, ModelCallKind] = {
    TaskKind.PROPOSE: ModelCallKind.PROPOSE,
    TaskKind.EXTRACT: ModelCallKind.EXTRACT,
}
_FIELDS, _SPACES = "fields", "spaces"
_FACTS, _HOLDERS = "facts", "holders"


# --- the context --------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelCallContext:
    """What a model call sends (`tasks.desk.Contract`): `document` without the links,
    `lists` the master data and the answer's schema, `pages` how many page images there are to
    link, `keys` what the node needs to read the answer (the contract and the keys of fields
    and spaces)."""

    contract: str
    document: JsonObject
    lists: JsonObject
    pages: int
    keys: JsonObject

    def body(self, task: JsonObject, link: Callable[[str], str]) -> JsonObject:
        document: JsonObject = {
            **self.document,
            "structure": link(STRUCTURE),
            "page_images": [link(page_file(number)) for number in range(1, self.pages + 1)],
        }
        return {CONTRACT: self.contract, "task": task, "document": document, **self.lists}

    def logged(self) -> str:
        """The context as the document keeps it (`exchanges`): without the task and the links;
        `page_images` says how many pages were offered as images."""
        document: JsonObject = {**self.document, "page_images": self.pages}
        kept = {CONTRACT: self.contract, "document": document, **self.lists}
        return json.dumps(kept, ensure_ascii=False, indent=2)


@dataclass(frozen=True)
class ListedSpace:
    """A space a proposal may choose, by its key (`s1`, ...): what the prompt calls it and
    what is written about it."""

    id: UUID
    label: str
    description: str | None = None

    @property
    def prompt_label(self) -> str:
        return self.label + (f": {self.description}" if self.description else "")


def _document(document: Document, text: str) -> JsonObject:
    return {
        "filename": document.original_filename,
        "media_type": document.media_type,
        "pages": document.page_count,
        "received": document.created_at.date().isoformat(),
        "text": text,
    }


def _field(definition: FieldDefinition, forms: Mapping[FieldType, str]) -> JsonObject:
    item: JsonObject = {
        "name": definition.name,
        "type": definition.data_type.value,
        "form": forms[definition.data_type],
    }
    if definition.data_type is FieldType.CHOICE:
        item["choices"] = list(definition.choices)
    if definition.description:
        item["description"] = definition.description
    return item


def _propose_descriptions(language: str) -> Mapping[str, str]:
    rules = propose_rules(language)
    return {
        "": f"The metadata proposed for the document. {NO_INVENTION}",
        **rules,
        "new_document_type": rules["document_type"],
        "new_tags": rules["tags"],
        "sender.evidence": EVIDENCE_RULE,
        "document_date.evidence": EVIDENCE_RULE,
        "fields.key": "the key of the field (`fields` of the context)",
        "fields.value": "the value as written in the document (an amount with its currency)",
        "fields.evidence": EVIDENCE_RULE,
        "fields.label": LABEL_RULE,
        _FACTS: f"{FACTS_RULE} The kinds and roles are `fact_kinds` and `fact_roles`.",
        "facts.evidence": EVIDENCE_RULE,
        "facts.label": LABEL_RULE,
        _HOLDERS: (f"{HOLDERS_RULE} The listed numbers are `numbers`, the holders `holder_kinds`."),
    }


def with_facts(schema: JsonObject) -> JsonObject:
    """The schema of `propose` with the parts of the facts call (`facts`, `holders`), required
    like every other part (strict, usable as structured output)."""
    parts = facts_schema([kind.value for kind in FACT_KINDS], [r.value for r in FACT_ROLES])
    properties = {
        **(as_object(schema.get("properties")) or {}),
        **(as_object(parts["properties"]) or {}),
    }
    return {**schema, "properties": properties, "required": list(properties)}


def propose_context(
    document: Document,
    text: str,
    *,
    contacts: Sequence[Listed],
    document_types: Sequence[tuple[Listed, Sequence[tuple[str, FieldDefinition]]]],
    general: Sequence[tuple[str, FieldDefinition]],
    tags: Sequence[str],
    spaces: Mapping[str, ListedSpace],
    schema: JsonObject,
    language: str,
    numbers: Sequence[Key] = (),
) -> ModelCallContext:
    """The context of `propose` (`PROPOSE_CONTRACT`): what the task of the prompt lists
    (`prompts.propose_task`) and that of the facts call (`prompts.facts_task`; `numbers`: the
    IBANs the patterns read in the text), as JSON, with the schema of the answer (described by
    the rules of the prompts; `language`: that of a new name, `prompts.propose_rules`)."""
    fields: dict[str, FieldDefinition] = {}
    for _, typed in document_types:
        fields.update(typed)
    fields.update(general)
    lists: JsonObject = {
        "contacts": [
            {"name": item.name, "aliases": list(item.aliases), "topics": list(item.topics)}
            for item in contacts
        ],
        "document_types": [
            {
                "name": listed.name,
                "description": listed.description,
                "fields": [key for key, _ in typed],
            }
            for listed, typed in document_types
        ],
        "fields": {key: _field(definition, WRITTEN_FORMS) for key, definition in fields.items()},
        "general_fields": [key for key, _ in general],
        "tags": list(tags),
        "spaces": [
            {"key": key, "label": space.label, "description": space.description}
            for key, space in spaces.items()
        ],
        "fact_kinds": {kind.value: text for kind, text in FACT_KINDS.items()},
        "fact_roles": {role.value: text for role, text in FACT_ROLES.items()},
        "numbers": [{"kind": kind.value, "value": value} for kind, value in numbers],
        "holder_kinds": {holder.value: text for holder, text in HOLDERS.items()},
        "answer_schema": described(with_facts(schema), _propose_descriptions(language)),
    }
    keys: JsonObject = {
        CONTRACT: PROPOSE_CONTRACT,
        _FIELDS: {key: str(definition.id) for key, definition in fields.items()},
        _SPACES: {key: str(space.id) for key, space in spaces.items()},
    }
    return ModelCallContext(
        PROPOSE_CONTRACT, _document(document, text), lists, document.page_count or 0, keys
    )


def extract_context(
    document: Document,
    text: str,
    document_type: str | None,
    keys: Mapping[str, FieldDefinition],
) -> ModelCallContext:
    """The context of `extract` (`EXTRACT_CONTRACT`): the fields to read, by key, with the
    schema of the answer."""
    descriptions = {"": f"The values of the fields. {NO_INVENTION}", _FIELDS: EXTRACT_RULE}
    for key, definition in keys.items():
        about = f'"{one_line(definition.name)}"'
        if definition.description:
            about += f": {one_line(definition.description)}"
        descriptions |= {
            f"{_FIELDS}.{key}": about,
            f"{_FIELDS}.{key}.value": VALUE_FORMS[definition.data_type],
            f"{_FIELDS}.{key}.evidence": EVIDENCE_RULE,
            f"{_FIELDS}.{key}.label": LABEL_RULE,
        }
    lists: JsonObject = {
        "document_type": document_type,
        _FIELDS: {key: _field(definition, VALUE_FORMS) for key, definition in keys.items()},
        "answer_schema": described(extract_schema(dict(keys)), descriptions),
    }
    sent: JsonObject = {
        CONTRACT: EXTRACT_CONTRACT,
        _FIELDS: {key: str(definition.id) for key, definition in keys.items()},
    }
    return ModelCallContext(
        EXTRACT_CONTRACT, _document(document, text), lists, document.page_count or 0, sent
    )


# --- the answer ---------------------------------------------------------------------------------


def check_answer(task: Task, answer: JsonValue) -> None:
    """ValidationError if `answer` to a model call does not have the structure the context
    asked for (as a model's answer is checked); nothing for other tasks."""
    try:
        if task.kind is TaskKind.PROPOSE:
            _proposal(task.context, answer)
            _facts(answer)
        elif task.kind is TaskKind.EXTRACT:
            _values(task.context, answer)
    except AnswerError as error:
        raise ValidationError(str(error)) from None


@dataclass(frozen=True)
class Proposed:
    """What a webhook answered for `propose`: the proposal, the ids of the fields and spaces by
    the keys sent, and the facts and holders it read (None: the answer has none)."""

    answer: ProposeAnswer
    fields: dict[str, FieldId]
    spaces: dict[str, UUID]
    facts: list[ReadFact] | None
    holders: list[ReadHolder] | None


def proposal_of(task: Task) -> Proposed:
    """The answered proposal with its facts. AnswerError if it does not fit (it was checked
    when it came)."""
    read = _facts(task.answer)
    return Proposed(
        _proposal(task.context, task.answer),
        {key: FieldId(UUID(id)) for key, id in _ids(task.context, _FIELDS).items()},
        {key: UUID(id) for key, id in _ids(task.context, _SPACES).items()},
        None if read is None else read[0],
        None if read is None else read[1],
    )


def values_of(task: Task) -> dict[FieldId, Proposal]:
    """The answered values by field id. AnswerError if they do not fit."""
    ids = _ids(task.context, _FIELDS)
    return {
        FieldId(UUID(ids[key])): value for key, value in _values(task.context, task.answer).items()
    }


def _proposal(context: JsonObject, answer: JsonValue) -> ProposeAnswer:
    """The proposal, without the facts and holders (`_facts`); the contract of before had
    none."""
    proposal = as_object(answer)
    if proposal is not None:
        answer = {key: value for key, value in proposal.items() if key not in (_FACTS, _HOLDERS)}
    return parse_propose(
        json.dumps(answer), list(_ids(context, _FIELDS)), list(_ids(context, _SPACES))
    )


def _facts(answer: JsonValue) -> tuple[list[ReadFact], list[ReadHolder]] | None:
    """The facts and holders of an answer to `propose`, read as the facts call's are; None
    without `facts` (a consumer may leave them out). AnswerError if they do not fit."""
    proposal = as_object(answer)
    if proposal is None or _FACTS not in proposal:
        return None
    parts = json.dumps({key: proposal[key] for key in (_FACTS, _HOLDERS) if key in proposal})
    return parse_facts(parts), parse_holders(parts)


def _values(context: JsonObject, answer: JsonValue) -> dict[str, Proposal]:
    return parse_extract(json.dumps(answer), list(_ids(context, _FIELDS)))


def _ids(context: JsonObject, name: str) -> dict[str, str]:
    return {
        key: value
        for key, value in (as_object(context.get(name)) or {}).items()
        if isinstance(value, str)
    }


# --- the task -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelCallState:
    """How the model call `kind` of a node stands in the document's run: its latest `task`,
    the `webhook` that serves the kind now and the name of the task's webhook (`webhook`
    without a task)."""

    kind: TaskKind
    desk: TaskDesk
    task: Task | None
    webhook: Webhook | None
    name: str

    @property
    def settled(self) -> Task | None:
        """The task, if it ended: the node reads what it brought."""
        return self.task if self.task is not None and self.task.status.settled else None

    @property
    def sent(self) -> bool:
        """Whether the task is open: it went out and the node waits."""
        return self.task is not None and self.task.status is TaskStatus.OPEN

    def input(self, document: Document, text: str) -> JsonObject:
        """The node's input for the log: the text as it went, the contract and the webhook,
        and what answered (`MODEL`)."""
        task = self.task
        assert task is not None
        input: JsonObject = {
            "text": text_key(document.id),
            "characters": len(text),
            "sent": len(text),
            TRUNCATED: False,
            CONTRACT: task.context.get(CONTRACT),
            "webhook": self.name,
            "task": str(task.id),
        }
        for name in (_FIELDS, _SPACES):
            if name in task.context:
                input[name] = task.context[name]
        if task.producer:
            input[MODEL] = task.producer
        return input

    def failed(self, input: JsonObject) -> NodeResult:
        """The node's result when the task ended without an answer (red)."""
        task = self.task
        assert task is not None and task.status is not TaskStatus.ANSWERED
        reason = task.reason or because(ReasonCode.TASK_RUN_OVER)
        return NodeResult(
            outcome=Outcome.FAILED,
            reasons=(reason,),
            model_version=task.producer or EXTERNAL,
            input=input,
        )

    def unfit(self, input: JsonObject, detail: str) -> NodeResult:
        """The node's result when the answer does not fit what was sent (red)."""
        unfit = because(ReasonCode.TASK_INVALID, webhook=self.name, detail=detail)
        return NodeResult(
            outcome=Outcome.FAILED,
            reasons=(unfit,),
            model_version=self.model_version,
            input=input,
        )

    @property
    def model_version(self) -> str:
        assert self.task is not None
        return self.task.producer or EXTERNAL


async def model_call_state(
    uow: UnitOfWorkFactory, desk: TaskDesk | None, document: Document, kind: TaskKind
) -> ModelCallState | None:
    """How the model call stands; None if no webhook answers it in the document's run (none
    serves the kind, and no task was placed): the language model of the configuration does,
    if there is one."""
    if desk is None:
        return None
    async with uow() as unit:
        task = await _latest(unit, document, kind)
        webhook = await serving_model_call(unit, _ROLES[kind])
        used = webhook if task is None else await unit.webhooks.find(task.webhook_id)
    if task is None and webhook is None:
        return None
    name = used.name if used is not None else str(task.webhook_id) if task is not None else ""
    return ModelCallState(kind, desk, task, webhook, name)


async def _latest(uow: UnitOfWork, document: Document, kind: TaskKind) -> Task | None:
    """The latest task of the model call in the document's run; one cancelled because its
    webhook serves no more does not count: the node asks anew."""
    tasks = await uow.tasks.list_for_run(document.id, NODES[kind], document.processing.run)
    return next(
        (
            task
            for task in reversed(tasks)
            if task.kind is kind and task.status is not TaskStatus.CANCELLED
        ),
        None,
    )


@dataclass(frozen=True)
class ExternalCall:
    """A node's run that hands its model call to a task (`DeferredResult`): in the transaction
    that stores it, the task is placed (sent, or waiting for room) unless it was, and the node
    waits for it. A task that ended meanwhile lets the node run anew at once. `context`: what
    to send; None while the task is open (nothing to send)."""

    state: ModelCallState
    context: ModelCallContext | None

    async def apply(
        self, uow: UnitOfWork, document: Document, now: datetime
    ) -> NodeResult | Delegation:
        kind = self.state.kind
        node = NODES[kind]
        task = await _latest(uow, document, kind)
        if task is not None and task.status.settled:
            return Delegation(None, again=True)
        if task is not None and task.status is TaskStatus.OPEN:
            return Delegation(task.deadline)
        if document.processing.status is not ProcessingStatus.PROCESSING:
            # The run failed meanwhile: the document goes out to no one.
            stopped = because(ReasonCode.TASK_RUN_STOPPED, webhook=self.state.name)
            if task is not None:  # it waited for room: it frees its place
                task.cancel(stopped, now)
                await end_task(uow, task, now, storing=document.id)
            return NodeResult(outcome=Outcome.UNCERTAIN, reasons=(stopped,))
        if self.context is None:
            return Delegation(None, again=True)  # it waits to be sent: the next run sends it
        serving = await serving_model_call(uow, _ROLES[kind])
        webhook = serving if task is None else await uow.webhooks.find(task.webhook_id)
        if webhook is None or serving is None or serving.id != webhook.id:
            # The role moved on (or the webhook went) since the node read it: it asks anew,
            # whoever answers now.
            if task is not None:
                gone = because(
                    ReasonCode.TASK_UNDELIVERED,
                    webhook=self.state.name,
                    error="the webhook serves the model call no more",
                )
                task.cancel(gone, now)
                await end_task(uow, task, now, storing=document.id)
            return Delegation(None, again=True)
        if task is None and (self.state.webhook is None or self.state.webhook.id != webhook.id):
            return Delegation(None, again=True)  # the context was made for another webhook
        role = webhook.model_call
        ask = Ask(
            kind=kind,
            step=None,
            webhook=webhook,
            timeout=task.timeout if task is not None else role.timeout if role else DEFAULT_TIMEOUT,
            request=TaskRequest(contract=self.context),
            task=task,
        )
        (placed,) = await self.state.desk.place(uow, document, node, [ask], now)
        if placed.status.settled:  # the request could not be made: the node reads why
            return Delegation(None, again=True)
        return Delegation(placed.deadline)


@dataclass(frozen=True)
class Answered[T]:
    """What a webhook's answer to a model call brought (`read`), and the run's input."""

    input: JsonObject
    read: T


async def by_webhook[T](
    outside: ModelCallState,
    store: ObjectStore,
    document: Document,
    node: Node,
    text: str,
    context: Callable[[], Awaitable[ModelCallContext]],
    read: Callable[[Task], T],
) -> Answered[T] | NodeResult | ExternalCall:
    """A model call a webhook takes over, as the model's signal and the fields node make it
    (SA-15): its answer as `read` reads it (kept beside what was sent), why it brought none
    (failed; unfit when `read` raises AnswerError), the call while it waits, or the call that
    sends the `context` built now (kept as the request)."""
    task = outside.settled
    if task is not None:
        input = outside.input(document, text)
        if task.status is not TaskStatus.ANSWERED:
            return outside.failed(input)
        try:
            answer = read(task)
        except AnswerError as error:  # checked when it came: the contract changed since
            return outside.unfit(input, str(error))
        written = json.dumps(task.answer, ensure_ascii=False, indent=2)
        await keep_answer(store, document, node, written, outside.model_version)
        return Answered(input, answer)
    if outside.sent:
        return ExternalCall(outside, None)
    sending = await context()
    await keep_request(store, document, node, await asyncio.to_thread(sending.logged))
    return ExternalCall(outside, sending)
