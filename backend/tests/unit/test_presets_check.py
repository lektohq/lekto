"""`lekto presets check DIR`: each problem of the preset files below a folder with its file and
line, status 1 if there is one."""

from pathlib import Path

import pytest

from lekto.adapters.outbound.pyyaml.text import PyYamlText
from lekto.composition.__main__ import main
from lekto.composition.presets_check import check_presets
from tests.builders import TEMPLATES

TYPE = """\
document_types:
  - name: Invoice
    groups: [Money]
tags:
  - name: Money
    scope: document_type
"""
RULE = """\
rules:
  - name: Tax notice
    conditions:
      all:
        - field: contact
          op: is
          value: Tax office
    actions:
      - type: add_tags
        tags: [Taxes]
    colour: red
"""
PLACEHOLDERS = """\
rules:
  - name: Tax notice
    scope: space
    space: Office
    conditions:
      all:
        - {field: contact, op: is, value: Tax office}
        - {field: mail_mailbox, op: is, value: Household}
        - {field: folder, op: is, value: Scans}
    actions:
      - {type: notify, recipients: users, users: [dora], title: Look}
      - {type: set_title, template: "{{ contact }}"}
"""


def _write(directory: Path, files: dict[str, str | bytes]) -> Path:
    for name, content in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return directory


def test_presets_that_hold_what_they_name_are_fine(tmp_path: Path) -> None:
    _write(tmp_path, {"document-types/en/invoice.yaml": TYPE, ".github/workflow.yaml": "on: ["})
    assert check_presets(tmp_path, PyYamlText(), TEMPLATES) == []


def test_each_problem_names_its_file_and_line(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "rules/en/tax.yaml": RULE,
            "rules/en/broken.yaml": "rules:\n  - name: [\n",
            "rules/fr/tax.yaml": RULE.replace("    colour: red\n", "").replace("[Taxes]", "[]"),
            "fields/en/types.yaml": TYPE,
            "tags/en/latin1.yaml": "tags:\n  - name: Gebühren\n".encode("latin-1"),
            "tags/en/rose.yaml": "tags:\n  - name: Rose\n    color: rose\n",
            "document-types/en/dated.yaml": (
                "document_types:\n  - name: Invoice\n"
                "    title_pattern: '{{ field.due }}'\n  - name: Receipt\n"
                "fields:\n  - name: Due\n    data_type: date\n    document_types: [Receipt]\n"
            ),
            "document-types/en/titled.yaml": (
                "document_types:\n  - name: Invoice\n"
                "    title_pattern: '{{ field.number }}'\n"
                "  - name: Receipt\n    title_pattern: '{{ contact | }}'\n"
            ),
        },
    )
    problems = check_presets(tmp_path, PyYamlText(), TEMPLATES)
    broken = [problem for problem in problems if problem.startswith("rules/en/broken.yaml")]
    assert [problem.split(": ")[0] for problem in broken] == ["rules/en/broken.yaml:3"]
    assert [problem for problem in problems if problem not in broken] == [
        "document-types/en/dated.yaml:3: the document type 'Invoice' writes field.due in "
        "'title_pattern', and the field 'Due' is not one of its",
        "document-types/en/titled.yaml:3: the document type 'Invoice' writes field.number in "
        "'title_pattern', and the preset holds no field of that key",
        "document-types/en/titled.yaml:5: 'title_pattern': invalid template: missing or malformed "
        "filter name (line 1, column 13)",
        "fields/en/types.yaml:1: the file holds nothing of 'fields'",
        "rules/en/tax.yaml:2: the rule 'Tax notice' names the document tag 'Taxes', which the "
        "preset does not hold",
        "rules/en/tax.yaml:11: 'colour' is no setting of a rule; not taken",
        "rules/fr/tax.yaml:1: expected <kind>/<language>/<name>.yaml: kind one of "
        "document-types, fields, lenses, rules, tags, webhooks, language one of de, en",
        "rules/fr/tax.yaml:2: the rule 'Tax notice' cannot be taken: actions[0]: give at least "
        "one tag",
        "tags/en/latin1.yaml:1: not in UTF-8",
        "tags/en/rose.yaml:3: 'color': 'rose' is no colour: one of the palette or #rrggbb; not "
        "taken",
    ], problems


def test_a_thing_an_import_would_not_take_is_a_problem(tmp_path: Path) -> None:
    """Each preset is imported on trial into an empty Lekto that has its placeholders."""
    _write(
        tmp_path,
        {
            "fields/en/state.yaml": (
                "fields:\n  - name: State\n    data_type: choice\n"
                "  - name: Typo\n    data_type: chioce\n"
            ),
            "document-types/en/invoice.yaml": (
                "document_types:\n  - name: Invoice\n    title_pattern: '{{ nonsense }}'\n"
            ),
            "lenses/en/due.yaml": (
                "fields:\n  - name: Due\n    data_type: text\n"
                "lenses:\n  - name: Due soon\n    due_field: Due\n"
            ),
            "rules/en/tax.yaml": PLACEHOLDERS.replace("{{ contact }}", "{{ nonsense }}"),
            "webhooks/en/chat.yaml": "webhooks:\n  - name: Chat\n    body: template\n",
        },
    )
    problems = check_presets(tmp_path, PyYamlText(), TEMPLATES)
    assert [problem.split("; ")[0] for problem in problems] == [
        "document-types/en/invoice.yaml:3: 'title_pattern': the title pattern uses nonsense, "
        "which a template of 'Invoice' does not know (fields: field.<key> of those that apply to "
        "the type)",
        "fields/en/state.yaml:2: the field 'State' cannot be taken: a choice field needs at least "
        "one choice",
        "fields/en/state.yaml:5: 'data_type': data_type: one of text, number, amount, date, "
        "boolean, choice, link, period, not 'chioce'",
        "lenses/en/due.yaml:5: the lens 'Due soon' cannot be taken: due_field_id: not a date field",
        "rules/en/tax.yaml:2: the rule 'Tax notice' cannot be taken: actions[1]: unknown value "
        "nonsense",
        "webhooks/en/chat.yaml:2: the webhook 'Chat' cannot be taken: the body 'template' needs a "
        "template",
    ], problems


def test_what_names_every_kind_of_placeholder_is_tried_and_fine(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "rules/en/tax.yaml": PLACEHOLDERS,
            # A name no contact can have: what names it is not tried.
            "rules/de/tax.yaml": PLACEHOLDERS.replace("Tax office", "x" * 1000),
        },
    )
    assert check_presets(tmp_path, PyYamlText(), TEMPLATES) == []


def test_the_command_prints_the_problems_and_ends_with_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, {"rules/en/tax.yaml": RULE})
    assert main(["presets", "check", str(tmp_path)]) == 1
    assert "rules/en/tax.yaml:11: 'colour' is no setting of a rule" in capsys.readouterr().out
    fine = _write(tmp_path / "fine", {"document-types/de/rechnung.yaml": TYPE})
    assert main(["presets", "check", str(fine)]) == 0
    assert main(["presets", "check", str(tmp_path / "none")]) == 1
    assert "no folder" in capsys.readouterr().err
