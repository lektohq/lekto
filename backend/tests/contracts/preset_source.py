"""What every preset source does (`core/ports/preset_source.py`): the YAML files of the presets
repository with their paths, the rest left out; PresetSourceError when they cannot be read."""

import pytest

from lekto.core.domain.presets import PresetFile
from lekto.core.ports.preset_source import MAX_FILE_BYTES, PresetSource, PresetSourceError

FILES = [
    PresetFile("document-types/de/rechnung.yaml", "document_types:\n  - name: Rechnung\n"),
    PresetFile("fields/en/amount.yml", "fields:\n  - name: Amount\n    data_type: money\n"),
]
OTHERS = [
    PresetFile("README.md", "# lekto-presets\n"),
    PresetFile("LICENSE", "CC0\n"),
    PresetFile("tags/de/gross.yaml", "tags:\n  - name: x\n" + "#" * MAX_FILE_BYTES),
]


class PresetSourceContract:
    def source(self, files: list[PresetFile]) -> PresetSource:
        """A source whose repository holds `files`."""
        raise NotImplementedError

    def failing(self) -> PresetSource:
        """A source whose repository cannot be read."""
        raise NotImplementedError

    async def test_the_yaml_files_with_their_paths(self) -> None:
        found = await self.source(FILES + OTHERS).files()
        assert sorted(found, key=lambda file: file.path) == sorted(
            FILES, key=lambda file: file.path
        )

    async def test_none_is_none(self) -> None:
        assert await self.source([]).files() == []

    async def test_a_failure_is_a_preset_source_error(self) -> None:
        with pytest.raises(PresetSourceError):
            await self.failing().files()
