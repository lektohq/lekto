"""The routes of the two intake channels, mail and folder (`/mailboxes`, `/mail-rules`,
`/intake-folders`, `/folder-rules`), and of the spaces their rules file into
(`/intake-spaces`): who holds `manage:intake` may use each, a user without it
gets 403 from each, the log of each keeps as many records as its domain says, and a rule of each
goes to another person by a patch."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from lekto.adapters.inbound.rest import PREFIX
from lekto.composition.openapi import openapi_document
from lekto.core.domain.folder_intake import KEPT_RECORDS as FOLDER_KEPT
from lekto.core.domain.mail_intake import KEPT_RECORDS as MAIL_KEPT
from lekto.core.domain.users import User
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post

PREFIXES = ("/mailboxes", "/mail-rules", "/intake-folders", "/folder-rules", "/intake-spaces")
METHODS = ("get", "post", "put", "patch", "delete")

MAILBOX = {
    "name": "Household",
    "host": "imap.example.test",
    "port": 993,
    "security": "tls",
    "username": "household@example.test",
    "password": "app-password",
}
FOLDER = {"name": "Scanner", "path": "/inbox"}


@dataclass(frozen=True)
class Scene:
    """What a case's request names: a channel and a rule of it, and who may use them."""

    admin: User
    channel: str
    rule: str
    rule_body: dict[str, Any]


type Body = Callable[[Scene], dict[str, Any] | None]


@dataclass(frozen=True)
class Case:
    """One route: its method and path as the OpenAPI names them, the thing `{id}` stands for
    (`channel` or `rule`), the body it needs, and the status an admin gets."""

    method: str
    path: str
    target: str
    body: Body
    admin_status: int = 200

    def url(self, scene: Scene) -> str:
        named = scene.rule if self.target == "rule" else scene.channel
        return f"{PREFIX}{self.path.replace('{id}', named)}"

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


def _none(scene: Scene) -> None:
    return None


def _rule_body(scene: Scene) -> dict[str, Any]:
    return scene.rule_body


def _renamed(scene: Scene) -> dict[str, Any]:
    return {"name": "Renamed"}


def _another(body: dict[str, Any]) -> Body:
    return lambda scene: body


def _path_check(scene: Scene) -> dict[str, Any]:
    return {"path": "/elsewhere"}


def _connection(scene: Scene) -> dict[str, Any]:
    return {key: MAILBOX[key] for key in ("host", "port", "security", "username", "password")}


CASES = (
    Case("GET", "/mailboxes", "channel", _none),
    Case("POST", "/mailboxes", "channel", _another({**MAILBOX, "name": "Second"}), 201),
    Case("POST", "/mailboxes/test", "channel", _connection),
    Case("POST", "/mailboxes/{id}/fetch", "channel", _none, 202),
    Case("GET", "/mailboxes/oauth", "channel", _none),
    Case("GET", "/mailboxes/{id}/mails", "channel", _none),
    Case("GET", "/mailboxes/{id}/mails/summary", "channel", _none),
    Case("GET", "/mailboxes/{id}", "channel", _none),
    Case("PATCH", "/mailboxes/{id}", "channel", _renamed),
    Case("DELETE", "/mailboxes/{id}", "channel", _none, 204),
    Case("GET", "/mail-rules", "rule", _none),
    Case("POST", "/mail-rules", "rule", _rule_body, 201),
    Case("POST", "/mail-rules/dry-run", "rule", _rule_body),
    Case("GET", "/mail-rules/{id}", "rule", _none),
    Case("PATCH", "/mail-rules/{id}", "rule", _renamed),
    Case("DELETE", "/mail-rules/{id}", "rule", _none, 204),
    Case("GET", "/intake-folders", "channel", _none),
    Case("POST", "/intake-folders", "channel", _another({"name": "Second", "path": "/other"}), 201),
    Case("POST", "/intake-folders/check", "channel", _path_check),
    Case("POST", "/intake-folders/{id}/scan", "channel", _none, 202),
    Case("GET", "/intake-folders/{id}/files", "channel", _none),
    Case("GET", "/intake-folders/{id}/files/summary", "channel", _none),
    Case("GET", "/intake-folders/{id}", "channel", _none),
    Case("PATCH", "/intake-folders/{id}", "channel", _renamed),
    Case("DELETE", "/intake-folders/{id}", "channel", _none, 204),
    Case("GET", "/folder-rules", "rule", _none),
    Case("POST", "/folder-rules", "rule", _rule_body, 201),
    Case("POST", "/folder-rules/dry-run", "rule", _rule_body),
    Case("GET", "/folder-rules/{id}", "rule", _none),
    Case("PATCH", "/folder-rules/{id}", "rule", _renamed),
    Case("DELETE", "/folder-rules/{id}", "rule", _none, 204),
    Case("GET", "/intake-spaces", "rule", _none),
)

