"""A setting of the role worker does not reach what the API holds, and a setting of the role API
not what the worker holds, unless it stands among the exceptions: those only the one service's
paths of a service use.

The configuration page compares the API's settings with the worker's only for those both read; a
setting of one role the other service reads too would differ unseen."""

import dataclasses
import datetime
import decimal
import enum
import types
import zoneinfo
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import pytest
from pydantic import SecretStr

from lekto.adapters.inbound import mcp, rest
from lekto.composition.api import api_context
from lekto.composition.container import (
    CODE_READERS,
    OCR_ENGINES,
    PAGE_RENDERERS,
    PARSERS,
    TEXT_LOCATORS,
    Container,
    build_memory_container,
    build_services,
)
from lekto.composition.settings import API_ONLY, WORKER_ONLY, Settings, role_of
from lekto.composition.worker import build_worker
from tests import builders
from tests.source_files import python_files

# Worker-only settings that reach a service the API holds (a policy, a retry, a lease, a
# prefix) and that only the paths of the worker use: the node and job runs of the pipeline, the
# index writing, the webhook deliveries.
WORKER_PATHS_ONLY = frozenset({
    "embedding_document_prefix",  # indexing, pipeline (neighbours node)
    "llm_max_tags",  # pipeline (language-model nodes)
    "llm_max_text",  # pipeline (language-model nodes)
    "llm_page_images",  # pipeline (language-model nodes, job lease)
    "llm_timeout",  # pipeline (job lease)
    "master_data_contact_match_threshold",  # pipeline (judge node)
    "meilisearch_task_timeout",  # indexing (job lease)
    "neighbours_count",  # pipeline (neighbours node)
    "neighbours_min_similarity",  # pipeline (judge node)
    "ocr_languages",  # pipeline (OCR node)
    "ocr_timeout",  # pipeline (OCR node)
    "pdf_separator_codes",  # pipeline (separate node)
    "pipeline_max_attempts",  # pipeline (retry of a node job)
    "pipeline_retry_delay",  # pipeline (retry of a node job)
    "search_chunk_size",  # indexing, pipeline (neighbours node)
    "search_max_chunks",  # indexing (sections of a document)
    "search_max_text",  # indexing (text of a document)
    "search_rebuild_timeout",  # indexing (job lease)
    "search_reconcile_interval",  # indexing (next reconciliation)
    "vision_timeout",  # pipeline (OCR node)
    "webhook_disable_after",  # webhook_delivery, webhooks (switching off after failures)
    "webhook_max_attempts",  # webhook_delivery, webhooks (attempts of a delivery)
    "webhook_retry_delay",  # webhook_delivery, webhooks (wait between attempts)
    "worker_concurrency",  # pipeline (OCR node: the cores of a job)
})  # fmt: skip

# API-only settings that reach a service the worker holds and that only the paths of the API
# use: requests, the search of a selection, the management of webhooks.
API_PATHS_ONLY = frozenset({
    "api_max_text",  # documents (a piece of a document's text)
    "embedding_query_prefix",  # search (a query, the selection of a bulk operation)
    "search_embed_timeout",  # search (a query, the selection of a bulk operation)
    "search_min_meaning_score",  # search (a query, the selection of a bulk operation)
    "search_semantic_ratio",  # search (a query, the selection of a bulk operation)
    "webhook_max_per_user",  # webhooks (creating a webhook)
    "webhook_secret_grace",  # webhooks (renewing a secret)
})  # fmt: skip

# The adapters `build_container` builds from the settings where the memory container has a fake,
# by their field of the container: built as `build_container` builds them. Every adapter counts
# by its state. Unseen stays a setting that reaches a service only through `mail_renderer`,
# `mail_server`, `push_sender` or `oidc`: the memory container has them as fakes or none.
TUNED: dict[str, Callable[[Settings], Any]] = {
    "ocr": OCR_ENGINES["ocrmypdf"],
    "parser": PARSERS["layout"],
    "pages": PAGE_RENDERERS["pdfium"],
    "locator": TEXT_LOCATORS["pdfium"],
    "codes": CODE_READERS["zxing"],
}

