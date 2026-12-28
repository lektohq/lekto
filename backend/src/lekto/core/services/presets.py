"""Presets: setup shared as YAML (`domain.presets`), read from a pasted text or from the
repository `lektohq/lekto-presets` (the catalog), previewed, imported and exported.

A preview plans an import: each thing of the preset gets a target (`PresetTarget`: the one here
of the same name, a new one, another one here, or none), each thing it needs that the preset
does not hold too; placeholders (contacts, spaces, users, mailboxes, intake folders) are only
ever assigned. A thing that cannot be taken says why (`PlannedThing.refused`): unreadable, not
allowed, not to be saved, or it needs what is not assigned. One the same name has here is the
same or different (`PresetStatus`), with the settings that differ; it stays as it is unless
overwritten.

An import carries out the plan in one transaction, through the services as a person would (their
rights, checks and jobs; `PresetServices`). A thing they do not take is refused with their
reason, and the others are carried out without it. A preview does the same and keeps nothing:
it shows what an import would do. Rights as for making the thing by hand: master data admins and
whose role lets them create or maintain the kind, global rules admins, space rules the space's
editors, lenses and webhooks their owner. Why it is built so:
`.knowledge/architecture/presets-as-yaml.md`.
"""

from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from lekto.core.domain import preset_settings as settings_
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    PresetsUnavailableError,
    ValidationError,
)
from lekto.core.domain.fields import FieldDefinition, template_key
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    IntakeFolderId,
    LensId,
    MailboxId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    WebhookId,
)
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.lenses import LensChanges
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.presets import DOCUMENT_TYPES as FIELD_TYPES
from lekto.core.domain.presets import (
    HEADERS,
    MAX_PRESET_BYTES,
    REQUIRED_DOCUMENT_TYPES,
    TAG_KINDS,
    Key,
    Need,
    Needs,
    Note,
    Preset,
    PresetFile,
    PresetKind,
    PresetPath,
    PresetThing,
    Section,
    key,
    read_preset,
    write_preset,
)
from lekto.core.domain.reasons import Action, Reason, ReasonCode, because
from lekto.core.domain.rights import DOCUMENT_TYPES, FIELDS, Actor, TokenRight, Upkeep
from lekto.core.domain.rules import RuleScope
from lekto.core.domain.templates import unknown_values
from lekto.core.domain.users import User
from lekto.core.domain.validation import name_key
from lekto.core.ports.clock import Clock
from lekto.core.ports.preset_source import PresetSource, PresetSourceError
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.ports.yaml_text import YamlText
from lekto.core.services._access import admin_only, check_right, load_actor, master_data_right
from lekto.core.services._shared_unit import shared
from lekto.core.services.lenses import LensService
from lekto.core.services.master_data import MASTER_DATA_LOCK, MasterDataService
from lekto.core.services.rules.management import RuleService, check_edited_space, managed_rule
from lekto.core.services.webhooks.management import WebhookService, manageable_webhook

CATALOG_FOR = timedelta(hours=1)
"""How long the catalog read from GitHub is held."""

_MASTER_DATA = frozenset(
    {
        PresetKind.TAG,
        PresetKind.CONTACT_GROUP,
        PresetKind.DOCUMENT_TYPE_GROUP,
        PresetKind.TOPIC,
        PresetKind.DOCUMENT_TYPE,
        PresetKind.FIELD,
    }
)
_UPKEEP: Mapping[PresetKind, Upkeep] = {
    PresetKind.TAG: TagScope.DOCUMENT.upkeep,
    PresetKind.TOPIC: TagScope.TOPIC.upkeep,
    PresetKind.CONTACT_GROUP: TagScope.CONTACT.upkeep,
    PresetKind.DOCUMENT_TYPE_GROUP: TagScope.DOCUMENT_TYPE.upkeep,
    PresetKind.DOCUMENT_TYPE: DOCUMENT_TYPES,
    PresetKind.FIELD: FIELDS,
}
"""The rights of roles over each kind of master data."""
_WRITES: Mapping[PresetKind, TokenRight] = {
    **dict.fromkeys(_MASTER_DATA, TokenRight.MASTER_DATA_WRITE),
    PresetKind.RULE: TokenRight.RULES_WRITE,
    PresetKind.WEBHOOK: TokenRight.WEBHOOKS_WRITE,
    PresetKind.LENS: TokenRight.LENSES_WRITE,
}
"""The right of an API token an import needs to make or change a thing of the kind."""
_CREATED_LATER = {
    PresetKind.DOCUMENT_TYPE: (settings_.RETENTION, settings_.TITLE_PATTERN),
    **dict.fromkeys(
        (
            PresetKind.TAG,
            PresetKind.CONTACT_GROUP,
            PresetKind.DOCUMENT_TYPE_GROUP,
            PresetKind.TOPIC,
        ),
        (settings_.RETENTION,),
    ),
    PresetKind.FIELD: (settings_.TEMPLATE,),
}
"""What a new thing gets once every thing is made: it may name the others."""


@dataclass(frozen=True)
class PresetServices:
    """The services an import makes things through, each on the unit of work it is given."""

    master_data: Callable[[UnitOfWorkFactory], MasterDataService]
    rules: Callable[[UnitOfWorkFactory], RuleService]
    webhooks: Callable[[UnitOfWorkFactory], WebhookService]
    lenses: Callable[[UnitOfWorkFactory], LensService]


class PresetTarget(StrEnum):
    """What a thing of a preset, or one it needs, becomes."""

    EXISTING = "existing"  # the one here of the same name
    CREATE = "create"  # a new one, of the preset's settings or those given
    MAP = "map"  # another one here, of the same kind (`Decision.id`)
    SKIP = "skip"  # none: what needs it is not taken


class PresetStatus(StrEnum):
    """A thing of a preset next to the one of the same name here."""

    NEW = "new"  # none here
    SAME = "same"  # here, with the settings of the preset
    DIFFERENT = "different"  # here, with other settings (`PlannedThing.differences`)


@dataclass(frozen=True)
class Decision:
    """The target of a thing, or of one it needs: `id` the one here (`MAP`); `overwrite` the
    one of the same name with the preset's settings (`EXISTING`); `settings` instead of the
    preset's (`CREATE`, an overwrite); `enabled` a rule's switch; `url` and `headers` (name
    to value) a webhook made of its template."""

    kind: PresetKind
    name: str
    target: PresetTarget
    id: UUID | None = None
    overwrite: bool = False
    settings: JsonObject | None = None
    enabled: bool = True
    url: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def key(self) -> Key:
        return key(self.kind, self.name)


