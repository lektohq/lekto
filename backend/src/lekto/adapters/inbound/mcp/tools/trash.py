"""The tools of the trash: lay a document there, see what lies there, take one out
(`.knowledge/decisions/2026-11-01-mcp.md`, decision 3). Deleting for good and the documents held
because their file lies in the trash stay in the web UI."""

from datetime import datetime, timedelta
from typing import Annotated

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.mcp.names import NamedDocument, Names
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.adapters.inbound.mcp.tools.listing import LIST_MAX, LIST_SIZE
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.ids import short_id
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.trash import TrashReason
from lekto.core.services.documents import DocumentView


class IntoOut(BaseModel):
    """A document a document in the trash went into."""

    id: str
    title: str


class TrashItem(NamedDocument):
    reason: TrashReason
    into: list[IntoOut] = Field(
        default_factory=list
    )  # merged or split: the documents it went into the caller reads
    trashed_at: datetime
    purge_at: datetime  # when Lekto deletes it for good


class TrashOut(BaseModel):
    items: list[TrashItem]
    next_offset: int | None


class DeletedOut(BaseModel):
    id: str
    trashed_at: datetime
    purge_at: datetime


class RestoredOut(BaseModel):
    id: str
    title: str
    lane: Lane | None  # none while processing that ran when it went to the trash runs again


def span(kept: timedelta) -> str:
    """How long the trash keeps a document, in words: days, or hours below a day."""
    if kept >= timedelta(days=1):
        days = kept // timedelta(days=1)
        return f"{days} day{'s' * (days != 1)}"
    hours = max(1, kept // timedelta(hours=1))
    return f"{hours} hour{'s' * (hours != 1)}"


def add_trash_tools(tools: Tools, context: ApiContext) -> None:
    kept = context.services.trash.kept

    @tools.delete(
        "documents_delete",
        "Delete a document (edit access): it goes to the trash, where it can be restored for "
        f"{span(kept)} (documents_restore); then Lekto deletes it for good.",
        needs=TokenRight.DOCUMENTS_WRITE,
    )
    async def documents_delete(ctx: Context, id: str) -> str:
        user = principal_of(ctx).actor
        document = await context.services.documents.resolve(user, id)
        await context.services.documents.delete(user, document)
        trash = (await context.services.documents.view(user, document)).document.trash
        assert trash is not None  # just laid there
        return compact(
            DeletedOut(id=short_id(document), trashed_at=trash.at, purge_at=trash.purged_at(kept))
        )

    @tools.read(
        "trash_list",
        "The documents in the trash, the latest put there first: why "
        f"({listed(TrashReason)}; for a merge or a split also the documents it went into), when, "
        "and when Lekto deletes them for good. They read as others do; to change one, restore "
        "it first.",
        needs=TokenRight.DOCUMENTS_READ,
    )
    async def trash_list(
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=LIST_MAX)] = LIST_SIZE,
        offset: Annotated[int, Field(ge=0, le=MAX_POSITION)] = 0,
    ) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        page = await context.services.trash.query(user, offset=offset, limit=limit)
        items = [_item(view, kept, names) for view in page.items]
        following = offset + limit if page.next is not None else None
        return compact(TrashOut(items=items, next_offset=following))

    @tools.write(
        "documents_restore",
        "Take a document out of the trash (edit access), as it was when it went there; "
        "processing that ran then starts again. One merged into another takes its versions "
        "back, which takes edit access to the document that holds them too.",
        idempotent=True,
        needs=TokenRight.DOCUMENTS_WRITE,
    )
    async def documents_restore(ctx: Context, id: str) -> str:
        user = principal_of(ctx).actor
        view = await context.services.trash.restore(
            user, await context.services.documents.resolve(user, id)
        )
        document = view.document
        return compact(
            RestoredOut(
                id=short_id(document.id),
                title=document.title,
                lane=document.lane,
            )
        )


def _item(view: DocumentView, kept: timedelta, names: Names) -> TrashItem:
    document, trash = view.document, view.document.trash
    assert trash is not None  # it lies in the trash
    return TrashItem.of(
        document,
        names,
        reason=trash.reason,
        into=[IntoOut(id=short_id(id), title=title) for id, title in view.into.items()],
        trashed_at=trash.at,
        purge_at=trash.purged_at(kept),
    )
