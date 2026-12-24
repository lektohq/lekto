"""The tool of the domain `expected`: the documents expected next."""

from datetime import date
from typing import Annotated

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.limits import in_words, listed
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.core.domain.ids import short_id
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.series import MIN_DOCUMENTS, SOON, SeriesState


class SeriesOut(BaseModel):
    contact: str
    document_type: str
    number: str | None
    cadence: str
    interval_days: int
    spread_days: int
    documents: int
    last_document: str
    last_date: date
    next_date: date
    next_period: str | None
    state: str


class ExpectedOut(BaseModel):
    series: list[SeriesOut]


def add_expected_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "expected_list",
        "The documents expected next: series of documents you may read (one contact and type, "
        "and one contract or customer number where they show one, at least "
        f"{in_words(MIN_DOCUMENTS)} at a steady interval) with the next date and state "
        f"{listed(SeriesState)} (soon: within {SOON.days} days); the overdue first. Nothing is "
        "stored.",
        needs=TokenRight.DOCUMENTS_READ,
    )
    async def expected_list(
        ctx: Context,
        include_ended: Annotated[
            bool, Field(description="Also the series that ended (two dates missed).")
        ] = False,
    ) -> str:
        user = principal_of(ctx).actor
        series = []
        for item in await context.services.expected.expected(user):
            if item.state is SeriesState.ENDED and not include_ended:
                continue
            key, last = item.series.key, item.last
            assert last.document_date is not None
            series.append(
                SeriesOut(
                    contact=item.contact,
                    document_type=item.document_type,
                    number=None if key.number is None else key.number[1],
                    cadence=item.series.cadence.value,
                    interval_days=item.series.interval,
                    spread_days=item.series.spread,
                    documents=len(item.series.documents),
                    last_document=short_id(last.id),
                    last_date=last.document_date,
                    next_date=item.series.next_date,
                    next_period=(
                        None
                        if item.series.next_period is None
                        else item.series.next_period.notation
                    ),
                    state=item.state.value,
                )
            )
        return compact(ExpectedOut(series=series))
