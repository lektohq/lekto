"""The OpenAPI document the web UI's client is generated from (`web/openapi.json`)."""

import re
from pathlib import Path
from typing import Any

from lekto.adapters.inbound.limits import MAX_SELECTED, in_words
from lekto.composition.openapi import main, render
from lekto.core.domain.inbox import DONE_PERIOD
from lekto.core.domain.rights import ADMIN_RIGHTS, ROLE_RIGHTS, TokenRight
from lekto.core.services.places import PLACES
from lekto.core.services.stream import LIMIT as STREAM_LIMIT
from tests.api import published_document
from tests.repository import ROOT

CHECKED_IN = ROOT / "web" / "openapi.json"
SECRET_NAMED = re.compile(r"token|secret|password|otpauth")
# Named like a secret, yet none a client must hide: the caller's own session token, how a
# document came in, the path of a file, a time.
NO_SECRETS = {
    ("InboxDoneOut", "via_token"),
    ("LogEntry", "via_token"),
    ("MailOAuthIn", "token_url"),
    ("MailOAuthOut", "token_url"),
    ("Me", "csrf_token"),
    ("SessionOut", "csrf_token"),
    ("SettingValueOut", "secret_file"),
    ("WebhookCreated", "previous_secret_valid_until"),
    ("WebhookOut", "previous_secret_valid_until"),
}


def test_the_web_ui_has_the_current_openapi_document() -> None:
    assert CHECKED_IN.read_text(encoding="utf-8") == render(published_document()), (
        "web/openapi.json is out of date: run `uv run python -m lekto.composition.openapi "
        "../web/openapi.json` in backend/, then `pnpm gen:api` in web/"
    )


def test_the_command_writes_the_document(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"
    assert main([str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render(published_document())


def test_the_command_refuses_extra_arguments() -> None:
    assert main(["a", "b"]) == 2


def test_the_descriptions_take_their_numbers_from_the_constants() -> None:
    """A limit changed in the code changes the text clients read: these are interpolated."""
    paths: Any = published_document()["paths"]
    ids = next(
        each for each in paths["/api/v1/documents"]["get"]["parameters"] if each["name"] == "ids"
    )
    assert ids["schema"]["anyOf"][0]["maxItems"] == MAX_SELECTED
    assert f"the last {DONE_PERIOD.days} days" in paths["/api/v1/inbox"]["get"]["description"]
    assert (
        f"the {STREAM_LIMIT} newest documents"
        in (paths["/api/v1/documents/stream"]["get"]["description"])
    )
    assert (
        f"at most {in_words(PLACES)}:"
        in (paths["/api/v1/identifiers/places/{kind}/{ref}"]["get"]["description"])
    )


def test_numbers_up_to_ten_are_written_as_words() -> None:
    assert [in_words(number) for number in (0, 5, 10, 11)] == ["zero", "five", "ten", "11"]


def test_the_published_document_tells_what_not_who_or_when() -> None:
    """docs.lekto.dev publishes the document: it tells no date of a decision, no issue and no
    note of the vault (`.knowledge/process/one-home-per-knowledge.md`)."""
    text = render(published_document())
    found = re.findall(r"\b\d{1,2}\.\d{1,2}\.20\d\d\b|issue #\d+|\.knowledge/", text)
    assert not found, found


def test_the_descriptions_name_only_rights_there_are() -> None:
    """A right renamed or taken out changes the texts that name it."""
    areas = "|".join(sorted({right.value.partition(":")[0] for right in TokenRight} | {"admin"}))
    text = render(published_document())
    named = set(re.findall(rf"`((?:{areas}):[a-z_]+)`", text))
    unknown = named - {right.value for right in TokenRight}
    assert not unknown, f"no rights (any more): {sorted(unknown)}"
    info: Any = published_document()["info"]
    lacks = {
        right.value
        for right in ADMIN_RIGHTS | ROLE_RIGHTS
        if f"`{right.value}`" not in info["description"]
    }
    assert not lacks, f"the description of the API lacks {sorted(lacks)}"


def _texts(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the text schemas a property may be, through `anyOf` and `oneOf`."""
    if schema.get("type") == "string":
        return [schema]
    return [
        text for key in ("anyOf", "oneOf") for part in schema.get(key, []) for text in _texts(part)
    ]


def test_every_text_named_like_a_secret_is_marked_as_a_password() -> None:
    """A text named like a secret is `format: password`, which clients keep out of their logs."""
    components: Any = published_document()["components"]
    schemas: dict[str, Any] = components["schemas"]
    unmarked = {
        (component, name)
        for component, schema in schemas.items()
        for name, field in schema.get("properties", {}).items()
        if SECRET_NAMED.search(name)
        and any(text.get("format") != "password" for text in _texts(field))
    }
    assert unmarked == NO_SECRETS
