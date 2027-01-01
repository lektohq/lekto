"""Reasons with codes: every code has its English template, parameters must fit it,
and what was stored without codes reads as written."""

from collections.abc import Callable
from dataclasses import replace

import pytest

from lekto.core.domain.classification import FieldCheck
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers import IdentifierKind, normalise_identifier
from lekto.core.domain.identity import PASSWORD_MIN_LENGTH, check_new_password
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.pipeline import Outcome
from lekto.core.domain.reasons import (
    ACTIONS,
    KINDS,
    TEMPLATES,
    Action,
    Reason,
    ReasonCode,
    because,
    catalog,
    read_reason,
    reasons_from_json,
    text_of,
    typed_value,
    written,
)
from lekto.core.domain.webhooks import validate_url


def test_every_code_has_a_template_and_the_catalog_lists_it() -> None:
    assert set(TEMPLATES) == set(ReasonCode)
    listed = catalog()
    assert set(listed) == {code.value for code in ReasonCode}
    assert listed["contact_not_in_text"] == {"contact": "text"}
    assert listed["signals_disagree"] == {"names": "names"}
    assert listed["page_poorly_read"] == {"page": "number", "share": "percent"}
    assert {kind for params in listed.values() for kind in params.values()} <= set(KINDS.values())


AS_IT_IS = {
    # Names of things, people, models and files.
    *("contact", "document", "field", "label", "model", "name", "other", "parent", "provider"),
    *("rule", "sender", "space", "subject", "tag", "title", "topic", "type", "user", "username"),
    "webhook",
    # What somebody, a file or a model wrote.
    *("alias", "at", "colour", "currency", "holder", "icon", "pattern", "section", "setting"),
    *("text", "value"),
    # Where something lies, and by what it is known.
    *("endpoint", "file", "folder", "header", "host", "id", "key", "own", "pages", "path", "poor"),
    # What another program said.
    *("detail", "error", "reason"),
}
KIND_UNKNOWN = {
    "fact_kind_unknown",
    "rule_fact_kind_gone",
    "rule_fact_role_gone",
    "rule_template_fact_kind_gone",
    "webhook_template_fact_kind_gone",
}


def test_what_a_client_writes_in_its_words_has_a_kind() -> None:
    """A code, a size or a day given as text would stand in the UI as the API sends it
    (`manage:contacts`, `104857600`): it gets a kind of its own (`KINDS`). Text is only what
    stands as it is; a `kind` only where Lekto does not know it."""
    as_text = {
        (code, name)
        for code, params in catalog().items()
        for name, kind in params.items()
        if kind == "text"
    }
    assert {code for code, name in as_text if name == "kind"} == KIND_UNKNOWN
    assert {name for _, name in as_text} - {"kind"} == AS_IT_IS


def test_every_action_has_its_words() -> None:
    assert set(ACTIONS) == set(Action)


def test_the_parameters_must_fit_the_template() -> None:
    with pytest.raises(ValidationError, match="expected \\['contact'\\]"):
        because(ReasonCode.CONTACT_NOT_IN_TEXT)
    with pytest.raises(ValidationError, match="parameters \\['extra'\\]"):
        because(ReasonCode.CONTACT_NONE, extra="x")


