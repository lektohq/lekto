"""YAML text of presets (`.knowledge/plans/presets.md`): read with the line of each part, written
in one fixed form.

The text comes from people and from GitHub; reading builds JSON values only, never objects of a
language. First adapter: PyYAML, which needs no service and serves the memory container as well.
"""

from typing import Protocol

from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.presets import YamlDocument


class YamlText(Protocol):
    def load(self, text: str) -> YamlDocument:
        """The one document of `text` as JSON values: mappings with text keys, lists, text,
        whole and finite numbers, `true` and `false`, null; with the line of each part. Only
        `true` and `false` are truth values (`yes`, `no`, `on` and `off` stay text, as in YAML
        1.2), and a date stays text. An empty text is null. ValidationError
        (`preset_yaml_unreadable`, with the line) for text that is no such YAML: unreadable,
        several documents, a key that is no text, a tag of a language, or more parts than
        `MAX_PARTS` (aliases counted each time they stand)."""
        ...

    def dump(self, data: JsonValue) -> str:
        """`data` as YAML that `load` reads back to the same values: block style, keys in their
        order, lists indented under their key, text as it is (not escaped to ASCII), quoted
        where it would otherwise read as something else."""
        ...


MAX_PARTS = 200_000
"""The most mappings, lists and values one document may hold."""
