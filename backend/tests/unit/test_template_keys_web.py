"""The web UI keys a field's name as the core does (`web/src/lib/folded-key.ts`): both sides
read the cases of `web/src/lib/template-key-cases.json`.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
from pathlib import Path

import pytest

from lekto.core.domain.fields import template_key

CASES = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "template-key-cases.json"
TABLE: list[dict[str, str]] = json.loads(CASES.read_text(encoding="utf-8"))


def test_the_table_is_read() -> None:
    assert len(TABLE) >= 10


@pytest.mark.parametrize(
    ("name", "key"), [pytest.param(case["name"], case["key"], id=case["key"]) for case in TABLE]
)
def test_the_core_keys_a_name_as_the_table_says(name: str, key: str) -> None:
    assert template_key(name) == key
