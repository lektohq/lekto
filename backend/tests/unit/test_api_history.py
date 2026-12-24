"""The history of the released APIs (`web/api-history`) and the guard against breaks: every break
from the newest released API to the current one is listed in `breaks.json` for the current
version (`.knowledge/decisions/2026-12-03-client-compatibility.md`). During the beta a break is
allowed at any time. The API of the last release, read from its git tag, keeps its shape until
`API_VERSION` is raised; the CI checks out the tags, a clone without them skips that test."""

import itertools
import json
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, NoReturn

import pytest

from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.composition.openapi import openapi_document
from tests.api_breaks import breaks
from tests.api_shape import fingerprint
from tests.repository import ROOT

HISTORY = ROOT / "web" / "api-history"
BREAKS = HISTORY / "breaks.json"
RELEASES = HISTORY / "releases.json"
# A release's tag; a pre-release (`v1.0.0-rc.1`) is none.
RELEASE_TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def version_key(version: str) -> tuple[int, int]:
    major, minor = version.split(".")
    return int(major), int(minor)


def released() -> list[str]:
    """The API versions in the history, oldest first."""
    found = [path.stem for path in HISTORY.glob("*.json") if path not in (BREAKS, RELEASES)]
    return sorted(found, key=version_key)


def test_every_released_api_is_named_by_its_version_and_release() -> None:
    releases: dict[str, str] = json.loads(RELEASES.read_text())
    assert set(releases) == set(released()), "releases.json names each file's Lekto release"
    for version in released():
        assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)", version), version
        assert re.fullmatch(r"\d+\.\d+\.\d+", releases[version]), releases[version]
        document = json.loads((HISTORY / f"{version}.json").read_text())
        assert document["info"]["version"] == version


def follows(earlier: str, later: str) -> bool:
    """Whether `later` is the version raised right after `earlier`: the next MINOR, or the next
    MAJOR from 0 on."""
    (major, minor), (next_major, next_minor) = version_key(earlier), version_key(later)
    return (next_major, next_minor) in ((major, minor + 1), (major + 1, 0))


def test_the_history_reaches_the_api_being_worked_on() -> None:
    """The history holds every released API from 0.16 on without a gap, the newest one being
    the current `API_VERSION` (nothing changed since its release) or the one right before it
    (the current one is being worked on). So raising `API_VERSION` without keeping the released
    API first fails, and so does a change of a released API without raising it."""
    versions = released()
    assert versions, "web/api-history holds the released APIs from 0.16 on"
    assert versions[0] == "0.16", versions
    for earlier, later in itertools.pairwise(versions):
        assert follows(earlier, later), f"web/api-history misses the API after {earlier}"
    newest = versions[-1]
    assert newest == API_VERSION or follows(newest, API_VERSION), (
        f"API_VERSION {API_VERSION} was raised without keeping the released API before it in "
        f"web/api-history (the newest there is {newest}): web/api-history/README.md"
    )
    if newest == API_VERSION:
        # Texts and examples may change without a new version, as for `FINGERPRINT`.
        kept = json.loads((HISTORY / f"{newest}.json").read_text())
        current = json.loads(json.dumps(openapi_document()))
        assert fingerprint(current) == fingerprint(kept), (
            f"The API changed since its release as {newest} (web/api-history/{newest}.json): "
            "raise API_VERSION in adapters/inbound/rest/version.py"
        )


def git(*arguments: str) -> str | None:
    """What a git command in the repository prints; None where git, the clone or the object is
    missing."""
    try:
        ran = subprocess.run(
            ["git", "-C", str(ROOT), *arguments], capture_output=True, check=True, text=True
        )
    except OSError, subprocess.CalledProcessError:
        return None
    return ran.stdout


def without_tags(why: str) -> NoReturn:
    """Fails in the CI, which checks out every tag (`.github/workflows/ci.yml`); skips in a clone
    without them."""
    if os.environ.get("CI", "") not in ("", "0", "false"):
        pytest.fail(f"{why}: the CI checks out every tag (fetch-depth: 0 in the job backend)")
    pytest.skip(f"{why}: the CI compares, or here after `git fetch --tags`")


def last_release_tag() -> str:
    """The highest release tag (`vX.Y.Z`) of the clone."""
    tags = [
        (tuple(int(part) for part in match.groups()), tag)
        for tag in (git("tag", "--list", "v*") or "").split()
        if (match := RELEASE_TAG.fullmatch(tag))
    ]
    if not tags:
        without_tags("the clone has no release tag")
    return max(tags)[1]


