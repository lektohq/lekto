"""The tools of the domain `inbox`: what waits for the caller, confirming it, marking it seen
(`.knowledge/decisions/2026-11-01-mcp.md`). The tools do not move documents: where one belongs is
decided in the web UI (decision 3)."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.mcp.names import FORMER_ACCOUNT, Names
from lekto.adapters.inbound.mcp.names import people as names_of_people
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.adapters.inbound.mcp.tools.documents import (
    ChangesIn,
    OpenOut,
    UpdateOut,
    changes_of,
    open_out,
    suggests_space,
    update_out,
)
from lekto.core.domain.classification import SPACE
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import short_id
from lekto.core.domain.inbox import DONE_PERIOD, InboxTab
from lekto.core.domain.rights import TokenRight

INBOX_SIZE = 20
"""Documents one page of the inbox returns unless the client asks for more."""
INBOX_MAX = 50

type TabName = Literal["new", "review", "intervene", "processing", "done"]


class DoneOut(BaseModel):
    how: str
    at: datetime
    by: str | None
    via_token: str | None


class ReviewOut(BaseModel):
    reason: str  # with the rule that asked
    by_resubmission: bool | None = None  # its rule counts from the resubmission: later ends it


class InboxItemOut(BaseModel):
    id: str
    title: str
    tab: str
    contact: str | None
    document_type: str | None
    document_date: date | None
    open: list[OpenOut]
    reviews: list[ReviewOut]
    done: DoneOut | None


class InboxOut(BaseModel):
    counts: dict[str, int]
    items: list[InboxItemOut]
    next_after: str | None


def add_inbox_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "inbox_list",
        f"What waits for you, newest first: `{InboxTab.REVIEW}` (yellow: a person should check; "
        f"or green, where rules ask to look at it: reviews), `{InboxTab.INTERVENE}` (red: "
        f"processing failed), `{InboxTab.NEW}` (green, not seen yet), `{InboxTab.PROCESSING}`; "
        f"`{InboxTab.DONE}`: what left it in {DONE_PERIOD.days} days. "
        "Each with what is open and why; a review by_resubmission also ends with "
        "documents_resubmit later while the resubmission is due. counts: per tab.",
        needs=TokenRight.DOCUMENTS_READ,
    )
    async def inbox_list(
        ctx: Context,
        tab: TabName | None = None,
        limit: Annotated[int, Field(ge=1, le=INBOX_MAX)] = INBOX_SIZE,
        after: Annotated[str | None, Field(description="next_after of the page before.")] = None,
    ) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        position = None if after is None else await context.services.documents.resolve(user, after)
        items = await context.services.inbox.items(
            user,
            tab=None if tab is None else InboxTab(tab),
            after=position,
            limit=limit,
        )
        summary = await context.services.inbox.summary(user)
        by_resubmission = await context.services.documents.rules_by_resubmission(
            item.document for item in items
        )
        if any(suggests_space(item.open) for item in items):
            names = await names.with_spaces(context, user)
        people = await names_of_people(context, user)
        return compact(
            InboxOut(
                counts={tab.value: count for tab, count in summary.counts.items()},
                items=[
                    InboxItemOut(
                        id=short_id(item.document.id),
                        title=item.document.title,
                        tab=item.state.tab.value,
                        contact=names.contact(item.document.contact_id),
                        document_type=names.document_type(item.document.document_type_id),
                        document_date=item.document.document_date,
                        open=[open_out(node, names) for node in item.open],
                        reviews=[
                            ReviewOut(
                                reason=review.reason.text,
                                by_resubmission=review.rule_id in by_resubmission or None,
                            )
                            for review in item.document.reviews
                        ],
                        done=(
                            None
                            if item.state.done is None
                            else DoneOut(
                                how=item.state.done.how.value,
                                at=item.state.done.at,
                                by=people.get(item.state.done.by, FORMER_ACCOUNT),
                                via_token=(
                                    None
                                    if item.state.done.via is None
                                    else item.state.done.via.name
                                ),
                            )
                        ),
                    )
                    for item in items
                ],
                next_after=short_id(items[-1].document.id) if len(items) == limit else None,
            )
        )

    @tools.write(
        "inbox_confirm",
        "Confirm a document in review or intervene. A green one rules ask to look at (reviews) "
        "is confirmed as it is, without changes. A yellow or red one: every open field needs a "
        "decision. changes: the values you decide, keys as in documents_update; "
        "accept_suggestions takes the suggestions for the rest; a value it has is kept. "
        "Processing goes on to filing; with another document type the fields of that type are "
        "read first, and the old one's are dropped. Where it belongs (space) is the person's to "
        "decide in the web UI.",
        idempotent=False,
        needs=TokenRight.DOCUMENTS_WRITE,
    )
    async def inbox_confirm(
        ctx: Context,
        id: str,
        changes: dict[str, Any] | None = None,
        accept_suggestions: bool = False,
    ) -> str:
        principal = principal_of(ctx)
        user = principal.actor
        names = await Names.load(context, user)
        document = await context.services.documents.resolve(user, id)
        try:
            given = ChangesIn.model_validate(changes or {})
        except PydanticValidationError as error:
            raise ValidationError(f"changes: {_first(error)}") from None
        review = await context.services.documents.review(user, document)
        if any(check.field == SPACE for node in review.open for check in node.fields):
            raise ValidationError(
                "where the document belongs is open: the person decides it in the web UI"
            )
        before = review.document
        view = await context.services.pipeline.confirm(
            user,
            document,
            changes_of(given, names),
            accept_suggestions=accept_suggestions,
            via=principal.via,
        )
        if view is None:
            return compact(UpdateOut(id=short_id(document), filed_away=True))
        out = await update_out(context, user, before, view.document, view.access, names)
        return compact(out)

    @tools.write(
        "inbox_mark_seen",
        "Mark a new document as seen, so it leaves your inbox (seen: false makes it new "
        "again). Seen changes nothing else.",
        idempotent=True,
        needs=TokenRight.DOCUMENTS_WRITE,
    )
    async def inbox_mark_seen(ctx: Context, id: str, seen: bool = True) -> str:
        principal = principal_of(ctx)
        document = await context.services.documents.resolve(principal.actor, id)
        if seen:
            await context.services.inbox.mark_seen(principal.actor, document, via=principal.via)
        else:
            await context.services.inbox.mark_unseen(principal.actor, document)
        return compact(UpdateOut(id=short_id(document)))


def _first(error: PydanticValidationError) -> str:
    problem = error.errors()[0]
    where = ".".join(str(part) for part in problem["loc"])
    return f"{where}: {problem['msg']}" if where else str(problem["msg"])
