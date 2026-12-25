"""The stored exchanges with the language model: JSON both ways, one entry per run."""

from dataclasses import replace

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.exchanges import (
    AnswerJson,
    ModelCall,
    RunExchange,
    answer_json,
    exchanges_from_json,
    exchanges_to_json,
    tokens_of,
    with_run,
)
from lekto.core.domain.json_value import JsonObject


def call(answer: str = "{}") -> ModelCall:
    return ModelCall(
        system="You read one document.",
        user="Contacts: …",
        answer=answer,
        model="qwen3:8b",
        usage={"prompt_tokens": 2318, "completion_tokens": 184, "eval_duration": 3030000000},
    )


def test_runs_go_to_json_and_back() -> None:
    runs = [RunExchange(run=1, calls=(call("x"), call())), RunExchange(run=3, calls=(call(),))]
    assert exchanges_from_json(exchanges_to_json(runs)) == runs


def test_a_call_in_three_parts_keeps_them_and_its_note() -> None:
    """Since `propose-6`: system, document, task, and once more the note to answer again; only
    what was sent is stored."""
    first = ModelCall(system="S", document="D", task="T", answer="no json", model="m", usage={})
    second = ModelCall(
        system="S", document="D", task="T", retry="not JSON", answer="{}", model="m", usage={}
    )
    assert first.to_json() == {
        "system": "S",
        "document": "D",
        "task": "T",
        "answer": "no json",
        "model": "m",
        "usage": {},
    }
    runs = [RunExchange(run=1, calls=(first, second))]
    assert exchanges_from_json(exchanges_to_json(runs)) == runs
    # A file of an earlier version reads as one message.
    old = ModelCall.from_json({"system": "S", "user": "U", "answer": "{}", "model": "m"})
    assert (old.user, old.document, old.task, old.retry) == ("U", "", "", None)


def test_a_run_replaces_its_earlier_entry_and_stays_in_order() -> None:
    runs = [RunExchange(run=2, calls=(call("old"),)), RunExchange(run=1, calls=(call(),))]
    updated = with_run(runs, RunExchange(run=2, calls=(call("new"),)))
    assert [(run.run, run.calls[0].answer) for run in updated] == [(1, "{}"), (2, "new")]
    assert [run.run for run in with_run(updated, RunExchange(run=4, calls=()))] == [1, 2, 4]


@pytest.mark.parametrize(
    "data",
    [None, {}, {"runs": "x"}, {"runs": [{"run": "1", "calls": []}]}, {"runs": [{"run": 1}]}],
)
def test_damaged_files_are_refused(data: object) -> None:
    with pytest.raises(ValidationError):
        exchanges_from_json(data)  # type: ignore[arg-type]


def test_runs_start_at_one() -> None:
    with pytest.raises(ValidationError):
        RunExchange(run=0, calls=())


def test_the_tokens_of_calls_from_their_usage_reports() -> None:
    usage: JsonObject = {"prompt_tokens": 12, "completion_tokens": 5, "total_duration": 9}
    assert tokens_of([usage, {}]) == [
        {"prompt": 12, "completion": 5, "usage": usage},
        {"prompt": None, "completion": None, "usage": {}},
    ]


def test_the_tokens_an_endpoint_took_from_its_cache() -> None:
    """OpenAI, Groq and LiteLLM report them in the details; Anthropic's counts through LiteLLM
    also on their own. Without a word about it, none."""
    openai: JsonObject = {"prompt_tokens": 2400, "prompt_tokens_details": {"cached_tokens": 2048}}
    anthropic: JsonObject = {"prompt_tokens": 2400, "cache_read_input_tokens": 1900}
    (first, second) = tokens_of([openai, anthropic])
    assert (first["cached"], second["cached"]) == (2048, 1900)  # type: ignore[index, call-overload]
    zero: JsonObject = {"prompt_tokens_details": {"cached_tokens": 0}}
    assert tokens_of([zero])[0]["cached"] == 0  # type: ignore[index, call-overload]


def test_the_tokens_of_anthropic_s_report() -> None:
    """Its `input_tokens` are the prompt's rest beside what was read from the cache and written
    to it; the prompt is the sum. The output counts the thinking."""
    usage: JsonObject = {
        "input_tokens": 120,
        "cache_creation_input_tokens": 1500,
        "cache_read_input_tokens": 2000,
        "cache_creation": {"ephemeral_5m_input_tokens": 1500, "ephemeral_1h_input_tokens": 0},
        "output_tokens": 400,
        "output_tokens_details": {"thinking_tokens": 250},
        "service_tier": "standard",
    }
    assert tokens_of([usage], request="facts") == [
        {
            "prompt": 3620,
            "completion": 400,
            "cached": 2000,
            "written": 1500,
            "thinking": 250,
            "request": "facts",
            "usage": usage,
        }
    ]
    # Without the cache's counts, the prompt is the rest alone.
    plain: JsonObject = {"input_tokens": 120, "output_tokens": 40}
    assert tokens_of([plain]) == [{"prompt": 120, "completion": 40, "usage": plain}]


def test_written_and_thinking_in_openai_s_report_where_it_says() -> None:
    """LiteLLM passes Anthropic's cache counts on in OpenAI's report; OpenAI names the tokens
    of reasoning. The prompt stays `prompt_tokens`."""
    usage: JsonObject = {
        "prompt_tokens": 2400,
        "completion_tokens": 300,
        "cache_creation_input_tokens": 1800,
        "cache_read_input_tokens": 0,
        "completion_tokens_details": {"reasoning_tokens": 120},
    }
    (entry,) = tokens_of([usage])
    assert entry == {
        "prompt": 2400,
        "completion": 300,
        "cached": 0,
        "written": 1800,
        "thinking": 120,
        "usage": usage,
    }


def test_a_report_in_both_forms_counts_openai_s_totals() -> None:
    """With `prompt_tokens` beside Anthropic's counts, the prompt is `prompt_tokens`, not the
    sum of `input_tokens` and the cache's; the completion likewise `completion_tokens`."""
    usage: JsonObject = {
        "prompt_tokens": 2400,
        "input_tokens": 100,
        "cache_read_input_tokens": 1800,
        "completion_tokens": 300,
        "output_tokens": 280,
    }
    assert tokens_of([usage]) == [
        {"prompt": 2400, "completion": 300, "cached": 1800, "usage": usage}
    ]


def test_the_json_of_an_answer_is_the_whole_or_its_last_object() -> None:
    whole = '{"a": 1}'
    assert answer_json(whole) == AnswerJson(0, 8)
    fenced = '```json\n{"a": 1}\n```'
    assert answer_json(fenced) == AnswerJson(8, 16)
    corrected = '{"a": 1}\n\nWait — corrected: {"a": 2}'
    at = corrected.index('{"a": 2}')
    assert answer_json(corrected) == AnswerJson(at, at + 8, last=True)
    assert answer_json('{"a": 1} Corrected: {"a": ') is None  # cut off: nothing withdrawn
    assert answer_json("no json") is None


def test_a_call_tells_the_part_of_its_answer_read() -> None:
    """For the processing tab, which strikes through what Lekto discarded."""
    answer = '{"a": 1} Wait — corrected: {"a": 2}'
    call = ModelCall(system="s", document="<doc>", task="t", answer=answer, model="m", usage={})
    at = answer.index('{"a": 2}')
    assert call.read_part() == (at, at + 8)
    assert replace(call, answer='{"a": 2}').read_part() is None  # read whole
    assert replace(call, document="", user="a page").read_part() == (at, at + 8)  # the VLM's
    assert replace(call, answer="").read_part() is None  # not there yet