def served(tag: str) -> dict[str, Any]:
    """The API the release of the tag `tag` served: its `web/openapi.json`."""
    document = git("show", f"{tag}:web/openapi.json")
    if document is None:
        without_tags(f"the clone has no web/openapi.json at the tag {tag}")
    loaded: dict[str, Any] = json.loads(document)
    return loaded


def test_the_api_of_the_last_release_changes_only_with_its_version() -> None:
    """While `API_VERSION` is the version the last release served (`info.version` of
    `web/openapi.json` at the highest tag `vX.Y.Z`), the API has that release's shape: the first
    change after a release raises `API_VERSION`, before the released API is in web/api-history."""
    tag = last_release_tag()
    released_api = served(tag)
    if released_api["info"]["version"] != API_VERSION:
        return
    assert fingerprint(openapi_document()) == fingerprint(released_api), (
        f"The API changed since the release {tag}, which served it as {API_VERSION}: raise "
        "API_VERSION in adapters/inbound/rest/version.py and keep the released API in "
        "web/api-history first: web/api-history/README.md"
    )


def kept(version: str) -> dict[str, Any]:
    """The released API `version` as web/api-history keeps it."""
    loaded: dict[str, Any] = json.loads((HISTORY / f"{version}.json").read_text())
    return loaded


def test_each_released_api_lists_its_breaks() -> None:
    """`breaks.json` names under each released API exactly what breaks a client of the one
    before it."""
    listed: dict[str, dict[str, str]] = json.loads(BREAKS.read_text())
    for earlier, later in itertools.pairwise(released()):
        found = set(breaks(kept(earlier), kept(later)))
        named = set(listed.get(later, {}))
        assert found == named, (
            f"web/api-history/breaks.json under {later!r} is not what breaks between "
            f"{earlier}.json and {later}.json: missing {sorted(found - named)}, not breaking "
            f"{sorted(named - found)}"
        )


def test_each_released_api_has_the_shape_its_release_served() -> None:
    """Each file has the shape of `web/openapi.json` at the tag of the release `releases.json`
    names for it; texts and examples may differ."""
    releases: dict[str, str] = json.loads(RELEASES.read_text())
    for version, release in releases.items():
        api = served(f"v{release}")
        assert api["info"]["version"] == version, (
            f"releases.json names {release} for {version}; it served {api['info']['version']}"
        )
        assert fingerprint(kept(version)) == fingerprint(api), (
            f"web/api-history/{version}.json is not the API the release {release} served: "
            f"git show v{release}:web/openapi.json"
        )


def test_the_current_api_lists_its_breaks() -> None:
    listed: dict[str, dict[str, str]] = json.loads(BREAKS.read_text())
    assert all(version in released() or version == API_VERSION for version in listed)
    newest = released()[-1]
    if newest == API_VERSION:
        # The current API is the newest kept one: its breaks are those of a released API.
        return
    found = set(breaks(json.loads((HISTORY / f"{newest}.json").read_text()), openapi_document()))
    named = set(listed.get(API_VERSION, {}))
    assert found <= named, (
        f"The API breaks clients of {newest} (allowed in the beta; pylekto needs to know): list "
        f"in web/api-history/breaks.json under {API_VERSION!r}, each with why, unless the last "
        f"release served {API_VERSION} (then raise API_VERSION first): "
        + ", ".join(sorted(found - named))
    )
    assert named <= found, f"breaks.json lists what no longer breaks: {sorted(named - found)}"


