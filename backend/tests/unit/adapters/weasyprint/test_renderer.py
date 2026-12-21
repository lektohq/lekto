"""A mail whose child ends at its time or memory limit fails its step at once; a child that ends
any other way is an error of Lekto's.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import signal
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

import pytest

from lekto.adapters.outbound.system import Completed
from lekto.adapters.outbound.system import child as module
from lekto.adapters.outbound.system.child import OUT_OF_MEMORY
from lekto.adapters.outbound.weasyprint import WeasyPrintMailRenderer
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.reasons import ReasonCode


def _renderer() -> WeasyPrintMailRenderer:
    return WeasyPrintMailRenderer("en", timeout=timedelta(minutes=1))


async def test_a_mail_child_out_of_time_is_too_complex(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def late(args: Sequence[str], **_: object) -> Completed:
        raise TimeoutError("did not finish")

    monkeypatch.setattr(module, "run_process", late)
    with pytest.raises(UnprocessableDocumentError) as raised:
        await _renderer().render(tmp_path / "mail.eml", tmp_path / "mail.pdf")
    assert raised.value.reason.code is ReasonCode.MAIL_TOO_COMPLEX


@pytest.mark.parametrize("returncode", [OUT_OF_MEMORY, -signal.SIGABRT, -signal.SIGKILL])
async def test_a_mail_child_beyond_its_memory_is_too_complex(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, returncode: int
) -> None:
    async def ended(args: Sequence[str], **_: object) -> Completed:
        return Completed(returncode=returncode, stdout="", stderr="")

    monkeypatch.setattr(module, "run_process", ended)
    with pytest.raises(UnprocessableDocumentError) as raised:
        await _renderer().render(tmp_path / "mail.eml", tmp_path / "mail.pdf")
    assert raised.value.reason.code is ReasonCode.MAIL_TOO_COMPLEX


async def test_a_mail_child_that_crashed_is_an_error_of_lektos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def ended(args: Sequence[str], **_: object) -> Completed:
        return Completed(returncode=-signal.SIGSEGV, stdout="", stderr="")

    monkeypatch.setattr(module, "run_process", ended)
    with pytest.raises(RuntimeError):
        await _renderer().render(tmp_path / "mail.eml", tmp_path / "mail.pdf")
