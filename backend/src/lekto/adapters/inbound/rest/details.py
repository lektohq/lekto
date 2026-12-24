"""Documents as the API shows them (`DocumentDetails`), with what only a service knows of them:
which of the rules that asked for their reviews count from the resubmission
(`by_resubmission`). A route that answers details builds them here, so none leaves it out."""

from collections.abc import Callable, Collection, Iterable
from typing import Protocol

from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.schemas.documents import DocumentDetails
from lekto.core.domain.documents import Document
from lekto.core.domain.ids import RuleId
from lekto.core.services.documents import DocumentView


class Shown(Protocol):
    """What a service answers about a document: a view, an item of a list, a change."""

    @property
    def document(self) -> Document: ...


async def each_detailed[S: Shown, T](
    context: Context, items: Iterable[S], make: Callable[[S, Collection[RuleId]], T]
) -> list[T]:
    """What `make` builds of each of `items`, given the rules that count from the resubmission;
    read once for all."""
    found = list(items)
    rules = await context.services.documents.rules_by_resubmission(item.document for item in found)
    return [make(item, rules) for item in found]


async def detailed[S: Shown, T](
    context: Context, item: S, make: Callable[[S, Collection[RuleId]], T]
) -> T:
    """What `make` builds of the one item (`each_detailed`)."""
    (built,) = await each_detailed(context, [item], make)
    return built


async def details(context: Context, view: DocumentView) -> DocumentDetails:
    return await detailed(
        context,
        view,
        lambda view, rules: DocumentDetails.of(view.document, view.access, by_resubmission=rules),
    )
