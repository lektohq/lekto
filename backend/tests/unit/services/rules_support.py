"""Rules on the services of `World`: a pattern matcher whose patterns can time out, a
classification that sets values like the model, and builders for rule definitions."""

import dataclasses
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from typing import Any

from lekto.core.domain.classification import (
    CONTACT,
    DOCUMENT_TYPE,
    TAGS,
    TITLE,
    TOPIC,
)
from lekto.core.domain.date_trigger import DateTrigger
from lekto.core.domain.documents import Channel, Document, DocumentChanges
from lekto.core.domain.errors import PatternTimeoutError, ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import ContactId, DocumentTypeId, SpaceId, TagId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import Contact, DocumentType, Tag
from lekto.core.domain.pipeline import Node, NodeRun
from lekto.core.domain.rights import Actor
from lekto.core.domain.rule_planner import Note
from lekto.core.domain.rules import (
    Action,
    AddTags,
    Condition,
    ConditionField,
    Group,
    Operator,
    Rule,
    RuleDefinition,
    RuleScope,
    SetSpace,
    Trigger,
)
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import Role, User
from lekto.core.services._executors import NodeExecutor
from lekto.core.services.documents import DocumentService, MetadataChange
from lekto.core.services.pipeline import MetadataResult, PipelineService
from lekto.core.services.rules import RuleService
from lekto.core.services.rules.dates import DateRules
from lekto.core.services.rules.retroactive import RuleApplicationService
from lekto.core.services.users import UserService
from tests import builders
from tests.builders import checked, sure
from tests.unit.services.support import World

MAX_TEXT = builders.DEFAULT_SETTINGS.rule_max_text
MAX_DOCUMENTS = builders.DEFAULT_SETTINGS.rule_max_apply_documents
ZONE = builders.ZONE
"""The zone of `TZ`: what today is for the rules by date."""

INGEST = (Trigger.INGEST,)
CHANGE = (Trigger.CHANGE,)
ON_DATE = (Trigger.DATE,)


class FakeMatcher:
    """`re` without a time limit; the patterns in `slow` time out."""

    def __init__(self) -> None:
        self.slow: set[str] = set()
        self.searched: list[str] = []

    def validate(self, pattern: str) -> None:
        try:
            re.compile(pattern)
        except re.error as error:
            raise ValidationError(f"invalid pattern {pattern!r}: {error}") from None

    async def search(self, pattern: str, text: str, *, case_sensitive: bool) -> bool:
        self.searched.append(pattern)
        if pattern in self.slow:
            raise PatternTimeoutError(f"pattern {pattern!r} took longer than 0.2 s")
        flags = 0 if case_sensitive else re.IGNORECASE
        return re.search(pattern, text, flags) is not None

    async def find(
        self, pattern: str, text: str, *, case_sensitive: bool, limit: int
    ) -> tuple[tuple[int, int], ...]:
        await self.search(pattern, text, case_sensitive=case_sensitive)
        flags = 0 if case_sensitive else re.IGNORECASE
        found = [match.span() for match in re.finditer(pattern, text, flags) if match.end()]
        return tuple(span for span in found if span[1] > span[0])[:limit]


class Classifies:
    """Classification that sets a contact, type, topic and tags as the model does: applied,
    unconfirmed."""

    def __init__(
        self,
        *,
        contact: ContactId | None = None,
        tags: Iterable[TagId] = (),
        document_type: DocumentTypeId | None = None,
        topic: TagId | None = None,
    ) -> None:
        self.contact = contact
        self.tags = frozenset(tags)
        self.document_type = document_type
        self.topic = topic

    async def run(self, document: Document) -> MetadataResult:
        checks = []
        changes = DocumentChanges()
        if self.contact is not None:
            checks.append(sure(CONTACT, str(self.contact), confidence=0.9))
            changes = DocumentChanges(contact_id=self.contact)
        if self.document_type is not None:
            checks.append(sure(DOCUMENT_TYPE, str(self.document_type), confidence=0.9))
            changes = replace(changes, document_type_id=self.document_type)
        if self.topic is not None:
            checks.append(sure(TOPIC, str(self.topic)))
            changes = replace(changes, topic_id=self.topic)
        checks.append(sure(TAGS, [str(tag) for tag in sorted(self.tags)], confidence=0.9))
        return MetadataResult(checked(*checks), changes, add_tags=self.tags)


