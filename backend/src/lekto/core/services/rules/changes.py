"""Rules with trigger `change`: when a person changes a document's metadata.

- Only on documents whose processing is complete.
- Edge, not state: a rule acts only if it holds after the change and did not hold before.
- The person wins: fields they set in this change, or decided before in this processing run,
  are not changed by a rule (the rule is logged as overruled).
- Nothing turns yellow: conflicts, refused actions and forced reviews change nothing and are
  only reported.
- The change, the rules' change, the events and the log entry are stored together. The log
  entry also records what the person changed; later rule runs read it.
- Fields Lekto read after such a change, for the document's new type, set off the rules the
  same way (`after_filling`); no person decided them.

A completed document that enters a space outside processing (a person moves or hands it over,
change rules or a rule applied to existing documents file it) runs that space's own rules with
trigger `ingest` the same way (`after_arrival`): as on arrival, but nothing turns yellow. Each
space at most once in the chain; a person's move fixes the space (the rules leave it). Values
rules set on unconfirmed values stay unconfirmed along the chain (`running.Chain`). It returns
the steps (`ArrivalStep`), which the preview of applying a rule shows.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import SPACE, TAGS, TITLE
from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import FieldId, RuleId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.pipeline import (
    ACTOR,
    RULES_CHANGE,
    TRIGGER,
    TRIGGER_MOVE,
    TRIGGER_TYPE,
    Node,
    NodeRun,
    ProcessingStatus,
    via_entry,
)
from lekto.core.domain.rule_planner import Mode, given_fields, title_giver
from lekto.core.domain.rules import Rule, Trigger
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.rules.running import (
    CHECKED,
    RUN_SPACE,
    ArrivalStep,
    Chain,
    Prepared,
    RuleRun,
    active_rules,
    checked_rules,
    corrected_fields,
    field_patterns,
    following_rules,
    looped,
    person_record,
    prepare,
    provenance,
    reachable_rules,
    settle,
    space_choice,
    space_rules,
)
from lekto.core.services.rules.situation import RunInput
from lekto.core.services.rules.steps import run_rules


class ChangeRules:
    """Runs the change rules for `DocumentService`."""

    def __init__(
        self,
        store: ObjectStore,
        matcher: PatternMatcher,
        templates: TemplateRenderer,
        *,
        max_text: int,
        pipeline_version: str,
        zone: ZoneInfo,
    ) -> None:
        """`zone` (`TZ`): in which today is counted (`run_rules`)."""
        self._store = store
        self._matcher = matcher
        self._templates = templates
        self._max_text = max_text
        self._version = pipeline_version
        self._zone = zone

    async def rules(self, uow: UnitOfWork, document: Document) -> list[Rule]:
        """The rules a change of `document` may set off."""
        if document.processing.status is not ProcessingStatus.COMPLETED:
            return []
        return await active_rules(uow, document.space_id, Trigger.CHANGE)

    async def candidates(self, uow: UnitOfWork, document: Document) -> list[Rule]:
        """`rules`, and those of the spaces they may file `document` into, and of the spaces those
        file it into (trigger `ingest`, `after_arrival`): what is prepared for a change."""
        rules = await self.rules(uow, document)
        return [*rules, *await following_rules(uow, rules)]

    async def prepare(self, rules: Sequence[Rule], document: Document) -> Prepared:
        """Outside a transaction: the text and its patterns, if a rule needs them."""
        return await prepare(self._store, self._matcher, rules, document, max_text=self._max_text)

    async def after_filling(
        self,
        uow: UnitOfWork,
        *,
        before: Document,
        document: Document,
        prepared: Prepared,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
    ) -> None:
        """After Lekto read the fields that came with another type of `document` (it was
        `before`; `services.filling`): run the rules as after a person's change, but as nobody's
        decision. The type's title pattern acts again, as the title could not name those fields
        before, unless a person or a rule of its own gave the title."""
        rules = await self.rules(uow, document)
        if not rules:
            return
        log = await uow.processing_log.list_for(document.id)
        origin = provenance(log, document)
        kept = await uow.document_facts.of_document(document.id)
        before_patterns, _ = await field_patterns(self._matcher, rules, before, kept)
        run = await run_rules(
            uow,
            self._matcher,
            self._templates,
            RunInput(
                mode=Mode.CHANGE,
                document=document,
                rules=rules,
                prepared=prepared,
                origin=origin,
                definitions=definitions,
                before=(before, before_patterns),
                anew=await _title_patterns(uow, rules, log, document),
                locked=origin.person,
                now=now,
                zone=self._zone,
            ),
        )
        if not run.plan.reports:
            return
        await settle(
            uow,
            document,
            run,
            definitions=definitions,
            now=now,
            version=self._version,
            input={TRIGGER: TRIGGER_TYPE, CHECKED: checked_rules(rules)},
            arrival=self,
            prepared=prepared,
        )

    async def arrival_rules(
        self, uow: UnitOfWork, document: Document, space: Space | None
    ) -> list[Rule]:
        """The rules `document` may meet when it enters `space` (see `after_arrival`): none
        while its processing is not complete, and none of a space that is gone."""
        if space is None or document.processing.status is not ProcessingStatus.COMPLETED:
            return []
        return await reachable_rules(uow, space.id, Trigger.INGEST, include_global=False)

    async def after_arrival(
        self,
        uow: UnitOfWork,
        *,
        document: Document,
        source: Space,
        prepared: Prepared,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
        by_person: bool,
        applier: User | None = None,
        via: ViaToken | None = None,
        chain: Chain | None = None,
    ) -> list[ArrivalStep]:
        """After `document` was moved out of `source` into the space it lies in now: run the
        rules of that space (its own, trigger `ingest`) in the manner of change rules, and of
        every space they file it into, each at most once; one log entry per space. `by_person`:
        a person chose the space, the rules leave it. `applier`: the person who set it off
        (through the API token `via`), named in the log entries; the rules run with the rights of
        whoever saved them. `chain`: what the rules that moved it carry on (`running.Chain`).
        Returns what the rules of each space did, in order (spaces where no rule holds are left
        out). None run on a document in the trash."""
        steps: list[ArrivalStep] = []
        if document.processing.status is not ProcessingStatus.COMPLETED:
            return steps
        if document.trash is not None:  # a rule laid it in the trash on its way: no rule follows
            return steps
        visited = [source.id]
        chain = Chain() if chain is None else chain
        while True:
            here = document.space_id
            visited.append(here)
            rules = await space_rules(uow, here, Trigger.INGEST)
            if not rules:
                return steps
            origin = chain.origin(
                provenance(await uow.processing_log.list_for(document.id), document)
            )
            locked = origin.person | ({SPACE} if by_person else set())
            run = await run_rules(
                uow,
                self._matcher,
                self._templates,
                RunInput(
                    mode=Mode.CHANGE,
                    document=document,
                    rules=rules,
                    prepared=prepared,
                    origin=origin,
                    definitions=definitions,
                    locked=locked,
                    now=now,
                    zone=self._zone,
                ),
            )
            target = run.plan.space
            looping = target is not None and target != here and target in visited
            settled = await settle(
                uow,
                document,
                run,
                definitions=definitions,
                now=now,
                version=self._version,
                input={
                    TRIGGER: Trigger.INGEST.value,
                    RUN_SPACE: str(here),
                    CHECKED: checked_rules(rules),
                    **({} if applier is None else {ACTOR: str(applier.id), **via_entry(via)}),
                },
                loop=await looped(uow, visited, target) if looping and target else None,
                chain=chain,
            )
            problem = settled.problem
            moved_to = None if document.space_id == here else document.space_id
            if run.plan.reports or problem is not None or moved_to is not None:
                steps.append(
                    ArrivalStep(
                        space_id=here,
                        reports=tuple(run.plan.reports),
                        moved_to=moved_to,
                        looped_to=target if looping else None,
                        problem=problem,
                    )
                )
            if looping or moved_to is None or document.trash is not None:
                return steps

    def space_chosen(
        self, document: Document, *, actor: User, now: datetime, via: ViaToken | None = None
    ) -> NodeRun:
        """The log entry of a person moving the document (through the API token `via`): rules
        leave the space then."""
        return space_choice(
            document,
            node=Node.APPLY_RULES,
            actor=actor.id,
            via=via,
            trigger=TRIGGER_MOVE,
            version=self._version,
            now=now,
        )

    async def after_change(
        self,
        uow: UnitOfWork,
        *,
        actor: User,
        before: Document,
        document: Document,
        changes: DocumentChanges,
        prepared: Prepared,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
        log: bool = True,
        kept_before: Sequence[DocumentFact] | None = None,
        via: ViaToken | None = None,
    ) -> RuleRun | None:
        """After the person's change (through the API token `via`) is applied to `document`:
        run the rules, apply their change and (with `log`) write the log entry. Returns the
        run, if rules were evaluated. `changes`: the person's change as given, before
        `checked_changes` (a topic it clears because the new contact does not enable it is no
        decision of theirs).
        `kept_before`: the facts before a person's decision about one (`fact_decisions`); the
        change is then to the facts, the document's values stay."""
        changed = given_fields(changes)
        record = person_record(
            changed=changed,
            tags_before=before.tag_ids,
            tags_after=document.tag_ids,
            corrected=corrected_fields(before, document, decided=changed),
        )
        input: dict[str, JsonValue] = {
            TRIGGER: Trigger.CHANGE.value,
            ACTOR: str(actor.id),
            **via_entry(via),
            **record,
        }
        rules = await self.rules(uow, document)
        if not rules:
            if log:
                await uow.processing_log.append(
                    NodeRun.beside(
                        document.id,
                        document.processing.run,
                        node=Node.APPLY_RULES,
                        model_version=RULES_CHANGE,
                        input=input,
                        output={},
                        version=self._version,
                        now=now,
                    )
                )
            return None
        origin = provenance(await uow.processing_log.list_for(document.id), document)
        origin = replace(
            origin,
            person=origin.person | changed,
            model_values={
                name: value for name, value in origin.model_values.items() if name not in changed
            },
            model_tags=frozenset() if TAGS in changed else origin.model_tags,
            machine_title=None if TITLE in changed else origin.machine_title,
            tags_added=(origin.tags_added & document.tag_ids) | (document.tag_ids - before.tag_ids),
            tags_removed=(origin.tags_removed - document.tag_ids)
            | (before.tag_ids - document.tag_ids),
        )
        # The facts stay as they are, unless the person decided one.
        kept = await uow.document_facts.of_document(document.id)
        earlier = kept if kept_before is None else kept_before
        before_patterns, _ = await field_patterns(self._matcher, rules, before, earlier)
        run = await run_rules(
            uow,
            self._matcher,
            self._templates,
            RunInput(
                mode=Mode.CHANGE,
                document=document,
                rules=rules,
                prepared=prepared,
                origin=origin,
                definitions=definitions,
                before=(before, before_patterns),
                kept_before=kept_before,
                locked=origin.person,
                now=now,
                zone=self._zone,
            ),
        )
        await settle(
            uow,
            document,
            run,
            definitions=definitions,
            now=now,
            version=self._version,
            input=input | {CHECKED: checked_rules(rules)} if log else None,
            arrival=self,
            prepared=prepared,
            applier=actor,
            via=via,
        )
        return run


async def _title_patterns(
    uow: UnitOfWork, rules: Sequence[Rule], log: Sequence[NodeRun], document: Document
) -> frozenset[RuleId]:
    """The title pattern among `rules` that belongs to the document's type (`Rule.managed_by`);
    none where a rule of its own, no title pattern, gave the title the document has."""
    for entry in reversed(log):
        giver = title_giver(entry.result.output, document.title)
        if giver is not None:
            rule = await uow.rules.find(giver)
            if rule is None or rule.managed_by is None:
                return frozenset()
            break
    return frozenset(
        rule.id
        for rule in rules
        if rule.managed_by is not None and rule.managed_by == document.document_type_id
    )
