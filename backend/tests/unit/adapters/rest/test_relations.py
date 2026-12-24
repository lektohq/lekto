"""The relations between documents over HTTP."""

from datetime import date

import pytest

from lekto.adapters.inbound.rest.schemas.relations import evidence_out
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import FieldId, new_id
from lekto.core.domain.relations import (
    Evidence,
    FactEvidence,
    LetterDateEvidence,
    MailEvidence,
    PeriodEvidence,
    TargetEvidence,
    evidence_to_json,
)
from tests.api import auth
from tests.unit.adapters.rest.support import DOCUMENTS, Api, upload


async def test_relating_documents(api: Api) -> None:
    owner = await api.user()
    first = await upload(api, auth(owner))
    second = await upload(api, auth(owner), content=b"%PDF-1.7 other")

    related = await api.client.post(
        f"{DOCUMENTS}/{second}/relations", json={"document_id": first}, headers=auth(owner)
    )
    assert related.status_code == 200, related.text
    body = related.json()
    assert body["editable"] is True
    # The later upload is the newer: it refers to the first.
    (item,) = body["refers_to"]
    assert (item["document"]["id"], item["origin"], item["state"]) == (first, "person", "set")
    again = await api.client.post(
        f"{DOCUMENTS}/{first}/relations", json={"document_id": second}, headers=auth(owner)
    )
    assert (again.status_code, again.json()["reason"]["code"]) == (409, "relation_exists")
    seen = (await api.client.get(f"{DOCUMENTS}/{first}/relations", headers=auth(owner))).json()
    assert [item["document"]["id"] for item in seen["referred_by"]] == [second]

    removed = await api.client.delete(
        f"{DOCUMENTS}/{first}/relations/{second}", headers=auth(owner)
    )
    assert removed.status_code == 200
    assert removed.json()["referred_by"] == []
    gone = await api.client.delete(f"{DOCUMENTS}/{first}/relations/{second}", headers=auth(owner))
    assert (gone.status_code, gone.json()["reason"]["code"]) == (404, "relation_not_found")


async def related(api: Api, headers: dict[str, str]) -> tuple[str, str]:
    """Two documents, the second refers to the first."""
    first = await upload(api, headers)
    second = await upload(api, headers, content=b"%PDF-1.7 other")
    answer = await api.client.post(
        f"{DOCUMENTS}/{second}/relations", json={"document_id": first}, headers=headers
    )
    assert answer.status_code == 200, answer.text
    await api.drain()
    return first, second


async def test_a_related_document_in_the_trash_is_marked(api: Api) -> None:
    owner = await api.user()
    first, second = await related(api, auth(owner))
    assert (await api.client.delete(f"{DOCUMENTS}/{first}", headers=auth(owner))).status_code == 204

    seen = (await api.client.get(f"{DOCUMENTS}/{second}/relations", headers=auth(owner))).json()
    (item,) = seen["refers_to"]
    assert (item["document"]["id"], item["document"]["in_trash"]) == (first, True)
    assert item["changeable"] is False
    back = (await api.client.get(f"{DOCUMENTS}/{first}/relations", headers=auth(owner))).json()
    assert back["editable"] is False
    assert [item["document"]["in_trash"] for item in back["referred_by"]] == [False]


async def test_a_related_document_that_is_hidden_is_marked(api: Api) -> None:
    owner = await api.user()
    first, second = await related(api, auth(owner))
    hidden = await api.client.put(f"{DOCUMENTS}/{first}/hidden", headers=auth(owner))
    assert hidden.status_code == 204, hidden.text

    seen = (await api.client.get(f"{DOCUMENTS}/{second}/relations", headers=auth(owner))).json()
    (item,) = seen["refers_to"]
    assert (item["document"]["id"], item["document"]["hidden"]) == (first, True)
    back = (await api.client.get(f"{DOCUMENTS}/{first}/relations", headers=auth(owner))).json()
    assert [item["document"]["hidden"] for item in back["referred_by"]] == [False]


@pytest.mark.parametrize(
    "evidence",
    [
        MailEvidence("<1@example.org>", "Rechnung"),
        FactEvidence(IdentifierKind.INVOICE_NUMBER, "4711"),
        TargetEvidence(FactEvidence(IdentifierKind.CONTRACT_NUMBER, "V-1")),
        TargetEvidence(since=date(2026, 1, 1)),
        PeriodEvidence(FieldId(new_id()), "2026-09"),
        LetterDateEvidence(date(2026, 6, 18)),
    ],
    ids=lambda evidence: evidence.kind.value,
)
def test_the_api_gives_the_evidence_as_it_is_logged(evidence: Evidence) -> None:
    given = evidence_out(evidence)
    assert given is not None
    assert given.model_dump(mode="json", exclude_none=True) == evidence_to_json(evidence)
    assert evidence_out(None) is None