class Titles:
    """The fields node giving the document a title, as the machine does."""

    def __init__(self, title: str) -> None:
        self.title = title

    async def run(self, document: Document) -> MetadataResult:
        return MetadataResult(checked(sure(TITLE, self.title)), DocumentChanges(title=self.title))


def all_of(*items: Condition | Group[Condition], negate: bool = False) -> Group[Condition]:
    return Group(mode="all", items=items, negate=negate)


def channel_api() -> Condition:
    """Holds for every document uploaded through the API (the default channel)."""
    return Condition(field=ConditionField.CHANNEL, op=Operator.IS, value=Channel.API.value)


def contact_is(contact: ContactId) -> Condition:
    return Condition(field=ConditionField.CONTACT, op=Operator.IS, value=str(contact))


def add_tags(*tags: TagId) -> AddTags:
    return AddTags(frozenset(tags))


def has_tag(tag: TagId) -> Condition:
    return Condition(field=ConditionField.TAGS, op=Operator.CONTAINS, value=str(tag))


def text_matches(pattern: str) -> Condition:
    return Condition(field=ConditionField.TEXT, op=Operator.MATCHES, value=pattern)


def files_into(space: Space, name: str = "File") -> RuleDefinition:
    """A rule that files every arrival through the API into `space`."""
    return definition(name, channel_api(), SetSpace(space.id), triggers=INGEST)


def definition(
    name: str,
    conditions: Condition | Group[Condition],
    *actions: Action,
    triggers: Iterable[Trigger] | None = None,
    priority: int = 100,
    date: DateTrigger | None = None,
) -> RuleDefinition:
    """Without `triggers`: on the day of `date`, or on arrival and change without one."""
    if triggers is None:
        triggers = INGEST + CHANGE if date is None else ON_DATE
    return RuleDefinition(
        name=name,
        conditions=conditions if isinstance(conditions, Group) else all_of(conditions),
        actions=actions,
        triggers=frozenset(triggers),
        priority=priority,
        date=date,
    )


def by_date(
    name: str, trigger: DateTrigger, *actions: Action, triggers: Iterable[Trigger] = ON_DATE
) -> RuleDefinition:
    """A rule that runs on the day of `trigger` for every document of the default channel."""
    return definition(name, channel_api(), *actions, triggers=triggers, date=trigger)


# --- the world ----------------------------------------------------------------------------------


