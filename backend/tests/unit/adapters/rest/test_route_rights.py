"""Every operation that needs a caller names the right an API token needs for it (`x-right`,
`.knowledge/plans/token-rights.md`); one without a mark would refuse every token."""

from typing import Any

from lekto.adapters.inbound.rest.auth import ANY, READS_KEY, RIGHT_KEY, SESSION
from lekto.composition.openapi import openapi_document
from lekto.core.domain.rights import ADMIN_RIGHTS, READ_RIGHTS, TokenRight

METHODS = ("get", "post", "put", "patch", "delete")
PREFIX = "/api/v1"


def _operations() -> dict[tuple[str, str], dict[str, Any]]:
    paths: dict[str, dict[str, Any]] = openapi_document()["paths"]  # type: ignore[assignment]
    return {
        (method.upper(), path.removeprefix(PREFIX)): operation
        for path, item in paths.items()
        for method, operation in item.items()
        if method in METHODS
    }


def test_every_operation_with_a_caller_names_its_right() -> None:
    allowed = {right.value for right in TokenRight if right not in ADMIN_RIGHTS} | {SESSION, ANY}
    operations = _operations()
    assert len(operations) > 150
    callers = {
        key: operation
        for key, operation in operations.items()
        if any({"session", "token"} & set(item) for item in operation.get("security", []))
    }
    assert len(callers) > 150
    unmarked = [
        key for key, operation in callers.items() if operation.get(RIGHT_KEY) not in allowed
    ]
    assert unmarked == []


WRITES_WITH_A_READ_RIGHT = {
    ("POST", "/documents/search/warm"): "loads the model of the embeddings for a search to "
    "come and stores nothing: whoever may search may get it ready",
    ("POST", "/rules/dates/sample"): "answers the document a trigger date reaches next among "
    "those the caller reads, stores nothing, and needs the right to read documents, not the "
    "one of its area",
}
"""The operations with a method that changes, not marked as reading, that need a read right
all the same, each with its reason."""


def test_no_writing_operation_needs_only_a_read_right() -> None:
    """A method other than GET that does not only read (`x-reads`) needs no right of
    `READ_RIGHTS`, besides the operations in `WRITES_WITH_A_READ_RIGHT`."""
    reads = {right.value for right in READ_RIGHTS}
    operations = _operations()
    writing = {
        key: operation
        for key, operation in operations.items()
        if key[0] != "GET" and not operation.get(READS_KEY)
    }
    assert len(writing) > 100
    with_a_read_right = {
        key for key, operation in writing.items() if operation.get(RIGHT_KEY) in reads
    }
    assert with_a_read_right == set(WRITES_WITH_A_READ_RIGHT)
    assert all(WRITES_WITH_A_READ_RIGHT.values())


def test_the_rights_follow_the_plan_where_an_area_does_not_say_it() -> None:
    marks = {key: operation.get(RIGHT_KEY) for key, operation in _operations().items()}
    assert marks["POST", "/documents"] == "documents:upload"
    assert marks["GET", "/documents"] == "documents:read"
    assert marks["PATCH", "/documents/{id}"] == "documents:write"
    assert marks["GET", "/documents/count"] == "documents:count"
    assert marks["GET", "/documents/sums"] == "documents:read"
    assert marks["GET", "/fields/{id}/values"] == "documents:read"
    assert marks["GET", "/inbox/summary"] == "documents:count"
    assert marks["GET", "/inbox"] == "documents:read"
    assert marks["POST", "/documents/search"] == "documents:read"
    assert marks["POST", "/documents/search/warm"] == "documents:read"
    assert marks["POST", "/documents/{id}/dry-run"] == "documents:read"
    assert marks["GET", "/events"] == "documents:read"
    assert marks["GET", "/search/status"] == "system:read"
    assert marks["POST", "/search/check"] == "system:read"
    assert marks["POST", "/search/reindex"] == "system:write"
    assert marks["GET", "/mailboxes"] == "system:read"
    assert marks["POST", "/mailboxes/{id}/fetch"] == "system:write"
    assert marks["POST", "/mail-rules/dry-run"] == "system:read"
    assert marks["GET", "/users"] == "spaces:read"
    assert marks["GET", "/users/{id}"] == "spaces:read"
    assert marks["PATCH", "/users/{id}"] == "system:write"
    assert marks["POST", "/webhooks"] == "webhooks:write"
    assert marks["POST", "/rules/{id}/apply/preview"] == "rules:read"
    assert marks["POST", "/rules/dates/sample"] == "documents:read"
    assert marks["POST", "/identifiers/open/search"] == "master_data:read"
    assert marks["GET", "/auth/me"] == ANY
    assert marks["POST", "/auth/tokens"] == SESSION
    assert marks["DELETE", "/users/{id}"] == SESSION


def test_only_numbers_of_no_document_need_the_counting_right() -> None:
    counting = {
        key
        for key, operation in _operations().items()
        if operation.get(RIGHT_KEY) == "documents:count"
    }
    assert counting == {
        ("GET", "/documents/count"),
        ("GET", "/documents/trash/count"),
        ("GET", "/fields/{id}/documents/count"),
        ("GET", "/inbox/summary"),
    }


def test_the_outlook_of_a_period_names_the_right_to_count_every_user() -> None:
    """The outlook of a retention period counts every user's documents: besides its area's
    right, the core asks an admin's token for `admin:count_all` (`test_retention.py`), and
    the operation says so."""
    operations = _operations()
    for path in ("/document-types/{id}/retention-outlook", "/tags/{id}/retention-outlook"):
        operation = operations["POST", path]
        assert operation[RIGHT_KEY] == "master_data:write"
        assert "`admin:count_all`" in operation["description"]
        assert "403" in operation["responses"]
