"""Who asks for a list of documents, and by what filter: the same for the list, its counts and
sums, the search and the stream."""

from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from lekto.core.domain.documents import Document
from lekto.core.domain.ids import UserId
from lekto.core.domain.inbox import InboxWanted
from lekto.core.domain.reasons import Action
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import User
from lekto.core.ports.repository import (
    NEWEST_FIRST,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
)
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import load_lister
from lekto.core.services._filters import check_filter
from lekto.core.services._tags import expanded
from lekto.core.services.inbox import inbox_filter


@dataclass(frozen=True)
class Listing:
    """`user`: who asks. `named`: the filter checked and prepared, with the inbox, its tags as they
    were named; `filter`: the same with each widened by its descendants (`_tags.expand`), as the
    repository takes it. `reach`: whose documents it finds, None for every user's."""

    user: User
    named: DocumentFilter
    filter: DocumentFilter
    reach: UserId | None

    async def documents(
        self,
        uow: UnitOfWork,
        *,
        limit: int,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        offset: int = 0,
    ) -> list[Document]:
        """A page of what it finds. The caller checks each document once more
        (`_access.listed_access`)."""
        if self.reach is None:
            return await uow.documents.query(
                self.filter, order=order, after=after, limit=limit, offset=offset
            )
        return await uow.documents.query_visible(
            self.reach, self.filter, order=order, after=after, limit=limit, offset=offset
        )


async def listing(
    uow: UnitOfWork,
    actor: Actor,
    filter: DocumentFilter,
    today: date,
    *,
    zone: ZoneInfo,
    action: Action,
    right: TokenRight = TokenRight.ADMIN_DOCUMENTS_ALL,
    all_users: bool = False,
    in_inbox: InboxWanted = None,
) -> Listing:
    """The caller of a list by `filter`, who may ask for it (`load_lister`, `check_filter`, with
    their errors); `in_inbox` keeps what stands open in their inbox or does not (`inbox_filter`)."""
    user = await load_lister(uow, actor, all_users, action, right)
    checked = await check_filter(uow, user, filter, today, zone=zone)
    named = inbox_filter(checked, user.id, in_inbox, all_users=all_users)
    return Listing(user, named, await expanded(uow, named), None if all_users else user.id)
