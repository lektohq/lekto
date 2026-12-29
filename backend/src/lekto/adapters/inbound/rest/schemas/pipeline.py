"""The processing graph."""

from pydantic import ConfigDict, Field

from lekto.adapters.inbound.schemas import ResponseBody
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reading import VisionRead


class GraphNodeOut(ResponseBody):
    node: Node
    requires: list[Node] = Field(description="The nodes whose results this node needs.")
    waits_for: list[Node] = Field(
        default=[],
        description=(
            "Nodes this node also waits for besides those it requires (the model's node for "
            "the page images, which go to a webhook as links and with `LEKTO_LLM_PAGE_IMAGES` "
            "to the model); processing again from one of them leaves this node alone."
        ),
    )


class VisionOut(ResponseBody):
    model: str
    endpoint: str = Field(description="Where the page images go: host and port.")
    read: VisionRead = Field(
        description=(
            "When the model reads pages without being asked (`LEKTO_VISION_READ`): `request` "
            "never; `fallback` where Tesseract read a page poorly or found no text; `primary` "
            "wherever OCR reads (a scan, a photo, the pages of a PDF without text of their "
            "own), Tesseract only to check it. Never a digital PDF's text or a mail, never in "
            "a migration."
        )
    )


class PipelineOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "nodes": [
                        {"node": "receive", "requires": []},
                        {"node": "ocr", "requires": ["receive"]},
                        {"node": "pages", "requires": ["receive"]},
                        {"node": "parse", "requires": ["ocr"]},
                        {"node": "file", "requires": ["apply_rules", "pages"]},
                    ],
                    "vision": {
                        "model": "claude-sonnet-5-5",
                        "endpoint": "chat.example",
                        "read": "fallback",
                    },
                    "logo_fetch": False,
                    "meaning_search": True,
                }
            ]
        }
    )

    nodes: list[GraphNodeOut] = Field(description="In graph order: every node after its needs.")
    vision: VisionOut | None = Field(
        description=(
            "The vision language model a person can have documents read with (`POST "
            "/documents/{id}/vision`), and when it reads by itself; none if it is not "
            "configured."
        )
    )
    logo_fetch: bool = Field(
        description=(
            "Whether Lekto fetches the logos of contacts from their websites "
            "(`LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED`; `POST /contacts/{id}/logo/fetch`)."
        )
    )
    meaning_search: bool = Field(
        description=(
            "Whether the search takes the meaning into account besides the words (a search "
            "index and embeddings are set up): only then does a client say how a search "
            "searched (`mode`, `reason`) and warm the model (`POST /documents/search/warm`)."
        )
    )


class QueuedOut(ResponseBody):
    queued: int = Field(description="How many were queued now (not those queued already).")
