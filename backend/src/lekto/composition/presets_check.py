"""`lekto presets check DIR`: the preset files below a folder, as `lektohq/lekto-presets` holds
them (`<kind>/<language>/<name>.yaml`), checked as an import reads them; needs no configuration.

A file is fine when its YAML can be read, its path names its kind and language, each of its
things has a name and only settings it knows, readable, and what it names that a preset holds
(a type, tag, field, webhook template or lens, also a field a template writes as
`field.<key>`) stands in the same file: a preset brings along what it needs. A field a type's
title pattern writes is one of the type's. Placeholders
(contacts, spaces, users, mailboxes, intake folders) are fine.
"""

import re
from collections.abc import Callable, Mapping
from pathlib import Path
from uuid import uuid4

from lekto.core.domain import preset_settings
from lekto.core.domain.errors import DomainError, ValidationError
from lekto.core.domain.fields import template_key
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.presets import (
    MAX_PRESET_BYTES,
    Key,
    PresetKind,
    PresetThing,
    Section,
    key,
    read_preset,
)
from lekto.core.domain.validation import name_key
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.yaml_text import YamlText

LANGUAGES = ("de", "en")
_LINE = re.compile(r"^line \d+: ")


def check_presets(directory: Path, yaml: YamlText, templates: TemplateRenderer) -> list[str]:
    """What is wrong with the preset files below `directory` (`.yaml`, `.yml`), each as
    `path:line: problem`, by path; empty when nothing is."""
    problems: list[str] = []
    files = sorted(
        path for path in directory.rglob("*") if path.is_file() and path.suffix in (".yaml", ".yml")
    )
    for path in files:
        name = path.relative_to(directory).as_posix()
        if any(part.startswith(".") for part in Path(name).parts):
            continue  # .github and the like
        problems += [
            f"{name}:{line}: {_LINE.sub('', text)}"
            for line, text in _check(path, name, yaml, templates)
        ]
    return problems


def _check(
    path: Path, name: str, yaml: YamlText, templates: TemplateRenderer
) -> list[tuple[int, str]]:
    data = path.read_bytes()
    if len(data) > MAX_PRESET_BYTES:
        return [(1, f"a preset has at most {MAX_PRESET_BYTES} bytes")]
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return [(1, "not in UTF-8")]
    try:
        preset = read_preset(yaml.load(text), name)
    except DomainError as error:
        return [(int(str(error.reason.params.get("line", 1))), error.reason.text)]
    problems = [
        (int(str(note.reason.params.get("line", 1))), note.reason.text) for note in preset.notes
    ]
    parts = name.split("/")
    sections = {section.value.replace("_", "-") for section in Section}
    if len(parts) != 3 or parts[0] not in sections or parts[1] not in LANGUAGES:
        problems.append(
            (
                1,
                f"expected <kind>/<language>/<name>.yaml: kind one of "
                f"{', '.join(sorted(sections))}, language one of {', '.join(LANGUAGES)}",
            )
        )
    elif not any(thing.kind.section == parts[0].replace("-", "_") for thing in preset.things):
        problems.append((1, f"the file holds nothing of '{parts[0]}'"))
    held = {thing.key for thing in preset.things}
    fields = {
        template_key(thing.name): thing for thing in preset.things if thing.kind is PresetKind.FIELD
    }
    for thing in preset.things:
        named: dict[Key, tuple[PresetKind, str]] = {}
        read = preset_settings.read(
            thing.kind, thing.name, thing.settings, _recorder(named), thing.line, thing.lines
        )
        problems += [
            (int(str(skipped.reason.params["line"])), skipped.reason.text)
            for skipped in read.skipped
        ]
        if read.refused is not None:
            problems.append((thing.line, read.refused.text))
        problems += _templates(thing, read.settings, templates, fields)
        for named_key, (kind, named_name) in named.items():
            if not kind.placeholder and named_key not in held and named_key != thing.key:
                problems.append(
                    (
                        thing.line,
                        f"the {thing.kind.thing} '{thing.name}' names the {kind.thing} "
                        f"'{named_name}', which the preset does not hold",
                    )
                )
    return sorted(problems, key=lambda problem: problem[0])


def _templates(
    thing: PresetThing,
    settings: JsonObject,
    templates: TemplateRenderer,
    fields: Mapping[str, PresetThing],
) -> list[tuple[int, str]]:
    """What is wrong with the templates of `thing`: one that is not a template, a field it
    writes that the preset does not hold, or in a type's title pattern one not of the type."""
    problems: list[tuple[int, str]] = []
    for setting, text in preset_settings.templates(thing.kind, settings):
        line = thing.lines.get(setting, thing.line)
        try:
            paths = templates.check(text)
        except ValidationError as error:
            problems.append((line, f"'{setting}': {error}"))
            continue
        for field_key in preset_settings.template_field_keys(paths):
            found = fields.get(field_key)
            if found is None:
                problems.append(
                    (
                        line,
                        f"the {thing.kind.thing} '{thing.name}' writes field.{field_key} in "
                        f"'{setting}', and the preset holds no field of that key",
                    )
                )
            elif setting == "title_pattern" and not _of_type(found, thing.name):
                problems.append(
                    (
                        line,
                        f"the {thing.kind.thing} '{thing.name}' writes field.{field_key} in "
                        f"'{setting}', and the field '{found.name}' is not one of its",
                    )
                )
    return problems


def _of_type(field: PresetThing, type_name: str) -> bool:
    """Whether the preset's field is one of the type's: of every type, or it among its types."""
    types = field.settings.get("document_types")
    return types is None or (
        isinstance(types, list) and name_key(type_name) in {name_key(str(n)) for n in types}
    )


def _recorder(named: dict[Key, tuple[PresetKind, str]]) -> Callable[[PresetKind, str], str]:
    """A stand-in for the ids of names, noting each name."""

    def record(kind: PresetKind, name: str) -> str:
        named.setdefault(key(kind, name), (kind, name))
        return str(uuid4())

    return record
