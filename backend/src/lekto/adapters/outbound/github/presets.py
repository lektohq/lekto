"""The presets of `lektohq/lekto-presets` from GitHub (`.knowledge/plans/presets.md`).

One unauthenticated GET of the archive of the branch `main` from GitHub's archive host; GitHub sees
the address and the user agent (`Lekto/<version>`), nothing else. The answer is bounded in size
(`MAX_ARCHIVE_BYTES`) and time (`TIMEOUT`) and unpacked in memory: only regular files, at most
`MAX_FILES` of them and `MAX_UNPACKED_BYTES` in all, of which the YAML files count.
"""

import asyncio
import io
import tarfile

import httpx2

from lekto.adapters.outbound.http_client import CONNECT_TIMEOUT, describe_failure
from lekto.core.domain.presets import PresetFile
from lekto.core.ports.preset_source import MAX_FILE_BYTES, PresetSource, PresetSourceError

URL = "https://codeload.github.com/lektohq/lekto-presets/tar.gz/refs/heads/main"
TIMEOUT = 10.0
"""Seconds for the whole download."""
MAX_ARCHIVE_BYTES = 10 * 1_048_576
"""The largest archive read: 10 MiB."""
MAX_UNPACKED_BYTES = 50 * 1_048_576
"""The most the files of the archive may hold together when unpacked."""
MAX_FILES = 5_000
"""The most entries of the archive looked at."""


class GitHubPresetSource(PresetSource):
    def __init__(
        self, *, user_agent: str, url: str = URL, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        """`transport` replaces the network in tests."""
        self._user_agent = user_agent
        self._url = url
        self._transport = transport

    async def files(self) -> list[PresetFile]:
        archive = await self._download()
        return await asyncio.to_thread(_unpack, archive)

    async def _download(self) -> bytes:
        try:
            async with asyncio.timeout(TIMEOUT):
                async with httpx2.AsyncClient(
                    transport=self._transport,
                    follow_redirects=False,
                    trust_env=False,
                    timeout=httpx2.Timeout(TIMEOUT, connect=min(CONNECT_TIMEOUT, TIMEOUT)),
                ) as client:
                    headers = {"User-Agent": self._user_agent}
                    async with client.stream("GET", self._url, headers=headers) as response:
                        if response.status_code != 200:
                            raise PresetSourceError(f"GitHub answered {response.status_code}")
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > MAX_ARCHIVE_BYTES:
                                raise PresetSourceError("the archive is too large")
                        return bytes(body)
        except (TimeoutError, httpx2.TimeoutException) as failure:
            raise PresetSourceError(f"no answer within {TIMEOUT:g} seconds") from failure
        except httpx2.HTTPError as failure:
            raise PresetSourceError(describe_failure(failure)) from failure


def _unpack(archive: bytes) -> list[PresetFile]:
    """The YAML files of a gzipped tar archive whose entries stand below one top folder."""
    found: list[PresetFile] = []
    unpacked = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for count, member in enumerate(tar):
                if count >= MAX_FILES:
                    raise PresetSourceError(f"the archive holds more than {MAX_FILES} entries")
                if not member.isfile():
                    continue
                unpacked += member.size
                if unpacked > MAX_UNPACKED_BYTES:
                    raise PresetSourceError("the archive unpacks too large")
                _, _, path = member.name.partition("/")
                if not path.endswith((".yaml", ".yml")) or member.size > MAX_FILE_BYTES:
                    continue
                content = tar.extractfile(member)
                if content is None:
                    continue
                try:
                    found.append(PresetFile(path=path, text=content.read().decode("utf-8")))
                except UnicodeDecodeError:
                    continue
    except (tarfile.TarError, EOFError, OSError) as failure:
        raise PresetSourceError("the answer is no archive") from failure
    return found