@dataclass(frozen=True)
class Source:
    """What a preview or import reads: a pasted YAML, or files of the catalog by path."""

    yaml: str | None = None
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlannedThing:
    """A thing of the preset: its settings as taken (as an export writes them), those left out
    (`skipped`), the one here of its name (`existing`), how they compare (`status`,
    `differences`: the settings that differ; `here`: the settings of the one here, as an export
    writes them, where it is the target and the thing is taken), what it names (`needs`), its
    `target`, and why it is not taken (`refused`; None: it is)."""

    kind: PresetKind
    name: str
    line: int
    file: str | None
    target: PresetTarget
    status: PresetStatus
    existing: UUID | None
    differences: tuple[str, ...]
    settings: JsonObject
    skipped: tuple[settings_.Skipped, ...]
    needs: tuple[Need, ...]
    refused: Reason | None
    overwrite: bool = False
    from_preset: bool = True
    here: JsonObject | None = None


@dataclass(frozen=True)
class PlannedReference:
    """What things name that the preset does not hold: the one here of its name (`existing`),
    its `target` (None: not assigned; what needs it is not taken), whether it is a
    placeholder."""

    kind: PresetKind
    name: str
    existing: UUID | None
    target: PresetTarget | None
    id: UUID | None

    @property
    def placeholder(self) -> bool:
        return self.kind.placeholder


@dataclass(frozen=True)
class PresetPlan:
    things: tuple[PlannedThing, ...]
    references: tuple[PlannedReference, ...]
    notes: tuple[Note, ...]


class ImportAction(StrEnum):
    """What an import did with a thing."""

    CREATED = "created"
    CHANGED = "changed"  # the one here overwritten
    KEPT = "kept"  # the one here of its name, as it is
    MAPPED = "mapped"  # one here the importer assigned


@dataclass(frozen=True)
class Imported:
    """A thing an import took, and what it did with it."""

    kind: PresetKind
    name: str
    id: UUID
    action: ImportAction


@dataclass(frozen=True)
class ImportResult:
    """What an import did; `secrets`: the secret of each signed webhook it made, by name, shown
    this once; `refused`: the things not taken, with why."""

    things: tuple[Imported, ...]
    refused: tuple[PlannedThing, ...]
    secrets: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CatalogEntry:
    """A preset of the catalog: its file, the thing it is about (`kind`, `name`, `description`)
    and what it brings along (`things`, the thing first), the placeholders it names, and
    whether a thing of its name is here (`exists`)."""

    path: str
    language: str | None
    kind: PresetKind
    name: str
    description: str | None
    things: tuple[Need, ...]
    placeholders: tuple[Need, ...]
    exists: bool


@dataclass(frozen=True)
class _Found:
    id: UUID
    name: str
    item: Any