# A value other than the default for the settings whose default is none.
OTHER_THAN_NONE: dict[str, Any] = {
    "admin_password": SecretStr("password"),
    "admin_username": "admin",
    "api_forwarded_allow_ips": "*",
    "embedding_query_prefix": "query",
    "oidc_admin_group": "admins",
    "oidc_client_id": "client",
    "oidc_client_secret": SecretStr("secret"),
    "oidc_groups_claim": "groups",
    "oidc_issuer": "https://id.example.com",
    "search_min_meaning_score": 0.5,
    "ui_dir": Path("/ui"),
    "ui_shortcut_url": "https://example.com/upload",
    "embedding_document_prefix": "passage",
    "llm_anthropic_effort": "medium",
    "llm_api_key": SecretStr("key"),
    "llm_base_url": "https://llm.example.com/v1",
    "llm_model": "model",
    "llm_seed": 1,
    "vision_anthropic_effort": "medium",
    "vision_api_key": SecretStr("key"),
}

# A value other than the default for the texts of a pattern.
OTHER_TEXT: dict[str, str] = {
    "locale_code": "en",
    "locale_currency": "CHF",
    "search_locales": "eng",
}

# What a value is made of; anything else is walked through its attributes.
PLAIN = (
    type(None),
    bool,
    int,
    float,
    str,
    bytes,
    datetime.timedelta,
    datetime.time,
    datetime.date,
    datetime.datetime,
    decimal.Decimal,
    zoneinfo.ZoneInfo,
    Path,
    enum.Enum,
    SecretStr,
)
DEPTH = 8


def _state(obj: Any, seen: frozenset[int] = frozenset(), depth: int = 0) -> Any:
    """What `obj` holds, down to plain values."""
    if isinstance(obj, PLAIN):
        return repr(obj)
    if depth > DEPTH or id(obj) in seen:
        return ("seen", type(obj).__name__)
    seen = seen | {id(obj)}

    def inner(value: Any) -> Any:
        return _state(value, seen, depth + 1)

    if isinstance(obj, list | tuple):
        return tuple(inner(item) for item in obj)
    if isinstance(obj, set | frozenset):
        return tuple(sorted((inner(item) for item in obj), key=repr))
    if isinstance(obj, dict):
        return tuple(sorted(((repr(key), inner(value)) for key, value in obj.items()), key=repr))
    if isinstance(obj, types.FunctionType | types.BuiltinFunctionType | type):
        return ("function", getattr(obj, "__qualname__", repr(obj)))
    if isinstance(obj, types.MethodType):
        return ("method", obj.__func__.__qualname__, inner(obj.__self__))
    held = dict(vars(obj)) if hasattr(obj, "__dict__") else {}
    for kind in type(obj).__mro__:
        for slot in getattr(kind, "__slots__", ()):
            if hasattr(obj, slot):
                held[slot] = getattr(obj, slot)
    return (type(obj).__name__, tuple(sorted((name, inner(value)) for name, value in held.items())))


def _built(settings: Settings) -> Container:
    """The memory container with the adapters of `TUNED` built from `settings`."""
    return dataclasses.replace(
        build_memory_container(settings=settings),
        **{name: factory(settings) for name, factory in TUNED.items()},
    )


def _held_by_the_api(settings: Settings, container: Container | None = None) -> dict[str, Any]:
    """What each service of the API context holds when built from `settings` (on `container`).
    Not the configuration service: it holds every setting to show them; nor the cleanup, which
    only the worker runs."""
    container = container or _built(settings)
    context = api_context(container, settings, build_services(container, settings))
    return {
        field.name: _state(getattr(held, field.name))
        for held in (context, context.services)
        for field in dataclasses.fields(held)
        if field.name not in ("configuration", "maintenance", "services")
    }


def test_the_api_asks_nothing_of_the_cleanup() -> None:
    files = [
        *python_files(Path(rest.__file__).parent, at_least=40),
        *python_files(Path(mcp.__file__).parent, at_least=15),
    ]
    assert [file.name for file in files if "services.maintenance" in file.read_text()] == []


def _held_by_the_worker(settings: Settings, container: Container | None = None) -> dict[str, Any]:
    """What the worker holds when built from `settings` (on `container`), by its attributes."""
    container = container or _built(settings)
    worker = build_worker(container, settings, build_services(container, settings))
    return {name: _state(value) for name, value in vars(worker).items()}


