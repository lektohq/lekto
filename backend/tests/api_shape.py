"""The shape of an OpenAPI document: what a client relies on, without the texts and examples that
only explain. `API_VERSION` rises with it
(`test_api_version`), and a released API kept in `web/api-history` stays the current one while it
is the same (`test_api_history`). The release compares pylekto's description of its API by it,
too (`.github/scripts/pylekto_api.py`, with the standard library alone).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import hashlib
import json
from typing import Any

TEXTS = frozenset({"description", "summary", "example", "examples", "title"})


def shape(value: Any, aside: frozenset[str] = TEXTS, *, names: bool = False) -> Any:
    """`value` without the keys `aside`, unless told otherwise those that only explain (texts,
    examples). The keys of `properties` are names of fields, kept all."""
    if isinstance(value, dict):
        return {
            key: shape(item, aside, names=key == "properties" and not names)
            for key, item in value.items()
            if names or key not in aside
        }
    if isinstance(value, list):
        return [shape(item, aside) for item in value]
    return value


def fingerprint(document: dict[str, Any]) -> str:
    """The SHA-256 of the document's shape, without `info` (its version and texts)."""
    bare = shape({key: item for key, item in document.items() if key != "info"})
    text = json.dumps(bare, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()