class PresetService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        yaml: YamlText,
        services: PresetServices,
        templates: TemplateRenderer,
        *,
        source: PresetSource | None = None,
    ) -> None:
        """`templates` tells which fields a template names; `source`: the catalog (None:
        switched off, only pasted presets)."""
        self._uow = uow
        self._clock = clock
        self._yaml = yaml
        self._services = services
        self._templates = templates
        self._source = source
        self._catalog: tuple[datetime, list[PresetFile]] | None = None

    # --- catalog ------------------------------------------------------------------------------

    async def catalog(self, actor: Actor) -> list[CatalogEntry]:
        """The presets of `lektohq/lekto-presets`, by path. PresetsUnavailableError when
        switched off or not reachable; a file that cannot be read is left out."""
        files = await self._files()
        entries: list[CatalogEntry] = []
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            here = _Here(uow, user)
            for file in sorted(files, key=lambda item: item.path):
                try:
                    preset = self._read(file.text, file.path)
                except ValidationError:
                    continue
                if not preset.things:
                    continue
                main = _main(file.path, preset.things)
                placeholders = {
                    need: None
                    for thing in preset.things
                    for need in _needs(thing)
                    if need.kind.placeholder
                }
                description = main.settings.get(settings_.DESCRIPTION)
                entries.append(
                    CatalogEntry(
                        path=file.path,
                        language=PresetPath.parse(file.path).language,
                        kind=main.kind,
                        name=main.name,
                        description=description if isinstance(description, str) else None,
                        things=(
                            Need(main.kind, main.name),
                            *(
                                Need(thing.kind, thing.name)
                                for thing in preset.things
                                if thing is not main
                            ),
                        ),
                        placeholders=tuple(placeholders),
                        exists=await here.find(main.kind, main.name) is not None,
                    )
                )
        return entries

    async def _files(self) -> list[PresetFile]:
        if self._source is None:
            raise PresetsUnavailableError(because(ReasonCode.PRESET_SOURCE_OFF))
        now = self._clock.now()
        if self._catalog is not None and now - self._catalog[0] < CATALOG_FOR:
            return self._catalog[1]
        try:
            files = await self._source.files()
        except PresetSourceError as error:
            raise PresetsUnavailableError(
                because(ReasonCode.PRESET_SOURCE_UNREACHABLE, detail=str(error))
            ) from None
        self._catalog = (now, files)
        return files

    # --- preview and import -------------------------------------------------------------------

    async def preview(
        self, actor: Actor, source: Source, decisions: Sequence[Decision] = ()
    ) -> PresetPlan:
        """The plan of importing `source` with `decisions` (the others as `PresetTarget` says by
        default), carried out and undone: what an import would refuse is refused. ValidationError
        for a preset that cannot be read or a decision that does not fit, PresetsUnavailableError
        for a catalog that cannot be read."""
        plan, _ = await self._carry_out(actor, source, decisions, keep=False)
        return plan

    async def import_(
        self, actor: Actor, source: Source, decisions: Sequence[Decision] = ()
    ) -> ImportResult:
        """Import `source` as `preview` plans it, in one transaction: the things refused are
        left out, the others are made or overwritten through the services."""
        _, result = await self._carry_out(actor, source, decisions, keep=True)
        return result

    async def _carry_out(
        self, actor: Actor, source: Source, decisions: Sequence[Decision], *, keep: bool
    ) -> tuple[PresetPlan, ImportResult]:
        """Plan the import and carry it out in one transaction, committed only to `keep` it. If
        the services do not take some of the things, it is undone and done anew without them,
        until they take all of the others."""
        preset = await self._preset(source)
        refused: dict[Key, Reason] = {}
        while True:
            async with self._uow() as uow:
                await uow.lock(MASTER_DATA_LOCK)
                user = await load_actor(uow, actor)
                planner = _Planner(uow, user, preset, decisions, self._templates, refused)
                plan = await planner.plan()
                run = _Import(actor, plan, uow, self._services)
                result = await run.run()
                if not run.refused:
                    if keep:
                        await uow.commit()
                    return plan.result, result
            refused.update(run.refused)

    async def _preset(self, source: Source) -> Preset:
        if source.yaml is not None:
            return self._read(source.yaml, None)
        files = {file.path: file for file in await self._files()}
        preset = Preset()
        for path in dict.fromkeys(source.paths):
            file = files.get(path)
            if file is None:
                raise ValidationError(because(ReasonCode.PRESET_NOT_FOUND, path=path))
            preset = preset + self._read(file.text, path)
        return preset

    def _read(self, text: str, file: str | None) -> Preset:
        if len(text.encode()) > MAX_PRESET_BYTES:
            raise ValidationError(because(ReasonCode.PRESET_TOO_LARGE, max=MAX_PRESET_BYTES))
        return read_preset(self._yaml.load(text), file)

    # --- export -------------------------------------------------------------------------------

    async def export(self, actor: Actor, kind: PresetKind, id: UUID, *, fields: bool = True) -> str:
        """The thing as a preset, in YAML, with what it names that a preset holds (a type's
        groups, a rule's tags, fields and webhook templates, ...); placeholders by name. A
        document type's fields with it unless `fields` is False. A field that comes along
        names only the types the preset holds. Who may change the thing exports it:
        NotFoundError or PermissionDeniedError otherwise."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            here = _Here(uow, user)
            if kind.scope is not None:  # a tag of any scope
                tag = await uow.tags.find(TagId(id))
                if tag is not None:
                    kind = TAG_KINDS[tag.scope]
            item = await _exportable(uow, user, kind, id)
            todo: list[tuple[PresetKind, Any]] = [(kind, item)]
            if kind is PresetKind.DOCUMENT_TYPE and fields:
                todo += [
                    (PresetKind.FIELD, field)
                    for field in await uow.fields.list_all()
                    if field.document_type_ids is not None and id in field.document_type_ids
                ]
            things: list[PresetThing] = []
            along: list[PresetThing] = []
            done: set[tuple[PresetKind, UUID]] = set()
            while todo:
                next_kind, next_item = todo.pop(0)
                if (next_kind, next_item.id) in done:
                    continue
                done.add((next_kind, next_item.id))
                data, named = await here.export(next_kind, next_item)
                named += await here.template_fields(self._templates, next_kind, data)
                name = next_item.definition.name if next_kind is PresetKind.RULE else next_item.name
                thing = PresetThing(next_kind, name, settings_.written(next_kind, data), line=0)
                things.append(thing)
                came_along = next_kind is PresetKind.FIELD and len(things) > 1
                if came_along:
                    along.append(thing)
                for named_kind, named_id in named:
                    if named_kind.placeholder or (named_kind, named_id) in done:
                        continue
                    if came_along and named_kind is PresetKind.DOCUMENT_TYPE:
                        continue
                    found = await here.get(named_kind, named_id)
                    if found is not None:
                        todo.append((named_kind, found.item))
        types = {name_key(thing.name) for thing in things if thing.kind is PresetKind.DOCUMENT_TYPE}
        for thing in along:
            for setting in (FIELD_TYPES, REQUIRED_DOCUMENT_TYPES):
                names = thing.settings.get(setting)
                if isinstance(names, list):
                    thing.settings[setting] = [n for n in names if name_key(str(n)) in types]
        return self._yaml.dump(write_preset(things))


# --- what is here -----------------------------------------------------------------------------


class _Here:
    """The things here by kind and name, and their names by id, as the caller sees them."""

    def __init__(self, uow: UnitOfWork, user: User) -> None:
        self._uow = uow
        self._user = user
        self._by_name: dict[Key, _Found | None] = {}
        self._by_id: dict[tuple[PresetKind, UUID], _Found | None] = {}
        self._fields: dict[str, FieldDefinition] | None = None

    async def find(self, kind: PresetKind, name: str) -> _Found | None:
        """The one of `kind` named `name` (regardless of case); None for none."""
        wanted = key(kind, name)
        if wanted not in self._by_name:
            self._by_name[wanted] = await self._find(kind, name)
        return self._by_name[wanted]

    async def get(self, kind: PresetKind, id: UUID) -> _Found | None:
        """The one of `kind` with `id`; None for none."""
        if (kind, id) not in self._by_id:
            self._by_id[(kind, id)] = await self._get(kind, id)
        return self._by_id[(kind, id)]

    async def export(
        self, kind: PresetKind, item: Any
    ) -> tuple[JsonObject, list[tuple[PresetKind, UUID]]]:
        """Every setting of `item` with names for ids, and what it names."""
        named: list[tuple[PresetKind, UUID]] = []

        def record(named_kind: PresetKind, id: str) -> str | None:
            named.append((named_kind, UUID(id)))
            return id

        settings_.export(kind, item, record)
        names: dict[tuple[PresetKind, UUID], str | None] = {}
        for named_kind, id in named:
            found = await self.get(named_kind, id)
            names[(named_kind, id)] = None if found is None else found.name
        return (
            settings_.export(kind, item, lambda kind_, id: names.get((kind_, UUID(id)))),
            named,
        )

    async def field_by_key(self, field_key: str) -> _Found | None:
        """The field whose templates' key is `field_key` (`field.<key>`); None for none."""
        if self._fields is None:
            self._fields = {item.key: item for item in await self._uow.fields.list_all()}
        return _found(self._fields.get(field_key))

    async def template_fields(
        self, templates: TemplateRenderer, kind: PresetKind, settings: JsonObject
    ) -> list[tuple[PresetKind, UUID]]:
        """The fields here that the templates among `settings` (as a preset writes them)
        name; a template that is not one names none."""
        named: list[tuple[PresetKind, UUID]] = []
        for _, text in settings_.templates(kind, settings):
            try:
                paths = templates.check(text)
            except ValidationError:
                continue
            for field_key in settings_.template_field_keys(paths):
                found = await self.field_by_key(field_key)
                if found is not None:
                    named.append((PresetKind.FIELD, found.id))
        return named

    async def _find(self, kind: PresetKind, name: str) -> _Found | None:
        uow = self._uow
        wanted = name_key(name)
        match kind:
            case PresetKind.DOCUMENT_TYPE:
                return _found(await uow.document_types.find_by_name(name))
            case (
                PresetKind.TAG
                | PresetKind.CONTACT_GROUP
                | PresetKind.DOCUMENT_TYPE_GROUP
                | PresetKind.TOPIC
            ):
                assert kind.scope is not None
                return _found(await uow.tags.find_by_name(name, kind.scope))
            case PresetKind.FIELD:
                return _found(await uow.fields.find_by_name(name))
            case PresetKind.CONTACT:
                return _found(await uow.contacts.find_by_name(name))
            case PresetKind.SPACE:
                return _found(await uow.spaces.find_by_name(name))
            case PresetKind.USER:
                user = await uow.users.find_by_username(name)
                return None if user is None else _Found(user.id, user.username, user)
            case PresetKind.WEBHOOK:
                items: Iterable[Any] = await uow.webhooks.list_for_owner(self._user.id)
            case PresetKind.LENS:
                items = await uow.lenses.list_for_owner(self._user.id)
            case PresetKind.MAILBOX:
                items = await uow.mailboxes.list_all()
            case PresetKind.FOLDER:
                items = await uow.intake_folders.list_all()
            case PresetKind.RULE:
                return None
        return next((_found(item) for item in items if name_key(item.name) == wanted), None)

    async def _get(self, kind: PresetKind, id: UUID) -> _Found | None:
        uow = self._uow
        match kind:
            case PresetKind.DOCUMENT_TYPE:
                return _found(await uow.document_types.find(DocumentTypeId(id)))
            case (
                PresetKind.TAG
                | PresetKind.CONTACT_GROUP
                | PresetKind.DOCUMENT_TYPE_GROUP
                | PresetKind.TOPIC
            ):
                tag = await uow.tags.find(TagId(id))
                return None if tag is None or tag.scope is not kind.scope else _found(tag)
            case PresetKind.FIELD:
                return _found(await uow.fields.find(FieldId(id)))
            case PresetKind.CONTACT:
                return _found(await uow.contacts.find(ContactId(id)))
            case PresetKind.SPACE:
                return _found(await uow.spaces.find(SpaceId(id)))
            case PresetKind.USER:
                user = await uow.users.find(UserId(id))
                return None if user is None else _Found(user.id, user.username, user)
            case PresetKind.WEBHOOK:
                return _found(await uow.webhooks.find(WebhookId(id)))
            case PresetKind.LENS:
                lens = await uow.lenses.find(LensId(id))
                return None if lens is None or lens.owner_id != self._user.id else _found(lens)
            case PresetKind.MAILBOX:
                return _found(await uow.mailboxes.find(MailboxId(id)))
            case PresetKind.FOLDER:
                return _found(await uow.intake_folders.find(IntakeFolderId(id)))
            case PresetKind.RULE:
                rule = await uow.rules.find(RuleId(id))
                if rule is None or rule.deleted_at is not None:
                    return None
                return _Found(rule.id, rule.definition.name, rule)

    async def rule(self, name: str, scope: RuleScope, space: SpaceId | None) -> _Found | None:
        """The rule of `name` where a rule of `scope` in `space` (None: the caller's personal
        space, or global) stands; not one that follows a type's title pattern."""
        uow = self._uow
        if scope is RuleScope.SPACE and space is None:
            space = (await uow.spaces.get_personal(self._user.id)).id
        rules = await uow.rules.list_for(
            spaces=[] if space is None else [space], include_global=scope is RuleScope.GLOBAL
        )
        for rule in rules:
            if (
                rule.deleted_at is None
                and rule.managed_by is None
                and rule.scope is scope
                and rule.space_id == space
                and name_key(rule.definition.name) == name_key(name)
            ):
                return _Found(rule.id, rule.definition.name, rule)
        return None


