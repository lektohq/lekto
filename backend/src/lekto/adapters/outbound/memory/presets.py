"""Preset files from a list, for tests and the memory container."""

from lekto.core.domain.presets import PresetFile
from lekto.core.ports.preset_source import MAX_FILE_BYTES, PresetSource, PresetSourceError


class FakePresetSource(PresetSource):
    """Answers with the YAML files of `files_given`, or raises `error` while it is set; counts
    the questions."""

    def __init__(self, files: list[PresetFile] | None = None) -> None:
        self.files_given = list(files or [])
        self.error: str | None = None
        self.asked = 0

    async def files(self) -> list[PresetFile]:
        self.asked += 1
        if self.error is not None:
            raise PresetSourceError(self.error)
        return [
            file
            for file in self.files_given
            if file.path.endswith((".yaml", ".yml")) and len(file.text.encode()) <= MAX_FILE_BYTES
        ]
