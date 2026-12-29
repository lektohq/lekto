"""Names proposed for master data by who may not create them."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import ConfigDict, Field

from lekto.adapters.inbound.rest.schemas.common import NamedOut
from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.proposals import MAX_NOTE, ProposalKind, ProposalStatus
from lekto.core.domain.validation import MAX_NAME
from lekto.core.services.proposals import ProposalView, ShownDocument


class ProposedDocumentOut(ResponseBody):
    """A document the name was proposed for, which the caller may read (with `documents:read`)."""

    document_id: UUID
    title: str
    proposed_by: UUID = Field(description="Who proposed it there (`GET /users`).")
    proposed_at: datetime

    @classmethod
    def of(cls, item: ShownDocument) -> Self:
        return cls(
            document_id=item.id,
            title=item.title,
            proposed_by=item.proposed.user_id,
            proposed_at=item.proposed.at,
        )


class ProposalOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-8888-7c1e-b6a3-2f4d5e6f7a8b",
                    "kind": "contact",
                    "name": "Example Utilities",
                    "status": "open",
                    "documents": [
                        {
                            "document_id": "01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b",
                            "title": "Electricity January",
                            "proposed_by": "01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b",
                            "proposed_at": "2026-12-18T09:00:00Z",
                        }
                    ],
                    "documents_hidden": 1,
                    "proposed_by": ["01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b"],
                    "created_at": "2026-12-18T09:00:00Z",
                    "proposed_at": "2026-12-18T09:00:00Z",
                    "decided_at": None,
                    "decided_by": None,
                    "note": "",
                    "made_id": None,
                    "exists": None,
                }
            ]
        }
    )

    id: UUID
    kind: ProposalKind = Field(description="A contact, a document type or a document tag.")
    name: str
    status: ProposalStatus = Field(
        description="`open`, `rejected` (with its `note`) or `done`: it was created (`made_id`)."
    )
    documents: list[ProposedDocumentOut] = Field(
        description="The documents it was proposed for that the caller may read (none "
        "without `documents:read`), the first proposed first; none in the trash."
    )
    documents_hidden: int = Field(
        description="How many more it was proposed for, which the caller may not read."
    )
    proposed_by: list[UUID] = Field(
        description="Who proposed it, the first first: of every document for who may create "
        "the kind, else of the documents in `documents`."
    )
    created_at: datetime = Field(description="When it was first proposed.")
    proposed_at: datetime = Field(description="When it was last proposed.")
    decided_at: datetime | None = Field(description="When it was rejected or created.")
    decided_by: UUID | None = Field(
        description="Who rejected or created it (null: created by none, as a preset's import "
        "of another's)."
    )
    note: str = Field(description="Of a rejection: why; empty otherwise.")
    made_id: UUID | None = Field(
        description="Done: the contact, document type or tag created from it."
    )
    exists: NamedOut | None = Field(
        description="Not done: the contact, document type or document tag of its kind the name "
        "is already (a contact's alias, or one renamed to it): then it is not created (409), "
        "only rejected; null otherwise."
    )

    @classmethod
    def of(cls, view: ProposalView) -> Self:
        proposal = view.proposal
        times = [item.at for item in proposal.documents] or [proposal.created_at]
        return cls(
            id=proposal.id,
            kind=proposal.kind,
            name=proposal.name,
            status=proposal.status,
            documents=[ProposedDocumentOut.of(item) for item in view.shown],
            documents_hidden=view.hidden,
            proposed_by=list(view.proposers),
            created_at=proposal.created_at,
            proposed_at=max(times),
            decided_at=proposal.decided_at,
            decided_by=proposal.decided_by,
            note=proposal.note,
            made_id=proposal.made_id,
            exists=None
            if view.exists is None
            else NamedOut(id=view.exists.id, name=view.exists.name),
        )


class ProposalCreate(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "kind": "contact",
                    "name": "Example Utilities",
                    "document_id": "01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b",
                }
            ]
        }
    )

    kind: ProposalKind
    name: str = Field(min_length=1, max_length=MAX_NAME)
    document_id: UUID = Field(
        description="The document it is proposed for, which the caller edits: Lekto sets the "
        "name there once it is created, where the document holds none of the kind."
    )


class ProposalReject(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"note": "We have it as “Example Utilities Ltd”."}]}
    )

    note: str = Field(
        default="",
        max_length=MAX_NOTE,
        description="Why, for who proposed it: they see it at their documents.",
    )