def _found(item: Any) -> _Found | None:
    return None if item is None else _Found(item.id, item.name, item)


async def _exportable(uow: UnitOfWork, user: User, kind: PresetKind, id: UUID) -> Any:
    """The thing to export, if the user may change it."""
    if kind in _MASTER_DATA:
        found = await _Here(uow, user).get(kind, id)
        if found is None:
            raise NotFoundError(kind.thing.value, id)
        check_right(user, master_data_right(found.item))
        return found.item
    match kind:
        case PresetKind.RULE:
            return await managed_rule(uow, user, RuleId(id))
        case PresetKind.WEBHOOK:
            return await manageable_webhook(uow, user, WebhookId(id))
        case PresetKind.LENS:
            lens = await uow.lenses.find(LensId(id))
            if lens is None or lens.owner_id != user.id:
                raise NotFoundError("lens", id)
            return lens
    raise ValidationError(f"a preset holds no {kind}")


def _main(path: str, things: Sequence[PresetThing]) -> PresetThing:
    """The thing a preset file is about: the first of the section its folder names
    (`document-types/de/…`), else the first."""
    section = PresetPath.parse(path).section
    return next(
        (thing for thing in things if thing.kind.section == section),
        things[0],
    )


def _needs(thing: PresetThing) -> list[Need]:
    """What the thing names, as written."""
    needs = Needs()
    settings_.read(thing.kind, thing.name, thing.settings, needs, thing.line)
    return [need for need in needs.found.values() if need.key != thing.key]


# --- the plan ---------------------------------------------------------------------------------


@dataclass
class _Planned:
    """A thing as planned, with what the import needs of it."""

    thing: PresetThing
    target: PresetTarget
    decision: Decision | None
    read: settings_.Read
    needs: dict[Key, Need]
    found: _Found | None
    names_itself: bool = False  # and so not among `needs`
    refused: Reason | None = None
    status: PresetStatus = PresetStatus.NEW
    differences: tuple[str, ...] = ()
    settings: JsonObject = field(default_factory=dict)
    here: JsonObject = field(default_factory=dict)
    # The one here may not be changed by the caller: its settings are not shown.
    hidden: bool = False


@dataclass(frozen=True)
class _Plan:
    result: PresetPlan
    planned: list[_Planned]
    ids: dict[Key, UUID]
    here: _Here
    rule_places: dict[Key, tuple[RuleScope, SpaceId | None]]


