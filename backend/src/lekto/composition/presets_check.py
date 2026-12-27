"""`lekto presets check DIR`: the preset files below a folder, as `lektohq/lekto-presets` holds
them (`<kind>/<language>/<name>.yaml`), checked as an import reads them, then imported on trial
into an empty Lekto in memory; needs no configuration.

A file is fine when its YAML can be read, its path names its kind and language, each of its
things has a name and only settings it knows, readable, and what it names that a preset holds
(a type, tag, field, webhook template or lens, also a field a template writes as
`field.<key>`) stands in the same file: a preset brings along what it needs. A field a type's
title pattern writes is one of the type's. Placeholders
(contacts, spaces, users, mailboxes, intake folders) are fine. An import takes each of its things:
its settings fit together, and to what it names.
"""

import asyncio
import re
from collections.abc import Collection, Mapping
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from pydantic import AnyHttpUrl

from lekto.composition.container import Container, build_memory_container, build_services
from lekto.composition.settings import Settings
from lekto.core.domain import preset_settings
from lekto.core.domain.errors import DomainError, ValidationError
from lekto.core.domain.fields import template_key
from lekto.core.domain.intake_folders import IntakeFolder
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail import Mailbox, MailSecurity
from lekto.core.domain.master_data import Contact
from lekto.core.domain.presets import (
    MAX_PRESET_BYTES,
    PRESET_LANGUAGES,
    Key,
    Need,
    Needs,
    Preset,
    PresetKind,
    PresetPath,
    PresetThing,
    Section,
    read_preset,
)
from lekto.core.domain.presets import key as thing_key
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.domain.validation import name_key
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.yaml_text import YamlText
from lekto.core.services.presets import Decision, PlannedThing, PresetTarget, Source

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
    place = PresetPath.parse(name)
    if not place.complete or place.section is None:
        folders = sorted(section.folder for section in Section)
        problems.append(
            (
                1,
                f"expected <kind>/<language>/<name>.yaml: kind one of {', '.join(folders)}, "
                f"language one of {', '.join(PRESET_LANGUAGES)}",
            )
        )
    elif not any(thing.kind.section == place.section for thing in preset.things):
        problems.append((1, f"the file holds nothing of '{place.section.folder}'"))
    held = {thing.key for thing in preset.things}
    fields = {
        template_key(thing.name): thing for thing in preset.things if thing.kind is PresetKind.FIELD
    }
    placeholders: dict[Key, Need] = {}
    faulty: set[Key] = set()
    for thing in preset.things:
        named = Needs()
        before = len(problems)
        read = preset_settings.read(
            thing.kind, thing.name, thing.settings, named, thing.line, thing.lines
        )
        problems += [
            (int(str(skipped.reason.params["line"])), skipped.reason.text)
            for skipped in read.skipped
        ]
        if read.refused is not None:
            problems.append((thing.line, read.refused.text))
        problems += _templates(thing, read.settings, templates, fields)
        for need in named.found.values():
            if not need.kind.placeholder and need.key not in held and need.key != thing.key:
                problems.append(
                    (
                        thing.line,
                        f"the {thing.kind.thing} '{thing.name}' names the {need.kind.thing} "
                        f"'{need.name}', which the preset does not hold",
                    )
                )
        placeholders |= {key: need for key, need in named.found.items() if need.kind.placeholder}
        if len(problems) > before:
            faulty.add(thing.key)
    for planned in asyncio.run(_tried(text, preset, placeholders.values())):
        if thing_key(planned.kind, planned.name) in faulty:
            continue  # told already, the import only says it in other words
        reasons = [skipped.reason for skipped in planned.skipped]
        if planned.refused is not None and planned.refused.code is ReasonCode.PRESET_REFUSED:
            reasons.append(planned.refused)
        problems += [(int(str(reason.params["line"])), reason.text) for reason in reasons]
    return sorted(problems, key=lambda problem: problem[0])


async def _tried(
    text: str, preset: Preset, placeholders: Collection[Need]
) -> tuple[PlannedThing, ...]:
    """The things of the preset as an import into an empty Lekto takes them: by an admin, with
    everything of `placeholders` there and a URL for each webhook."""
    settings = Settings.model_construct(public_url=AnyHttpUrl("https://lekto.example.org"))
    container = build_memory_container(settings=settings)
    admin = await _prepared(container, placeholders)
    decisions = [
        Decision(thing.kind, thing.name, PresetTarget.CREATE, url="https://hooks.example.org")
        for thing in preset.things
        if thing.kind is PresetKind.WEBHOOK
    ]
    presets = build_services(container, settings).presets
    return (await presets.preview(admin, Source(yaml=text), decisions)).things


async def _prepared(container: Container, placeholders: Collection[Need]) -> Actor:
    """An admin, and a stand-in for each of `placeholders` whose name can be one (what names
    another is not tried); each user edits each space."""
    now = container.clock.now()
    admin = User.create(username="preset-check", role=Role.ADMIN, now=now)
    users = [admin]
    for need in placeholders:
        if need.kind is PresetKind.USER:
            with suppress(ValidationError):
                users.append(User.create(username=need.name, role=Role.USER, now=now))
    members = {user.id: SpaceRole.EDIT for user in users}
    async with container.unit_of_work() as uow:
        for user in users:
            await uow.users.add(user)
            await uow.spaces.add(Space.create_personal(user=user.id, now=now))
        for number, need in enumerate(placeholders):
            with suppress(ValidationError):
                match need.kind:
                    case PresetKind.SPACE:
                        await uow.spaces.add(Space.create(name=need.name, members=members, now=now))
                    case PresetKind.CONTACT:
                        await uow.contacts.add(Contact.create(name=need.name, now=now))
                    case PresetKind.MAILBOX:
                        await uow.mailboxes.add(_mailbox(need.name, now))
                    case PresetKind.FOLDER:
                        path = f"/intake/{number}"
                        folder = IntakeFolder.create(name=need.name, path=path, now=now)
                        await uow.intake_folders.add(folder)
        await uow.commit()
    return Actor(admin.id)


def _mailbox(name: str, now: datetime) -> Mailbox:
    return Mailbox.create(
        name=name,
        host="imap.example.org",
        port=993,
        security=MailSecurity.TLS,
        username="preset-check",
        now=now,
    )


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
