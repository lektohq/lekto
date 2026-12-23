"""Inbox, review and confirmation over HTTP.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx2 import Response

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.cursors import encode_cursor
from lekto.adapters.inbound.rest.schemas.inbox import FieldCheckOut, Question
from lekto.core.domain.classification import (
    Candidate,
    CandidateSource,
    FieldCheck,
    checks_to_json,
    field_key,
)
from lekto.core.domain.documents import DocumentChanges, RuleReview
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import DocumentId, FieldId, RuleId, new_id
from lekto.core.domain.inbox import QUESTIONS
from lekto.core.domain.labels import LabelCheck, LabelOutcome
from lekto.core.domain.master_data import Contact, DocumentType
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reasons import written
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
from lekto.core.services.pipeline import MetadataResult
from tests.api import auth
from tests.builders import NOW, Returns
from tests.unit.adapters.rest.support import DOCUMENTS, Api, sample_file, unique_pdf, upload

PROBLEM = "application/problem+json"
NEIGHBOUR = UUID("01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b")


def test_a_check_names_the_question_it_asks() -> None:
    """A check carries the inbox's question for its field (`domain.inbox.question_of`), as the
    API groups the documents: a custom field asks the fields,
    a field no group names (the tags) other. The API's questions are the core's, in order."""

    def asked(field: str) -> str:
        check = FieldCheck(field=field, outcome=Outcome.OK, confidence=1.0)
        return str(FieldCheckOut.of(check).question.value)

    custom = field_key(FieldId(new_id()))
    assert [asked(field) for field in ("contact", "review", custom, "tags")] == [
        "contact",
        "review",
        "fields",
        "other",
    ]
    assert [question.value for question in Question] == [group.value for group in QUESTIONS]


def uncertain(contact: Contact) -> NodeResult:
    checks = [
        FieldCheck(
            field="contact",
            outcome=Outcome.UNCERTAIN,
            confidence=0.8,
            reasons=(written("'Stadtwerk' is similar to the contact 'Stadtwerke'"),),
            proposed="Stadtwerk",
            suggestion=str(contact.id),
            candidates=(
                Candidate(
                    value=str(contact.id),
                    label="Stadtwerke",
                    sources=(
                        CandidateSource(signal="signal_llm", score=0.8, quote="Stadtwerk"),
                        CandidateSource(
                            signal="signal_neighbours",
                            names=True,
                            score=2 / 3,
                            votes=2,
                            of=3,
                            documents=(str(NEIGHBOUR), str(NEIGHBOUR)),
                        ),
                        CandidateSource(
                            signal="signal_facts", identifiers=("iban",), named_in_text=True
                        ),
                    ),
                ),
            ),
        ),
        FieldCheck(
            field="document_date",
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(written("the date does not appear in the text"),),
            proposed="2026-03-31",
            label=LabelCheck("Datum", LabelOutcome.APART),
        ),
    ]
    return NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written("contact, document_date"),),
        model_version="fake-llm 1",
        input={"truncated": False},
        output={"fields": checks_to_json(checks)},
    )


async def test_the_inbox_pages_through_its_groups(api: Api) -> None:
    """A yellow document with two questions stands in both groups; a page goes on in the group
    its cursor names, and a cursor without one asks for the first
    page. The summary counts the groups."""
    owner = await api.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    api.services.pipeline.replace_executor(Node.JUDGE, Returns(uncertain(contact)))
    await api.client.post(DOCUMENTS, files=sample_file(), headers=auth(owner))
    await api.drain()
    inbox = f"{PREFIX}/inbox"

    first = (await api.client.get(inbox, params={"limit": 1}, headers=auth(owner))).json()
    (item,) = first["items"]
    assert item["group"] == "document_date"
    params = {"limit": 1, "cursor": first["next_cursor"]}
    second = (await api.client.get(inbox, params=params, headers=auth(owner))).json()
    (again,) = second["items"]
    assert (again["group"], again["document"]["id"]) == ("contact", item["document"]["id"])
    old = encode_cursor(DocumentId(UUID(item["document"]["id"])))
    stale = await api.client.get(inbox, params={"cursor": old}, headers=auth(owner))
    assert stale.status_code == 422
    assert "first page" in stale.json()["detail"]
    broken = await api.client.get(inbox, params={"cursor": "AAAA"}, headers=auth(owner))
    assert broken.status_code == 422

    summary = (await api.client.get(f"{inbox}/summary", headers=auth(owner))).json()
    assert (summary["review"], summary["groups"]) == (1, {"document_date": 1, "contact": 1})


async def test_confirm_from_the_inbox(api: Api) -> None:
    owner = await api.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    api.services.pipeline.replace_executor(Node.JUDGE, Returns(uncertain(contact)))
    response = await api.client.post(DOCUMENTS, files=sample_file(), headers=auth(owner))
    url = response.json()["status_url"]
    await api.drain()

    inbox = (await api.client.get(f"{PREFIX}/inbox", headers=auth(owner))).json()
    # Once under each question it leaves open, in the order of the details.
    item, again = inbox["items"]
    assert (item["group"], again["group"]) == ("document_date", "contact")
    assert item["document"]["id"] == again["document"]["id"]
    assert item["open"] == again["open"]
    assert inbox["next_cursor"] is None
    assert item["document"]["lane"] == "yellow"
    assert item["document"]["processing"]["status"] == "review"
    (open,) = item["open"]
    assert (open["node"], open["outcome"]) == ("judge", "uncertain")
    assert [field["field"] for field in open["fields"]] == ["contact", "document_date"]
    # Each check names the question it asks: the group the document stands in for it.
    assert [field["question"] for field in open["fields"]] == ["contact", "document_date"]
    assert open["fields"][0]["suggestion"] == str(contact.id)
    (candidate,) = open["fields"][0]["candidates"]
    assert (candidate["label"], candidate["contradicted"]) == ("Stadtwerke", False)
    llm, neighbours, facts = candidate["sources"]
    assert (llm["signal"], llm["names"], llm["score"], llm["quote"]) == (
        "signal_llm",
        False,
        0.8,
        "Stadtwerk",
    )
    assert (neighbours["votes"], neighbours["found"], neighbours["score"]) == (2, 3, 0.6667)
    # A similar document the caller cannot read (here: one that does not exist) is left out.
    assert neighbours["documents"] == []
    assert (facts["identifiers"], facts["named_in_text"]) == (["iban"], True)
    assert open["fields"][1]["candidates"] == []

    review = (await api.client.get(f"{url}/review", headers=auth(owner))).json()
    (classify,) = [node for node in review["nodes"] if node["node"] == "judge"]
    assert (classify["model_version"], classify["truncated"]) == ("fake-llm 1", False)
    assert classify["fields"][1]["proposed"] == "2026-03-31"
    # The label check is exposed as recorded (the fields node's), null where there is none.
    assert classify["fields"][1]["label"] == {"text": "Datum", "outcome": "apart"}
    assert classify["fields"][0]["label"] is None
    assert open["fields"][1]["label"] == {"text": "Datum", "outcome": "apart"}

    undecided = await api.client.post(
        f"{url}/confirm", json={"accept_suggestions": True}, headers=auth(owner)
    )
    assert undecided.status_code == 422
    assert undecided.headers["content-type"] == PROBLEM
    assert undecided.json()["open_fields"] == ["document_date"]

    for body in ({"resume_at": "file"}, {"changes": {"space_id": "x"}}, {"other": 1}):
        invalid = await api.client.post(f"{url}/confirm", json=body, headers=auth(owner))
        assert invalid.status_code == 422, body

    confirmed = await api.client.post(
        f"{url}/confirm",
        json={"changes": {"document_date": "2026-03-31"}, "accept_suggestions": True},
        headers=auth(owner),
    )
    assert confirmed.status_code == 202, confirmed.text
    nodes = {node["node"]: node["status"] for node in confirmed.json()["processing"]["nodes"]}
    assert (nodes["fields"], nodes["apply_rules"]) == ("done", "waiting")
    await api.drain()
    document = (await api.client.get(url, headers=auth(owner))).json()
    assert document["lane"] == "green"
    assert (document["contact_id"], document["document_date"]) == (str(contact.id), "2026-03-31")
    assert (await api.client.get(f"{PREFIX}/inbox", headers=auth(owner))).json()["items"] == []

    again = await api.client.post(f"{url}/confirm", json={}, headers=auth(owner))
    assert again.status_code == 409


@pytest.mark.parametrize(
    ("named", "resumes"),
    [
        pytest.param({}, "fields", id="Lekto chooses"),
        pytest.param({"resume_at": "fields"}, "fields", id="fields"),
        pytest.param({"resume_at": "apply_rules"}, "apply_rules", id="apply_rules"),
    ],
)
async def test_confirming_with_another_type_reads_its_fields_unless_told_otherwise(
    api: Api, named: dict[str, str], resumes: str
) -> None:
    owner = await api.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    old, new = (DocumentType.create(name=name, now=NOW) for name in ("Contract", "Invoice"))
    number = FieldDefinition.create(
        name="Contract number", data_type=FieldType.TEXT, document_type_ids=[old.id], now=NOW
    )
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        for kind in (old, new):
            await uow.document_types.add(kind)
        await uow.fields.add(number)
        await uow.commit()
    judged = MetadataResult(uncertain(contact), DocumentChanges(document_type_id=old.id))
    api.services.pipeline.replace_executor(Node.JUDGE, Returns(judged))
    response = await api.client.post(DOCUMENTS, files=sample_file(), headers=auth(owner))
    url = response.json()["status_url"]
    await api.drain()

    async def confirm(**changes: object) -> Response:
        decided = {"contact_id": None, "document_date": None, **changes}
        body = {"changes": decided, **named}
        return await api.client.post(f"{url}/confirm", json=body, headers=auth(owner))

    of_the_old = {str(number.id): "V-1"}
    if named:  # what the caller says holds as it is: no value is dropped
        refused = await confirm(document_type_id=str(new.id), fields=of_the_old)
        assert refused.status_code == 422
        confirmed = await confirm(document_type_id=str(new.id))
    else:
        confirmed = await confirm(document_type_id=str(new.id), fields=of_the_old)
    assert confirmed.status_code == 202, confirmed.text
    document = confirmed.json()
    waiting = [node for node in document["processing"]["nodes"] if node["status"] == "waiting"]
    assert waiting[0]["node"] == resumes
    assert (document["document_type_id"], document["fields"]) == (str(new.id), {})


async def test_confirming_a_hand_over_answers_that_the_document_is_out_of_reach(
    api: Api,
) -> None:
    owner, friend = await api.user(), await api.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    api.services.pipeline.replace_executor(Node.JUDGE, Returns(uncertain(contact)))
    response = await api.client.post(DOCUMENTS, files=sample_file(), headers=auth(owner))
    url = response.json()["status_url"]
    await api.drain()
    theirs = (await api.client.get(f"{PREFIX}/users/{friend.id}", headers=auth(owner))).json()
    confirmed = await api.client.post(
        f"{url}/confirm",
        json={
            "changes": {"document_date": "2026-03-31"},
            "accept_suggestions": True,
            "space_id": theirs["personal_space_id"],
        },
        headers=auth(owner),
    )
    assert confirmed.status_code == 202, confirmed.text
    assert confirmed.json() == {"id": url.rsplit("/", 1)[-1], "access": None}
    await api.drain()
    received = (await api.client.get(f"{PREFIX}/inbox", headers=auth(friend))).json()
    assert [item["document"]["id"] for item in received["items"]] == [url.rsplit("/", 1)[-1]]
    assert received["items"][0]["tab"] == "new"


async def test_the_tabs_the_summary_and_seen(api: Api) -> None:
    owner = await api.user()
    first = await upload(api, auth(owner), content=unique_pdf("first"))
    second = await upload(api, auth(owner), content=unique_pdf("second"))
    inbox = f"{PREFIX}/inbox"

    page = (await api.client.get(inbox, headers=auth(owner))).json()
    assert [(item["document"]["id"], item["tab"], item["done"]) for item in page["items"]] == [
        (second, "new", None),
        (first, "new", None),
    ]
    summary = (await api.client.get(f"{inbox}/summary", headers=auth(owner))).json()
    assert summary == {
        "new": 2,
        "review": 0,
        "intervene": 0,
        "processing": 0,
        "done": 0,
        "open": 2,
        "worst_lane": "green",
        "groups": {"new": 2},
    }

    api.clock.advance(timedelta(minutes=1))
    seen = await api.client.put(f"{DOCUMENTS}/{first}/seen", headers=auth(owner))
    assert seen.status_code == 204
    new = (await api.client.get(inbox, params={"tab": "new"}, headers=auth(owner))).json()
    assert [item["document"]["id"] for item in new["items"]] == [second]
    done = (await api.client.get(inbox, params={"tab": "done"}, headers=auth(owner))).json()
    (item,) = done["items"]
    assert (item["document"]["id"], item["tab"], item["open"]) == (first, "done", [])
    assert item["done"]["how"] == "seen"
    assert item["done"]["by"] == str(owner.id)
    assert datetime.fromisoformat(item["done"]["at"]) == api.clock.now()

    again = await api.client.delete(f"{DOCUMENTS}/{first}/seen", headers=auth(owner))
    assert again.status_code == 204
    marked = await api.client.post(f"{inbox}/seen", headers=auth(owner))
    assert marked.status_code == 200
    assert marked.json() == {"marked": 2}
    summary = (await api.client.get(f"{inbox}/summary", headers=auth(owner))).json()
    assert (summary["open"], summary["done"], summary["worst_lane"]) == (0, 2, None)


async def test_done_goes_by_when_documents_left(api: Api) -> None:
    owner = await api.user()
    first = await upload(api, auth(owner), content=unique_pdf("first"))
    second = await upload(api, auth(owner), content=unique_pdf("second"))
    for document in (second, first):  # the older one is seen last
        api.clock.advance(timedelta(minutes=1))
        seen = await api.client.put(f"{DOCUMENTS}/{document}/seen", headers=auth(owner))
        assert seen.status_code == 204
    found, cursor = [], None
    while True:
        params: dict[str, str | int] = {"tab": "done", "limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = (await api.client.get(f"{PREFIX}/inbox", params=params, headers=auth(owner))).json()
        found += [item["document"]["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert found == [first, second]
    await api.client.delete(f"{DOCUMENTS}/{first}/seen", headers=auth(owner))
    gone = await api.client.get(
        f"{PREFIX}/inbox",
        params={"tab": "done", "cursor": encode_cursor(DocumentId(UUID(first)))},
        headers=auth(owner),
    )
    assert gone.status_code == 422  # its document is no longer done


async def test_the_inbox_refuses_what_it_does_not_know(api: Api) -> None:
    owner = await api.user()
    missing = "01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b"
    for method in ("PUT", "DELETE"):
        response = await api.client.request(
            method, f"{DOCUMENTS}/{missing}/seen", headers=auth(owner)
        )
        assert response.status_code == 404
        assert response.headers["content-type"] == PROBLEM
    invalid = await api.client.get(f"{PREFIX}/inbox", params={"tab": "all"}, headers=auth(owner))
    assert invalid.status_code == 422


async def test_the_document_list_filters_by_the_inbox(api: Api) -> None:
    """`in_inbox` keeps what `GET /inbox/summary` counts as open, with and without `all_users`
    (.knowledge/plans/inbox-filter.md)."""
    owner, other, admin = await api.user(), await api.user(), await api.admin()
    first = await upload(api, auth(owner), content=unique_pdf("first"))
    second = await upload(api, auth(owner), content=unique_pdf("second"))
    theirs = await upload(api, auth(other), content=unique_pdf("theirs"))
    api.clock.advance(timedelta(minutes=1))
    for user, document in ((owner, first), (admin, second)):
        seen = await api.client.put(f"{DOCUMENTS}/{document}/seen", headers=auth(user))
        assert seen.status_code == 204

    async def get(path: str, user: User, **params: str) -> dict[str, Any]:
        response = await api.client.get(f"{DOCUMENTS}{path}", params=params, headers=auth(user))
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    for user, everyone, open in (
        (owner, {}, {second}),
        (admin, {}, set()),
        (admin, {"all_users": "true"}, {first, theirs}),
    ):
        summary = await api.client.get(
            f"{PREFIX}/inbox/summary", params=everyone, headers=auth(user)
        )
        assert summary.json()["open"] == len(open)
        for wanted, expected in (("true", open), ("false", None)):
            listed = await get("", user, in_inbox=wanted, **everyone)
            ids = {item["id"] for item in listed["items"]}
            assert all(item["in_inbox"] is (wanted == "true") for item in listed["items"])
            if expected is not None:
                assert ids == expected
            count = await get("/count", user, in_inbox=wanted, **everyone)
            facets = await get("/facets", user, in_inbox=wanted, **everyone)
            assert count["total"] == facets["total"] == len(ids)
        every = await get("/count", user, **everyone)
        assert (
            every["total"]
            == len(open) + (await get("/count", user, in_inbox="false", **everyone))["total"]
        )
    invalid = await api.client.get(DOCUMENTS, params={"in_inbox": "maybe"}, headers=auth(owner))
    assert invalid.status_code == 422


async def test_a_review_of_rules_stands_in_the_inbox_and_is_confirmed_as_it_is(api: Api) -> None:
    owner, reader = await api.user(), await api.user()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    id = await upload(api, auth(owner), space=str(shared.id))
    url = f"{DOCUMENTS}/{id}"
    rule = RuleId(new_id())
    async with api.container.unit_of_work() as uow:
        document = await uow.documents.get(DocumentId(UUID(id)))
        document.ask_review([RuleReview(written("check").by_rule("Audit"), rule, 3, NOW)], NOW)
        await uow.documents.update(document)
        await uow.commit()

    (item,) = (await api.client.get(f"{PREFIX}/inbox", headers=auth(owner))).json()["items"]
    assert (item["tab"], item["group"], item["open"]) == ("review", "review", [])
    assert item["document"]["lane"] == "green"
    (review,) = item["document"]["reviews"]
    assert (review["reason"]["rule"], review["rule_id"], review["version"]) == (
        "Audit",
        str(rule),
        3,
    )
    summary = (await api.client.get(f"{PREFIX}/inbox/summary", headers=auth(owner))).json()
    assert (summary["review"], summary["worst_lane"]) == (1, "yellow")
    # A reader sees the green document, without the reviews.
    assert (await api.client.get(url, headers=auth(reader))).json()["reviews"] == []

    changed = await api.client.post(
        f"{url}/confirm", json={"changes": {"title": "Other"}}, headers=auth(owner)
    )
    assert changed.status_code == 422
    confirmed = await api.client.post(f"{url}/confirm", json={}, headers=auth(owner))
    assert confirmed.status_code == 202, confirmed.text
    assert (confirmed.json()["reviews"], confirmed.json()["lane"]) == ([], "green")
    (done,) = (
        await api.client.get(f"{PREFIX}/inbox", params={"tab": "done"}, headers=auth(owner))
    ).json()["items"]
    assert (done["document"]["id"], done["done"]["how"]) == (id, "confirmed")