class _Planner:
    def __init__(
        self,
        uow: UnitOfWork,
        user: User,
        preset: Preset,
        decisions: Sequence[Decision],
        templates: TemplateRenderer,
        refused: Mapping[Key, Reason],
    ) -> None:
        """`refused`: the things the services did not take, with why."""
        self._uow = uow
        self._user = user
        self._preset = preset
        self._refused = refused
        self._templates = templates
        self._field_keys: dict[str, str] = {}
        self._decisions = {decision.key: decision for decision in decisions}
        self._here = _Here(uow, user)
        self._fake: dict[Key, UUID] = {}
        self._fake_names: dict[UUID, str] = {}

    def _fake_id(self, kind: PresetKind, name: str) -> UUID:
        wanted = key(kind, name)
        if wanted not in self._fake:
            self._fake[wanted] = uuid4()
            self._fake_names[self._fake[wanted]] = name
        return self._fake[wanted]

    async def plan(self) -> _Plan:
        things = list(self._preset.things)
        held = {thing.key for thing in things}
        for decision in self._decisions.values():
            if decision.key in held:
                continue
            if decision.target is PresetTarget.CREATE:
                if decision.kind.placeholder or decision.kind.section is None:
                    raise ValidationError(
                        f"{decision.kind} '{decision.name}': a preset never creates one"
                    )
                things.append(
                    PresetThing(decision.kind, decision.name, decision.settings or {}, line=0)
                )
                held.add(decision.key)
        self._field_keys = {
            template_key(thing.name): thing.name
            for thing in things
            if thing.kind is PresetKind.FIELD
        }
        planned = [await self._planned(thing) for thing in things]
        by_key = {item.thing.key: item for item in planned}

        # What the things need that the preset does not hold.
        references: dict[Key, PlannedReference] = {}
        for item in planned:
            for need_key, need in item.needs.items():
                if need_key in by_key or need_key in references:
                    continue
                references[need_key] = await self._reference(need)

        # The ids the names stand for: of the one here, or one made later (a stand-in).
        ids: dict[Key, UUID] = {}
        for item in planned:
            match item.target:
                case PresetTarget.EXISTING if item.found is not None:
                    ids[item.thing.key] = item.found.id
                case PresetTarget.MAP:
                    assert item.decision is not None and item.decision.id is not None
                    ids[item.thing.key] = item.decision.id
                case PresetTarget.CREATE:
                    ids[item.thing.key] = self._fake_id(item.thing.kind, item.thing.name)
                case _:
                    pass
        for reference_key, reference in references.items():
            if reference.id is not None:
                ids[reference_key] = reference.id

        rule_places = await self._rule_places(planned, ids)
        for item in planned:
            await self._compare(item, ids, rule_places)
            if item.refused is None:
                item.refused = self._refused.get(item.thing.key)
        for item in await self._title_patterns(planned, ids):
            await self._compare(item, ids, rule_places)
        await self._refuse(planned, ids, rule_places)

        result = PresetPlan(
            things=tuple(_result(item) for item in planned),
            references=tuple(references.values()),
            notes=self._preset.notes,
        )
        return _Plan(result, planned, ids, self._here, rule_places)

    async def _planned(self, thing: PresetThing) -> _Planned:
        decision = self._decisions.get(thing.key)
        if decision is not None and decision.settings is not None:
            thing = PresetThing(
                thing.kind, thing.name, decision.settings, thing.line, thing.lines, thing.file
            )
        needs = Needs(self._fake_id)
        read = settings_.read(
            thing.kind, thing.name, thing.settings, needs, thing.line, thing.lines
        )
        read = await self._read_templates(thing, read, needs)
        names_itself = needs.found.pop(thing.key, None) is not None
        found = (
            None if thing.kind is PresetKind.RULE else await self._here.find(thing.kind, thing.name)
        )
        target = PresetTarget.EXISTING if found is not None else PresetTarget.CREATE
        if decision is not None:
            target = decision.target
            if (
                target is PresetTarget.EXISTING
                and found is None
                and thing.kind is not PresetKind.RULE
            ):
                raise ValidationError(f"{thing.kind} '{thing.name}': none of the name here")
            if target is PresetTarget.MAP:
                await self._check_map(decision)
        return _Planned(
            thing,
            target,
            decision,
            read,
            needs.found,
            found,
            names_itself=names_itself,
            refused=read.refused,
        )

    async def _read_templates(
        self, thing: PresetThing, read: settings_.Read, needs: Needs
    ) -> settings_.Read:
        """`read` with the fields its templates name among `needs` (the preset's of that key,
        else the one here, else the key itself: not assigned); a template that is not one is
        left out (of a rule: the rule)."""
        if read.refused is not None:
            return read
        settings = dict(read.settings)
        skipped = list(read.skipped)
        for setting, text in settings_.templates(thing.kind, read.settings):
            if setting not in settings:
                continue
            try:
                paths = self._templates.check(text)
            except ValidationError as error:
                if setting in settings_.RULE_DEFINITION:
                    refused = because(
                        ReasonCode.PRESET_UNREADABLE,
                        line=thing.line,
                        kind=thing.kind.thing,
                        name=thing.name,
                        detail=f"{setting}: {error}",
                    )
                    return settings_.Read({}, refused=refused)
                del settings[setting]
                reason = because(
                    ReasonCode.PRESET_SETTING_UNREADABLE,
                    line=thing.lines.get(setting, thing.line),
                    setting=setting,
                    detail=str(error),
                )
                skipped.append(settings_.Skipped(setting, reason))
                continue
            for field_key in settings_.template_field_keys(paths):
                name = self._field_keys.get(field_key)
                if name is None:
                    here = await self._here.field_by_key(field_key)
                    name = field_key if here is None else here.name
                needs.add(PresetKind.FIELD, name)
        return settings_.Read(settings, tuple(skipped))

    async def _reference(self, need: Need) -> PlannedReference:
        found = await self._here.find(need.kind, need.name)
        decision = self._decisions.get(key(need.kind, need.name))
        target: PresetTarget | None = PresetTarget.EXISTING if found is not None else None
        id = None if found is None else found.id
        if decision is not None:
            match decision.target:
                case PresetTarget.EXISTING:
                    if found is None:
                        raise ValidationError(f"{need.kind} '{need.name}': none of the name here")
                case PresetTarget.MAP:
                    await self._check_map(decision)
                    id = decision.id
                case PresetTarget.SKIP:
                    id = None
            target = None if decision.target is PresetTarget.SKIP else decision.target
        return PlannedReference(
            need.kind, need.name, None if found is None else found.id, target, id
        )

    async def _check_map(self, decision: Decision) -> None:
        if decision.id is None or await self._here.get(decision.kind, decision.id) is None:
            raise ValidationError(
                f"{decision.kind} '{decision.name}': assign it to one of its kind here (id)"
            )

    async def _rule_places(
        self, planned: list[_Planned], ids: dict[Key, UUID]
    ) -> dict[Key, tuple[RuleScope, SpaceId | None]]:
        """Where each rule goes, and the one of its name there (`_Planned.found`)."""
        places: dict[Key, tuple[RuleScope, SpaceId | None]] = {}
        for item in planned:
            if item.thing.kind is not PresetKind.RULE or item.refused is not None:
                continue
            scope = _rule_scope(item)
            space_name = item.read.settings.get(settings_.SPACE)
            space = None
            if isinstance(space_name, str):
                space_id = ids.get(key(PresetKind.SPACE, space_name))
                space = None if space_id is None else SpaceId(space_id)
            places[item.thing.key] = (scope, space)
            if scope is RuleScope.SPACE and isinstance(space_name, str) and space is None:
                continue  # its space is not assigned: refused below
            item.found = await self._here.rule(item.thing.name, scope, space)
            decision = item.decision
            if decision is None:
                item.target = (
                    PresetTarget.EXISTING if item.found is not None else PresetTarget.CREATE
                )
            elif decision.target is PresetTarget.EXISTING and item.found is None:
                raise ValidationError(f"rule '{item.thing.name}': none of the name here")
            if item.target is PresetTarget.EXISTING and item.found is not None:
                ids[item.thing.key] = item.found.id
        return places

    async def _compare(
        self,
        item: _Planned,
        ids: dict[Key, UUID],
        rule_places: dict[Key, tuple[RuleScope, SpaceId | None]],
    ) -> None:
        """The settings as taken, and how they compare with the one here."""
        if item.refused is not None:
            return
        names: dict[UUID, str] = dict(self._fake_names)
        for found_key, id in ids.items():
            found = await self._here.get(found_key[0], id)
            if found is not None:
                names[id] = found.name

        def inward(kind: PresetKind, name: str) -> str:
            return str(ids.get(key(kind, name)) or self._fake_id(kind, name))

        def outward(kind: PresetKind, id: str) -> str | None:
            return names.get(UUID(id))

        thing = item.thing
        try:
            item.settings = settings_.canonical(
                thing.kind, thing.name, item.read.settings, inward, outward
            )
        except ValidationError as error:
            item.refused = because(
                ReasonCode.PRESET_UNREADABLE,
                line=thing.line,
                kind=thing.kind.thing,
                name=thing.name,
                detail=str(error),
            )
            return
        if item.found is None or item.target is not PresetTarget.EXISTING:
            return
        here, named = await self._here.export(thing.kind, item.found.item)
        item.here = here
        for named_kind, named_id in named:  # an overwrite joins what it names by name
            other = await self._here.get(named_kind, named_id)
            if other is not None:
                ids.setdefault(key(named_kind, other.name), named_id)
        members = settings_.members(thing.kind)
        differences = []
        for setting, value in item.settings.items():
            if setting in members and isinstance(value, list):
                held = here.get(setting)
                if held is None and setting == FIELD_TYPES:
                    continue  # global: every type
                if isinstance(held, list) and {name_key(str(v)) for v in value} <= {
                    name_key(str(v)) for v in held
                }:
                    continue
                differences.append(setting)
            elif here.get(setting) != value:
                differences.append(setting)
        item.differences = tuple(differences)
        item.status = PresetStatus.DIFFERENT if differences else PresetStatus.SAME

    async def _title_patterns(
        self, planned: list[_Planned], ids: dict[Key, UUID]
    ) -> list[_Planned]:
        """The types whose title pattern names what a pattern of the type cannot use after the
        import, as saving would refuse it (`TITLE_PATTERN_UNKNOWN`): a field that is not one of
        the type's, a value no template knows. The pattern is left out, the type taken."""
        by_key = {item.thing.key: item for item in planned}
        changed: list[_Planned] = []
        for item in planned:
            thing = item.thing
            pattern = item.read.settings.get(settings_.TITLE_PATTERN)
            id = ids.get(thing.key)
            if (
                thing.kind is not PresetKind.DOCUMENT_TYPE
                or item.refused is not None
                or not isinstance(pattern, str)
                or id is None
            ):
                continue
            paths = self._templates.check(pattern)
            field_keys = {
                field_key
                for field_key in settings_.template_field_keys(paths)
                if await self._field_applies(field_key, DocumentTypeId(id), by_key, ids)
            }
            unknown = unknown_values(paths, field_keys)
            if not unknown:
                continue
            settings = {k: v for k, v in item.read.settings.items() if k != settings_.TITLE_PATTERN}
            detail = because(ReasonCode.TITLE_PATTERN_UNKNOWN, value=unknown[0], type=thing.name)
            reason = because(
                ReasonCode.PRESET_SETTING_UNREADABLE,
                line=thing.lines.get(settings_.TITLE_PATTERN, thing.line),
                setting=settings_.TITLE_PATTERN,
                detail=detail.text,
            )
            skipped = (*item.read.skipped, settings_.Skipped(settings_.TITLE_PATTERN, reason))
            item.read = settings_.Read(settings, skipped)
            changed.append(item)
        return changed

    async def _field_applies(
        self,
        field_key: str,
        type_id: DocumentTypeId,
        by_key: Mapping[Key, _Planned],
        ids: Mapping[Key, UUID],
    ) -> bool:
        """Whether the field of `field_key` is one of the type's after the import: the preset's
        made (its types), the one here (its types, joined with the preset's if overwritten)."""
        name = self._field_keys.get(field_key)
        item = None if name is None else by_key.get(key(PresetKind.FIELD, name))
        if item is not None and item.refused is None:
            types = item.read.settings.get(FIELD_TYPES)
            named = types is None or (
                isinstance(types, list)
                and any(ids.get(key(PresetKind.DOCUMENT_TYPE, str(n))) == type_id for n in types)
            )
            if item.target is PresetTarget.CREATE:
                return named
            if item.target is PresetTarget.EXISTING and item.found is not None:
                overwritten = _acts(item) and FIELD_TYPES in item.differences
                return item.found.item.applies_to(type_id) or (overwritten and named)
        here = await self._here.field_by_key(field_key)
        return here is not None and here.item.applies_to(type_id)

    async def _refuse(
        self,
        planned: list[_Planned],
        ids: dict[Key, UUID],
        rule_places: dict[Key, tuple[RuleScope, SpaceId | None]],
    ) -> None:
        """Why each thing that cannot be taken cannot: not allowed, a webhook without its URL,
        or it needs what is not assigned or not made (one here that is not overwritten stays
        and serves); until nothing changes."""
        for item in planned:
            if item.refused is not None:
                continue
            if not _acts(item):
                if item.target is PresetTarget.EXISTING and item.found is not None:
                    place = rule_places.get(item.thing.key)
                    item.hidden = await self._not_allowed(item, place) is not None
                continue
            item.refused = await self._not_allowed(item, rule_places.get(item.thing.key))
            if (
                item.refused is None
                and item.thing.kind is PresetKind.WEBHOOK
                and item.target is PresetTarget.CREATE
                and not (item.decision and item.decision.url)
            ):
                item.refused = because(ReasonCode.PRESET_WEBHOOK_URL_MISSING, name=item.thing.name)
        by_key = {item.thing.key: item for item in planned}
        changed = True
        while changed:
            changed = False
            for item in planned:
                if item.refused is not None or not _acts(item):
                    continue
                for need_key, need in item.needs.items():
                    other = by_key.get(need_key)
                    missing = need_key not in ids or (
                        other is not None
                        and (
                            other.target is PresetTarget.SKIP
                            or (other.target is PresetTarget.CREATE and other.refused is not None)
                        )
                    )
                    if missing:
                        item.refused = because(
                            ReasonCode.PRESET_UNASSIGNED, kind=need.kind.thing, name=need.name
                        )
                        changed = True
                        break

    async def _not_allowed(
        self, item: _Planned, place: tuple[RuleScope, SpaceId | None] | None
    ) -> Reason | None:
        """Why the caller may not make or change the thing, as by hand; None: they may. Master
        data needs the right of a role to create its kind or to maintain it (`_UPKEEP`), to
        maintain it also for a new one with what maintaining covers (`_CREATED_LATER`: a
        retention, a title pattern, a template); a rule of a space an editor of the space
        (`place`: where it goes)."""
        right = _WRITES[item.thing.kind]
        if not self._user.may(right):
            return because(ReasonCode.TOKEN_LACKS_RIGHT, right=right.value)
        try:
            if item.thing.kind in _MASTER_DATA:
                create, maintain = _UPKEEP[item.thing.kind]
                maintained = any(
                    key in item.read.settings for key in _CREATED_LATER.get(item.thing.kind, ())
                )
                new = item.target is PresetTarget.CREATE and not maintained
                check_right(self._user, create if new else maintain)
            elif item.thing.kind is PresetKind.RULE:
                if _rule_scope(item) is RuleScope.GLOBAL:
                    admin_only(
                        self._user,
                        Action.MAKE_GLOBAL_RULES
                        if item.target is PresetTarget.CREATE
                        else Action.CHANGE_GLOBAL_RULES,
                    )
                elif place is not None and place[1] is not None:
                    await check_edited_space(self._uow, self._user, place[1])
        except (PermissionDeniedError, NotFoundError) as error:
            return error.reason
        return None


