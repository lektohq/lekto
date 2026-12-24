"""The tools of the domains `identifiers`, `rules` and `system`: whose a number is and where it
stands, the rules read (to understand why a document came where it is), and the state of the system
as the caller may see it (`.knowledge/decisions/2026-11-01-mcp.md`). Rules
are made, changed and applied in the web UI; identifiers are decided there."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.mcp.names import (
    Names,
    identifier_kind,
    member_labels,
    similar_names,
    space_label,
)
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers import MAX_IDENTIFIER_VALUE, normalise_identifier
from lekto.core.domain.ids import short_id
from lekto.core.domain.jobs import JobState
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.open_identifiers import OpenSource
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import Rule
from lekto.core.domain.rules_json import definition_to_json
from lekto.core.domain.spaces import Space
from lekto.core.domain.validation import name_key

OPEN_SIZE = 20


class PlaceOut(BaseModel):
    id: str
    title: str
    date: date
    text: str | None  # around it


class IdentifierFoundOut(BaseModel):
    kind: str
    value: str
    contacts: list[str]
    documents: list[PlaceOut]


class OpenOut(BaseModel):
    kind: str
    value: str
    source: str
    contacts: list[str]
    person: str | None
    documents: int
    last: date | None
    recommended: str | None
    why: str | None


class OpenListOut(BaseModel):
    total: int
    items: list[OpenOut]
    next_offset: int | None


class RuleOut(BaseModel):
    name: str
    scope: str
    space: str | None
    enabled: bool
    disabled_because: str | None
    triggers: list[str]
    priority: int
    managed: bool | None  # a type's title pattern


class RulesOut(BaseModel):
    rules: list[RuleOut]


class RuleDetailOut(RuleOut):
    version: int
    changed_at: datetime
    definition: JsonValue


class JobKindOut(BaseModel):
    kind: str
    running: int
    due: int
    planned: int
    failed: int


class SearchStatusOut(BaseModel):
    documents: int
    with_meaning: int
    queued: int
    model: str | None


class ClassifierStatusOut(BaseModel):
    model: int | None  # its number
    trained_at: datetime | None
    examples: int | None
    confirmed_since: int


class SystemOut(BaseModel):
    jobs: list[JobKindOut]
    search: SearchStatusOut | None
    classifier: ClassifierStatusOut | None


def add_reference_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "identifiers_find",
        "Whose an identifier is (IBAN, customer number, ...: the kinds as documents_get "
        "include facts names them) and the newest of your documents that show it, with the "
        "text around it.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def identifiers_find(
        ctx: Context,
        kind: str,
        value: Annotated[str, Field(min_length=1, max_length=MAX_IDENTIFIER_VALUE)],
    ) -> str:
        user = principal_of(ctx).actor
        chosen = identifier_kind(kind, "identifier")
        normal = normalise_identifier(chosen, value)
        holders = [
            contact.name
            for contact in await context.services.master_data.holders_of(user, chosen, normal)
        ]
        places = await context.services.documents.identifier_places(user, chosen, normal)
        return compact(
            IdentifierFoundOut(
                kind=chosen.value,
                value=normal,
                contacts=holders,
                documents=[
                    PlaceOut(
                        id=short_id(place.document),
                        title=place.title,
                        date=place.dated,
                        text=(
                            None
                            if place.excerpt is None
                            else f"{place.excerpt.before}{place.excerpt.match}{place.excerpt.after}"
                        ),
                    )
                    for place in places
                ],
            )
        )

    @tools.read(
        "identifiers_open",
        "Identifiers no person confirmed yet: learned by training at a contact, or suggested "
        "(a domain that fits its contact's name, an IBAN for a person's profile); the most "
        "documents first, with Lekto's recommendation. Decided in the web UI.",
        admin=TokenRight.ADMIN_MANAGE,
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def identifiers_open(
        ctx: Context,
        source: Literal["learned", "suggested"] | None = None,
        query: Annotated[str | None, Field(max_length=MAX_IDENTIFIER_VALUE)] = None,
        offset: Annotated[int, Field(ge=0, le=MAX_POSITION)] = 0,
    ) -> str:
        user = principal_of(ctx).actor
        page = await context.services.open_identifiers.page(
            user,
            source=None if source is None else OpenSource(source),
            words=query,
            offset=offset,
            limit=OPEN_SIZE,
        )
        following = offset + OPEN_SIZE
        return compact(
            OpenListOut(
                total=page.total,
                items=[
                    OpenOut(
                        kind=item.kind.value,
                        value=item.written or item.value,
                        source=item.source.value,
                        contacts=[page.names[id] for id in item.contacts if id in page.names],
                        person=None if item.person is None else page.persons.get(item.person),
                        documents=len(item.seen),
                        last=item.last,
                        recommended=(
                            None if item.recommended is None else item.recommended.action.value
                        ),
                        why=None if item.recommended is None else item.recommended.reason.text,
                    )
                    for item in page.items
                ],
                next_offset=following if following < page.total else None,
            )
        )

    @tools.read(
        "rules_list",
        "The rules that act on your documents, in the order they apply: global ones and "
        "those of the spaces you edit, with triggers (ingest, change, ...) and whether they "
        "are enabled. Made and changed in the web UI.",
        needs=TokenRight.RULES_READ,
    )
    async def rules_list(ctx: Context) -> str:
        user = principal_of(ctx).actor
        rules = await context.services.rules.list_rules(user)
        spaces = await _spaces(context, user)
        return compact(RulesOut(rules=[_rule(rule, spaces) for rule in rules]))

    @tools.read(
        "rules_get",
        "A rule by name: its conditions and actions as stored, with names for the ids of "
        "contacts, types, tags, topics, fields and spaces. space: where two rules share the "
        "name, the space as rules_list names it, or global.",
        needs=TokenRight.RULES_READ,
    )
    async def rules_get(ctx: Context, name: str, space: str | None = None) -> str:
        user = principal_of(ctx).actor
        spaces = await _spaces(context, user)
        found = _named_rule(await context.services.rules.list_rules(user), name, space, spaces)
        rule = await context.services.rules.get(user, found.id)
        names = await Names.load(context, user)
        lookup: dict[str, str] = {
            str(id): label
            for table in (
                names.contacts,
                names.document_types,
                names.tags,
                names.topics,
                names.groups,
                {id: field.name for id, field in names.fields.items()},
                {space.id: label for space, label in spaces.values()},
            )
            for id, label in table.items()
        }
        base = _rule(rule, spaces)
        return compact(
            RuleDetailOut(
                **base.model_dump(),
                version=rule.current.number,
                changed_at=rule.updated_at,
                definition=_named(definition_to_json(rule.current.definition), lookup),
            )
        )

    @tools.read(
        "system_status",
        "How Lekto is doing: jobs by kind "
        f"({listed(s for s in JobState if s.is_open or s is JobState.FAILED)}), the search index "
        "(documents, with meaning) and the classifier's model.",
        needs=TokenRight.SYSTEM_READ,
    )
    async def system_status(ctx: Context) -> str:
        user = principal_of(ctx).actor
        jobs = await context.services.jobs.summary(user)
        search = None
        if context.services.indexing is not None:
            index = await context.services.indexing.status(user)
            search = SearchStatusOut(
                documents=index.documents,
                with_meaning=index.stats.embedded,
                queued=index.queued,
                model=index.model,
            )
        classifier = None
        if context.services.classifier is not None:
            status = await context.services.classifier.status(user)
            model = status.model
            classifier = ClassifierStatusOut(
                model=None if model is None else model.number,
                trained_at=None if model is None else model.trained_at,
                examples=None if model is None else model.examples,
                confirmed_since=status.since,
            )
        return compact(
            SystemOut(
                jobs=[
                    JobKindOut(
                        kind=item.kind,
                        running=item.running,
                        due=item.due,
                        planned=item.planned,
                        failed=item.failed,
                    )
                    for item in jobs.kinds
                    if item.running or item.due or item.planned or item.failed
                ],
                search=search,
                classifier=classifier,
            )
        )


async def _spaces(context: ApiContext, user: Actor) -> dict[UUID, tuple[Space, str]]:
    """The caller's spaces with how they read them (a personal one by its person's name)."""
    spaces = await context.services.spaces.list_spaces(user)
    people = await member_labels(context, user, spaces)
    return {space.id: (space, space_label(space, people)) for space in spaces}


def _rule(rule: Rule, spaces: dict[UUID, tuple[Space, str]]) -> RuleOut:
    definition = rule.current.definition
    return RuleOut(
        name=definition.name,
        scope=rule.scope.value,
        space=None if rule.space_id is None else spaces.get(rule.space_id, (None, None))[1],
        enabled=rule.enabled,
        disabled_because=None if rule.disabled_reason is None else rule.disabled_reason.text,
        triggers=sorted(trigger.value for trigger in definition.triggers),
        priority=definition.priority,
        managed=True if rule.managed_by is not None else None,
    )


def _named(value: JsonValue, lookup: dict[str, str]) -> JsonValue:
    """`value` with the ids it holds replaced by their names, where known."""
    if isinstance(value, dict):
        return {key: _named(item, lookup) for key, item in value.items()}
    if isinstance(value, list):
        return [_named(item, lookup) for item in value]
    if isinstance(value, str):
        return lookup.get(value, value)
    return value


GLOBAL = "global"
"""How `rules_get` names where a global rule is (`space`)."""


def _named_rule(
    rules: list[Rule], name: str, space: str | None, spaces: dict[UUID, tuple[Space, str]]
) -> Rule:
    """The rule named `name` (as names compare), in `space` if given (as `rules_list` names
    it, or `GLOBAL`): rule names are not unique, also not in a space. An error with similar
    names for none, and with their spaces for more than one."""
    wanted = name_key(name)
    named = [rule for rule in rules if name_key(rule.current.definition.name) == wanted]
    if not named:
        alike = similar_names(name, {rule.current.definition.name for rule in rules})
        hint = f"; similar: {', '.join(alike)}" if alike else ""
        raise ValidationError(f"no rule named '{name}'{hint}")
    where = {id(rule): _where(rule, spaces) for rule in named}
    if space is not None:
        found = [rule for rule in named if name_key(where[id(rule)]) == name_key(space)]
        if not found:
            places = ", ".join(sorted({repr(place) for place in where.values()}))
            raise ValidationError(f"no rule named '{name}' in '{space}'; it is in {places}")
        named = found
    if len(named) > 1:
        places = ", ".join(sorted(repr(where[id(rule)]) for rule in named))
        more = "; give space" if space is None else "; rename one in the web UI"
        raise ValidationError(f"{len(named)} rules are named '{name}', in {places}{more}")
    return named[0]


def _where(rule: Rule, spaces: dict[UUID, tuple[Space, str]]) -> str:
    """The space of `rule` as `rules_list` names it; `GLOBAL` for a global rule."""
    if rule.space_id is None:
        return GLOBAL
    return spaces.get(rule.space_id, (None, str(rule.space_id)))[1]