def _other_than_default(name: str) -> Any:
    field = Settings.model_fields[name]
    default = field.get_default(call_default_factory=True)
    if default is None:
        return OTHER_THAN_NONE[name]
    if isinstance(default, bool):
        return not default
    if isinstance(default, int):
        return default + 1
    if isinstance(default, float):
        return round(default * 0.9 + 0.01, 4)  # stays within 0 to 1
    if isinstance(default, datetime.timedelta):
        return default + datetime.timedelta(seconds=7)
    if isinstance(default, datetime.time):
        return default.replace(hour=(default.hour + 2) % 24)
    if isinstance(default, Path):
        return default / "other"
    if name in OTHER_TEXT:
        return OTHER_TEXT[name]
    if isinstance(default, str):
        literals = _literals(field.annotation)
        return next((other for other in literals if other != default), default + "x")
    raise AssertionError(f"no other value for {name}: {default!r}")


def _literals(annotation: Any) -> list[Any]:
    if get_origin(annotation) is Literal:
        return list(get_args(annotation))
    return [value for argument in get_args(annotation) for value in _literals(argument)]


@pytest.fixture(scope="module")
def by_default() -> dict[str, Any]:
    return _held_by_the_api(builders.settings_of())


@pytest.fixture(scope="module")
def worker_by_default() -> dict[str, Any]:
    return _held_by_the_worker(builders.settings_of())


def _reached(
    name: str, by_default: dict[str, Any], held_by: Callable[[Settings], dict[str, Any]]
) -> list[str]:
    """What holds another state when `name` is not at its default."""
    held = held_by(builders.settings_of(**{name: _other_than_default(name)}))
    return sorted(part for part in by_default if held[part] != by_default[part])


@pytest.mark.parametrize("name", sorted(WORKER_ONLY - WORKER_PATHS_ONLY))
def test_a_worker_only_setting_reaches_no_service_of_the_api(
    name: str, by_default: dict[str, Any]
) -> None:
    assert _reached(name, by_default, _held_by_the_api) == [], (
        f"{name} is read by the API: give it the role both, or name it in WORKER_PATHS_ONLY"
    )


@pytest.mark.parametrize("name", sorted(WORKER_PATHS_ONLY))
def test_an_exception_is_worker_only_and_reaches_a_service_of_the_api(
    name: str, by_default: dict[str, Any]
) -> None:
    assert role_of(name) == "worker", f"{name} is no worker-only setting: take it off the list"
    assert _reached(name, by_default, _held_by_the_api), (
        f"{name} reaches no service of the API: take it off the list"
    )


@pytest.mark.parametrize("name", sorted(API_ONLY - API_PATHS_ONLY))
def test_an_api_only_setting_reaches_nothing_the_worker_holds(
    name: str, worker_by_default: dict[str, Any]
) -> None:
    assert _reached(name, worker_by_default, _held_by_the_worker) == [], (
        f"{name} is read by the worker: give it the role both, or name it in API_PATHS_ONLY"
    )


@pytest.mark.parametrize("name", sorted(API_PATHS_ONLY))
def test_an_exception_is_api_only_and_reaches_what_the_worker_holds(
    name: str, worker_by_default: dict[str, Any]
) -> None:
    assert role_of(name) == "api", f"{name} is no API-only setting: take it off the list"
    assert _reached(name, worker_by_default, _held_by_the_worker), (
        f"{name} reaches nothing the worker holds: take it off the list"
    )


def test_every_adapter_built_from_the_settings_shows_in_what_the_api_or_the_worker_holds(
    by_default: dict[str, Any], worker_by_default: dict[str, Any]
) -> None:
    """An adapter whose state the settings change counts by its state: built from other
    settings, it changes what the API or the worker holds."""
    default = builders.settings_of()
    other = builders.settings_of(
        **{
            name: _other_than_default(name)
            for name, field in Settings.model_fields.items()
            if field.get_default(call_default_factory=True) is not None
        }
    )
    first, second = _built(default), _built(other)
    tuned = [
        field.name
        for field in dataclasses.fields(Container)
        if _state(getattr(first, field.name)) != _state(getattr(second, field.name))
    ]
    assert tuned
    for name in tuned:
        container = dataclasses.replace(first, **{name: getattr(second, name)})
        assert (
            _held_by_the_api(default, container) != by_default
            or _held_by_the_worker(default, container) != worker_by_default
        ), f"what {name} holds reaches neither the API nor the worker"