def _rule_scope(item: _Planned) -> RuleScope:
    """Where the rule stands: global, unless its settings say otherwise."""
    return RuleScope(str(item.read.settings.get(settings_.SCOPE, RuleScope.GLOBAL.value)))


def _acts(item: _Planned) -> bool:
    """Whether the import makes or changes the thing (else it is only named, or left out)."""
    if item.target is PresetTarget.CREATE:
        return True
    return (
        item.target is PresetTarget.EXISTING
        and item.decision is not None
        and item.decision.overwrite
        and item.status is PresetStatus.DIFFERENT
    )


def _result(item: _Planned) -> PlannedThing:
    return PlannedThing(
        kind=item.thing.kind,
        name=item.thing.name,
        line=item.thing.line,
        file=item.thing.file,
        target=item.target,
        status=item.status,
        existing=None if item.found is None else item.found.id,
        differences=item.differences,
        settings=item.settings,
        skipped=item.read.skipped,
        needs=tuple(item.needs.values()),
        refused=item.refused,
        overwrite=item.decision is not None and item.decision.overwrite,
        from_preset=item.thing.line > 0,
        # Only of what the caller may change: else nothing of the one here shows.
        here=item.here
        if item.target is PresetTarget.EXISTING
        and item.found is not None
        and item.refused is None
        and not item.hidden
        else None,
    )


