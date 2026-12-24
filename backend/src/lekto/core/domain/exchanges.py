"""What a node sent to the language model and what came back, per processing run.

The processing log names the prompt only by its version (`classify-2`); the rendered messages
are kept beside the document, one file per node with every run. A person checking a document
reads them there; nothing in the pipeline reads them back.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-events.md`.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    as_int,
    as_list,
    as_object,
    loads,
    objects_in,
)

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


@dataclass(frozen=True)
class AnswerJson:
    """Where the JSON of a model's answer stands in it, from `start` to `end` (characters):
    the whole answer or the inside of a Markdown fence around it, or (`last`) the last JSON
    object of an answer that is no JSON as a whole."""

    start: int
    end: int
    last: bool = False


def answer_json(content: str) -> AnswerJson | None:
    """The JSON a model's answer holds. The whole answer, without a Markdown fence around it;
    if that is no JSON, its last JSON object, with words around or between. None if it holds
    none, or the last one is cut off."""
    fenced = _FENCE.match(content)
    start, end = fenced.span(1) if fenced else (0, len(content))
    text = content[start:end]
    try:
        loads(text)
    except ValueError:
        pass
    else:
        return AnswerJson(start, end)
    try:
        found = objects_in(text)
    except ValueError:
        return None
    if not found or found[-1].value is None:
        return None
    return AnswerJson(start + found[-1].start, start + found[-1].end, last=True)


def retry_note(error: str) -> str:
    """After an answer that did not fit the schema: what was wrong, and to answer again. It
    follows the task."""
    return (
        f"Your previous answer was not valid: {error}. Answer the task again with exactly one "
        "JSON object that follows the schema, and nothing before or after it: no explanation, "
        "no earlier version. If you correct a value, write only the corrected object."
    )


@dataclass(frozen=True, kw_only=True)
class SentImage:
    """A page image that went with a call (`LEKTO_LLM_PAGE_IMAGES`): its page and its size in
    pixels, not its content."""

    page: int
    width: int
    height: int

    def to_json(self) -> JsonObject:
        return {"page": self.page, "width": self.width, "height": self.height}

    @classmethod
    def from_json(cls, data: JsonValue) -> SentImage:
        found = as_object(data) or {}
        page, width, height = (as_int(found.get(key)) for key in ("page", "width", "height"))
        if page is None or width is None or height is None:
            raise ValidationError(f"invalid image {data!r}")
        return cls(page=page, width=width, height=height)


@dataclass(frozen=True, kw_only=True)
class ModelCall:
    """One request and its answer: `answer` is the model's text as it came, `usage` the
    endpoint's usage report (empty if it sent none). A call of the signal or the fields node
    (since `propose-6`, `extract-6`) sent the system prompt, the `document`, the `task` and,
    once more after an unfit answer, the note to answer again (`retry`); a call of one message
    has it as `user`: a page the VLM read, the context a webhook got for a model call, a call
    before `propose-6`. `request`: a node's further request about the document (`facts`);
    empty for the first. `images`: the page images that went in the document's message after
    its text."""

    system: str
    answer: str
    model: str
    usage: JsonObject
    user: str = ""
    document: str = ""
    task: str = ""
    retry: str | None = None
    request: str = ""
    images: tuple[SentImage, ...] = ()

    def read_part(self) -> tuple[int, int] | None:
        """Where the part of the answer Lekto read stands, if it read a part (`answer_json`,
        `last`): the last JSON object of a call that sent a document, which the classification
        reads so; None for the whole answer and for another call (a page the VLM read)."""
        if not self.document:
            return None
        found = answer_json(self.answer)
        return (found.start, found.end) if found is not None and found.last else None

    def to_json(self) -> JsonObject:
        sent: JsonObject = {
            key: value
            for key, value in (
                ("user", self.user),
                ("document", self.document),
                ("task", self.task),
                ("retry", self.retry),
                ("request", self.request),
            )
            if value
        }
        if self.images:
            sent["images"] = [image.to_json() for image in self.images]
        return {
            "system": self.system,
            **sent,
            "answer": self.answer,
            "model": self.model,
            "usage": self.usage,
        }

    @classmethod
    def from_json(cls, data: JsonValue) -> ModelCall:
        if not isinstance(data, dict):
            raise ValidationError(f"invalid model call {data!r}")
        retry = data.get("retry")
        images = data.get("images")
        return cls(
            system=str(data.get("system", "")),
            user=str(data.get("user", "")),
            document=str(data.get("document", "")),
            task=str(data.get("task", "")),
            retry=retry if isinstance(retry, str) and retry else None,
            request=str(data.get("request", "")),
            images=tuple(SentImage.from_json(image) for image in as_list(images)),
            answer=str(data.get("answer", "")),
            model=str(data.get("model", "")),
            usage=as_object(data.get("usage")) or {},
        )


@dataclass(frozen=True, kw_only=True)
class RunExchange:
    """The calls of one node in processing run `run`: one, or two after an unfit answer, and
    those of a further request (`ModelCall.request`)."""

    run: int
    calls: tuple[ModelCall, ...]

    def __post_init__(self) -> None:
        if self.run < 1:
            raise ValidationError("run starts at 1")

    def to_json(self) -> JsonObject:
        return {"run": self.run, "calls": [call.to_json() for call in self.calls]}

    @classmethod
    def from_json(cls, data: JsonValue) -> RunExchange:
        if not isinstance(data, dict):
            raise ValidationError(f"invalid run exchange {data!r}")
        run, calls = as_int(data.get("run")), data.get("calls")
        if run is None or not isinstance(calls, list):
            raise ValidationError(f"invalid run exchange {data!r}")
        return cls(run=run, calls=tuple(ModelCall.from_json(call) for call in calls))


def exchanges_to_json(runs: Sequence[RunExchange]) -> JsonObject:
    return {"runs": [run.to_json() for run in runs]}


def exchanges_from_json(data: JsonValue) -> list[RunExchange]:
    """The runs of a stored file, oldest first."""
    runs = (as_object(data) or {}).get("runs")
    if not isinstance(runs, list):
        raise ValidationError("invalid exchanges: no list of runs")
    return sorted((RunExchange.from_json(run) for run in runs), key=lambda run: run.run)


def with_run(runs: Sequence[RunExchange], exchange: RunExchange) -> list[RunExchange]:
    """`runs` with `exchange` in place of an earlier one of the same run (a node that ran
    again within its run, e.g. after a lost lease), oldest first."""
    kept = [run for run in runs if run.run != exchange.run]
    return sorted([*kept, exchange], key=lambda run: run.run)


TOKENS = "tokens"
"""Where a node's output in the log keeps the tokens of its model calls (`tokens_of`)."""


