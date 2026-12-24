"""What a tool returns: its result as compact JSON, the text a client hands the model.

The text has no indentation and no key whose value is null or empty, at any depth (an absent
key means "none", the instructions say so: no tags, no hits, no further page).
"""

from typing import Any

from pydantic import BaseModel

from lekto.core.domain.json_value import compact_json


def compact(result: BaseModel) -> str:
    return compact_json(_pruned(result.model_dump(mode="json")))


def _pruned(value: Any) -> Any:
    if isinstance(value, dict):
        pruned = {key: _pruned(item) for key, item in value.items()}
        return {key: item for key, item in pruned.items() if not _empty(item)}
    if isinstance(value, list):
        return [_pruned(item) for item in value]
    return value


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, dict | list | str) and not value)