@dataclass
class RuleWorld:
    """`World` with a pattern matcher under the test's control and an admin for master data and
    global rules; its pipeline relates, runs the rules and files as the container's does."""

    world: World
    admin: User
    matcher: FakeMatcher = dataclasses.field(default_factory=FakeMatcher)

    def __post_init__(self) -> None:
        self.world.swap(patterns=self.matcher)

    @property
    def rules(self) -> RuleService:
        return self.world.rules

    @property
    def applications(self) -> RuleApplicationService:
        return self.world.rule_applications

    @property
    def dates(self) -> DateRules:
        """The rules by date, run at the shipped time of day."""
        return self.dates_at(builders.DEFAULT_SETTINGS.rule_date_time)

    def dates_at(self, at: time) -> DateRules:
        return self.world.wired(settings={"rule_date_time": at}).dates

    async def run_on(self, day: date) -> int:
        """The run of the dates in the morning of `day`, queued as the worker queues it."""
        dates = self.dates
        await dates.schedule()
        at = builders.DEFAULT_SETTINGS.rule_date_time
        self.world.clock.set(datetime.combine(day, at, ZONE).astimezone(UTC))
        return await builders.drain(dates)

    @property
    def documents(self) -> DocumentService:
        return self.world.documents

    @property
    def users(self) -> UserService:
        return self.world.users

    def pipeline(
        self,
        classify: NodeExecutor | None = None,
        fields: NodeExecutor | None = None,
        facts: NodeExecutor | None = None,
    ) -> PipelineService:
        given = {Node.JUDGE: classify, Node.FIELDS: fields, Node.SIGNAL_FACTS: facts}
        return self.world.pipeline(
            {node: executor for node, executor in given.items() if executor is not None},
            keep={Node.RELATE, Node.APPLY_RULES, Node.FILE},
        )

    # --- seeding ---------------------------------------------------------------------------------

    async def contact(self, name: str) -> Contact:
        return await self.world.master_data.create_contact(Actor(self.admin.id), name)

    async def tag(self, name: str) -> Tag:
        return await self.world.master_data.create_tag(Actor(self.admin.id), name)

    async def document_type(self, name: str) -> DocumentType:
        return await self.world.master_data.create_document_type(Actor(self.admin.id), name)

    async def field(
        self, name: str, kind: FieldType = FieldType.DATE, **more: Any
    ) -> FieldDefinition:
        return await self.world.master_data.create_field(Actor(self.admin.id), name, kind, **more)

    async def personal_rule(self, owner: User, rule: RuleDefinition) -> Rule:
        """A rule of `owner`'s personal space, where their uploads land."""
        return await self.rules.create(Actor(owner.id), RuleScope.SPACE, rule)

    async def space_rule(self, author: User, space: SpaceId, rule: RuleDefinition) -> Rule:
        return await self.rules.create(Actor(author.id), RuleScope.SPACE, rule, space=space)

    async def global_rule(self, rule: RuleDefinition) -> Rule:
        return await self.rules.create(Actor(self.admin.id), RuleScope.GLOBAL, rule)

    async def arrive(
        self,
        owner: User,
        *,
        space: SpaceId | None = None,
        text: str | None = None,
        classify: NodeExecutor | None = None,
        fields: NodeExecutor | None = None,
        filename: str = "scan.pdf",
        facts: NodeExecutor | None = None,
    ) -> Document:
        """Upload a document, give it `text` as its parsed Markdown, process it; the stored
        document."""
        pipeline = self.pipeline(classify, fields, facts)
        return await self.world.arrive(
            owner, pipeline=pipeline, text=text, filename=filename, space=space
        )

    async def change(self, user: User, document: Document, **changes: Any) -> MetadataChange:
        """`user` changes `document`: the fields of `DocumentChanges`."""
        return await self.documents.change_metadata(
            Actor(user.id), document.id, DocumentChanges(**changes)
        )

    async def apply(self, user: User, rule: Rule, *documents: Document) -> None:
        """`user` applies the rule's first version to documents that are there."""
        ids = [document.id for document in documents]
        await self.applications.start(Actor(user.id), rule.id, version=1, documents=ids)
        await builders.drain(self.applications)

    async def dated(
        self,
        owner: User,
        field: FieldDefinition,
        value: object,
        *,
        space: SpaceId | None = None,
    ) -> Document:
        """A document of `owner` (in `space`, else their personal one), processed, whose
        `field` holds `value`."""
        document = await self.arrive(owner, space=space)
        return (await self.change(owner, document, fields={field.id: value})).document

    async def log(self, document: Document) -> list[NodeRun]:
        async with self.world.uow() as uow:
            return await uow.processing_log.list_for(document.id)

    async def rule_entries(self, document: Document, model_version: str) -> list[NodeRun]:
        return [
            entry
            for entry in await self.log(document)
            if entry.node is Node.APPLY_RULES and entry.result.model_version == model_version
        ]

    async def deactivate(self, user: User) -> None:
        await self.world.users.update(Actor(self.admin.id), user.id, active=False)


async def rule_world(world: World) -> RuleWorld:
    return RuleWorld(world, await world.user(role=Role.ADMIN))


def reported(change: MetadataChange) -> list[Note]:
    """The notes of the rules `change` ran."""
    assert change.rules is not None
    return [note for report in change.rules.plan.reports for note in report.notes]


def reports(output: JsonObject) -> list[JsonObject]:
    """The rule reports of a log entry's output."""
    found = output.get("rules", [])
    assert isinstance(found, list)
    return [item for item in found if isinstance(item, dict)]


def notes(output: JsonObject) -> list[tuple[str, str]]:
    """(field, kind) of every note in a log entry's output."""
    found: list[tuple[str, str]] = []
    for report in reports(output):
        items = report.get("notes", [])
        assert isinstance(items, list)
        found.extend(
            (str(item["field"]), str(item["kind"])) for item in items if isinstance(item, dict)
        )
    return found
