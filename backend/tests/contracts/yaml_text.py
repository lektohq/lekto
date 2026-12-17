"""Contract suite for the `YamlText` port: YAML of presets, read with lines, written back."""

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.yaml_text import MAX_PARTS, YamlText

PRESET = """\
document_types:
  - name: Rechnung
    description: Forderung für eine Lieferung oder Leistung
    title_pattern: "{{ contact }} - Rechnung {{ field.rechnungsnummer }}"
    groups: [Finanzen]
    retention: {period: 10 years}
fields:
  - name: Antwort
    data_type: choice
    choices: [yes, no, on, off]
    position: 3
    required: true
    rate: 0.5
    since: 2026-12-17
    template: null
"""


def _line(yaml_text: YamlText, text: str) -> int:
    with pytest.raises(ValidationError) as raised:
        yaml_text.load(text)
    assert raised.value.reason.code is ReasonCode.PRESET_YAML_UNREADABLE
    line = raised.value.reason.params["line"]
    assert isinstance(line, int)
    return line


class YamlTextContract:
    """Needs the fixture `yaml_text`."""

    def test_reads_json_values_with_their_lines(self, yaml_text: YamlText) -> None:
        document = yaml_text.load(PRESET)
        assert document.data == {
            "document_types": [
                {
                    "name": "Rechnung",
                    "description": "Forderung für eine Lieferung oder Leistung",
                    "title_pattern": "{{ contact }} - Rechnung {{ field.rechnungsnummer }}",
                    "groups": ["Finanzen"],
                    "retention": {"period": "10 years"},
                }
            ],
            "fields": [
                {
                    "name": "Antwort",
                    "data_type": "choice",
                    "choices": ["yes", "no", "on", "off"],
                    "position": 3,
                    "required": True,
                    "rate": 0.5,
                    "since": "2026-12-17",
                    "template": None,
                }
            ],
        }
        assert document.line(("document_types", 0)) == 2
        assert document.line(("document_types", 0, "groups", 0)) == 5
        assert document.line(("fields", 0, "since")) == 14
        assert document.line(("fields", 0, "unknown")) == 8

    def test_an_empty_text_is_null(self, yaml_text: YamlText) -> None:
        assert yaml_text.load("").data is None
        assert yaml_text.load("# only a comment\n").data is None

    def test_aliases_stand_for_their_anchor(self, yaml_text: YamlText) -> None:
        document = yaml_text.load("a: &x {name: Betrag}\nb: *x\nc: {<<: *x, more: 1}\n")
        assert document.data == {
            "a": {"name": "Betrag"},
            "b": {"name": "Betrag"},
            "c": {"name": "Betrag", "more": 1},
        }

    @pytest.mark.parametrize(
        ("text", "line"),
        [
            ("a: 1\nb: [1, 2\n", 3),
            ("a: 1\n---\nb: 2\n", 2),
            ("a: 1\n? [1]\n: x\n", 2),
            ("a: 1\nb: !!binary aGVsbG8=\n", 2),
            ("a: !!python/object/apply:os.system [ls]\n", 1),
            ("a: 1\nb: .inf\n", 2),
            ("a: 1\na: 2\n", 2),
            ("a: &a [*a]\n", 1),
            ("[" * 5000, 1),
        ],
        ids=[
            "unreadable",
            "two documents",
            "key no text",
            "binary",
            "language object",
            "infinite",
            "key twice",
            "alias in itself",
            "too deep",
        ],
    )
    def test_refuses_with_the_line(self, yaml_text: YamlText, text: str, line: int) -> None:
        assert _line(yaml_text, text) == line

    def test_counts_aliases_each_time_they_stand(self, yaml_text: YamlText) -> None:
        width = 100
        levels = ["a0: &a0 [" + ", ".join(["x"] * width) + "]"]
        levels += [f"a{n}: &a{n} [" + ", ".join([f"*a{n - 1}"] * width) + "]" for n in range(1, 4)]
        assert width**4 > MAX_PARTS
        _line(yaml_text, "\n".join(levels) + "\n")

    def test_writes_what_it_reads_back(self, yaml_text: YamlText) -> None:
        data = yaml_text.load(PRESET).data
        text = yaml_text.dump(data)
        assert yaml_text.load(text).data == data
        assert "Forderung für" in text
        assert "  - name: Rechnung\n" in text

    def test_writes_text_that_reads_otherwise_quoted(self, yaml_text: YamlText) -> None:
        choices: list[JsonValue] = ["yes", "no", "true", "1", "2026-12-17", "null", "{{ x }}", ""]
        data: JsonValue = {"choices": choices}
        assert yaml_text.load(yaml_text.dump(data)).data == data
