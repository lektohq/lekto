"""The stream of documents (`GET /documents/stream`)."""

from collections.abc import Mapping
from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from lekto.adapters.inbound.rest.schemas.common import IdentifierKeyOut
from lekto.adapters.inbound.schemas import ResponseBody
from lekto.core.domain.documents import Document
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.pipeline import Lane as DocumentLane
from lekto.core.domain.series import Cadence, SeriesState
from lekto.core.services.stream import LIMIT, MAX_LANES, Lane, LaneKind, Stream


class StreamDocumentOut(ResponseBody):
    """A document as the stream shows it."""

    id: UUID
    title: str
    document_date: date | None
    created_at: datetime
    day: date = Field(
        description="The day it stands on: its document date, else the day it came in, in the "
        "time zone of `TZ`."
    )
    contact_id: UUID | None
    document_type_id: UUID | None
    lane: DocumentLane | None

    @classmethod
    def of(cls, document: Document, days: Mapping[DocumentId, date]) -> StreamDocumentOut:
        return cls(
            id=document.id,
            title=document.title,
            document_date=document.document_date,
            created_at=document.created_at,
            day=days[document.id],
            contact_id=document.contact_id,
            document_type_id=document.document_type_id,
            lane=document.lane,
        )


class ExpectedNextOut(ResponseBody):
    """The document a series expects next: a placeholder at the end of its lane."""

    next_date: date
    next_period: str | None = Field(description="In ISO notation (`2026-11`), where it has one.")
    state: SeriesState
    cadence: Cadence
    spread_days: int


class StreamLaneOut(ResponseBody):
    kind: LaneKind = Field(
        description="`series`; `branch` (documents that refer to one of a series or to its "
        "target, with the chain of theirs); `chain` (documents related only among themselves); "
        "`single` (documents without series and relation)."
    )
    documents: list[StreamDocumentOut] = Field(description="Oldest first.")
    contact_id: UUID | None = Field(description="Of a series.")
    document_type_id: UUID | None = Field(description="Of a series.")
    number: IdentifierKeyOut | None = Field(
        description="The contract or customer number a series follows, if its documents show one."
    )
    target: StreamDocumentOut | None = Field(
        description="The relation target at the start of a series (the contract); one may stand "
        "at the start of several."
    )
    expected: ExpectedNextOut | None = Field(
        description="Of a series that has not ended: the document it expects next."
    )
    parent: int | None = Field(description="Of a branch: the index of its series lane.")
    joins: UUID | None = Field(
        description="Of a branch: the document of the series (or its target) it refers to."
    )
    folded: bool = Field(
        description=f"Beyond {MAX_LANES} lanes of series and chains, the rest (with their "
        "branches): shown "
        "on demand."
    )

    @classmethod
    def of(cls, lane: Lane, days: Mapping[DocumentId, date]) -> StreamLaneOut:
        series = lane.series
        expected = None
        if series is not None and lane.state is not SeriesState.ENDED:
            assert lane.state is not None
            expected = ExpectedNextOut(
                next_date=series.next_date,
                next_period=series.next_notation,
                state=lane.state,
                cadence=series.cadence,
                spread_days=series.spread,
            )
        key = None if series is None else series.key
        return cls(
            kind=lane.kind,
            documents=[StreamDocumentOut.of(item, days) for item in lane.documents],
            contact_id=None if key is None else key.contact_id,
            document_type_id=None if key is None else key.document_type_id,
            number=IdentifierKeyOut.of(None if key is None else key.number),
            target=None if lane.target is None else StreamDocumentOut.of(lane.target, days),
            expected=expected,
            parent=lane.parent,
            joins=lane.joins,
            folded=lane.folded,
        )


class StreamOut(ResponseBody):
    lanes: list[StreamLaneOut]
    truncated: bool = Field(
        description=f"More documents than a stream shows ({LIMIT}, the newest): a narrower filter "
        "shows it whole."
    )

    @classmethod
    def of(cls, stream: Stream) -> StreamOut:
        return cls(
            lanes=[StreamLaneOut.of(lane, stream.days) for lane in stream.lanes],
            truncated=stream.truncated,
        )
