"""`lekto presets check DIR`: the preset files below a folder, as `lektohq/lekto-presets` holds
them (`<kind>/<language>/<name>.yaml`), checked as an import reads them; needs no configuration.

A file is fine when its YAML can be read, its path names its kind and language, each of its
things has a name and only settings it knows, readable, and what it names that a preset holds
(a type, tag, field, webhook template or lens) stands in the same file: a preset brings along
what it needs. Placeholders (contacts, spaces, users, mailboxes, intake folders) are fine.
"""

import re
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from lekto.core.domain import preset_settings
from lekto.core.domain.errors import DomainError
from lekto.core.domain.presets import (
    MAX_PRESET_BYTES,
    Key,
    Kind,
    Section,
    key,
    read_preset,
)
from lekto.core.ports.yaml_text import YamlText

LANGUAGES = ("de", "en")
_LINE = re.compile(r"^line \d+: ")


def check_presets(directory: Path, yaml: YamlText) -> list[str]:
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
            f"{name}:{line}: {_LINE.sub('', text)}" for line, text in _check(path, name, yaml)
        ]
    return problems


def _check(path: Path, name: str, yaml: YamlText) -> list[tuple[int, str]]:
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
    for thing in preset.things:
        named: dict[Key, tuple[Kind, str]] = {}
        read = preset_settings.read(
            thing.kind, thing.name, thing.settings, _recorder(named), thing.line, thing.lines
        )
        problems += [
            (int(str(skipped.reason.params["line"])), skipped.reason.text)
            for skipped in read.skipped
        ]
        if read.refused is not None:
            problems.append((thing.line, read.refused.text))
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


def _recorder(named: dict[Key, tuple[Kind, str]]) -> Callable[[Kind, str], str]:
    """A stand-in for the ids of names, noting each name."""

    def record(kind: Kind, name: str) -> str:
        named.setdefault(key(kind, name), (kind, name))
        return str(uuid4())

    return record
