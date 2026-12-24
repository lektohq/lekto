"""The texts that name a set or a number of the core, as the OpenAPI document and the tools of
the MCP server give them: each holds every value."""

from collections.abc import Callable, Iterable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

from mcp.server.mcpserver import MCPServer

from lekto.adapters.inbound.limits import in_words
from lekto.adapters.inbound.mcp.registry import Tools, ToolSpec
from lekto.adapters.inbound.mcp.tools import add_tools
from lekto.adapters.inbound.mcp.tools.master_data import PATH_SEPARATOR
from lekto.adapters.inbound.rest import streams
from lekto.adapters.inbound.rest.master_data import LOGO_CACHE
from lekto.composition.openapi import openapi_document
from lekto.core.domain.appearance import PaletteColor
from lekto.core.domain.documents import RESUMABLE_NODES, Channel
from lekto.core.domain.events import DocumentEvent
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import CONTACT_KINDS, NAMING_KINDS, PERSON_KINDS
from lekto.core.domain.inbox import QUESTIONS, InboxTab
from lekto.core.domain.intake_folders import DEFAULT_FAILED_TO, DEFAULT_MOVE_TO
from lekto.core.domain.intake_folders import DEFAULT_INTERVAL as FOLDER_INTERVAL
from lekto.core.domain.jobs import OPEN_STATES, JobState
from lekto.core.domain.mail import DEFAULT_FOLDER
from lekto.core.domain.mail import DEFAULT_INTERVAL as MAILBOX_INTERVAL
from lekto.core.domain.mail_traits import FlagColor, Importance
from lekto.core.domain.presets import PLACEHOLDERS, Section
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.rules import DEFAULT_PRIORITY
from lekto.core.domain.series import MIN_DOCUMENTS, SOON, SeriesState
from lekto.core.domain.tag_tree import MAX_LEVELS
from lekto.core.domain.text_match import MAX_STARS
from lekto.core.domain.trash import TrashReason
from lekto.core.ports.metadata import MetadataSource
from lekto.core.services.automation import DEFAULT_CHANNELS, HISTORY_MONTHS
from lekto.core.services.presets import CATALOG_FOR

type Read = Callable[[dict[str, Any]], str]


def _field(schema: str, name: str) -> Read:
    return lambda api: api["components"]["schemas"][schema]["properties"][name]["description"]


def _operation(method: str, path: str) -> Read:
    return lambda api: api["paths"][f"/api/v1{path}"][method]["description"]


def _model(schema: str) -> Read:
    return lambda api: api["components"]["schemas"][schema]["description"]


def _color(schema: str) -> Read:
    return lambda api: api["components"]["schemas"][schema]["properties"]["color"]["anyOf"][0][
        "description"
    ]


