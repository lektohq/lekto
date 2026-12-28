"""Editing a document's pages (`POST /documents/{id}/edit`, `domain.editing`)."""

from collections.abc import Mapping
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from lekto.adapters.inbound.rest.schemas.common import FormFields
from lekto.adapters.inbound.rest.schemas.documents import DocumentDetails
from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.documents import MAX_DOCUMENT_PAGES
from lekto.core.domain.editing import MAX_ADDED, MAX_MERGED, EditPart, PagePick

PARTS_LIMIT = 256 * 1024
"""Bytes the field `parts` may have: some 6,000 pages."""
MAX_PICKS = (1 + MAX_ADDED + MAX_MERGED) * MAX_DOCUMENT_PAGES
"""Parts of an edit, and pages of a part, at most: the pages of all its sources (the document,
the files added, the documents merged), each counted with a document's most pages.
`PARTS_LIMIT` holds the field to fewer."""
TARGET_LIMIT = 100
"""Bytes the field `target` may have: more than a document ID (36 characters)."""


class PagePickIn(RequestBody):
    source: int = Field(
        default=0,
        ge=0,
        description=(
            "0: the document's original (its current version); 1, 2, …: the files sent along "
            "in `files`, in their order, then the originals of the documents in `documents`, "
            "in theirs."
        ),
    )
    page: int = Field(ge=1, description="The page of that source, from 1; an image's frames.")
    rotate: Literal[0, 90, 180, 270] = Field(
        default=0, description="Degrees clockwise, beyond how the page is shown now."
    )


class EditPartIn(RequestBody):
    pages: list[PagePickIn] = Field(
        min_length=1,
        max_length=MAX_PICKS,
        description="Its pages in their order; each page goes in one part at most.",
    )
    replaces: bool = Field(
        default=False,
        description=(
            "It becomes the document's next version (of the `target` in a merge); at most one "
            "part does, in a merge exactly one. Every other part becomes a new document in the "
            "document's space; without one, the document is deleted."
        ),
    )

    def to_domain(self) -> EditPart:
        picks = tuple(PagePick(pick.source, pick.page, pick.rotate) for pick in self.pages)
        return EditPart(picks, replaces=self.replaces)


PARTS: TypeAdapter[list[EditPartIn]] = TypeAdapter(
    Annotated[list[EditPartIn], Field(max_length=MAX_PICKS)]
)
"""The field `parts`: JSON of a list of parts."""
DOCUMENTS: TypeAdapter[list[UUID]] = TypeAdapter(
    Annotated[list[UUID], Field(max_length=MAX_MERGED)]
)
"""The field `documents`: JSON of a list of document IDs."""
TARGET = TypeAdapter(UUID)
"""The field `target`: a document ID."""
ORIGINALS: TypeAdapter[dict[UUID, str]] = TypeAdapter(
    Annotated[
        dict[UUID, Annotated[str, Field(pattern="^[0-9a-f]{64}$")]],
        Field(max_length=1 + MAX_MERGED),
    ]
)
"""The field `originals`: JSON of the document IDs, each with its `sha256`."""


def parts_schema() -> dict[str, Any]:
    """The JSON schema of `parts` with its definitions in place, for the form's description."""
    schema = PARTS.json_schema()
    definitions = schema.pop("$defs", {})

    def inline(value: Any) -> Any:
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and reference.startswith("#/$defs/"):
                return inline(definitions[reference.removeprefix("#/$defs/")])
            return {key: inline(item) for key, item in value.items()}
        if isinstance(value, list):
            return [inline(item) for item in value]
        return value

    return inline(schema)  # type: ignore[no-any-return]


class EditFields(FormFields):
    """The text fields of the form of `POST /documents/{id}/edit`, as sent: the route reads them
    with `PARTS`, `DOCUMENTS`, `TARGET` and `ORIGINALS`."""

    LIMITS: ClassVar[Mapping[str, int]] = {
        "parts": PARTS_LIMIT,
        "documents": PARTS_LIMIT,
        "target": TARGET_LIMIT,
        "originals": PARTS_LIMIT,
    }

    parts: str = Field(
        description=(
            f"JSON of the parts, up to {PARTS_LIMIT // 1024} KiB: each a list of pages, and "
            "whether it replaces the document."
        ),
        json_schema_extra={
            "contentMediaType": "application/json",
            "contentSchema": parts_schema(),
        },
    )
    documents: str | None = Field(
        default=None,
        description=(
            f"JSON of up to {MAX_MERGED} IDs of other documents whose pages the parts take (the "
            "sources after the files): a merge."
        ),
        json_schema_extra={
            "contentMediaType": "application/json",
            "contentSchema": DOCUMENTS.json_schema(),
        },
    )
    target: str | None = Field(
        default=None,
        description=(
            "In a merge, the document the part that replaces makes the next version of: this "
            "one (the default) or one of `documents`."
        ),
        json_schema_extra={"format": "uuid"},
    )
    originals: str | None = Field(
        default=None,
        description=(
            "JSON of the files the pages were chosen from: the ID of this document and of each "
            "in `documents` with its `sha256` as read. 409 (reason `pages_changed_meanwhile`) "
            "if one has another file by now; without it, the parts take the pages of the files "
            "as they are."
        ),
        json_schema_extra={
            "contentMediaType": "application/json",
            "contentSchema": ORIGINALS.json_schema(),
        },
    )


class EditedDocuments(ResponseBody):
    documents: list[DocumentDetails] = Field(
        description=(
            "In the order of the parts: the document where a part replaces it, a new one for "
            "each other part. Each is processed again and waits in the inbox."
        )
    )
    deleted: bool = Field(description="No part replaced the document, and it is deleted.")
    merged: list[UUID] = Field(
        description=(
            "The other documents of a merge: deleted, their versions now the target's, their "
            "relations the target's."
        )
    )


class PagePreviews(ResponseBody):
    pages: list[str] = Field(
        description=(
            "Each page of the file in its order, as large as a document's page images, as a "
            "`data:` URL of a WebP image."
        )
    )
