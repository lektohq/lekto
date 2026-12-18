"""Presets: setup shared as YAML (`.knowledge/plans/presets.md`).

A preset holds document types, tags, fields, webhook templates, rules and lenses, each in its
section, with the keys of the REST API and names instead of ids:

    document_types:
      - name: Invoice
        groups: [Money]
    tags:
      - name: Money
        scope: document_type
    fields:
      - name: Amount
        data_type: amount
        document_types: [Invoice]

What a thing names it finds in the preset or here by name; contacts, spaces, users, mailboxes
and intake folders are placeholders, assigned on import and never created (`Kind.placeholder`).
Reading is lenient: an unknown section, an entry without a name or a thing twice is left out
with a note (`Note`), the rest is read. Two presets may hold the same thing: the same in both, it
is taken once without a note. What a thing's settings mean is in `preset_settings`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.reasons import Reason, ReasonCode, Thing, because
from lekto.core.domain.validation import name_key

MAX_PRESET_BYTES = 1_048_576
"""The YAML of a preset, at most."""
MAX_THINGS = 500
"""The things of a preset, at most."""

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


class Section(StrEnum):
    """The sections of a preset, in the order an import creates what they hold."""

    TAGS = "tags"
    DOCUMENT_TYPES = "document_types"
    FIELDS = "fields"
    WEBHOOKS = "webhooks"
    RULES = "rules"
    LENSES = "lenses"


class Kind(StrEnum):
    """What a preset holds (a tag of each scope a kind of its own) and what its names refer to:
    those and the placeholders."""

    TAG = "tag"
    CONTACT_GROUP = "contact_group"
    DOCUMENT_TYPE_GROUP = "document_type_group"
    TOPIC = "topic"
    DOCUMENT_TYPE = "document_type"
    FIELD = "field"
    WEBHOOK = "webhook"
    RULE = "rule"
    LENS = "lens"
    CONTACT = "contact"
    SPACE = "space"
    USER = "user"
    MAILBOX = "mailbox"
    FOLDER = "folder"

    @property
    def placeholder(self) -> bool:
        """Never in a preset: assigned to one here, never created."""
        return self in PLACEHOLDERS

    @property
    def thing(self) -> Thing:
        """The noun of the reasons."""
        return _THINGS[self]

    @property
    def scope(self) -> TagScope | None:
        """The scope of a kind of tag; None for the others."""
        return _SCOPES.get(self)

    @property
    def section(self) -> Section | None:
        """Where a preset holds it; None for a placeholder."""
        return _SECTIONS.get(self)


PLACEHOLDERS = frozenset({Kind.CONTACT, Kind.SPACE, Kind.USER, Kind.MAILBOX, Kind.FOLDER})
TAG_KINDS: Mapping[TagScope, Kind] = {
    TagScope.DOCUMENT: Kind.TAG,
    TagScope.CONTACT: Kind.CONTACT_GROUP,
    TagScope.DOCUMENT_TYPE: Kind.DOCUMENT_TYPE_GROUP,
    TagScope.TOPIC: Kind.TOPIC,
}
_SCOPES = {kind: scope for scope, kind in TAG_KINDS.items()}
_SECTIONS: Mapping[Kind, Section] = {
    **dict.fromkeys(TAG_KINDS.values(), Section.TAGS),
    Kind.DOCUMENT_TYPE: Section.DOCUMENT_TYPES,
    Kind.FIELD: Section.FIELDS,
    Kind.WEBHOOK: Section.WEBHOOKS,
    Kind.RULE: Section.RULES,
    Kind.LENS: Section.LENSES,
}
_KINDS: Mapping[Section, Kind] = {
    Section.DOCUMENT_TYPES: Kind.DOCUMENT_TYPE,
    Section.FIELDS: Kind.FIELD,
    Section.WEBHOOKS: Kind.WEBHOOK,
    Section.RULES: Kind.RULE,
    Section.LENSES: Kind.LENS,
}
_THINGS: Mapping[Kind, Thing] = {
    Kind.TAG: Thing.DOCUMENT_TAG,
    Kind.CONTACT_GROUP: Thing.CONTACT_GROUP,
    Kind.DOCUMENT_TYPE_GROUP: Thing.DOCUMENT_TYPE_GROUP,
    Kind.TOPIC: Thing.TOPIC,
    Kind.DOCUMENT_TYPE: Thing.DOCUMENT_TYPE,
    Kind.FIELD: Thing.FIELD,
    Kind.WEBHOOK: Thing.WEBHOOK,
    Kind.RULE: Thing.RULE,
    Kind.LENS: Thing.LENS,
    Kind.CONTACT: Thing.CONTACT,
    Kind.SPACE: Thing.SPACE,
    Kind.USER: Thing.USER,
    Kind.MAILBOX: Thing.MAILBOX,
    Kind.FOLDER: Thing.INTAKE_FOLDER,
}


type Key = tuple[Kind, str]
"""A thing by kind and name, as names are compared (`name_key`)."""


def key(kind: Kind, name: str) -> Key:
    return (kind, name_key(name))


@dataclass(frozen=True)
class Note:
    """What a preset holds that is not taken, and why; `file` the preset file it is in."""

    reason: Reason
    file: str | None = None


@dataclass(frozen=True)
class PresetThing:
    """A thing of a preset: its settings as written, without `name` (and `scope` of a tag);
    `line` where it starts, `lines` where each setting does; `file` the preset file it is in."""

    kind: Kind
    name: str
    settings: JsonObject
    line: int
    lines: Mapping[str, int] = field(default_factory=dict)
    file: str | None = None

    @property
    def key(self) -> Key:
        return key(self.kind, self.name)


@dataclass(frozen=True)
class Preset:
    """What a preset holds, and what of it is not taken."""

    things: tuple[PresetThing, ...] = ()
    notes: tuple[Note, ...] = ()

    def __add__(self, other: Preset) -> Preset:
        """Both presets; a thing of `other` that `self` holds is left out, with a note
        (`PRESET_DUPLICATE`) where its settings differ. ValidationError for more than
        `MAX_THINGS` together."""
        held = {thing.key: thing for thing in self.things}
        things = list(self.things)
        notes = [*self.notes, *other.notes]
        for thing in other.things:
            first = held.get(thing.key)
            if first is None:
                held[thing.key] = thing
                things.append(thing)
            elif first.settings != thing.settings:
                notes.append(_duplicate(thing))
        _check_count(len(things))
        return Preset(tuple(things), tuple(notes))


def read_preset(document: YamlDocument, file: str | None = None) -> Preset:
    """The things of `document`. ValidationError (`PRESET_YAML_UNREADABLE`) for a document
    that is no mapping of sections, `PRESET_TOO_MANY` for more than `MAX_THINGS` things."""
    data = document.data
    if data is None:
        return Preset()
    if not isinstance(data, dict):
        raise ValidationError(
            because(
                ReasonCode.PRESET_YAML_UNREADABLE,
                line=document.line(()) or 1,
                detail=f"expected the sections {', '.join(Section)}",
            )
        )
    things: list[PresetThing] = []
    notes: list[Note] = []
    held: set[Key] = set()
    for name, items in data.items():
        line = document.line((name,)) or 1
        if name not in tuple(Section):
            notes.append(
                Note(because(ReasonCode.PRESET_SECTION_UNKNOWN, line=line, section=name), file)
            )
            continue
        if items is None:
            continue
        if not isinstance(items, list):
            notes.append(Note(_unreadable(line, f"{name}: expected a list"), file))
            continue
        for index, item in enumerate(items):
            found = _thing(document, Section(name), index, item, file)
            if isinstance(found, Note):
                notes.append(found)
            elif found.key in held:
                notes.append(_duplicate(found))
            else:
                held.add(found.key)
                things.append(found)
    _check_count(len(things))
    return Preset(tuple(things), tuple(notes))


def _thing(
    document: YamlDocument, section: Section, index: int, item: JsonValue, file: str | None
) -> PresetThing | Note:
    path: YamlPath = (section.value, index)
    line = document.line(path) or 1
    if not isinstance(item, dict):
        return Note(_unreadable(line, f"{section}[{index}]: expected a mapping"), file)
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        return Note(because(ReasonCode.PRESET_NAME_MISSING, line=line, section=section), file)
    settings = {key: value for key, value in item.items() if key != "name"}
    kind = _KINDS.get(section)
    if section is Section.TAGS:
        scope = settings.pop("scope", TagScope.DOCUMENT.value)
        if scope not in tuple(TagScope):
            return Note(
                because(
                    ReasonCode.PRESET_UNREADABLE,
                    line=line,
                    kind=Thing.TAG,
                    name=name.strip(),
                    detail=f"scope: one of {', '.join(TagScope)}, not {scope!r}",
                ),
                file,
            )
        kind = TAG_KINDS[TagScope(str(scope))]
    assert kind is not None
    lines = {
        key: found for key in settings if (found := document.lines.get((*path, key))) is not None
    }
    return PresetThing(kind, name.strip(), settings, line, lines, file)


def write_preset(things: list[PresetThing]) -> JsonObject:
    """The preset of `things`, as `read_preset` reads it: each section once, in the order of
    `Section`, its things in the order given."""
    data: JsonObject = {}
    for section in Section:
        items: list[JsonValue] = []
        for thing in things:
            if thing.kind.section is not section:
                continue
            item: JsonObject = {"name": thing.name}
            scope = thing.kind.scope
            if scope is not None and scope is not TagScope.DOCUMENT:
                item["scope"] = scope.value
            item.update(thing.settings)
            items.append(item)
        if items:
            data[section.value] = items
    return data


def _check_count(count: int) -> None:
    if count > MAX_THINGS:
        raise ValidationError(because(ReasonCode.PRESET_TOO_MANY, max=MAX_THINGS))


def _duplicate(thing: PresetThing) -> Note:
    return Note(
        because(
            ReasonCode.PRESET_DUPLICATE, line=thing.line, kind=thing.kind.thing, name=thing.name
        ),
        thing.file,
    )


def _unreadable(line: int, detail: str) -> Reason:
    return because(ReasonCode.PRESET_YAML_UNREADABLE, line=line, detail=detail)