WITH_A_BROWSER = {("POST", "/mailboxes/{id}/oauth/sign-in"), ("GET", "/mailboxes/oauth/callback")}
"""Asked in a session or by a provider's page, not with a token: `test_mail_sign_in.py`."""


async def _scene(api: Api, case: Case) -> Scene:
    """A channel and a rule of the case's kind, made as an admin."""
    admin = await api.admin()
    headers = auth(admin)
    if case.path.startswith(("/mailboxes", "/mail-rules")):
        channel = (await post(api, "/mailboxes", MAILBOX, headers))["id"]
        rule_body: dict[str, Any] = {
            "mailbox_id": channel,
            "name": "Invoices",
            "user_id": str(admin.id),
        }
        rule = (await post(api, "/mail-rules", rule_body, headers))["id"]
    else:
        channel = (await post(api, "/intake-folders", FOLDER, headers))["id"]
        rule_body = {"folder_id": channel, "name": "Post", "user_id": str(admin.id)}
        rule = (await post(api, "/folder-rules", rule_body, headers))["id"]
    # The body of a rule to create or try carries another name than the rule made above.
    return Scene(admin, channel, rule, {**rule_body, "name": "Another"})


async def _request(api: Api, case: Case, scene: Scene, caller: User) -> int:
    answer = await api.client.request(
        case.method, case.url(scene), json=case.body(scene), headers=auth(caller)
    )
    return answer.status_code


@pytest.mark.parametrize("case", CASES, ids=str)
async def test_a_user_without_the_right_is_refused_by_every_route(api: Api, case: Case) -> None:
    scene = await _scene(api, case)
    user = await api.user()
    assert await _request(api, case, scene, user) == 403


@pytest.mark.parametrize("case", CASES, ids=str)
async def test_an_admin_is_answered_by_every_route(api: Api, case: Case) -> None:
    scene = await _scene(api, case)
    assert await _request(api, case, scene, scene.admin) == case.admin_status


@pytest.mark.parametrize(
    ("channel", "path", "kept"),
    [
        ("mailbox", "/mailboxes/{id}/mails/summary", MAIL_KEPT),
        ("folder", "/intake-folders/{id}/files/summary", FOLDER_KEPT),
    ],
)
async def test_the_summary_of_a_log_says_how_many_records_it_keeps(
    api: Api, channel: str, path: str, kept: int
) -> None:
    admin = await api.admin()
    if channel == "mailbox":
        created = await post(api, "/mailboxes", MAILBOX, auth(admin))
    else:
        created = await post(api, "/intake-folders", FOLDER, auth(admin))
    answer = await api.client.get(
        f"{PREFIX}{path.replace('{id}', created['id'])}", headers=auth(admin)
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["kept"] == kept


@pytest.mark.parametrize("path", ["/mail-rules", "/folder-rules"])
async def test_a_patch_gives_a_rule_to_another_person(api: Api, path: str) -> None:
    scene = await _scene(api, next(case for case in CASES if case.path == path))
    other = await api.user()
    answer = await api.client.patch(
        f"{PREFIX}{path}/{scene.rule}", json={"user_id": str(other.id)}, headers=auth(scene.admin)
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["user_id"] == str(other.id)


def test_every_route_of_the_channels_has_a_case() -> None:
    """A route below the channels' prefixes with no case in `CASES` fails here: add its case."""
    paths: dict[str, dict[str, Any]] = openapi_document()["paths"]  # type: ignore[assignment]
    routes = {
        (method.upper(), path.removeprefix(PREFIX))
        for path, item in paths.items()
        for method in item
        if method in METHODS and path.removeprefix(PREFIX).startswith(PREFIXES)
    }
    assert len(routes) > 20
    assert routes == {(case.method, case.path) for case in CASES} | WITH_A_BROWSER
