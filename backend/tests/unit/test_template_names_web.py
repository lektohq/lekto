"""The web UI offers a template the values the core gives it (`web/src/lib/templates/values.ts`
against `templates.NAMES`) and filters the renderer knows (`web/src/lib/templates/liquid.ts`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import re
from pathlib import Path

from lekto.adapters.outbound.liquid.renderer import LiquidTemplateRenderer
from lekto.core.domain.templates import EDITORS_ONLY, FACT_LIST, FACTS, FIELD, NAMES

VALUES = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "templates" / "values.ts"
LIQUID = VALUES.with_name("liquid.ts")
# What the web UI names apart from the list: a field by its key (`field.<key>`), the facts by
# their kinds (`factNames`).
NAMED_APART = {FIELD, FACTS, FACT_LIST}


def _list(source: str, declaration: str) -> list[str]:
    """The strings of `export const NAME … = [ 'a', 'b' ]`."""
    body = re.search(rf"export const {declaration}[^=]*= \[([^\]]*)\]", source, re.S)
    assert body, f"no list {declaration}"
    return re.findall(r"'(\w+)'", body.group(1))


def test_the_editor_offers_each_value_of_the_core() -> None:
    web = _list(VALUES.read_text(encoding="utf-8"), "TEMPLATE_NAMES")
    assert "title" in web  # the list is read
    assert sorted(web) == sorted(set(NAMES) - NAMED_APART)


def test_the_editor_holds_back_from_a_template_field_what_only_editors_see() -> None:
    web = _list(VALUES.read_text(encoding="utf-8"), "EDITORS_ONLY_NAMES")
    assert sorted(web) == sorted(EDITORS_ONLY)


def test_the_renderer_knows_each_filter_the_editor_offers() -> None:
    offered = re.findall(
        r"""\{ name: '(\w+)', insert: (["'])(.*?)\2 \}""", LIQUID.read_text(encoding="utf-8")
    )
    names = {name for name, _, _ in offered}
    assert {"date", "end_of", "json"} <= names  # the list is read
    renderer = LiquidTemplateRenderer(locale="de", currency="EUR")
    for _, _, insert in offered:
        renderer.check(f"{{{{ title | {insert} }}}}")
