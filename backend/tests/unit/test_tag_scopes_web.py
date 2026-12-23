"""The web UI has the rules of each scope of tags as the core does
(`web/src/lib/tag-scopes.json`, which `tag-scopes.test.ts` holds the web UI's table to).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
from pathlib import Path

from lekto.core.domain.master_data import RETENTION_SCOPES, TagScope

RULES = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "tag-scopes.json"


def test_the_web_ui_has_the_rules_of_each_scope() -> None:
    assert json.loads(RULES.read_text(encoding="utf-8")) == {
        scope.value: {
            "group": scope.is_group,
            "shown": scope.shown,
            "retention": scope in RETENTION_SCOPES,
        }
        for scope in TagScope
    }