# --- the import -------------------------------------------------------------------------------


class _Import:
    """Carry out a plan through the services on one unit of work (which holds
    `MASTER_DATA_LOCK`): first what is new (each without what may name another new thing), then
    what new things name, what is overwritten, then webhooks, rules and lenses. `refused`: the
    things the services did not take, with why; if there is one, the unit holds less than the
    plan, or halves, and is only good to undo."""

    def __init__(
        self, actor: Actor, plan: _Plan, uow: UnitOfWork, services: PresetServices
    ) -> None:
        self.refused: dict[Key, Reason] = {}
        self._actor = actor
        self._plan = plan
        self._uow = uow
        self._ids = dict(plan.ids)
        self._made: set[Key] = set()
        self._left_out: set[Key] = set()  # new things that will not be there
        on = shared(uow, locked=(MASTER_DATA_LOCK,))
        self._master_data = services.master_data(on)
        self._rules = services.rules(on)
        self._webhooks = services.webhooks(on)
        self._lenses = services.lenses(on)
        self._done: list[Imported] = []
        self._secrets: dict[str, str] = {}

    async def run(self) -> ImportResult:
        planned = [item for item in self._plan.planned if item.refused is None]
        for item in planned:
            if item.target in (PresetTarget.EXISTING, PresetTarget.MAP) and not _acts(item):
                id = self._ids.get(item.thing.key)
                if id is not None:
                    action = (
                        ImportAction.KEPT
                        if item.target is PresetTarget.EXISTING
                        else ImportAction.MAPPED
                    )
                    self._done.append(Imported(item.thing.kind, item.thing.name, id, action))
        of = {
            section: [i for i in planned if i.thing.kind.section is section] for section in Section
        }
        new_tags = [i for i in of[Section.TAGS] if i.target is PresetTarget.CREATE]
        for item in self._in_order(new_tags):
            await self._take(item, self._create_tag)
        for item in of[Section.DOCUMENT_TYPES]:
            if item.target is PresetTarget.CREATE:
                await self._take(item, self._create_type)
        for item in of[Section.FIELDS]:
            if item.target is PresetTarget.CREATE:
                await self._take(item, self._create_field)
        # Fields before types: a title pattern names the fields of its type.
        for section in (Section.TAGS, Section.FIELDS, Section.DOCUMENT_TYPES):
            for item in of[section]:
                await self._take(item, self._complete)
        for item in of[Section.WEBHOOKS]:
            await self._take(item, self._webhook)
        for item in of[Section.RULES]:
            await self._take(item, self._rule)
        for item in self._in_order([i for i in of[Section.LENSES] if _acts(i)]):
            await self._take(item, self._lens)
        refused = tuple(_result(item) for item in self._plan.planned if item.refused is not None)
        return ImportResult(tuple(self._done), refused, self._secrets)

    async def _take(self, item: _Planned, step: Callable[[_Planned], Awaitable[None]]) -> None:
        """One step for `item`; what the services do not take is refused with their reason.
        Nothing for what is refused already or names a new thing that will not be there."""
        if self._uow.failed or item.thing.key in self.refused:
            return
        if any(need in self._left_out for need in item.needs):
            if item.target is PresetTarget.CREATE:
                self._left_out.add(item.thing.key)
            return
        try:
            await step(item)
        except ConcurrencyError:
            raise
        except (ValidationError, NotFoundError, PermissionDeniedError, ConflictError) as error:
            self._refuse(item, error.reason)

    def _refuse(self, item: _Planned, problem: Reason) -> None:
        thing = item.thing
        self.refused[thing.key] = (
            because(
                ReasonCode.PRESET_REFUSED,
                line=thing.line,
                kind=thing.kind.thing,
                name=thing.name,
                problem=problem.to_json(),
            )
            if thing.line > 0
            else problem  # made by a decision: in no line of the preset
        )
        if item.target is PresetTarget.CREATE:
            self._left_out.add(thing.key)

    def _in_order(self, items: list[_Planned]) -> list[_Planned]:
        """Tags or lenses, each after those among them it names (the tag above it, the lenses in
        its conditions); one that names itself, also through others, is refused."""
        by_key = {item.thing.key: item for item in items}
        ordered: dict[Key, _Planned] = {}

        def visit(item: _Planned, path: tuple[Key, ...]) -> None:
            if item.thing.key in ordered:
                return
            path = (*path, item.thing.key)
            if item.names_itself:
                self._refuse(item, _loop(item))
            for need_key in item.needs:
                if need_key in path:
                    for looped in path[path.index(need_key) :]:
                        self._refuse(by_key[looped], _loop(by_key[looped]))
                elif need_key in by_key:
                    visit(by_key[need_key], path)
            ordered[item.thing.key] = item

        for item in items:
            visit(item, ())
        return list(ordered.values())

    def _translate(self, kind: PresetKind, name: str) -> str:
        return str(self._ids[key(kind, name)])

    def _values(self, item: _Planned, settings: JsonObject) -> dict[str, Any]:
        return settings_.values(item.thing.kind, item.thing.name, settings, self._translate)

    def _record(self, item: _Planned, id: UUID, action: ImportAction) -> None:
        self._ids[item.thing.key] = id
        self._done.append(Imported(item.thing.kind, item.thing.name, id, action))

    def _first(self, item: _Planned) -> JsonObject:
        """The settings a new thing is made with: without what may name a new thing."""
        later = _CREATED_LATER.get(item.thing.kind, ())
        settings = {k: v for k, v in item.read.settings.items() if k not in later}
        if (
            item.thing.kind is PresetKind.FIELD
            and settings.get(settings_.ASSIGNMENT) == Assignment.TEMPLATE.value
        ):
            del settings[settings_.ASSIGNMENT]
        return settings

    async def _create_tag(self, item: _Planned) -> None:
        scope = item.thing.kind.scope
        assert scope is not None
        values = self._values(item, self._first(item))
        tag = await self._master_data.create_tag(
            self._actor, item.thing.name, scope=scope, **values
        )
        self._made.add(item.thing.key)
        self._record(item, tag.id, ImportAction.CREATED)

    async def _create_type(self, item: _Planned) -> None:
        values = self._values(item, self._first(item))
        document_type = await self._master_data.create_document_type(
            self._actor, item.thing.name, **values
        )
        self._made.add(item.thing.key)
        self._record(item, document_type.id, ImportAction.CREATED)

    async def _create_field(self, item: _Planned) -> None:
        values = self._values(item, self._first(item))
        data_type = values.pop(settings_.DATA_TYPE, None)
        if data_type is None:
            raise ValidationError(because(ReasonCode.INPUT_MISSING).about(settings_.DATA_TYPE))
        definition = await self._master_data.create_field(
            self._actor, item.thing.name, data_type, **values
        )
        self._made.add(item.thing.key)
        self._record(item, definition.id, ImportAction.CREATED)

    async def _complete(self, item: _Planned) -> None:
        """A new tag, type or field gets what it may name of the others; one here that is
        overwritten gets the settings that differ (sets of names joined)."""
        kind = item.thing.kind
        if item.thing.key in self._made:
            later = _CREATED_LATER.get(kind, ())
            settings = {k: v for k, v in item.read.settings.items() if k in later}
        elif _acts(item):
            settings = self._overwritten(item)
        else:
            return
        if kind is PresetKind.FIELD:
            settings |= self._assignment(item, settings)
        if not settings:
            return
        values = self._values(item, settings)
        id = self._ids[item.thing.key]
        match kind:
            case PresetKind.DOCUMENT_TYPE:
                await self._master_data.change_document_type(
                    self._actor, DocumentTypeId(id), **values
                )
            case PresetKind.FIELD:
                values.pop(settings_.DATA_TYPE, None)  # a field keeps its type
                await self._master_data.change_field(self._actor, FieldId(id), **values)
            case _:
                await self._master_data.change_tag(self._actor, TagId(id), **values)
        if item.thing.key not in self._made:
            self._done.append(Imported(kind, item.thing.name, id, ImportAction.CHANGED))

    def _assignment(self, item: _Planned, settings: JsonObject) -> JsonObject:
        """The assignment that goes with what a field gets now: Lekto computes one with a
        template unless the preset says otherwise, which is a ValidationError."""
        assignment = item.read.settings.get(settings_.ASSIGNMENT, Assignment.TEMPLATE.value)
        computed = assignment == Assignment.TEMPLATE.value
        if settings.get(settings_.TEMPLATE):
            if not computed:
                raise ValidationError(because(ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS))
            return {settings_.ASSIGNMENT: assignment}
        made = item.thing.key in self._made  # without the assignment (`_first`)
        if made and computed and settings_.ASSIGNMENT in item.read.settings:
            return {settings_.ASSIGNMENT: assignment}
        return {}

    def _overwritten(self, item: _Planned) -> JsonObject:
        """The settings that differ, as taken; a set of names joined with the one here's."""
        settings: JsonObject = {}
        members = settings_.members(item.thing.kind)
        assert item.found is not None
        for setting in item.differences:
            value = item.read.settings.get(setting)
            if setting in members and isinstance(value, list):
                held = _here_names(item, setting)
                value = [
                    *held,
                    *(v for v in value if name_key(str(v)) not in {name_key(h) for h in held}),
                ]
            settings[setting] = value
        return settings

    async def _webhook(self, item: _Planned) -> None:
        decision = item.decision
        if item.target is PresetTarget.CREATE:
            assert decision is not None and decision.url is not None
            values = self._values(item, item.read.settings)
            names = values.pop(HEADERS, ())
            created = await self._webhooks.create(
                self._actor,
                name=item.thing.name,
                url=decision.url,
                event_types=values.pop(settings_.EVENT_TYPES, ()),  # none: for rules only
                headers=[
                    (name, decision.headers[name]) for name in names if name in decision.headers
                ],
                **values,
            )
            if created.secret is not None:
                self._secrets[item.thing.name] = created.secret
            self._record(item, created.webhook.id, ImportAction.CREATED)
        elif _acts(item):
            values = self._values(item, self._overwritten(item))
            names = values.pop(HEADERS, None)
            if names is not None:
                given = decision.headers if decision is not None else {}
                held = set(_here_names(item, HEADERS))
                values[HEADERS] = [
                    (name, None if name in held else given.get(name)) for name in names
                ]
            values.pop(settings_.SIGNED, None)  # a webhook keeps its secret, or none
            id = self._ids[item.thing.key]
            await self._webhooks.update(self._actor, WebhookId(id), **values)
            self._done.append(Imported(item.thing.kind, item.thing.name, id, ImportAction.CHANGED))

    async def _rule(self, item: _Planned) -> None:
        enabled = item.decision.enabled if item.decision is not None else True
        if item.target is PresetTarget.CREATE:
            values = self._values(item, item.read.settings)
            scope, _ = self._plan.rule_places[item.thing.key]
            rule = await self._rules.create(
                self._actor,
                scope,
                values[settings_.DEFINITION],
                space=values.get(settings_.SPACE),
                enabled=enabled,
            )
            self._record(item, rule.id, ImportAction.CREATED)
        elif _acts(item):
            values = self._values(item, item.read.settings)
            id = self._ids[item.thing.key]
            await self._rules.change(
                self._actor, RuleId(id), values[settings_.DEFINITION], enabled=enabled
            )
            self._done.append(Imported(item.thing.kind, item.thing.name, id, ImportAction.CHANGED))

    async def _lens(self, item: _Planned) -> None:
        if item.target is PresetTarget.CREATE:
            values = self._values(item, item.read.settings)
            lens = await self._lenses.create(self._actor, item.thing.name, LensChanges(**values))
            self._record(item, lens.id, ImportAction.CREATED)
        elif _acts(item):
            values = self._values(item, self._overwritten(item))
            id = self._ids[item.thing.key]
            await self._lenses.update(self._actor, LensId(id), LensChanges(**values))
            self._done.append(Imported(item.thing.kind, item.thing.name, id, ImportAction.CHANGED))


def _here_names(item: _Planned, setting: str) -> list[str]:
    """The names of a set the one here holds (as an export writes them)."""
    held = item.here.get(setting)
    return [str(name) for name in held] if isinstance(held, list) else []


def _loop(item: _Planned) -> Reason:
    """Why a tag or lens that names itself, also through others, cannot be made."""
    if item.thing.kind is PresetKind.LENS:
        return because(ReasonCode.LENS_CONDITION_CYCLE)
    parent = str(item.read.settings.get(settings_.PARENT))
    if name_key(parent) == name_key(item.thing.name):
        return because(ReasonCode.TAG_OWN_PARENT)
    return because(ReasonCode.TAG_UNDER_OWN_CHILD, tag=item.thing.name, parent=parent)
