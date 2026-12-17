"""Where Lekto reads the presets of `lektohq/lekto-presets` (`.knowledge/plans/presets.md`).

First adapter: one download of the repository's archive (branch `main`) from GitHub over httpx2,
bounded in size and time, unpacked in memory. Tells nothing about the instance that asks.
"""

from typing import Protocol

from lekto.core.domain.presets import PresetFile


class PresetSourceError(Exception):
    """The presets could not be read; the message says why, without anything secret."""


class PresetSource(Protocol):
    async def files(self) -> list[PresetFile]:
        """The YAML files (`.yaml`, `.yml`) of the repository with their paths, in any order;
        other files are left out, and so is a file larger than `MAX_FILE_BYTES` or not in
        UTF-8. PresetSourceError if they cannot be read."""
        ...


MAX_FILE_BYTES = 1_048_576
"""The largest preset file read: 1 MiB, as for a pasted one."""
