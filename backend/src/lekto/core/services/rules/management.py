"""Creating, changing, enabling, disabling and deleting rules.

Who may do what:

- A space rule belongs to its space: its editors read and change it. Admins read and change
  every rule. Whoever saves a rule may let it file only into spaces they
  may file into, or hand documents over into another user's personal space; that is checked
  for the author of the current version whenever the rule runs. Users who do not edit a space
  do not learn that its rules exist (NotFoundError).
- Global rules are read by everyone and changed by admins only; they may do everything.
- A change may move a rule into another space or between a space and global: whoever moves it
  changes it where it is and edits where it goes (global: admins). The new version names the
  space.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from lekto.core.domain.codes import Code
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import (
    ConflictError,
    MissingValueError,
    NotFoundError,
    PermissionDeniedError,
    SpaceWriteDeniedError,
    ValidationError,
)
from lekto.core.domain.fields import (
    MAX_FIELD_TEMPLATE,
    FieldDefinition,
    FieldType,
    FieldValue,
    Writing,
    read_written,
)
from lekto.core.domain.ids import (
    DocumentId,
    DocumentTypeId,
    EventId,
    FieldId,
    RuleId,
    SpaceId,
    new_id,
)
from lekto.core.domain.links import Links
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import Reach, can_edit_document, can_file_into, space_role
from lekto.core.domain.reasons import Action, Reason, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import (
    MAX_TEXT,
    TEMPLATE_MARKUP,
    AskWebhook,
    ForceReview,
    Notify,
    Rule,
    RuleDefinition,
    RuleScope,
    RuleVersion,
    SetField,
    SetResubmission,
    SetTitle,
    check_date_field,
    check_fields,
    is_template,
)
from lekto.core.domain.template_fields import (
    every_other,
    other_paths,
    reads,
    type_keys,
    unknown_reads,
)
from lekto.core.domain.templates import (
    FIELD,
    NAMES,
    STEPS,
    TRIGGER,
    TRIGGER_VALUES,
    WEBHOOK_NAMES,
    TemplateValue,
    rename_field_key,
    unknown_values,
    writing_templates,
)
from lekto.core.domain.templates import uses_field as field_used
from lekto.core.domain.users import User
from lekto.core.domain.webhooks import MAX_BODY_TEMPLATE, TEST_EVENT, rendered_body
from lekto.core.ports.clock import Clock
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    admin_only,
    check_rule_facts,
    edited_spaces,
    field_definitions,
    load_actor,
    load_lister,
    readable_document,
    visible_space,
)
from lekto.core.services._tags import tag_tree
from lekto.core.services._template_fields import other_documents
from lekto.core.services._templates import document_values, event_values, webhook_values
from lekto.core.services.objects import load_codes
from lekto.core.services.rules.date_sample import DateSample, date_sample

MAX_SPACE_RULES = 200
"""Rules a space (personal or shared) holds at most
(`.knowledge/closed/rules-per-user-limit.md`). Global rules have no bound."""


@dataclass(frozen=True)
class TemplatePreview:
    """What a template gives for a document: the values it uses, the rendered text
    (whitespace collapsed, as in a title; a webhook's body as it is), or the missing value or
    the error that stops it.
    `values`: what the document has, each value as a template writes it (by its path, such as
    `field.la_brutto`); None without a document.
    `read`: for a field's template, the value the rendered text gives the field; `unreadable` if
    it gives none (the action would set nothing).
    `undated`: the `missing` value is one of `trigger`, as the document lacks the date the
    trigger `date` counts from (the rule never reaches it by that date)."""

    used: tuple[str, ...] = ()
    rendered: str | None = None
    missing: str | None = None
    error: str | None = None
    error_reason: Reason | None = None
    values: Mapping[str, str] | None = None
    read: FieldValue | None = None
    unreadable: bool = False
    undated: bool = False


class RuleService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        templates: TemplateRenderer,
        patterns: PatternMatcher,
        *,
        links: Links | None = None,
        store: ObjectStore | None = None,
        zone: ZoneInfo,
        language: str,
    ) -> None:
        """`links` (`LEKTO_PUBLIC_URL`): the link to a document a webhook's template sees;
        `store`: where the codes on its pages are (`facts.girocode` in a preview); `zone`
        (`TZ`): what today is for a trigger `date`, and the day a document came in; `language`:
        in which a preview names a base of the trigger that is no field (`trigger.date`)."""
        self._uow = uow
        self._clock = clock
        self._templates = templates
        self._patterns = patterns
        self._links = links
        self._store = store
        self._zone = zone
        self._language = language

    async def list_rules(
        self,
        actor: Actor,
        *,
        scope: RuleScope | None = None,
        space: SpaceId | None = None,
        include_disabled: bool = True,
        all_users: bool = False,
    ) -> list[Rule]:
        """The global rules and the rules of the spaces the caller edits, in the order they
        are applied; with `space`, only that space's (an admin's for any space). `all_users`:
        the rules of every space instead of the caller's (admins only)."""
        async with self._uow() as uow:
            user = await load_lister(uow, actor, all_users, Action.LIST_ALL_RULES)
            edited = None if all_users else await _edited_spaces(uow, user)
            if space is not None:
                anyone = edited is None or user.may(TokenRight.ADMIN_DOCUMENTS_ALL)
                edited = [space] if anyone or space in (edited or ()) else []
            rules = await uow.rules.list_for(
                spaces=edited,
                include_global=scope is not RuleScope.SPACE and space is None,
            )
        return sorted(
            (
                rule
                for rule in rules
                if (scope is None or rule.scope is scope) and (include_disabled or rule.enabled)
            ),
            key=lambda rule: rule.order,
        )

    async def get(self, actor: Actor, id: RuleId) -> Rule:
        async with self._uow() as uow:
            rule = await visible_rule(uow, await load_actor(uow, actor), id)
            if rule.deleted_at is not None:
                raise NotFoundError("rule", id)
            return rule

    async def versions(self, actor: Actor, id: RuleId) -> list[RuleVersion]:
        """All versions, oldest first; also of a deleted rule."""
        async with self._uow() as uow:
            await visible_rule(uow, await load_actor(uow, actor), id)
            return await uow.rules.versions(id)

    async def version(self, actor: Actor, id: RuleId, number: int) -> RuleVersion:
        async with self._uow() as uow:
            await visible_rule(uow, await load_actor(uow, actor), id)
            return await uow.rules.get_version(id, number)

    async def create(
        self,
        actor: Actor,
        scope: RuleScope,
        definition: RuleDefinition,
        *,
        space: SpaceId | None = None,
        enabled: bool = True,
    ) -> Rule:
        """A global rule needs an admin; a space rule belongs to `space`, which the caller
        edits (None: the caller's personal space). `enabled=False`: saved switched off, in the
        same transaction; it never runs before it is switched on.
        ConflictError for a space that holds `MAX_SPACE_RULES` already."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            space = await _place(uow, user, scope, space)
            await _room_in(uow, space)
            rule = Rule.create(
                scope=scope,
                space_id=space,
                definition=definition,
                by=user.id,
                now=self._clock.now(),
            )
            if not enabled:
                rule.disable(self._clock.now())
            await check_references(
                uow, rule.definition, author=user, writing=self._templates.writing
            )
            await check_recipients(uow, rule.definition, space)
            check_rule_facts(user, rule.definition)
            check_patterns(self._patterns, rule.definition)
            await check_templates(uow, self._templates, rule.definition)
            self._check_asks(rule.definition)
            await uow.rules.add(rule)
            await uow.commit()
        return rule

    async def date_sample(
        self, actor: Actor, trigger: DateTrigger, *, space: SpaceId | None
    ) -> DateSample | None:
        """For the editor of a rule with `trigger`, saved or not: the document whose day it
        reaches next, today in `TZ` included, or without one the one whose day passed last
        (`date_sample.date_sample`); among the documents of `space` (a space rule's; None: a
        global rule's, of every space) within the caller's reach, by the date `resubmission`
        of the spaces they edit only (who only reads sees no resubmission). NotFoundError for
        a space the caller is no member of or a field that does not exist; ValidationError for
        a field that holds no date (`check_date_field`)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            if trigger.field_id is not None:
                check_date_field(trigger, await uow.fields.get(trigger.field_id))
            if space is not None:
                await visible_space(uow, user, space)
            reach = Reach.of(user.id, await uow.spaces.list_accessible(user.id))
            if trigger.base is DateBase.RESUBMISSION:
                reach = Reach(edits=reach.edits, reads=frozenset())
            return await date_sample(
                uow,
                trigger,
                today=local_day(self._clock.now(), self._zone),
                zone=self._zone,
                reach=reach,
                space=space,
            )

    async def preview_template(
        self,
        actor: Actor,
        template: str,
        *,
        document: DocumentId | None = None,
        document_type: DocumentTypeId | None = None,
        webhook: bool = False,
        field: FieldId | None = None,
        template_field: bool = False,
        data_type: FieldType | None = None,
        date: DateTrigger | None = None,
    ) -> TemplatePreview:
        """`template` checked (syntax, values; the fields of `document_type`, or of the
        document's type, else all) and rendered with a document the caller may read, as it
        is, with the document's values whatever the template. Nothing is stored. What only the
        document's editors see (`templates.EDITORS_ONLY`, `trigger` of the date
        `resubmission`) is missing for a caller who only reads it.

        `field`: the template sets this field (a rule's action): what it renders is read as the
        field's type has it (`read`, `unreadable`), with a document or, using no value, without.

        `webhook`: the template of a webhook's body (`webhooks.BodyFormat.TEMPLATE`): it sees
        `event` (here a `webhook.test`), `document_id`, `lane` and `link` too, is rendered as
        it is and must make JSON.

        `template_field`: the template of a template field (`field`, or one not saved yet of
        `data_type`): it sees what a template field sees of other documents
        (`_template_fields.other_documents`), no `steps`, and what every reader sees only.

        `date`: the trigger `date` of the rule whose template it is (saved or not): it sees
        `trigger` as when the document's date reaches its day; `undated` where the document has
        no such date and a value of `trigger` is missing. Without it, `trigger` is unknown."""
        limit = MAX_BODY_TEMPLATE if webhook else MAX_FIELD_TEMPLATE if template_field else MAX_TEXT
        if len(template) > limit:
            return TemplatePreview(error=f"the template has more than {limit} characters")
        # Read before the transaction; used only for a document the actor may read.
        codes: tuple[Code, ...] = ()
        if document is not None and self._store is not None and "fact" in template:
            codes = await load_codes(self._store, document) or ()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            found, space = (
                (None, None) if document is None else await readable_document(uow, user, document)
            )
            # Who only reads the document sees no resubmission, nor does a template field.
            editor = (
                found is not None
                and space is not None
                and can_edit_document(user, found, space)
                and not template_field
            )
            kind = document_type or (None if found is None else found.document_type_id)
            if kind is not None:
                await uow.document_types.get(kind)
            fields = await uow.fields.list_all()
            applying = [item for item in fields if kind is None or item.applies_to(kind)]
            target = None if field is None or webhook else await uow.fields.get(field)
            if target is None and template_field and data_type is not None:
                target = FieldDefinition.create(
                    name="preview", data_type=data_type, now=self._clock.now()
                )
            if found is None:
                values = None
            elif webhook:
                values = await webhook_values(uow, found, self._links, codes, editor=editor)
            else:
                values = await document_values(uow, found, kind, applying, codes, editor=editor)
                # Who only reads the document sees no resubmission, not as `trigger` either.
                seen = editor or (date is not None and date.base is not DateBase.RESUBMISSION)
                if date is not None and not template_field and seen:
                    values |= self._trigger(date, found, fields)
            written = None if values is None else self._written(values)
            type_names = {item.id: item.name for item in await uow.document_types.list_all()}
            if values is not None and found is not None and template_field:
                definitions = {item.id: item for item in fields}
                # Every other document it may read, for the values shown with it.
                every = every_other(type_keys(type_names).values())
                others = await other_documents(
                    uow, found, [reads(template, self._paths(template)), every], definitions
                )
                values |= others
                assert written is not None
                written |= self._rendered(other_paths(others), values)
        try:
            used = self._templates.check(template)
        except ValidationError as invalid:
            return TemplatePreview(error=str(invalid), values=written)
        paths = tuple(sorted(used))
        # A rule's template may write what a step before it asks for, and the day a date
        # reached; the former the preview never knows, so such a value is missing here, the
        # latter only with the trigger (`date`): without it `trigger` is unknown, as when
        # saving, and with it a part that is none of the trigger's.
        names = WEBHOOK_NAMES if webhook else (*NAMES, STEPS)
        keys = {item.key for item in applying}
        trigger = set() if webhook or template_field else trigger_paths(used)
        unknown = (
            unknown_reads(used, keys, set(type_keys(type_names).values()))
            if template_field
            else unknown_values(used - trigger, keys, names) + unknown_trigger(trigger, date)
        )
        if unknown:
            reason = because(ReasonCode.TEMPLATE_UNKNOWN_VALUE, value=unknown[0])
            return TemplatePreview(
                used=paths, error=reason.text, error_reason=reason, values=written
            )
        if values is None and (target is None or used):
            return TemplatePreview(used=paths)
        values = values or {}
        if webhook:
            values |= event_values(EventId(new_id()), TEST_EVENT, self._clock.now())
        try:
            text = self._templates.render(template, values)
            rendered = text if webhook else " ".join(text.split())
            if webhook:
                rendered_body(rendered)
        except MissingValueError as missing:
            undated = (
                date is not None
                and found is not None
                and missing.path.split(".")[0] == TRIGGER
                and TRIGGER not in values
            )
            return TemplatePreview(
                used=paths, missing=missing.path, values=written, undated=undated
            )
        except (ValidationError, ValueError) as invalid:
            return TemplatePreview(used=paths, error=str(invalid), values=written)
        if target is None or not rendered:
            return TemplatePreview(used=paths, rendered=rendered, values=written)
        read = read_written(
            target,
            text,
            self._templates.writing,
            received=None if found is None else found.created_at.date(),
        )
        return TemplatePreview(
            used=paths,
            rendered=rendered,
            values=written,
            read=read,
            unreadable=read is None,
        )

    def _trigger(
        self, date: DateTrigger, document: Document, fields: Iterable[FieldDefinition]
    ) -> dict[str, TemplateValue]:
        """What the templates of a rule with `date` see of `document` as `trigger`: its base
        date and the day it reaches; nothing where it has no such date."""
        base = date.base_of_document(document, self._zone)
        reached = None if base is None else date.reached(base)
        if base is None or reached is None:
            return {}
        name = next((field.name for field in fields if field.id == date.field_id), None)
        return {TRIGGER: date.values(date.label(name, self._language), base, reached)}

    def _paths(self, template: str) -> frozenset[str]:
        """The values `template` uses; none if it is no template (the check says so later)."""
        try:
            return self._templates.check(template)
        except ValidationError:
            return frozenset()

    def _written(self, values: Mapping[str, TemplateValue]) -> dict[str, str]:
        """Each of a document's values as a template writes it."""
        return self._rendered(writing_templates(values), values)

    def _rendered(
        self, templates: Mapping[str, str], values: Mapping[str, TemplateValue]
    ) -> dict[str, str]:
        """Each of `templates` (by path) rendered with `values`, those that write something."""
        written: dict[str, str] = {}
        for path, template in templates.items():
            try:
                written[path] = self._templates.render(template, values)
            except MissingValueError, ValidationError:
                continue
        return written

    async def change(
        self,
        actor: Actor,
        id: RuleId,
        definition: RuleDefinition,
        *,
        scope: RuleScope | None = None,
        space: SpaceId | None = None,
        enabled: bool | None = None,
    ) -> Rule:
        """A new version. With `scope` the rule moves: into the space
        `space`, which the caller edits (None: the caller's personal space), or, by an admin,
        to global; whoever moves it may change it where it is, too. Without `scope` it stays
        where it is. `enabled`: switched on or off with it, in the same transaction (None: as
        it was); the new version is checked either way."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            rule = await _managed_rule(uow, user, id)
            if scope is None:
                if space is not None:
                    raise ValidationError("space_id: give the scope with it")
                rule.change(definition, user.id, self._clock.now())
            else:
                place = await _place(uow, user, scope, space)
                if place != rule.space_id:
                    await _room_in(uow, place)
                rule.change(definition, user.id, self._clock.now(), scope=scope, space_id=place)
            await check_references(uow, definition, author=user, writing=self._templates.writing)
            await check_recipients(uow, definition, rule.space_id)
            check_rule_facts(user, definition)
            check_patterns(self._patterns, definition)
            await check_templates(uow, self._templates, definition)
            self._check_asks(definition)
            if enabled is True:
                rule.enable(self._clock.now())
            elif enabled is False:
                rule.disable(self._clock.now())
            await uow.rules.update(rule)
            await uow.commit()
        return rule

    def _check_asks(self, definition: RuleDefinition) -> None:
        """A step that asks needs `LEKTO_PUBLIC_URL` (ValidationError)."""
        if definition.asks and (self._links is None or self._links.public is None):
            raise ValidationError(because(ReasonCode.RULE_ASKS_WITHOUT_PUBLIC_URL))

    async def set_enabled(self, actor: Actor, id: RuleId, enabled: bool) -> Rule:
        """Enabling checks the references, recipients and templates again."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            rule = await _managed_rule(uow, user, id)
            if enabled:
                await check_references(
                    uow,
                    rule.definition,
                    author=await _author(uow, rule),
                    writing=self._templates.writing,
                )
                await check_recipients(uow, rule.definition, rule.space_id)
                await check_templates(uow, self._templates, rule.definition)
                rule.enable(self._clock.now())
            else:
                rule.disable(self._clock.now())
            await uow.rules.update(rule)
            await uow.commit()
        return rule

    async def delete(self, actor: Actor, id: RuleId) -> None:
        """Soft delete: the rule never runs again, its versions stay readable."""
        async with self._uow() as uow:
            rule = await _managed_rule(uow, await load_actor(uow, actor), id)
            rule.delete(self._clock.now())
            await uow.rules.update(rule)
            await uow.commit()


async def check_references(
    uow: UnitOfWork, definition: RuleDefinition, *, author: User | None, writing: Writing
) -> None:
    """Everything the definition refers to exists (NotFoundError otherwise), field
    conditions and values fit their field (text read as `writing` writes it), tags are of the
    scope their place asks for (groups in the conditions on groups, topics in those on the topic
    and in "set topic", document tags elsewhere; ValidationError), the rule's `author` may file
    into the spaces it files into, unless one is the personal space of another, active user
    (handing over; PermissionDeniedError; checked again whenever it runs), and sends and asks
    only through their own webhooks (someone else's is not found)."""
    references = definition.references()
    for webhook_id in references.webhooks:
        webhook = await uow.webhooks.find(webhook_id)
        if webhook is None or author is None or webhook.owner_id != author.id:
            raise NotFoundError("webhook", webhook_id)
    for contact in references.contacts:
        await uow.contacts.get(contact)
    for document_type in references.document_types:
        await uow.document_types.get(document_type)
    if references.tags:
        tree = await tag_tree(uow)
        for id in references.tags:
            tree.get(id)
        for id, scope in references.tag_scopes:
            tree.require(id, scope)
    if references.fields:
        fields = await field_definitions(uow)
        for field_id in references.fields:
            if field_id not in fields:
                raise NotFoundError("field", field_id)
        check_fields(definition, fields, writing, saved=True)
    for space_id in references.spaces:
        space = await uow.spaces.find(space_id)
        if (
            space is not None
            and space.personal_of is not None
            and (author is None or author.active)
        ):
            receiver = await uow.users.find(space.personal_of)
            if receiver is not None and receiver.active:
                continue  # handing over: no membership needed
        role = None if space is None or author is None else space_role(author, space)
        if space is None or role is None:
            raise NotFoundError("space", space_id)
        if not role.can_edit:
            raise SpaceWriteDeniedError(space.id, space.name)


async def check_recipients(
    uow: UnitOfWork, definition: RuleDefinition, space_id: SpaceId | None
) -> None:
    """The persons the rule notifies by name are active users (NotFoundError: unknown, deleted or
    deactivated ones are none to choose), and those of a space's rule (`space_id`) are its members
    (ValidationError, `RULE_NOTIFIES_NON_MEMBER`); a global rule notifies anyone. Whether each
    may read a document is checked when it goes."""
    persons = definition.references().users
    if not persons:
        return
    space = None if space_id is None else await uow.spaces.get(space_id)
    for id in sorted(persons):
        user = await uow.users.find(id)
        if user is None or not user.active:
            raise NotFoundError("user", id)
        if space is not None and id not in space.members:
            raise ValidationError(
                because(ReasonCode.RULE_NOTIFIES_NON_MEMBER, space=space.name, user=user.username)
            )


def check_patterns(patterns: PatternMatcher, definition: RuleDefinition) -> None:
    """The regular expressions of the conditions are patterns the matcher that runs them can
    run (ValidationError)."""
    for _, pattern, _ in sorted(definition.patterns()):
        patterns.validate(pattern)


async def check_templates(
    uow: UnitOfWork, templates: TemplateRenderer, definition: RuleDefinition
) -> None:
    """The templates of the actions (title, field, review reason) are valid and use values a
    template has (ValidationError naming the action)."""
    fields = await uow.fields.list_all()
    keys = {field.key for field in fields}
    for index, template in action_templates(definition, fields):
        try:
            used = templates.check(template)
        except ValidationError as error:
            raise ValidationError(f"actions[{index}]: {error}") from None
        asked = {step.name for step in definition.actions[:index] if isinstance(step, AskWebhook)}
        steps = {path for path in used if path.split(".")[0] == STEPS}
        trigger = trigger_paths(used)
        unknown = unknown_values(used - steps - trigger, keys)
        unknown += sorted(
            path for path in steps if path.partition(".")[2].split(".")[0] not in asked
        )
        unknown += unknown_trigger(trigger, definition.date)
        if unknown:
            known = tuple(name for name in NAMES if name != FIELD)
            raise ValidationError(
                because(
                    ReasonCode.TEMPLATE_UNKNOWN_VALUE_AT,
                    at=f"actions[{index}]",
                    value=unknown[0],
                    known=known,
                )
            )


def trigger_paths(used: Iterable[str]) -> set[str]:
    """The paths among `used` (`TemplateRenderer.check`) that read `trigger`."""
    return {path for path in used if path.split(".")[0] == TRIGGER}


def unknown_trigger(paths: Iterable[str], date: DateTrigger | None) -> list[str]:
    """The paths of `trigger` that name nothing a rule's template has: any of them in a rule
    without the trigger `date` (`date`), else those that are none of `trigger.date`,
    `trigger.day` and `trigger.reached`."""
    return sorted(
        path
        for path in paths
        if date is None or path.partition(".")[2].split(".")[0] not in ("", *TRIGGER_VALUES)
    )


def action_templates(
    definition: RuleDefinition, fields: Iterable[FieldDefinition] | None = None
) -> list[tuple[int, str]]:
    """The templates among the actions, with their place: a title, a field's value given as
    text, a review's reason, a notification's title and text, a resubmission's note. With
    `fields`, a choice field's value that is one of its options is no template
    (`rules.is_template`)."""
    by_id = None if fields is None else {field.id: field for field in fields}
    found: list[tuple[int, str]] = []
    for index, action in enumerate(definition.actions):
        match action:
            case SetTitle(template=template) | ForceReview(reason=template):
                found.append((index, template))
            case Notify(title=title, text=text):
                found += [(index, template) for template in (title, text) if template]
            case SetResubmission(note=note) if note:
                found.append((index, note))
            case SetField(field_id=field, value=str() as value):
                definition_of = None if by_id is None else by_id.get(field)
                if definition_of is None or is_template(definition_of, value):
                    found.append((index, value))
    return found


def uses_field(templates: TemplateRenderer, definition: RuleDefinition, key: str) -> bool:
    """Whether a template of the definition uses the field with `key`; one that is no valid
    template uses none."""
    for _, template in action_templates(definition):
        try:
            if field_used(templates.check(template), key):
                return True
        except ValidationError:
            continue
    return False


def renamed_field(definition: RuleDefinition, old: str, new: str) -> RuleDefinition:
    """The definition with `field.<old>` written `field.<new>` in its templates; a field's value
    without markup is a fixed one and stays."""
    actions = []
    for action in definition.actions:
        match action:
            case SetTitle(template=template):
                action = replace(action, template=rename_field_key(template, old, new))
            case ForceReview(reason=reason):
                action = replace(action, reason=rename_field_key(reason, old, new))
            case Notify(title=title, text=text):
                action = replace(
                    action,
                    title=rename_field_key(title, old, new),
                    text=rename_field_key(text, old, new),
                )
            case SetResubmission(note=note):
                action = replace(action, note=rename_field_key(note, old, new))
            case SetField(value=str() as value) if TEMPLATE_MARKUP.search(value):
                action = replace(action, value=rename_field_key(value, old, new))
        actions.append(action)
    return replace(definition, actions=tuple(actions))


async def visible_rule(uow: UnitOfWork, user: User, id: RuleId) -> Rule:
    """Global rules and the rules of the spaces the caller edits; all rules for admins.
    Includes deleted rules."""
    rule = await uow.rules.find(id)
    if rule is None or not (
        rule.space_id is None
        or user.may(TokenRight.ADMIN_DOCUMENTS_ALL)
        or await _edits(uow, user, rule.space_id)
    ):
        raise NotFoundError("rule", id)
    return rule


async def _managed_rule(uow: UnitOfWork, user: User, id: RuleId) -> Rule:
    """The rule, if the user may change, switch or delete it; the rule of a title pattern
    nobody does (ConflictError): it follows its document type."""
    rule = await visible_rule(uow, user, id)
    if rule.deleted_at is not None:
        raise NotFoundError("rule", id)
    if rule.managed_by is not None:
        document_type = await uow.document_types.find(rule.managed_by)
        name = rule.definition.name if document_type is None else document_type.name
        raise ConflictError(because(ReasonCode.RULE_FOLLOWS_TYPE, type=name))
    if rule.scope is not RuleScope.GLOBAL:
        return rule  # visible: the caller edits its space, or reaches every space
    if not user.may(TokenRight.ADMIN_MANAGE):
        raise PermissionDeniedError(
            because(ReasonCode.ADMINS_ONLY, action=Action.CHANGE_GLOBAL_RULES.value)
        )
    return rule


async def _author(uow: UnitOfWork, rule: Rule) -> User | None:
    """Who saved the rule's current version, for checking its references; None if no user is
    named (one deleted is there, inactive)."""
    by = rule.current.created_by
    return None if by is None else await uow.users.find(by)


async def _place(
    uow: UnitOfWork, user: User, scope: RuleScope, space: SpaceId | None
) -> SpaceId | None:
    """Where a rule of `scope` the user makes or moves belongs: global (admins only, no space)
    or the space `space`, which they edit (None: their personal space)."""
    if scope is RuleScope.GLOBAL:
        admin_only(user, Action.MAKE_GLOBAL_RULES)
        if space is not None:
            raise ValidationError("space_id: a global rule belongs to no space")
        return None
    if space is None:
        return (await uow.spaces.get_personal(user.id)).id
    await check_edited_space(uow, user, space)
    return space


async def _room_in(uow: UnitOfWork, space: SpaceId | None) -> None:
    """ConflictError if the space `space` holds `MAX_SPACE_RULES` already (None: global, no
    bound)."""
    if space is None:
        return
    held = await uow.rules.list_for(spaces=[space], include_global=False)
    if len(held) >= MAX_SPACE_RULES:
        raise ConflictError(because(ReasonCode.RULES_LIMIT, max=MAX_SPACE_RULES))


async def _edits(uow: UnitOfWork, user: User, space: SpaceId) -> bool:
    found = await uow.spaces.find(space)
    return found is not None and can_file_into(user, found)


async def check_edited_space(uow: UnitOfWork, user: User, id: SpaceId) -> None:
    """That the user may make and change the rules of the space `id`: NotFoundError unless they
    are a member of the space (or an admin), PermissionDeniedError unless they edit it."""
    space = await uow.spaces.find(id)
    role = None if space is None else space_role(user, space)
    if space is None or role is None:
        raise NotFoundError("space", id)
    if not role.can_edit:
        raise PermissionDeniedError(
            because(ReasonCode.EDITORS_ONLY, action=Action.MAKE_SPACE_RULES.value)
        )


async def _edited_spaces(uow: UnitOfWork, user: User) -> list[SpaceId]:
    """The spaces the user edits (without the rights of an admin)."""
    return sorted(await edited_spaces(uow, user.id), key=str)
