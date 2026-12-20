"""Proposals over HTTP: who edits a document proposes a name, who may create the kind lists,
rejects or creates it, and the name lands in the document (`/proposals`)."""

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.rights import Actor, TokenRight
from tests import builders
from tests.api import auth, bearer
from tests.unit.adapters.rest.support import Api, unique_pdf, upload

PROPOSALS = f"{PREFIX}/proposals"
NAME = "Example Utilities"


async def test_a_proposed_name_is_created_into_the_document(api: Api) -> None:
    admin, kim = await api.admin("admin"), await api.user("kim")
    document = await upload(api, auth(kim))
    body = {"kind": "contact", "name": NAME, "document_id": document}

    made = await api.client.post(PROPOSALS, json=body, headers=auth(kim))
    assert made.status_code == 201, made.text
    proposal = made.json()
    assert (proposal["kind"], proposal["name"], proposal["status"]) == ("contact", NAME, "open")
    assert [item["document_id"] for item in proposal["documents"]] == [document]
    assert proposal["proposed_by"] == [str(kim.id)] and proposal["documents_hidden"] == 0
    again = await api.client.post(PROPOSALS, json={**body, "name": NAME.lower()}, headers=auth(kim))
    assert again.status_code == 201 and again.json()["id"] == proposal["id"]

    # Kim may create no contact: their list is empty; their document's proposals they read.
    assert (await api.client.get(PROPOSALS, headers=auth(kim))).json() == []
    of_it = await api.client.get(PROPOSALS, params={"document_id": document}, headers=auth(kim))
    assert [item["id"] for item in of_it.json()] == [proposal["id"]]
    listed = await api.client.get(PROPOSALS, headers=auth(admin))
    assert [item["id"] for item in listed.json()] == [proposal["id"]]

    other = await api.client.post(
        f"{PREFIX}/document-types",
        json={"name": NAME, "from_proposal_id": proposal["id"]},
        headers=auth(admin),
    )
    assert other.status_code == 422, other.text
    assert other.json()["reason"]["code"] == "proposal_of_other_kind"
    contact = await api.client.post(
        f"{PREFIX}/contacts",
        json={"name": f"{NAME} Ltd", "from_proposal_id": proposal["id"]},
        headers=auth(admin),
    )
    assert contact.status_code == 201, contact.text
    twice = await api.client.post(
        f"{PREFIX}/contacts",
        json={"name": "Other", "from_proposal_id": proposal["id"]},
        headers=auth(admin),
    )
    assert twice.status_code == 409 and twice.json()["reason"]["code"] == "proposal_decided"
    await builders.drain(api.services.proposals)

    read = await api.client.get(f"{PREFIX}/documents/{document}", headers=auth(kim))
    assert read.json()["contact_id"] == contact.json()["id"]
    done = (await api.client.get(f"{PROPOSALS}/{proposal['id']}", headers=auth(kim))).json()
    assert (done["status"], done["made_id"]) == ("done", contact.json()["id"])
    assert done["exists"] is None
    assert done["decided_by"] == str(admin.id)
    taken = await api.client.post(
        PROPOSALS, json={**body, "name": f"{NAME} Ltd"}, headers=auth(kim)
    )
    assert taken.status_code == 409 and taken.json()["reason"]["code"] == "name_of_contact"


async def test_who_may_create_the_kind_rejects_with_a_note(api: Api) -> None:
    admin, kim = await api.admin("admin"), await api.user("kim")
    stranger = await api.user("stranger")
    document = await upload(api, auth(kim))
    body = {"kind": "document_type", "name": "Ticket", "document_id": document}
    hidden = await api.client.post(PROPOSALS, json=body, headers=auth(stranger))
    assert hidden.status_code == 404, hidden.text
    proposal = (await api.client.post(PROPOSALS, json=body, headers=auth(kim))).json()
    path = f"{PROPOSALS}/{proposal['id']}/reject"

    refused = await api.client.post(path, json={"note": "No"}, headers=auth(kim))
    assert refused.status_code == 403 and refused.json()["reason"]["code"] == "right_missing"
    long = await api.client.post(path, json={"note": "x" * 501}, headers=auth(admin))
    assert long.status_code == 422, long.text
    rejected = await api.client.post(path, json={"note": "We have Fare."}, headers=auth(admin))
    assert rejected.status_code == 200, rejected.text
    assert (rejected.json()["status"], rejected.json()["note"]) == ("rejected", "We have Fare.")
    twice = await api.client.post(path, json={}, headers=auth(admin))
    assert twice.status_code == 409 and twice.json()["reason"]["code"] == "proposal_decided"

    seen = await api.client.get(PROPOSALS, params={"document_id": document}, headers=auth(kim))
    assert [(item["status"], item["note"]) for item in seen.json()] == [
        ("rejected", "We have Fare.")
    ]
    rejected_ones = await api.client.get(
        PROPOSALS, params={"status": "rejected"}, headers=auth(admin)
    )
    assert [item["id"] for item in rejected_ones.json()] == [proposal["id"]]
    assert (
        await api.client.get(f"{PROPOSALS}/{proposal['id']}", headers=auth(stranger))
    ).status_code == 404


