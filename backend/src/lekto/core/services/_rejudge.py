"""Judging again what waits for a person once a name it proposed is known
(`.knowledge/decisions/2026-12-02-rejudge-proposed-names.md`).

A check of the contact or the document type can propose a name Lekto does not know yet
(`FieldCheck.new_name`). It is not judged again on its own when someone makes that contact or
type. So a contact made, renamed or given an alias (by hand or learned on a confirmation), and a
type made or renamed, queue a job (`queue_rejudge`) that the pipeline runs
(`PipelineService`): every document waiting for a person whose open check proposed a name the
contact or type carries now is processed again from the judge. The signals that ask no language
model run again, the model's answer stays, and what is green then is applied (a document all
green is filed). Left alone: a document whose metadata a person set or confirmed
(`Document.confirmed_at`), one being processed, and the one the contact or type was made from
(`spared`: the person reviewing it decides it)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Self
from uuid import UUID

from lekto.core.domain.classification import CONTACT, DOCUMENT_TYPE, CheckField, FieldCheck
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.names import best_match
from lekto.core.domain.validation import name_key
from lekto.core.ports.unit_of_work import UnitOfWork

REJUDGE_JOB = "pipeline.rejudge"
"""Job kind of judging again the documents that proposed a name of a contact or type; payload:
`RejudgeJob`."""

JUDGED_AGAIN = frozenset({CONTACT, DOCUMENT_TYPE})
"""The fields whose check proposes names Lekto may come to know (`FieldCheck.new_name`)."""


@dataclass(frozen=True)
class RejudgeJob:
    """The payload of a `REJUDGE_JOB`: the contact or type (`field`, `id`), the names of it
    that became known (only those: a document that proposed an older one was judged again
    then, or spared), and the document it was made from, if any."""

    field: CheckField
    id: UUID
    names: tuple[str, ...]
    spared: DocumentId | None = None

    def __post_init__(self) -> None:
        if self.field not in JUDGED_AGAIN:
            raise ValueError(f"no names are proposed for {self.field}")

    def to_json(self) -> JsonObject:
        return {
            "field": self.field.value,
            "id": str(self.id),
            "names": list(self.names),
            "spared": None if self.spared is None else str(self.spared),
        }

    @classmethod
    def from_json(cls, payload: JsonObject) -> Self:
        """KeyError, TypeError or ValueError for a payload that is none."""
        names = payload["names"]
        if not isinstance(names, list):
            raise TypeError(f"names {names!r}")
        spared = payload.get("spared")
        return cls(
            field=CheckField(str(payload["field"])),
            id=UUID(str(payload["id"])),
            names=tuple(str(name) for name in names),
            spared=None if spared is None else DocumentId(UUID(str(spared))),
        )

    def still(self, carried: Sequence[str]) -> list[str]:
        """Its names that the contact or type still carries (`carried`, its names now)."""
        keys = {name_key(name) for name in carried}
        return [name for name in self.names if name_key(name) in keys]


async def queue_rejudge(
    uow: UnitOfWork,
    field: CheckField,
    id: UUID,
    names: Sequence[str],
    now: datetime,
    *,
    spared: DocumentId | None = None,
) -> None:
    """Queue judging again the documents whose check of `field` proposed one of `names`, which
    the contact or type `id` has carried since the transaction `uow` (the one that made them
    known); nothing without names."""
    if names:
        job = RejudgeJob(field, id, tuple(names), spared)
        await uow.jobs.enqueue(REJUDGE_JOB, job.to_json(), run_at=now)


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