def test_the_english_text_writes_each_kind() -> None:
    assert because(ReasonCode.TEMPLATE_UNREADABLE, value="n/a", type="amount").text == (
        "'n/a' cannot be read as an amount"
    )
    assert because(ReasonCode.SIGNALS_DISAGREE, names=["A", "B"]).text == (
        "the signals disagree: 'A' or 'B'"
    )
    assert because(ReasonCode.PAGE_POORLY_READ, page=2, share=0.1834).text == (
        "page 2 was poorly read (18% of its words unsure)"
    )
    assert because(ReasonCode.DATE_IMPLAUSIBLE, date="1899-12-31").text == (
        "1899-12-31 is not plausible"
    )
    assert because(ReasonCode.UPLOAD_TOO_LARGE, max=104857600).text == (
        "the file is larger than 104857600 bytes"
    )
    assert because(ReasonCode.FILE_TYPE_UNSUPPORTED, types=["application/pdf"]).text == (
        "unsupported file type; supported: 'application/pdf'"
    )
    assert because(ReasonCode.VALUE_INVALID, value="n/a", field="Total", type="number").text == (
        "'n/a' is not a valid value of 'Total' (a number)"
    )
    # A value with its type reads as its English text.
    day = typed_value("date", "2026-03-31", "2026-03-31")
    assert because(ReasonCode.MODEL_VALUE_OTHER, value=day).text == (
        "the model set another value (2026-03-31)"
    )
    values: list[JsonValue] = [{"rule": "Paid", "value": True}, {"rule": "Open", "value": None}]
    assert because(ReasonCode.RULES_DISAGREE, values=values).text == (
        "rules set different values ('Paid': yes, 'Open': none)"
    )
    assert because(
        ReasonCode.SPACE_WIDENS_NEEDS_CONFIRMED, space="Family", fields=["contact"]
    ).text == (
        "files into the space 'Family', where more people see it or more of it, only with a "
        "confirmed contact"
    )


def test_the_vision_model_s_reasons_read_for_one_page_as_for_several() -> None:
    model = {"model": "fake-vlm", "endpoint": "vlm.example:443"}
    assert because(ReasonCode.VISION_READ_PRIMARY, **model, pages="1").text == (
        "the vision language model fake-vlm (vlm.example:443) read in Tesseract's place, as set "
        "for every scan (page 1)"
    )
    assert because(ReasonCode.VISION_READ_NO_TEXT, **model, pages="1, 2").text == (
        "Tesseract recognised no text: the vision language model fake-vlm (vlm.example:443) "
        "read again (page 1, 2)"
    )
    assert because(ReasonCode.VISION_READ_POOR, **model, pages="1, 2", poor="2").text == (
        "Tesseract read poorly (page 2): the vision language model fake-vlm (vlm.example:443) "
        "read again (page 1, 2)"
    )
    # The count is of words, of an IBAN whose check sum fails too: not only of numbers.
    assert because(ReasonCode.VISION_DISPUTED, numbers=6).text == (
        "words of the vision language model count as unsure, where Tesseract read a number "
        "otherwise or the check sum of an IBAN fails: 6"
    )
    assert because(ReasonCode.VISION_OMITTED, numbers=2, pages="1, 3").text == (
        "numbers Tesseract read are missing in the text of the vision language model (page 1, 3): 2"
    )


def test_a_reason_names_the_field_it_is_about_and_the_rule_it_comes_from() -> None:
    reason = because(ReasonCode.AMOUNT_NOT_IN_TEXT).about("Amount")
    assert reason.text == "'Amount': the amount does not appear in the text"
    assert written("look at it").by_rule("Check").text == "rule 'Check': look at it"
    assert text_of([reason, because(ReasonCode.QUOTE_MISSING)]) == (
        "'Amount': the amount does not appear in the text; no quoted passage"
    )
    assert text_of([]) is None


def test_a_reason_survives_json() -> None:
    reason = because(ReasonCode.SENDER_ONLY_SIMILAR, sender="Stadtwerk", contact="Stadtwerke")
    for item in (reason, reason.about("Amount"), written("x").by_rule("R")):
        assert Reason.from_json(item.to_json()) == item
    assert reason.to_json() == {
        "code": "sender_only_similar",
        "params": {"sender": "Stadtwerk", "contact": "Stadtwerke"},
    }


def test_reasons_without_codes_or_of_a_newer_version_read_as_written() -> None:
    assert reasons_from_json(None, "old text") == (written("old text"),)
    assert reasons_from_json([{"code": "from_the_future", "params": {}}], "new text") == (
        written("new text"),
    )
    assert reasons_from_json(None, None) == ()
    with pytest.raises(ValidationError, match="unknown reason code"):
        Reason.from_json({"code": "from_the_future", "params": {}})