def _every(seconds: float) -> str:
    minutes = int(seconds // 60)
    return "every minute" if minutes == 1 else f"every {minutes} minutes"


def _tool(name: str) -> Read:
    return lambda api: api["tools"][name]


async def _tools() -> dict[str, str]:
    """The description of each tool, as the server lists it."""
    server = MCPServer("described")
    specs: dict[str, ToolSpec] = {}
    services = SimpleNamespace(trash=SimpleNamespace(kept=timedelta(days=1)))
    context: Any = SimpleNamespace(text_max=1, services=services)
    add_tools(Tools(server, specs), context)
    return {tool.name: tool.description or "" for tool in await server.list_tools()}


def _ticked(values: Iterable[str]) -> list[str]:
    return [f"`{value}`" for value in values]


# Where the text stands, and what it has to hold.
DESCRIBED: list[tuple[str, Read, list[str]]] = [
    ("PersonIdentifierIn.kind", _field("PersonIdentifierIn", "kind"), _ticked(PERSON_KINDS)),
    (
        "ContactNumberIn.kind",
        _field("ContactNumberIn", "kind"),
        _ticked(NAMING_KINDS & CONTACT_KINDS),
    ),
    ("GET /automation", _operation("get", "/automation"), _ticked(DEFAULT_CHANNELS)),
    (
        "GET /events",
        _operation("get", "/events"),
        _ticked(event.type for event in DocumentEvent.__subclasses__()),
    ),
    (
        "GET /events, classifier.trained",
        _operation("get", "/events"),
        _ticked([TokenRight.SYSTEM_READ]),
    ),
    ("GET /inbox", _operation("get", "/inbox"), _ticked(QUESTIONS)),
    ("FieldCheckOut.question", _field("FieldCheckOut", "question"), _ticked(QUESTIONS)),
    ("InboxItemOut.group", _field("InboxItemOut", "group"), _ticked(QUESTIONS)),
    (
        "POST /documents/{id}/confirm",
        _operation("post", "/documents/{id}/confirm"),
        _ticked(RESUMABLE_NODES),
    ),
    (
        "ConfirmRequest.resume_at",
        _field("ConfirmRequest", "resume_at"),
        _ticked(RESUMABLE_NODES),
    ),
    ("DocumentDetails.channel", _field("DocumentDetails", "channel"), _ticked(Channel)),
    ("MetadataEntryOut.source", _field("MetadataEntryOut", "source"), _ticked(MetadataSource)),
    ("MailRuleCreate.after", _field("MailRuleCreate", "after"), _ticked(FlagColor)),
    (
        "MailRuleCreate.conditions",
        _field("MailRuleCreate", "conditions"),
        _ticked([*FlagColor, *Importance]),
    ),
    (
        "ConditionSchema",
        _model("ConditionSchema"),
        [*_ticked([*FlagColor, *Importance]), f"at most {in_words(MAX_STARS)} `*`"],
    ),
    ("FolderRuleCreate", _model("FolderRuleCreate"), [f"priority {DEFAULT_PRIORITY}"]),
    ("MailRuleCreate", _model("MailRuleCreate"), [f"priority {DEFAULT_PRIORITY}"]),
    (
        "MailboxCreate",
        _model("MailboxCreate"),
        [f"folder `{DEFAULT_FOLDER}`", _every(MAILBOX_INTERVAL.total_seconds())],
    ),
    (
        "IntakeFolderCreate",
        _model("IntakeFolderCreate"),
        [
            _every(FOLDER_INTERVAL.total_seconds()),
            f"`{DEFAULT_MOVE_TO}` and `{DEFAULT_FAILED_TO}`",
        ],
    ),
    ("FolderCheckBody.move_to", _field("FolderCheckBody", "move_to"), _ticked([DEFAULT_MOVE_TO])),
    (
        "FolderCheckBody.failed_to",
        _field("FolderCheckBody", "failed_to"),
        _ticked([DEFAULT_FAILED_TO]),
    ),
    ("TagCreate", _model("TagCreate"), [f"at most {in_words(MAX_LEVELS)} levels"]),
    ("TagCreate.color", _color("TagCreate"), [f"the {in_words(len(PaletteColor))} colours"]),
    ("POST /presets/preview", _operation("post", "/presets/preview"), _ticked(Section)),
    (
        "POST /presets/preview, placeholders",
        _operation("post", "/presets/preview"),
        _ticked(PLACEHOLDERS),
    ),
    ("an export", _operation("get", "/rules/{id}/export"), _ticked(PLACEHOLDERS)),
    (
        "PresetReferenceOut.placeholder",
        _field("PresetReferenceOut", "placeholder"),
        _ticked(PLACEHOLDERS),
    ),
    (
        "GET /presets",
        _operation("get", "/presets"),
        [f"held for {int(CATALOG_FOR.total_seconds() // 60)} minutes"],
    ),
    ("AutomationOut.months", _field("AutomationOut", "months"), [f"last {HISTORY_MONTHS} months"]),
    (
        "GET /contacts/{id}/logo",
        _operation("get", "/contacts/{id}/logo"),
        [f"`Cache-Control: {LOGO_CACHE}`"],
    ),
    ("trash_list", _tool("trash_list"), _ticked(TrashReason)),
    (
        "expected_list",
        _tool("expected_list"),
        [
            *_ticked(SeriesState),
            f"at least {in_words(MIN_DOCUMENTS)} at",
            f"within {SOON.days} days",
        ],
    ),
    ("fields_list", _tool("fields_list"), _ticked(FieldType)),
    ("tags_list", _tool("tags_list"), [f"'{PATH_SEPARATOR}'"]),
    ("inbox_list", _tool("inbox_list"), _ticked(InboxTab)),
    ("system_status", _tool("system_status"), _ticked(OPEN_STATES | {JobState.FAILED})),
]


async def test_every_description_holds_the_set_it_names() -> None:
    api: Any = {**openapi_document(), "tools": await _tools()}
    missing: dict[str, list[str]] = {}
    read = 0
    for name, text_of, values in DESCRIBED:
        assert values, f"nothing to look for in {name}"
        text = " ".join(text_of(api).split())  # a docstring breaks its lines anywhere
        read += len(values)
        if absent := sorted(value for value in values if value not in text):
            missing[name] = absent
    assert not missing
    assert read >= 130


def test_every_document_event_has_its_words_in_the_stream() -> None:
    assert set(streams.EVENT_NOTES) == {event.type for event in DocumentEvent.__subclasses__()}


def test_the_search_leaves_the_filters_to_the_list() -> None:
    text = _operation("post", "/documents/search")(openapi_document())
    assert "`GET /documents`" in text
    assert not sorted(name for name in ("`tag_id`", "`lane`", "`topic_id`") if name in text)
