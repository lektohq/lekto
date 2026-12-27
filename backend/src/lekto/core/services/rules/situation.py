"""What a run of rules is told (`RunInput`), what it reads of the document besides (`Evidence`), and
the situation the planner decides in (`situation`)."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import DocumentTypeId, FieldId, RuleId, SpaceId, UserId
from lekto.core.domain.links import Links
from lekto.core.domain.periods import local_day
from lekto.core.domain.rule_conditions import FolderOf, MailOf
from lekto.core.domain.rule_planner import Mode, Situation, SpaceTarget
from lekto.core.domain.rules import Rule, SetSpace
from lekto.core.domain.spaces import space_label
from lekto.core.domain.tasks import Task, TaskStatus
from lekto.core.domain.templates import TemplateValue
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.rules.running import Loaded, PatternKey, Prepared, Provenance


@dataclass(frozen=True)
class TaskBook:
    """What the tasks of a node's run brought, by what they ask for (`Task.key`): `current`
    those of the run, `earlier` those of the runs before that a confirmation or judging again
    carries on (answered or ended without an answer)."""

    current: Mapping[str, Task] = field(default_factory=dict)
    earlier: Mapping[str, Task] = field(default_factory=dict)

    def find(self, key: str) -> Task | None:
        return self.current.get(key) or self.earlier.get(key)

    def open_deadline(self) -> datetime | None:
        """When the last open task of the run ends at the latest."""
        deadlines = [
            task.deadline
            for task in self.current.values()
            if task.status is TaskStatus.OPEN and task.deadline is not None
        ]
        return max(deadlines, default=None)


@dataclass(frozen=True, kw_only=True)
class RunInput:
    """What a run of rules is told by whoever starts it (`steps.run_rules`).

    - `origin`: where the document's values came from; `locked`: the fields the rules leave alone.
    - `before`: for a change, the state before it and its field pattern results (`kept_before`:
      the facts before it, where a person decided one; else the facts are as now); only rules
      that become true with the change act, and those of `anew`, which held before.
    - `accept_conflicts`, `applier`: for rules applied to existing documents, whether they
      replace what stands there, and who applies them.
    - `book`: what the tasks of the node's run brought, on arrival; without it, no step asks
      (`links`: where consumers answer).
    - `triggers`: what the templates of each rule with the trigger `date` see as `trigger`
      (`Situation.triggers`).
    - `zone` (`TZ`): in which today, the day of `now`, is counted for the resubmission the rules
      set (`Situation.today`), and the day a document without a date came in for the relations."""

    mode: Mode
    document: Document
    rules: Sequence[Rule]
    prepared: Prepared
    origin: Provenance
    definitions: Mapping[FieldId, FieldDefinition]
    before: tuple[Document, Mapping[PatternKey, bool]] | None = None
    kept_before: Sequence[DocumentFact] | None = None
    anew: Collection[RuleId] = ()
    locked: Collection[str] = ()
    accept_conflicts: bool = False
    applier: UserId | None = None
    book: TaskBook | None = None
    links: Links | None = None
    triggers: Mapping[RuleId, Mapping[str, TemplateValue]] = field(default_factory=dict)
    now: datetime
    zone: ZoneInfo


@dataclass(frozen=True, kw_only=True)
class Evidence:
    """What a run reads of the document besides the document itself: its facts, the types of the
    documents it refers to, by who saved a rule, and the mail or the folder it came in by."""

    kept_facts: tuple[DocumentFact, ...]
    referred_types: Mapping[UserId | None, tuple[DocumentTypeId | None, ...]]
    mail: MailOf | None
    folder: FolderOf | None


async def situation(
    uow: UnitOfWork,
    templates: TemplateRenderer,
    run: RunInput,
    rules: Sequence[Rule],
    evidence: Evidence,
    loaded: Loaded,
) -> Situation:
    """Everything `plan` needs to know besides the matching rules (`rules`). `loaded`: the master
    data of the run (`taxonomy`, for the document and at least `rules`); beyond it, only the
    spaces and the users are read."""
    document, origin = run.document, run.origin
    references = [rule.definition.references() for rule in rules]
    existing: set[object] = set(run.definitions)
    names: dict[object, str] = {}
    contacts = {id for refs in references for id in refs.contacts}
    types = {id for refs in references for id in refs.document_types}
    if document.contact_id is not None:
        contacts.add(document.contact_id)
    if document.document_type_id is not None:
        types.add(document.document_type_id)
    for contact_id in contacts:
        if (name := loaded.contacts.get(contact_id)) is not None:
            existing.add(contact_id)
            names[contact_id] = name
    for type_id in types:
        if (name := loaded.types.get(type_id)) is not None:
            existing.add(type_id)
            names[type_id] = name
    tree = loaded.taxonomy.tree
    shown = {*document.tag_ids, *([] if document.topic_id is None else [document.topic_id])}
    for tag_id in {id for refs in references for id in refs.tags} | shown:
        if tag_id in tree:
            existing.add(tag_id)
            names[tag_id] = tree.tags[tag_id].name
    users = {user.id: user for user in await uow.users.list_all()}
    people = {id: user.label for id, user in users.items()}
    admins = frozenset(id for id, user in users.items() if user.is_active_admin)
    current = await uow.spaces.get(document.space_id)
    names[current.id] = space_label(current, people)
    spaces: dict[SpaceId, SpaceTarget] = {}
    for rule in rules:
        for action in rule.definition.actions:
            if isinstance(action, SetSpace) and action.space_id not in spaces:
                space = await uow.spaces.find(action.space_id)
                if space is not None:
                    editors = {id for id in space.editors if id in users and users[id].active}
                    receiver = None if space.personal_of is None else users.get(space.personal_of)
                    spaces[space.id] = SpaceTarget(
                        name=space_label(space, people),
                        filers=admins | editors,
                        personal=receiver is not None and receiver.active,
                        widens=current.widens(space),
                    )
                    names[space.id] = spaces[space.id].name
    uploader = None if document.uploaded_by is None else users.get(document.uploaded_by)
    return Situation(
        mode=run.mode,
        document=document,
        definitions=run.definitions,
        render=templates.render,
        writing=templates.writing,
        in_personal_space=current.is_personal,
        uploader_name=None if uploader is None else uploader.label,
        spaces=spaces,
        existing=frozenset(existing),
        names=names,
        model_values=origin.model_values,
        chained=origin.chained,
        machine_title=origin.machine_title,
        locked=frozenset(run.locked),
        person_added_tags=origin.tags_added,
        person_removed_tags=origin.tags_removed,
        reviewed=origin.reviewed,
        accept_conflicts=run.accept_conflicts,
        taxonomy=loaded.taxonomy,
        applier=run.applier,
        kept_facts=evidence.kept_facts,
        codes=run.prepared.codes,
        referred_types=dict(evidence.referred_types),
        mail=evidence.mail,
        folder=evidence.folder,
        zone=run.zone,
        triggers=dict(run.triggers),
        today=local_day(run.now, run.zone),
    )