NEWER = "code_of_a_newer_version"


def test_a_stored_reason_this_version_cannot_read_is_as_written_or_names_its_code() -> None:
    reason = because(ReasonCode.MAIL_RULE_UNREADABLE, detail="x")
    about = replace(reason, subject="scan.pdf", rule="Audit", field="amount")
    assert read_reason(about.to_json(), "a text") == about
    newer = {**about.to_json(), "code": NEWER}
    assert read_reason(newer, "a text") == written("a text")
    named = written(f"a reason this version of Lekto cannot read: {NEWER}")
    assert read_reason(newer) == replace(named, subject="scan.pdf", rule="Audit", field="amount")
    assert read_reason(newer, "") == read_reason(newer)


@pytest.mark.parametrize("value", ["text", 7, [], {}, {"code": None}, {"code": NEWER, "params": 1}])
def test_whatever_is_stored_as_a_reason_is_read_as_one(value: JsonValue) -> None:
    assert read_reason(value).code is ReasonCode.TEXT
    assert read_reason(value, "a text") == written("a text")


def test_a_field_check_stores_its_reasons_beside_the_english_text() -> None:
    check = FieldCheck(
        field="contact",
        outcome=Outcome.UNCERTAIN,
        confidence=0.5,
        reasons=(because(ReasonCode.CONTACT_NOT_IN_TEXT, contact="Stadtwerke"),),
    )
    stored = check.to_json()
    assert stored["reason"] == "the contact 'Stadtwerke' does not appear in the text"
    assert stored["reasons"] == [
        {"code": "contact_not_in_text", "params": {"contact": "Stadtwerke"}}
    ]
    assert FieldCheck.from_json(stored) == check
    # A check stored before reasons had codes keeps its text.
    old = FieldCheck.from_json({**stored, "reasons": None, "reason": "'X' is similar"})
    assert old.reasons == (written("'X' is similar"),) and old.reason == "'X' is similar"


@pytest.mark.parametrize(
    ("check", "code", "params", "text"),
    [
        (
            lambda: normalise_identifier(IdentifierKind.IBAN, "DE00 1234"),
            ReasonCode.NOT_IBAN,
            {"value": "DE00 1234"},
            "'DE00 1234' is not a valid IBAN",
        ),
        (
            lambda: normalise_identifier(IdentifierKind.CUSTOMER_NUMBER, "A12"),
            ReasonCode.NOT_CUSTOMER_NUMBER,
            {"value": "A12", "min": 4, "max": 30},
            "'A12' is no customer number (4 to 30 letters and digits, one a digit)",
        ),
        (
            lambda: normalise_identifier(IdentifierKind.PERSONNEL_NUMBER, "ABC"),
            ReasonCode.NOT_PERSONNEL_NUMBER,
            {"value": "ABC", "min": 3, "max": 30},
            "'ABC' is no personnel number (3 to 30 letters and digits, one a digit)",
        ),
        (
            lambda: check_new_password("short", "john"),
            ReasonCode.PASSWORD_TOO_SHORT,
            {"min": PASSWORD_MIN_LENGTH},
            f"the password must have at least {PASSWORD_MIN_LENGTH} characters",
        ),
        (
            lambda: validate_url("ftp://example.org/hook"),
            ReasonCode.URL_SCHEME,
            {},
            "the URL must start with http:// or https://",
        ),
    ],
)
def test_a_value_check_a_person_meets_refuses_with_its_code(
    check: Callable[[], object], code: ReasonCode, params: dict[str, JsonValue], text: str
) -> None:
    with pytest.raises(ValidationError) as caught:
        check()
    assert caught.value.reason == because(code, **params)
    assert str(caught.value) == text
