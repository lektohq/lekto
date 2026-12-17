"""YAML of presets with PyYAML's safe loader, which builds no objects of a language.

Reading composes the node graph and turns it into JSON values itself, so that each part keeps its
line and aliases count each time they stand (`MAX_PARTS`, also against an alias that holds itself).
Truth values are those of YAML 1.2 (`true`, `false`), and a date stays text: a choice `no` or a
date in a title stays what was written.
"""

import math
import re

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.presets import YamlDocument, YamlPath
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.yaml_text import MAX_PARTS, YamlText

MAX_DEPTH = 64
"""The deepest a document may nest its mappings and lists."""

_BOOL = "tag:yaml.org,2002:bool"
_TIMESTAMP = "tag:yaml.org,2002:timestamp"
_ALLOWED = {
    "tag:yaml.org,2002:str",
    "tag:yaml.org,2002:int",
    "tag:yaml.org,2002:float",
    _BOOL,
    "tag:yaml.org,2002:null",
    "tag:yaml.org,2002:map",
    "tag:yaml.org,2002:seq",
}


class _Loader(yaml.SafeLoader):
    """The safe loader without YAML 1.1's truth words and timestamps."""

    yaml_implicit_resolvers = {  # noqa: RUF012 - PyYAML reads it from the class
        first: [(tag, pattern) for tag, pattern in resolvers if tag not in (_BOOL, _TIMESTAMP)]
        for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }


_Loader.add_implicit_resolver(
    _BOOL, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)


class _Dumper(yaml.SafeDumper):
    """The safe dumper, with the items of a list indented under their key."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


class _UnreadableError(Exception):
    def __init__(self, line: int, detail: str) -> None:
        super().__init__(detail)
        self.line = line
        self.detail = detail


class PyYamlText(YamlText):
    def load(self, text: str) -> YamlDocument:
        loader = _Loader(text)
        try:
            try:
                node = loader.get_single_node()
            except yaml.MarkedYAMLError as failure:
                mark = failure.problem_mark or failure.context_mark
                raise _UnreadableError(
                    mark.line + 1 if mark is not None else 1,
                    failure.problem or failure.context or "unreadable",
                ) from failure
            except yaml.YAMLError as failure:
                raise _UnreadableError(1, str(failure)) from failure
            except RecursionError as failure:
                raise _UnreadableError(1, "the document is nested too deeply") from failure
            if node is None:
                return YamlDocument(None, {})
            lines: dict[YamlPath, int] = {}
            data = _Reader(loader, lines).value(node, ())
            return YamlDocument(data, lines)
        except _UnreadableError as failure:
            raise ValidationError(
                because(ReasonCode.PRESET_YAML_UNREADABLE, line=failure.line, detail=failure.detail)
            ) from failure
        finally:
            loader.dispose()

    def dump(self, data: JsonValue) -> str:
        return yaml.dump(
            data,
            Dumper=_Dumper,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
            width=100,
        )


class _Reader:
    """Turns a node graph into JSON values, noting the line of each part."""

    def __init__(self, loader: _Loader, lines: dict[YamlPath, int]) -> None:
        self._loader = loader
        self._lines = lines
        self._parts = 0

    def value(self, node: Node, path: YamlPath) -> JsonValue:
        line = node.start_mark.line + 1
        self._parts += 1
        if self._parts > MAX_PARTS:
            raise _UnreadableError(line, f"more than {MAX_PARTS} parts")
        if len(path) > MAX_DEPTH:
            raise _UnreadableError(line, f"nested deeper than {MAX_DEPTH} levels")
        if node.tag not in _ALLOWED:
            raise _UnreadableError(line, f"the tag {node.tag} is not allowed")
        self._lines[path] = line
        if isinstance(node, MappingNode):
            return self._mapping(node, path)
        if isinstance(node, SequenceNode):
            return [self.value(item, (*path, index)) for index, item in enumerate(node.value)]
        assert isinstance(node, ScalarNode)
        return self._scalar(node, line)

    def _mapping(self, node: MappingNode, path: YamlPath) -> JsonValue:
        try:
            self._loader.flatten_mapping(node)  # merge keys (`<<`)
        except yaml.MarkedYAMLError as failure:
            line = node.start_mark.line + 1
            raise _UnreadableError(line, failure.problem or "unreadable") from None
        result: dict[str, JsonValue] = {}
        for key_node, value_node in node.value:
            key_line = key_node.start_mark.line + 1
            if not isinstance(key_node, ScalarNode) or key_node.tag != "tag:yaml.org,2002:str":
                raise _UnreadableError(key_line, "a key must be text")
            key = key_node.value
            if key in result:
                raise _UnreadableError(key_line, f"the key '{key}' stands twice")
            result[key] = self.value(value_node, (*path, key))
        return result

    def _scalar(self, node: ScalarNode, line: int) -> JsonValue:
        try:
            value = self._loader.construct_object(node)
        except yaml.YAMLError as failure:
            raise _UnreadableError(line, str(failure)) from None
        if isinstance(value, float) and not math.isfinite(value):
            raise _UnreadableError(line, "a number must be finite")
        if value is None or isinstance(value, str | bool | int | float):
            return value
        raise _UnreadableError(line, "a value must be text, a number, true, false or null")
