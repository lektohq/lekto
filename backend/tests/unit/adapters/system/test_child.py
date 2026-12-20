"""A task in a child: how the child serves it, and what the parent makes of how it ends, with the
reasons the adapter names and without.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import io
import json
import signal
from collections.abc import Sequence
from datetime import timedelta

import pytest

from lekto.adapters.outbound.system import Completed, child
from lekto.adapters.outbound.system.child import (
    OUT_OF_MEMORY,
    UNPROCESSABLE,
    Ends,
    Task,
    run_child,
    serve,
)
from lekto.adapters.outbound.system.process import last_line
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode, because

MODULE = "lekto.example"
REASON = json.dumps(because(ReasonCode.FILE_DAMAGED).to_json())
NAMED = Ends(
    too_complex=because(ReasonCode.PDF_TOO_COMPLEX),
    crashed=lambda ended: because(ReasonCode.PDF_UNREADABLE_DETAIL, detail=ended.name),
)


def _ending(monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str = "") -> None:
    async def ended(args: Sequence[str], **_: object) -> Completed:
        return Completed(
            returncode=returncode, stdout=stdout, stderr="Traceback\nKeyError: 'x'\n\n"
        )

    monkeypatch.setattr(child, "run_process", ended)


async def _run(ends: Ends) -> JsonValue:
    return await run_child(MODULE, "task", [], timeout=timedelta(minutes=1), memory=None, ends=ends)


@pytest.mark.parametrize(
    ("returncode", "expected"),
    [
        (OUT_OF_MEMORY, ReasonCode.PDF_TOO_COMPLEX),
        (-signal.SIGABRT, ReasonCode.PDF_TOO_COMPLEX),
        (-signal.SIGKILL, ReasonCode.PDF_TOO_COMPLEX),
        (-signal.SIGSEGV, ReasonCode.PDF_UNREADABLE_DETAIL),
    ],
)
async def test_a_child_beyond_its_limits_or_crashed_ends_as_the_adapter_names_it(
    monkeypatch: pytest.MonkeyPatch, returncode: int, expected: ReasonCode
) -> None:
    _ending(monkeypatch, returncode)
    with pytest.raises(UnprocessableDocumentError) as raised:
        await _run(NAMED)
    assert raised.value.reason.code is expected


@pytest.mark.parametrize("returncode", [OUT_OF_MEMORY, -signal.SIGKILL, -signal.SIGSEGV])
async def test_without_a_reason_named_it_is_an_error_of_lektos(
    monkeypatch: pytest.MonkeyPatch, returncode: int
) -> None:
    _ending(monkeypatch, returncode)
    with pytest.raises(RuntimeError, match=f"exit code {returncode}: KeyError: 'x'$"):
        await _run(Ends())


async def test_a_child_out_of_time(monkeypatch: pytest.MonkeyPatch) -> None:
    async def late(args: Sequence[str], **_: object) -> Completed:
        raise TimeoutError("did not finish")

    monkeypatch.setattr(child, "run_process", late)
    with pytest.raises(UnprocessableDocumentError) as raised:
        await _run(NAMED)
    assert raised.value.reason.code is ReasonCode.PDF_TOO_COMPLEX
    with pytest.raises(TimeoutError):
        await _run(Ends())


async def test_an_unprocessable_file_ends_with_the_childs_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ending(monkeypatch, UNPROCESSABLE, REASON)
    with pytest.raises(UnprocessableDocumentError) as raised:
        await _run(Ends())
    assert raised.value.reason.code is ReasonCode.FILE_DAMAGED


@pytest.mark.parametrize(
    ("returncode", "stdout"), [(1, ""), (0, "not json"), (UNPROCESSABLE, "not json")]
)
async def test_any_other_end_is_an_error_of_lektos(
    monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str
) -> None:
    _ending(monkeypatch, returncode, stdout)
    with pytest.raises(RuntimeError):
        await _run(NAMED)


def test_the_last_line_leaves_blank_lines_out() -> None:
    assert last_line("Traceback\n  KeyError: 'x'  \n\n") == "KeyError: 'x'"
    assert last_line("\n \n") == ""


def _served(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], task: Task, given: str
) -> tuple[int, str]:
    monkeypatch.setattr("sys.stdin", io.StringIO(given))
    code = serve(MODULE, {"task": task}, ["task", "argument"])
    return code, capsys.readouterr().out


def test_the_child_prints_its_answer_or_why_it_cannot(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def answers(args: Sequence[str], given: JsonValue) -> JsonValue:
        return {"args": list(args), "given": given}

    assert _served(monkeypatch, capsys, answers, '["a"]') == (
        0,
        '{"args": ["argument"], "given": ["a"]}',
    )
    assert json.loads(_served(monkeypatch, capsys, answers, "")[1])["given"] is None

    def unprocessable(args: Sequence[str], given: JsonValue) -> JsonValue:
        raise UnprocessableDocumentError(because(ReasonCode.FILE_DAMAGED))

    assert _served(monkeypatch, capsys, unprocessable, "") == (UNPROCESSABLE, REASON)

    def too_large(args: Sequence[str], given: JsonValue) -> JsonValue:
        raise MemoryError

    assert _served(monkeypatch, capsys, too_large, "") == (OUT_OF_MEMORY, "")
    assert serve(MODULE, {"task": answers}, ["other"]) == 2
