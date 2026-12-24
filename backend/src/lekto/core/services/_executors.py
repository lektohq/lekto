"""What the pipeline runs for its nodes, and what they give it back."""

from datetime import datetime
from typing import Protocol, runtime_checkable

from lekto.core.domain.documents import Document
from lekto.core.domain.pipeline import NodeResult, Outcome
from lekto.core.domain.reasons import Reason
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.tasks.settling import Delegation


class DeferredResult(Protocol):
    """A node result that is completed in the transaction that stores it, on the state that is
    stored (applying metadata, running rules). A `Delegation` instead of a result: the node
    handed work to tasks and waits for their answers ("running externally"); it runs anew
    when one of them ends (`services.tasks`)."""

    async def apply(
        self, uow: UnitOfWork, document: Document, now: datetime
    ) -> NodeResult | Delegation: ...


@runtime_checkable
class Discardable(Protocol):
    """A deferred result that stored files before it is stored itself (the parts of a stack,
    `services.separating`): if it is never stored (the document was deleted, its run is over,
    or storing failed), they go, unless a document names them after all (`remove_unnamed`: a
    commit cancelled while the database answered it; `PipelineService._record`)."""

    async def discard(self) -> None: ...


class NodeExecutor(Protocol):
    """Does the work of one pipeline node (OCR, parsing, classification, ...).

    Runs outside any transaction and may take long. Returns what the node decided, or a result
    to complete when it is stored; raising an exception counts as a failed attempt and is
    retried, except UnprocessableDocumentError, which fails the node at once, and
    NodeUnavailableError, whose fallback ends the node after the last attempt.
    """

    async def run(self, document: Document) -> NodeResult | DeferredResult: ...


def failed(reason: Reason) -> NodeResult:
    return NodeResult(outcome=Outcome.FAILED, reasons=(reason,))
