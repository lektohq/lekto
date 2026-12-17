"""A setting of the role worker does not reach what the API holds, unless it stands among the
exceptions: those only the worker's paths of a service use.

The configuration page compares the API's settings with the worker's only for those both read; a
worker-only setting the API reads too would differ unseen."""

import dataclasses
import datetime
import decimal
import enum
import types
import zoneinfo
from typing import Any, Literal, get_args, get_origin

import pytest
from pydantic import SecretStr

from lekto.composition.api import api_context
from lekto.composition.container import Container, build_memory_container, build_services
from lekto.composition.settings import WORKER_ONLY, Settings, role_of
from tests import builders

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
    "pdf_separator_codes",  # pipeline (separate node)
    "pdf_timeout",  # pipeline (job lease)
    "pipeline_max_attempts",  # pipeline (retry of a node job)
    "pipeline_retry_delay",  # pipeline (retry of a node job)
    "search_chunk_size",  # indexing, pipeline (neighbours node)
    "search_max_chunks",  # indexing (sections of a document)
    "search_max_text",  # indexing (text of a document)
    "search_rebuild_timeout",  # indexing (job lease)
    "search_reconcile_interval",  # indexing (next reconciliation)
    "webhook_disable_after",  # webhook_delivery, webhooks (switching off after failures)
    "webhook_max_attempts",  # webhook_delivery, webhooks (attempts of a delivery)
    "webhook_retry_delay",  # webhook_delivery, webhooks (wait between attempts)
})  # fmt: skip

# A value other than the default for the settings whose default is none.
OTHER_THAN_NONE: dict[str, Any] = {
    "embedding_document_prefix": "passage",
    "llm_anthropic_effort": "medium",
    "llm_api_key": SecretStr("key"),
    "llm_base_url": "https://llm.example.com/v1",
    "llm_model": "model",
    "llm_seed": 1,
    "vision_anthropic_effort": "medium",
    "vision_api_key": SecretStr("key"),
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
    enum.Enum,
    SecretStr,
)
DEPTH = 8


def _state(obj: Any, adapters: set[int], seen: frozenset[int] = frozenset(), depth: int = 0) -> Any:
    """What `obj` holds, down to plain values; an adapter of the container counts by its type."""
    if isinstance(obj, PLAIN):
        return repr(obj)
    if id(obj) in adapters:
        return ("adapter", type(obj).__name__)
    if depth > DEPTH or id(obj) in seen:
        return ("seen", type(obj).__name__)
    seen = seen | {id(obj)}

    def inner(value: Any) -> Any:
        return _state(value, adapters, seen, depth + 1)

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


def _held_by_the_api(settings: Settings) -> dict[str, Any]:
    """What each service of the API context holds when built from `settings`. Not the
    configuration service: it holds every setting to show them."""
    container: Container = build_memory_container()
    adapters = {id(getattr(container, field.name)) for field in dataclasses.fields(container)}
    context = api_context(container, settings, build_services(container, settings))
    return {
        field.name: _state(getattr(context, field.name), adapters)
        for field in dataclasses.fields(context)
        if field.name != "configuration"
    }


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


def _reached(name: str, by_default: dict[str, Any]) -> list[str]:
    """The services of the API that hold another state when `name` is not at its default."""
    held = _held_by_the_api(builders.settings_of(**{name: _other_than_default(name)}))
    return sorted(service for service in by_default if held[service] != by_default[service])


@pytest.mark.parametrize("name", sorted(WORKER_ONLY - WORKER_PATHS_ONLY))
def test_a_worker_only_setting_reaches_no_service_of_the_api(
    name: str, by_default: dict[str, Any]
) -> None:
    assert _reached(name, by_default) == [], (
        f"{name} is read by the API: give it the role both, or name it in WORKER_PATHS_ONLY"
    )


@pytest.mark.parametrize("name", sorted(WORKER_PATHS_ONLY))
def test_an_exception_is_worker_only_and_reaches_a_service_of_the_api(
    name: str, by_default: dict[str, Any]
) -> None:
    assert role_of(name) == "worker", f"{name} is no worker-only setting: take it off the list"
    assert _reached(name, by_default), f"{name} reaches no service of the API: take it off the list"
