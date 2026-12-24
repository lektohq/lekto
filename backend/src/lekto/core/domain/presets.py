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
and intake folders are placeholders, assigned on import and never created
(`PresetKind.placeholder`).
Reading is lenient: an unknown section, an entry without a name or a thing twice is left out
with a note (`Note`), the rest is read. Two presets may hold the same thing: it is taken once, its
sets of names (`MEMBERS`) joined, with a note only where the two differ in another setting. What a
thing's settings mean is in `preset_settings`.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from uuid import UUID, uuid4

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

    @property
    def folder(self) -> str:
        """Its folder in the presets repository."""
        return self.value.replace("_", "-")


PRESET_LANGUAGES = ("de", "en")
"""The languages the presets repository has folders for."""


@dataclass(frozen=True)
class PresetPath:
    """Where a preset file lies in the presets repository, `<kind>/<language>/<name>.yaml`: the
    section its folder names (None: none) and the language (None: the path has no folder for
    it); `complete`, whether the path is of that form, in one of `PRESET_LANGUAGES`."""

    section: Section | None
    language: str | None
    complete: bool

    @classmethod
    def parse(cls, path: str) -> PresetPath:
        folders = path.split("/")[:-1]
        named = folders[0] if folders else ""
        section = next((section for section in Section if section.folder == named), None)
        language = folders[1] if len(folders) >= 2 else None
        complete = section is not None and len(folders) == 2 and language in PRESET_LANGUAGES
        return cls(section, language, complete)


class PresetKind(StrEnum):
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


PLACEHOLDERS = frozenset(
    {PresetKind.CONTACT, PresetKind.SPACE, PresetKind.USER, PresetKind.MAILBOX, PresetKind.FOLDER}
)
TAG_KINDS: Mapping[TagScope, PresetKind] = {
    TagScope.DOCUMENT: PresetKind.TAG,
    TagScope.CONTACT: PresetKind.CONTACT_GROUP,
    TagScope.DOCUMENT_TYPE: PresetKind.DOCUMENT_TYPE_GROUP,
    TagScope.TOPIC: PresetKind.TOPIC,
}
_SCOPES = {kind: scope for scope, kind in TAG_KINDS.items()}
_SECTIONS: Mapping[PresetKind, Section] = {
    **dict.fromkeys(TAG_KINDS.values(), Section.TAGS),
    PresetKind.DOCUMENT_TYPE: Section.DOCUMENT_TYPES,
    PresetKind.FIELD: Section.FIELDS,
    PresetKind.WEBHOOK: Section.WEBHOOKS,
    PresetKind.RULE: Section.RULES,
    PresetKind.LENS: Section.LENSES,
}
_KINDS: Mapping[Section, PresetKind] = {
    Section.DOCUMENT_TYPES: PresetKind.DOCUMENT_TYPE,
    Section.FIELDS: PresetKind.FIELD,
    Section.WEBHOOKS: PresetKind.WEBHOOK,
    Section.RULES: PresetKind.RULE,
    Section.LENSES: PresetKind.LENS,
}
_THINGS: Mapping[PresetKind, Thing] = {
    PresetKind.TAG: Thing.DOCUMENT_TAG,
    PresetKind.CONTACT_GROUP: Thing.CONTACT_GROUP,
    PresetKind.DOCUMENT_TYPE_GROUP: Thing.DOCUMENT_TYPE_GROUP,
    PresetKind.TOPIC: Thing.TOPIC,
    PresetKind.DOCUMENT_TYPE: Thing.DOCUMENT_TYPE,
    PresetKind.FIELD: Thing.FIELD,
    PresetKind.WEBHOOK: Thing.WEBHOOK,
    PresetKind.RULE: Thing.RULE,
    PresetKind.LENS: Thing.LENS,
    PresetKind.CONTACT: Thing.CONTACT,
    PresetKind.SPACE: Thing.SPACE,
    PresetKind.USER: Thing.USER,
    PresetKind.MAILBOX: Thing.MAILBOX,
    PresetKind.FOLDER: Thing.INTAKE_FOLDER,
}


