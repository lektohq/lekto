"""The presets of `lekto-presets` from GitHub's archive, against a stand-in for GitHub."""

import io
import tarfile

import httpx2
import pytest

from lekto.adapters.outbound.github import presets
from lekto.adapters.outbound.github.presets import MAX_ARCHIVE_BYTES, URL, GitHubPresetSource
from lekto.core.domain.presets import PresetFile
from lekto.core.ports.preset_source import PresetSource, PresetSourceError
from tests.contracts.preset_source import FILES, PresetSourceContract
from tests.http_stubs import CountedBody, answering, unreachable

TOP = "lekto-presets-main"


def _archive(files: list[PresetFile]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        folder = tarfile.TarInfo(TOP)
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        for file in files:
            data = file.text.encode()
            info = tarfile.TarInfo(f"{TOP}/{file.path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def source(transport: httpx2.AsyncBaseTransport) -> GitHubPresetSource:
    return GitHubPresetSource(user_agent="Lekto/0.24.0", transport=transport)


def _answering(status: int, body: bytes) -> GitHubPresetSource:
    return source(answering(status, content=body))


class TestGitHubPresetSource(PresetSourceContract):
    def source(self, files: list[PresetFile]) -> PresetSource:
        return _answering(200, _archive(files))

    def failing(self) -> PresetSource:
        return _answering(503, b"")


async def test_asks_for_the_archive_of_main_with_the_user_agent_only() -> None:
    seen: list[httpx2.Request] = []
    await source(answering(seen=seen, content=_archive(FILES))).files()
    [request] = seen
    assert str(request.url) == URL
    assert request.headers["User-Agent"] == "Lekto/0.24.0"
    assert "Authorization" not in request.headers
    assert "Cookie" not in request.headers


async def test_leaves_out_links_and_text_not_in_utf8() -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, data in [
            (FILES[0].path, FILES[0].text.encode()),
            ("tags/de/latin.yaml", "tags:\n  - name: Gebühr\n".encode("latin-1")),
        ]:
            info = tarfile.TarInfo(f"{TOP}/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo(f"{TOP}/tags/de/link.yaml")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    assert await _answering(200, buffer.getvalue()).files() == [FILES[0]]


async def test_an_archive_too_large_is_refused_and_not_read_to_its_end() -> None:
    chunk = 1_048_576
    body = CountedBody([b"x" * chunk] * (3 * MAX_ARCHIVE_BYTES // chunk))
    source = GitHubPresetSource(user_agent="Lekto/0.15.6", transport=answering(stream=body))
    with pytest.raises(PresetSourceError, match="too large"):
        await source.files()
    assert MAX_ARCHIVE_BYTES < body.read <= MAX_ARCHIVE_BYTES + chunk


async def test_an_answer_that_is_no_archive_is_refused() -> None:
    with pytest.raises(PresetSourceError, match="no archive"):
        await _answering(200, b"<html>rate limited</html>").files()


async def test_an_archive_that_unpacks_too_large_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(presets, "MAX_UNPACKED_BYTES", 10)
    with pytest.raises(PresetSourceError, match="unpacks too large"):
        await _answering(200, _archive(FILES)).files()


async def test_too_many_entries_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(presets, "MAX_FILES", 2)
    with pytest.raises(PresetSourceError, match="more than 2 entries"):
        await _answering(200, _archive(FILES)).files()


async def test_a_redirect_is_no_answer() -> None:
    with pytest.raises(PresetSourceError, match="302"):
        await _answering(302, b"").files()


async def test_no_network_is_an_error() -> None:
    with pytest.raises(PresetSourceError, match="cannot connect"):
        await source(unreachable()).files()
