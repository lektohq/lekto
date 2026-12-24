"""The web UI offers a template the values the core gives it (`web/src/lib/templates/values.ts`
against `templates.NAMES`) and filters the renderer knows (`web/src/lib/templates/liquid.ts`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import re
from pathlib import Path

from lekto.adapters.outbound.liquid.renderer import LiquidTemplateRenderer
from lekto.core.domain.templates import (
    EDITORS_ONLY,
    EVENT,
    EVENT_VALUES,
    FACT_LIST,
    FACTS,
    FIELD,
    GIROCODE_NAMES,
    NAMES,
    RULE,
    RULE_VALUES,
    STEPS,
    TASK,
    TASK_VALUES,
    TRIGGER,
    TRIGGER_VALUES,
    WEBHOOK_NAMES,
)

VALUES = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "templates" / "values.ts"
LIQUID = VALUES.with_name("liquid.ts")
# What the web UI names apart from the list: a field by its key (`field.<key>`), the facts by
# their kinds (`factNames`).
NAMED_APART = {FIELD, FACTS, FACT_LIST}


def _list(source: str, declaration: str) -> list[str]:
    """The strings of `const NAME … = [ 'a', 'b.c' ]`."""
    body = re.search(rf"^(?:export )?const {declaration}\b[^=]*= \[([^\]]*)\]", source, re.S | re.M)
    assert body, f"no list {declaration}"
    return re.findall(r"'([\w.]+)'", body.group(1))


def _below(name: str, values: tuple[str, ...]) -> set[str]:
    return {f"{name}.{value}" for value in values}


def test_the_editor_offers_each_value_of_the_core() -> None:
    web = _list(VALUES.read_text(encoding="utf-8"), "TEMPLATE_NAMES")
    assert "title" in web  # the list is read
    assert sorted(web) == sorted(set(NAMES) - NAMED_APART)


def test_the_editor_holds_back_from_a_template_field_what_only_editors_see() -> None:
    web = _list(VALUES.read_text(encoding="utf-8"), "EDITORS_ONLY_NAMES")
    assert sorted(web) == sorted(EDITORS_ONLY)


def test_the_editor_offers_each_value_of_a_webhook() -> None:
    web = _list(VALUES.read_text(encoding="utf-8"), "WEBHOOK_TEMPLATE_NAMES")
    below = {EVENT: EVENT_VALUES, RULE: RULE_VALUES, TASK: TASK_VALUES}
    # The answers of the steps are named by the rule itself (`stepNames`).
    alone = set(WEBHOOK_NAMES) - set(NAMES) - set(below) - {STEPS}
    assert sorted(web) == sorted(
        alone.union(*(_below(name, values) for name, values in below.items()))
    )


def test_the_editor_offers_each_value_of_a_date_and_of_a_girocode() -> None:
    source = VALUES.read_text(encoding="utf-8")
    assert set(_list(source, "TRIGGER_TEMPLATE_NAMES")) == _below(TRIGGER, TRIGGER_VALUES)
    assert sorted(_list(source, "GIROCODE_PARTS")) == sorted(GIROCODE_NAMES)


def test_the_renderer_knows_each_filter_the_editor_offers() -> None:
    offered = re.findall(
        r"""\{ name: '(\w+)', insert: (["'])(.*?)\2 \}""", LIQUID.read_text(encoding="utf-8")
    )
    names = {name for name, _, _ in offered}
    assert {"date", "end_of", "json"} <= names  # the list is read
    renderer = LiquidTemplateRenderer(locale="de", currency="EUR")
    for _, _, insert in offered:
        renderer.check(f"{{{{ title | {insert} }}}}")
