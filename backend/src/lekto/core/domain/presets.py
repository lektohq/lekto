"""Presets: setup shared as YAML (`.knowledge/plans/presets.md`).

A preset file holds document types, tags, fields, rules, lenses and webhook templates by name; this
module holds what the core reads from it and writes into it.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lekto.core.domain.json_value import JsonValue

type YamlPath = tuple[str | int, ...]
"""Where a part of a YAML document stands: the keys and positions from the top."""


@dataclass(frozen=True)
class YamlDocument:
    """A YAML document read as JSON values, with the line (from 1) each mapping, list and value
    starts on."""

    data: JsonValue
    lines: Mapping[YamlPath, int] = field(default_factory=dict)

    def line(self, path: YamlPath) -> int | None:
        """The line of `path`, or of the nearest part around it that has one; None for none."""
        for end in range(len(path), -1, -1):
            if (found := self.lines.get(path[:end])) is not None:
                return found
        return None


@dataclass(frozen=True)
class PresetFile:
    """A YAML file of the presets repository: its path from the top of the repository
    (`document-types/de/rechnung.yaml`) and its text."""

    path: str
    text: str