DOCUMENT_TYPES = "document_types"
REQUIRED_DOCUMENT_TYPES = "required_document_types"
HEADERS = "headers"
MEMBERS: Mapping[PresetKind, frozenset[str]] = {
    PresetKind.DOCUMENT_TYPE: frozenset({"groups"}),
    PresetKind.FIELD: frozenset({DOCUMENT_TYPES, REQUIRED_DOCUMENT_TYPES, "choices"}),
    PresetKind.WEBHOOK: frozenset({HEADERS}),
}
"""The settings of a kind that are sets of names: joined where two presets hold the same thing,
and with the one here's where it is overwritten. Missing, a set is empty, but a field without
`document_types` is one of every type (`ALL_WHEN_MISSING`)."""
ALL_WHEN_MISSING = frozenset({(PresetKind.FIELD, DOCUMENT_TYPES)})


type Key = tuple[PresetKind, str]
"""A thing by kind and name, as names are compared (`name_key`)."""


def key(kind: PresetKind, name: str) -> Key:
    return (kind, name_key(name))


@dataclass(frozen=True)
class Need:
    """What a thing names: by kind and name."""

    kind: PresetKind
    name: str

    @property
    def key(self) -> Key:
        return key(self.kind, self.name)


class Needs:
    """Notes what a thing names while its settings are read (`preset_settings.read`), each once
    in `found`; stands in for the ids of the names with those of `id_of`."""

    def __init__(self, id_of: Callable[[PresetKind, str], UUID] | None = None) -> None:
        self.found: dict[Key, Need] = {}
        self._id_of = id_of or (lambda kind, name: uuid4())

    def __call__(self, kind: PresetKind, name: str) -> str:
        self.add(kind, name)
        return str(self._id_of(kind, name))

    def add(self, kind: PresetKind, name: str) -> None:
        self.found.setdefault(key(kind, name), Need(kind, name))


@dataclass(frozen=True)
class Note:
    """What a preset holds that is not taken, and why; `file` the preset file it is in."""

    reason: Reason
    file: str | None = None


@dataclass(frozen=True)
class PresetThing:
    """A thing of a preset: its settings as written, without `name` (and `scope` of a tag);
    `line` where it starts, `lines` where each setting does; `file` the preset file it is in."""

    kind: PresetKind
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
        """Both presets; a thing of `other` that `self` holds is taken once: its sets of names
        joined (`joined`), its other settings the first's, with a note (`PRESET_DUPLICATE`) where
        they differ. ValidationError for more than `MAX_THINGS` together."""
        things = {thing.key: thing for thing in self.things}
        notes = [*self.notes, *other.notes]
        for thing in other.things:
            first = things.get(thing.key)
            if first is None:
                things[thing.key] = thing
                continue
            things[thing.key], differ = joined(first, thing)
            if differ:
                notes.append(_duplicate(thing))
        _check_count(len(things))
        return Preset(tuple(things.values()), tuple(notes))


def joined(first: PresetThing, other: PresetThing) -> tuple[PresetThing, bool]:
    """`first` with the sets of names of `other` (`MEMBERS`) joined to its own, its names first
    (compared as `name_key`), and whether the two differ in another setting. A set missing on one
    side is the other's, but one that is all when missing (`ALL_WHEN_MISSING`) joins only with a
    set: else it is a setting that differs, the first's taken."""
    members = MEMBERS.get(first.kind, frozenset())
    settings = dict(first.settings)
    differ = False
    for setting in dict.fromkeys([*first.settings, *other.settings]):
        mine, theirs = first.settings.get(setting), other.settings.get(setting)
        if mine == theirs:
            continue
        if setting in members and _joinable(first.kind, setting, mine, theirs):
            settings[setting] = _join(mine, theirs)
        elif mine != theirs:
            differ = True
    return replace(first, settings=settings), differ


def _joinable(kind: PresetKind, setting: str, mine: JsonValue, theirs: JsonValue) -> bool:
    if (kind, setting) in ALL_WHEN_MISSING:
        return isinstance(mine, list) and isinstance(theirs, list)
    return isinstance(mine, list | None) and isinstance(theirs, list | None)


def _join(mine: JsonValue, theirs: JsonValue) -> list[JsonValue]:
    joined_: list[JsonValue] = list(mine) if isinstance(mine, list) else []
    held = {name_key(str(item)) for item in joined_}
    for item in theirs if isinstance(theirs, list) else []:
        if name_key(str(item)) not in held:
            held.add(name_key(str(item)))
            joined_.append(item)
    return joined_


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