async def test_a_proposal_says_what_its_name_is_already(api: Api) -> None:
    admin, kim = await api.admin("admin"), await api.user("kim")
    document = await upload(api, auth(kim))
    body = {"kind": "contact", "name": NAME, "document_id": document}
    proposal = (await api.client.post(PROPOSALS, json=body, headers=auth(kim))).json()
    assert proposal["exists"] is None
    contact = await api.client.post(
        f"{PREFIX}/contacts",
        json={"name": f"{NAME} Ltd", "aliases": [NAME]},
        headers=auth(admin),
    )
    assert contact.status_code == 201, contact.text
    (listed,) = (await api.client.get(PROPOSALS, headers=auth(admin))).json()
    assert listed["status"] == "open"
    assert listed["exists"] == {"id": contact.json()["id"], "name": f"{NAME} Ltd"}


async def test_a_token_without_documents_read_sees_no_title_of_a_document(api: Api) -> None:
    """The documents of a proposal count as hidden to a token without `documents:read`: the
    list, one proposal and a rejection name no title."""
    admin, kim = await api.admin("admin"), await api.user("kim")
    document = await upload(api, auth(kim))
    body = {"kind": "contact", "name": NAME, "document_id": document}
    made = await api.client.post(PROPOSALS, json=body, headers=auth(kim))
    assert made.status_code == 201, made.text
    path = f"{PROPOSALS}/{made.json()['id']}"
    own = await upload(api, auth(admin), content=unique_pdf("own"))
    other = {"kind": "contact", "name": "Other Utilities", "document_id": own}
    assert (await api.client.post(PROPOSALS, json=other, headers=auth(admin))).status_code == 201

    _, kims = await api.services.auth.create_api_token(
        Actor(kim.id), "md", frozenset({TokenRight.MASTER_DATA_READ})
    )
    closed = await api.client.get(f"{PREFIX}/documents/{document}", headers=bearer(kims))
    assert closed.status_code == 403
    of_document = await api.client.get(
        PROPOSALS, params={"document_id": document}, headers=bearer(kims)
    )
    assert [(p["documents"], p["documents_hidden"]) for p in of_document.json()] == [([], 1)]
    assert (await api.client.get(path, headers=bearer(kims))).status_code == 404

    decider = {
        TokenRight.MASTER_DATA_READ,
        TokenRight.MASTER_DATA_WRITE,
        TokenRight.MANAGE_CONTACTS_CREATE,
    }
    _, admins = await api.services.auth.create_api_token(Actor(admin.id), "md", frozenset(decider))
    listed = await api.client.get(PROPOSALS, headers=bearer(admins))
    assert [(p["documents"], p["documents_hidden"]) for p in listed.json()] == [([], 1)] * 2
    one = await api.client.get(path, headers=bearer(admins))
    assert (one.json()["documents"], one.json()["documents_hidden"]) == ([], 1)
    rejected = await api.client.post(f"{path}/reject", json={}, headers=bearer(admins))
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["documents"] == []

    _, reading = await api.services.auth.create_api_token(
        Actor(admin.id), "read", frozenset({*decider, TokenRight.DOCUMENTS_READ})
    )
    titled = await api.client.get(PROPOSALS, headers=bearer(reading))
    assert [d["document_id"] for p in titled.json() for d in p["documents"]] == [own]
