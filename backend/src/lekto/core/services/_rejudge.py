"""Judging again what waits for a person once a name it proposed, or an identifier it shows,
is known (`.knowledge/decisions/2026-12-02-rejudge-proposed-names.md`,
`.knowledge/decisions/2026-12-02-rejudge-identifiers.md`).

A check of the contact or the document type can propose a name Lekto does not know yet
(`FieldCheck.new_name`); a document can show a number or domain no contact has yet. Neither is
judged again on its own when someone makes that contact or type, or gives a contact that
identifier. So a contact made, renamed or given an alias (by hand or learned on a confirmation),
a type made or renamed, and a contact given an identifier that counts (entered by hand, also from
a document's facts or as a user's number in their profile, or learned by training) queue a job
(`queue_rejudge`) that the pipeline runs (`PipelineService`): every document waiting for a
person whose open check proposed a name the contact or type carries now, or whose open check of
the contact stands beside a fact the contact's new identifier is (`identifiers.matches`), is
processed again from the judge. The
signals that ask no language model run again, the model's answer stays (the fields node takes
the fields over from it and asks for none it lacks), and what is green then is applied (a
document all green is filed). The run begins with a `judge` entry
(`pipeline.REJUDGE`, `rejudged`) and carries on the run before it as a confirmation does: the
steps of the rules keep the answers their tasks brought, so whoever operates a webhook answers
each question once (provisional, 03.12.2026, as `.knowledge/closed/rule-asks-twice.md`). Left
alone: a document whose metadata a person set or confirmed (`Document.confirmed_at`), one being
processed, and the one the contact or type was made from, or the identifier given from
(`spared`: the person reviewing it decides it)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Self
from uuid import UUID

from lekto.core.domain.classification import CONTACT, DOCUMENT_TYPE, CheckField, FieldCheck
from lekto.core.domain.document_facts import DocumentFact, FactState
from lekto.core.domain.identifiers import Identifier, IdentifierKind, Key, matches
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.names import best_match
from lekto.core.domain.pipeline import REJUDGE, NodeResult, NodeRun, Outcome
from lekto.core.domain.validation import name_key
from lekto.core.ports.unit_of_work import UnitOfWork

REJUDGE_JOB = "pipeline.rejudge"
"""Job kind of judging again the documents that proposed a name of a contact or type, or show an
identifier of a contact; payload: `RejudgeJob`."""

JUDGED_AGAIN = frozenset({CONTACT, DOCUMENT_TYPE})
"""The fields whose check proposes names Lekto may come to know (`FieldCheck.new_name`)."""


@dataclass(frozen=True)
class RejudgeJob:
    """The payload of a `REJUDGE_JOB`: the contact or type (`field`, `id`), the names of it
    and the identifiers of a contact (kind and normalised value) that became known (only those:
    a document that proposed an older name, or shows an older identifier, was judged again then,
    or spared), and the document it was made from, or the identifier given from, if any."""

    field: CheckField
    id: UUID
    names: tuple[str, ...]
    spared: DocumentId | None = None
    identifiers: tuple[Key, ...] = ()

    def __post_init__(self) -> None:
        if self.field not in JUDGED_AGAIN:
            raise ValueError(f"no names are proposed for {self.field}")
        if self.identifiers and self.field != CONTACT:
            raise ValueError(f"no identifiers belong to {self.field}")

    def to_json(self) -> JsonObject:
        return {
            "field": self.field.value,
            "id": str(self.id),
            "names": list(self.names),
            "identifiers": [[kind.value, value] for kind, value in self.identifiers],
            "spared": None if self.spared is None else str(self.spared),
        }

    @classmethod
    def from_json(cls, payload: JsonObject) -> Self:
        """KeyError, TypeError or ValueError for a payload that is none (one without
        identifiers has none: it was queued before them)."""
        names = payload["names"]
        if not isinstance(names, list):
            raise TypeError(f"names {names!r}")
        identifiers = payload.get("identifiers", [])
        if not isinstance(identifiers, list):
            raise TypeError(f"identifiers {identifiers!r}")
        keys: list[Key] = []
        for item in identifiers:
            if not isinstance(item, list) or len(item) != 2:
                raise TypeError(f"identifier {item!r}")
            keys.append((IdentifierKind(str(item[0])), str(item[1])))
        spared = payload.get("spared")
        return cls(
            field=CheckField(str(payload["field"])),
            id=UUID(str(payload["id"])),
            names=tuple(str(name) for name in names),
            spared=None if spared is None else DocumentId(UUID(str(spared))),
            identifiers=tuple(keys),
        )

    def still(self, carried: Sequence[str]) -> list[str]:
        """Its names that the contact or type still carries (`carried`, its names now)."""
        keys = {name_key(name) for name in carried}
        return [name for name in self.names if name_key(name) in keys]

    def held(self, carried: Iterable[Identifier]) -> list[Identifier]:
        """Its identifiers that the contact still has and that count (`carried`, its
        identifiers now): one rejected or moved to another contact meanwhile is no evidence
        for it."""
        keys = set(self.identifiers)
        return [item for item in carried if item.counts and item.key in keys]


async def queue_rejudge(
    uow: UnitOfWork,
    field: CheckField,
    id: UUID,
    names: Sequence[str],
    now: datetime,
    *,
    identifiers: Sequence[Key] = (),
    spared: DocumentId | None = None,
) -> None:
    """Queue judging again the documents whose check of `field` proposed one of `names`, or
    whose open check of the contact stands beside a fact one of `identifiers` is, which the
    contact or type `id` has carried since the transaction `uow` (the one that made them known);
    nothing without either."""
    if names or identifiers:
        job = RejudgeJob(field, id, tuple(names), spared, tuple(identifiers))
        await uow.jobs.enqueue(REJUDGE_JOB, job.to_json(), run_at=now)


def rejudge_entry(target: RejudgeJob) -> NodeResult:
    """The result of the `judge` entry a run of judging again begins with (`pipeline.REJUDGE`):
    the contact or type that became known, in its input."""
    return NodeResult(
        outcome=Outcome.OK,
        model_version=REJUDGE,
        input={"field": target.field.value, "id": str(target.id)},
    )


def rejudged(log: Iterable[NodeRun], run: int) -> bool:
    """Whether `run` began with judging again (its `rejudge_entry`)."""
    return any(entry.run == run and entry.result.model_version == REJUDGE for entry in log)


def new_identifiers(before: Iterable[Identifier], after: Iterable[Identifier]) -> list[Key]:
    """The identifiers that count in `after` (a contact's now) and did not in `before`: entered
    or learned, or moved here from another contact; one learned and now entered by hand counted
    already."""
    counted = {item.key for item in before if item.counts}
    return [item.key for item in after if item.counts and item.key not in counted]


def names_it(check: FieldCheck, names: Sequence[str], *, suggest_contact: float) -> bool:
    """Whether the name `check` proposed as new is one of `names` now, as the judge compares
    them: a contact's names and aliases from `suggest_contact` similarity on (legal form and
    punctuation aside, `names.best_match`), a type's name regardless of case and surrounding
    spaces."""
    proposed = check.new_name
    if not proposed:
        return False
    if check.field == CONTACT:
        match = best_match(proposed, [(None, name) for name in names])
        return match.score >= suggest_contact
    key = name_key(proposed)
    return any(name_key(name) == key for name in names)


def shows(facts: Iterable[DocumentFact], identifiers: Sequence[Identifier]) -> bool:
    """Whether a document's `facts` hold one of `identifiers` as the judge finds it
    (`identifiers.matches`: a domain also stands for its subdomains, a customer number for the
    contract number of its value); a fact a person rejected is none."""
    return any(
        fact.state is not FactState.REJECTED and matches(identifier, (fact.kind, fact.value))
        for fact in facts
        for identifier in identifiers
    )
