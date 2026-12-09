"""The web UI offers each condition the comparisons the core takes (`web/src/lib/rules/model.ts`,
`web/src/lib/mail-traits.ts`, `web/src/lib/folder-fields.ts`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import re
from pathlib import Path

from lekto.core.domain.rules import (
    _FIELD_OPERATORS,  # the table the core checks a condition against
    FIELD_TYPE_OPERATORS,
    ConditionField,
)

WEB = Path(__file__).resolve().parents[3] / "web" / "src" / "lib"


def _constants(source: str) -> dict[str, list[str]]:
    """`const NAME: readonly Operator[] = ['is', ...];` by name."""
    found = re.findall(r"^const (\w+): readonly \w+\[\] = \[([^\]]*)\];", source, re.M)
    return {name: re.findall(r"'(\w+)'", items) for name, items in found}


def _record(source: str, name: str, known: dict[str, list[str]]) -> dict[str, set[str]]:
    """The entries of `export const NAME: Record<…> = { key: value, … };`, each value a list of
    operators, a constant of the file or another table's entry (`MAIL_FIELD_OPERATORS.sender`,
    `FOLDER_FIELD_OPERATORS.subfolder`)."""
    body = re.search(rf"export const {name}: Record<[^=]*= \{{(.*?)\n\}};", source, re.S)
    assert body, f"no table {name}"
    table: dict[str, set[str]] = {}
    for key, value in re.findall(r"^\t(\w+): (.+?),?$", body.group(1), re.M):
        if value.startswith("["):
            table[key] = set(re.findall(r"'(\w+)'", value))
        else:
            table[key] = set(known[value])
    return table


def _shared(file: str, name: str) -> dict[str, list[str]]:
    """The entries of another file's table, as `model.ts` names them (`NAME.field`)."""
    source = (WEB / file).read_text(encoding="utf-8")
    table = _record(source, name, _constants(source))
    return {f"{name}.{field}": sorted(ops) for field, ops in table.items()}


def _web_tables() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    model = (WEB / "rules" / "model.ts").read_text(encoding="utf-8")
    known = (
        _constants(model)
        | _shared("mail-traits.ts", "MAIL_FIELD_OPERATORS")
        | _shared("folder-fields.ts", "FOLDER_FIELD_OPERATORS")
    )
    return (
        _record(model, "CONDITION_FIELD_OPERATORS", known),
        _record(model, "FIELD_TYPE_OPERATORS", known),
    )


def test_each_condition_offers_the_comparisons_of_the_core() -> None:
    fields, _ = _web_tables()
    core = {
        field.value: {op.value for op in ops}
        for field, ops in _FIELD_OPERATORS.items()
        if field is not ConditionField.FIELD
    }
    assert {"contact", "mail_subject", "folder_filename"} <= fields.keys()  # the table is read
    assert fields == core


def test_a_custom_field_offers_the_comparisons_of_its_type() -> None:
    _, types = _web_tables()
    core = {kind.value: {op.value for op in ops} for kind, ops in FIELD_TYPE_OPERATORS.items()}
    assert "period" in types  # the table is read
    assert types == core