def test_a_kept_api_lists_its_breaks_before_api_version_rises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between keeping a released API in web/api-history and raising `API_VERSION`, `breaks.json`
    names its breaks under its version, as for every released API."""
    later = deepcopy(BASE)
    del later["paths"]["/items"]["post"]
    (tmp_path / "0.1.json").write_text(json.dumps(BASE))
    (tmp_path / "0.2.json").write_text(json.dumps(later))
    (tmp_path / "breaks.json").write_text(
        json.dumps({"0.2": {"operation removed: POST /items": "why"}})
    )
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "HISTORY", tmp_path)
    monkeypatch.setattr(module, "BREAKS", tmp_path / "breaks.json")
    monkeypatch.setattr(module, "RELEASES", tmp_path / "releases.json")
    monkeypatch.setattr(module, "API_VERSION", "0.2")
    monkeypatch.setattr(module, "openapi_document", lambda: later)

    test_each_released_api_lists_its_breaks()
    test_the_current_api_lists_its_breaks()


# --- what counts as a break ---------------------------------------------------------------------


def document(**schemas: Any) -> dict[str, Any]:
    """An OpenAPI document with `GET /items` answering `Item`, `POST /items` taking `ItemIn` or a
    form with a file, and the webhook `item.saved`: Lekto sends `Item` with two headers, the
    consumer answers with a verdict."""
    return {
        "paths": {
            "/items": {
                "get": {
                    "parameters": [
                        {
                            "in": "query",
                            "name": "limit",
                            "required": False,
                            "schema": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                        },
                        {
                            "in": "query",
                            "name": "order",
                            "required": False,
                            "schema": {"type": "array", "items": {"enum": ["id", "-id"]}},
                        },
                    ],
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Item"}
                                }
                            }
                        }
                    },
                },
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/ItemIn"}},
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"file": {"type": "string", "format": "binary"}},
                                    "required": ["file"],
                                }
                            },
                        },
                    },
                    "responses": {"204": {"description": "done"}},
                },
            }
        },
        "webhooks": {
            "item.saved": {
                "post": {
                    "parameters": [
                        {
                            "in": "header",
                            "name": "webhook-id",
                            "required": True,
                            "schema": {"type": "string"},
                        },
                        {
                            "in": "header",
                            "name": "webhook-signature",
                            "required": False,
                            "schema": {"type": "string"},
                        },
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Item"}}
                        },
                    },
                    "responses": {
                        "2XX": {
                            "description": "taken",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"verdict": {"enum": ["keep", "drop"]}},
                                    }
                                }
                            },
                        }
                    },
                }
            }
        },
        "components": {"schemas": schemas},
    }


ITEM = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "lane": {"$ref": "#/components/schemas/Lane"},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["id", "lane"],
}
ITEM_IN = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "maxLength": 100},
        "kind": {"enum": ["a", "b"]},
        "tags": {"$ref": "#/components/schemas/Tags"},
        "place": {
            "anyOf": [
                {"type": "object", "properties": {"room": {"enum": ["hall", "attic"]}}},
                {"type": "null"},
            ]
        },
    },
    "required": ["name"],
}
LANE = {"type": "string", "enum": ["red", "yellow", "green"]}
TAGS = {"type": "array", "items": {"enum": ["x", "y"]}, "maxItems": 5}
BASE = document(Item=ITEM, ItemIn=ITEM_IN, Lane=LANE, Tags=TAGS)


def changed(edit: Any) -> list[str]:
    new = deepcopy(BASE)
    edit(new)
    return breaks(BASE, new)


def test_additions_break_nothing() -> None:
    def add(new: dict[str, Any]) -> None:
        schemas = new["components"]["schemas"]
        schemas["Item"]["properties"]["title"] = {"type": "string"}
        schemas["Item"]["required"].append("title")  # a response gives more
        schemas["ItemIn"]["properties"]["tag"] = {"type": "string"}  # optional in a request
        schemas["ItemIn"]["properties"]["kind"]["enum"].append("c")
        schemas["ItemIn"]["properties"]["name"]["maxLength"] = 200
        schemas["ItemIn"]["properties"]["name"]["description"] = "the name"
        schemas["Lane"]["enum"].append("blue")  # a value Lekto may send
        schemas["Tags"]["items"]["enum"].append("z")
        schemas["Tags"]["maxItems"] = 10
        room = schemas["ItemIn"]["properties"]["place"]["anyOf"][0]["properties"]["room"]
        del room["enum"]  # takes any value
        new["paths"]["/items"]["get"]["parameters"].append({"in": "query", "name": "q"})
        new["paths"]["/items"]["get"]["parameters"][1]["schema"]["items"]["enum"].append("name")
        body = new["paths"]["/items"]["post"]["requestBody"]["content"]
        body["multipart/form-data"]["schema"]["properties"]["note"] = {"type": "string"}
        body["application/x-www-form-urlencoded"] = {"schema": {"type": "object"}}  # one more
        new["paths"]["/other"] = {"get": {"responses": {}}}
        hook = new["webhooks"]["item.saved"]["post"]
        hook["parameters"][1]["required"] = True  # a header Lekto now always sets
        hook["parameters"].append(
            {"in": "header", "name": "lekto-deadline", "required": True, "schema": {}}
        )
        answer = hook["responses"]["2XX"]["content"]["application/json"]["schema"]
        answer["properties"]["verdict"]["enum"].append("hold")
        answer["properties"]["reason"] = {"type": "string"}  # optional in the answer
        hook["responses"]["2XX"]["content"]["text/plain"] = {"schema": {"type": "string"}}
        hook["responses"]["410"] = {"description": "unsubscribed"}
        new["webhooks"]["item.gone"] = deepcopy(new["webhooks"]["item.saved"])

    assert changed(add) == []
    assert breaks(BASE, BASE) == []


def test_what_a_client_used_is_gone() -> None:
    def remove(new: dict[str, Any]) -> None:
        del new["paths"]["/items"]["post"]
        del new["components"]["schemas"]["Item"]["properties"]["note"]
        new["paths"]["/items"]["get"]["parameters"] = []

    assert changed(remove) == [
        "field removed: Item.note",
        "operation removed: POST /items",
        "parameter removed: GET /items query:limit",
        "parameter removed: GET /items query:order",
    ]


def test_a_response_header_that_is_gone_or_changed_breaks() -> None:
    old = deepcopy(BASE)
    old["paths"]["/items"]["get"]["responses"]["200"]["headers"] = {
        "Location": {"description": "where it is", "schema": {"type": "string"}},
        "ETag": {"schema": {"type": "string"}},
    }
    new = deepcopy(old)
    headers = new["paths"]["/items"]["get"]["responses"]["200"]["headers"]
    del headers["Location"]
    headers["ETag"]["schema"] = {"type": "integer"}
    headers["Link"] = {"schema": {"type": "string"}}  # an addition
    assert breaks(old, new) == [
        "response header changed: GET /items 200 ETag",
        "response header removed: GET /items 200 Location",
    ]


def test_a_redirect_that_is_gone_breaks() -> None:
    old = deepcopy(BASE)
    old["paths"]["/login"] = {
        "get": {
            "responses": {
                "302": {
                    "description": "to the provider",
                    "headers": {"Location": {"schema": {"type": "string"}}},
                }
            }
        }
    }
    new = deepcopy(old)
    answers = new["paths"]["/login"]["get"]["responses"]
    answers["303"] = answers.pop("302")
    answers["200"] = {"description": "a page", "content": {"text/html": {"schema": {}}}}
    assert breaks(old, new) == ["response changed: GET /login 302"]


def test_a_type_that_changed_breaks() -> None:
    def retype(new: dict[str, Any]) -> None:
        new["components"]["schemas"]["Item"]["properties"]["id"] = {"type": "integer"}

    assert changed(retype) == ["field changed: Item.id"]


def test_a_parameter_that_changed_its_type_breaks() -> None:
    def retype(new: dict[str, Any]) -> None:
        new["paths"]["/items"]["get"]["parameters"][0]["schema"] = {"type": "string"}

    assert changed(retype) == ["parameter changed: GET /items query:limit"]


def test_a_request_body_of_another_schema_or_media_type_breaks() -> None:
    def reshape(new: dict[str, Any]) -> None:
        body = new["paths"]["/items"]["post"]["requestBody"]["content"]
        body["application/json"]["schema"] = {"$ref": "#/components/schemas/Item"}
        del body["multipart/form-data"]

    def require(new: dict[str, Any]) -> None:
        form = new["paths"]["/items"]["post"]["requestBody"]["content"]["multipart/form-data"]
        form["schema"]["properties"]["space"] = {"type": "string"}
        form["schema"]["required"].append("space")

    assert changed(reshape) == [
        "body changed: POST /items application/json",
        "body removed: POST /items multipart/form-data",
    ]
    assert changed(require) == ["field required: POST /items multipart/form-data.space"]


def test_a_component_that_is_no_object_changed_its_type() -> None:
    def retype(new: dict[str, Any]) -> None:
        schemas = new["components"]["schemas"]
        schemas["Tags"]["items"] = {"type": "integer"}
        schemas["Lane"] = {"type": "integer", "enum": [1, 2, 3]}

    assert changed(retype) == ["schema changed: Lane", "schema changed: Tags"]


def test_what_a_client_sends_needs_more() -> None:
    def require(new: dict[str, Any]) -> None:
        schemas = new["components"]["schemas"]
        schemas["ItemIn"]["required"].append("kind")
        schemas["ItemIn"]["properties"]["kind"]["enum"] = ["a"]
        new["paths"]["/items"]["get"]["parameters"][0]["required"] = True

    assert changed(require) == [
        "field required: ItemIn.kind",
        "parameter required: GET /items query:limit",
        "value removed: ItemIn.kind=b",
    ]


def test_a_value_gone_below_the_top_of_a_request_breaks() -> None:
    def narrow(new: dict[str, Any]) -> None:
        schemas = new["components"]["schemas"]
        schemas["Tags"]["items"]["enum"] = ["x"]  # in a list
        room = schemas["ItemIn"]["properties"]["place"]["anyOf"][0]["properties"]["room"]
        room["enum"] = ["hall"]  # in a field of an object in a union
        new["paths"]["/items"]["get"]["parameters"][1]["schema"]["items"]["enum"] = ["id"]

    assert changed(narrow) == [
        "value removed: GET /items query:order=-id",
        "value removed: ItemIn.place.room=attic",
        "value removed: Tags=y",
    ]


def test_what_a_client_reads_gives_less() -> None:
    def loosen(new: dict[str, Any]) -> None:
        schemas = new["components"]["schemas"]
        schemas["Item"]["required"] = ["id"]
        schemas["Lane"]["enum"] = ["red", "green"]  # read only: Lekto sends one value less

    assert changed(loosen) == ["field optional: Item.lane"]


def test_another_shape_of_the_answer_breaks() -> None:
    def reshape(new: dict[str, Any]) -> None:
        new["paths"]["/items"]["get"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ] = {"type": "array", "items": {"$ref": "#/components/schemas/Item"}}
        del new["components"]["schemas"]["Lane"]

    assert changed(reshape) == ["response changed: GET /items 200", "schema removed: Lane"]


def test_what_lekto_sends_to_a_webhook_gives_less() -> None:
    """The consumer of a webhook reads what Lekto sends, as a client reads a response."""

    def remove(new: dict[str, Any]) -> None:
        hook = new["webhooks"]["item.saved"]["post"]
        del hook["parameters"][1]
        hook["requestBody"]["content"] = {"text/plain": {"schema": {"type": "string"}}}

    def loosen(new: dict[str, Any]) -> None:
        hook = new["webhooks"]["item.saved"]["post"]
        hook["parameters"][0]["required"] = False
        hook["requestBody"]["required"] = False

    def retype(new: dict[str, Any]) -> None:
        hook = new["webhooks"]["item.saved"]["post"]
        hook["parameters"][0]["schema"] = {"type": "integer"}
        body = hook["requestBody"]["content"]["application/json"]
        body["schema"] = {"$ref": "#/components/schemas/ItemIn"}

    def drop(new: dict[str, Any]) -> None:
        del new["webhooks"]["item.saved"]

    assert changed(remove) == [
        "webhook body removed: POST item.saved application/json",
        "webhook parameter removed: POST item.saved header:webhook-signature",
    ]
    assert changed(loosen) == [
        "webhook body optional: POST item.saved",
        "webhook parameter optional: POST item.saved header:webhook-id",
    ]
    assert changed(retype) == [
        "webhook body changed: POST item.saved application/json",
        "webhook parameter changed: POST item.saved header:webhook-id",
    ]
    assert changed(drop) == ["webhook removed: POST item.saved"]


def test_what_the_consumer_of_a_webhook_answers_needs_more() -> None:
    """Lekto reads what the consumer of a webhook answers, as a server reads a request."""

    def narrow(new: dict[str, Any]) -> None:
        answer = new["webhooks"]["item.saved"]["post"]["responses"]["2XX"]
        schema = answer["content"]["application/json"]["schema"]
        schema["properties"]["verdict"]["enum"] = ["keep"]
        schema["properties"]["reason"] = {"type": "string"}
        schema["required"] = ["reason"]

    def retype(new: dict[str, Any]) -> None:
        answer = new["webhooks"]["item.saved"]["post"]["responses"]["2XX"]
        answer["content"]["application/json"]["schema"] = {"type": "array", "items": {}}

    def refuse(new: dict[str, Any]) -> None:
        answers = new["webhooks"]["item.saved"]["post"]["responses"]
        answers["2XX"]["content"] = {"text/plain": {"schema": {"type": "string"}}}
        answers["204"] = {"description": "taken"}

    def renumber(new: dict[str, Any]) -> None:
        answers = new["webhooks"]["item.saved"]["post"]["responses"]
        answers["200"] = answers.pop("2XX")

    assert changed(narrow) == [
        "field required: POST item.saved 2XX application/json.reason",
        "value removed: POST item.saved 2XX application/json.verdict=drop",
    ]
    assert changed(retype) == [
        "field removed: POST item.saved 2XX application/json.verdict",
        "webhook answer changed: POST item.saved 2XX application/json",
    ]
    assert changed(refuse) == ["webhook answer removed: POST item.saved 2XX application/json"]
    assert changed(renumber) == ["webhook answer removed: POST item.saved 2XX"]
