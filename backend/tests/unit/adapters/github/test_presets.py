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


def _answering(
    status: int, body: bytes, seen: list[httpx2.Request] | None = None
) -> GitHubPresetSource:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return httpx2.Response(status, content=body)

    return GitHubPresetSource(user_agent="Lekto/0.24.0", transport=httpx2.MockTransport(handle))


class TestGitHubPresetSource(PresetSourceContract):
    def source(self, files: list[PresetFile]) -> PresetSource:
        return _answering(200, _archive(files))

    def failing(self) -> PresetSource:
        return _answering(503, b"")


async def test_asks_for_the_archive_of_main_with_the_user_agent_only() -> None:
    seen: list[httpx2.Request] = []
    await _answering(200, _archive(FILES), seen).files()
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


async def test_an_archive_too_large_is_refused() -> None:
    with pytest.raises(PresetSourceError, match="too large"):
        await _answering(200, b"x" * (MAX_ARCHIVE_BYTES + 1)).files()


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


async def test_a_redirect_is_not_followed() -> None:
    with pytest.raises(PresetSourceError, match="302"):
        await _answering(302, b"").files()


async def test_no_network_is_a_preset_source_error() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("unreachable", request=request)

    source = GitHubPresetSource(user_agent="Lekto/0.24.0", transport=httpx2.MockTransport(handle))
    with pytest.raises(PresetSourceError):
        await source.files()