class TokenKind(StrEnum):
    """The tokens of a model call the log counts: the input, of it those read from the cache
    and those written to it; the output, of it those of thinking."""

    PROMPT = "prompt"
    CACHED = "cached"
    WRITTEN = "written"
    COMPLETION = "completion"
    THINKING = "thinking"


def tokens_of(usages: Iterable[JsonObject], *, request: str | None = None) -> list[JsonValue]:
    """Per model call (a page, or once more after an answer that did not fit) its tokens and
    the endpoint's usage report as it came, as the log keeps them: `prompt` and `completion`
    in OpenAI's report or Anthropic's (`prompt_tokens`). Where the endpoint says: of the
    prompt's tokens `cached`, those it took from its cache (`cached_tokens`), and `written`,
    those it wrote to it; of the completion's `thinking`, those the model thought in.
    `request`: a node's further request about the document (`facts`), not another attempt of
    its first."""
    tokens: list[JsonValue] = []
    for usage in usages:
        entry: JsonObject = {
            TokenKind.PROMPT.value: prompt_tokens(usage),
            TokenKind.COMPLETION.value: completion_tokens(usage),
        }
        if (cached := cached_tokens(usage)) is not None:
            entry[TokenKind.CACHED.value] = cached
        if (written := as_int(usage.get("cache_creation_input_tokens"))) is not None:
            entry[TokenKind.WRITTEN.value] = written
        if (thinking := thinking_tokens(usage)) is not None:
            entry[TokenKind.THINKING.value] = thinking
        if request is not None:
            entry["request"] = request
        tokens.append(entry | {"usage": usage})
    return tokens


def prompt_tokens(usage: JsonObject) -> int | None:
    """All tokens of the prompt: OpenAI's `prompt_tokens`; in Anthropic's report, which has
    none, the sum of its `input_tokens` (those neither read from the cache nor written to it)
    and of those read and written. None where the report has neither."""
    if "prompt_tokens" in usage or "input_tokens" not in usage:
        return as_int(usage.get("prompt_tokens"))
    parts = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    counts = [as_int(usage.get(name)) for name in parts]
    return None if counts[0] is None else sum(count or 0 for count in counts)


def completion_tokens(usage: JsonObject) -> int | None:
    """All tokens of the completion: OpenAI's `completion_tokens` or Anthropic's
    `output_tokens`. None where the report has neither."""
    return as_int(usage.get("completion_tokens", usage.get("output_tokens")))


def thinking_tokens(usage: JsonObject) -> int | None:
    """Of the completion's tokens, those the model thought in: Anthropic's
    `output_tokens_details.thinking_tokens`, OpenAI's `completion_tokens_details.
    reasoning_tokens`. None where the report has neither."""
    for details, name in (
        ("output_tokens_details", "thinking_tokens"),
        ("completion_tokens_details", "reasoning_tokens"),
    ):
        found = as_int((as_object(usage.get(details)) or {}).get(name))
        if found is not None:
            return found
    return None


def cached_tokens(usage: JsonObject) -> int | None:
    """The prompt's tokens an endpoint read from its cache: `prompt_tokens_details.cached_tokens`,
    else `cache_read_input_tokens`. None where the report has neither."""
    details = as_object(usage.get("prompt_tokens_details")) or {}
    found = as_int(details.get("cached_tokens"))
    return found if found is not None else as_int(usage.get("cache_read_input_tokens"))
