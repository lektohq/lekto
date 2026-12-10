"""`/identifiers/open`: the open identifiers, where one stands, decisions.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import json

import pytest

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.outbound.memory.unit_of_work import MemoryContactRepository
from lekto.core.domain.document_facts import DocumentFact, FactOrigin, role_of
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.labels import grid_layout
from lekto.core.domain.master_data import Contact
from lekto.core.domain.profiles import Profile
from lekto.core.domain.users import User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services import open_identifiers
from lekto.core.services.objects import structure_key, text_key
from tests import builders
from tests.api import auth
from tests.unit.adapters.rest.support import Api

URL = f"{PREFIX}/identifiers/open"
CUSTOMER = (IdentifierKind.CUSTOMER_NUMBER, "12345678")
SITE = (IdentifierKind.EMAIL_DOMAIN, "stadtwerke-nord.example")
TEXT = "Kundennummer 12345678, service@stadtwerke-nord.example"


async def seeded(api: Api, owner: User | None = None) -> Contact:
    owner = owner or await api.user()
    contact = Contact.create(name="Stadtwerke", now=builders.NOW)
    contact.set_learned([Identifier(*CUSTOMER, IdentifierSource.LEARNED)])
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        space = await uow.spaces.get_personal(owner.id)
        for _ in range(2):
            document = builders.processed(owner, space)
            document.contact_id = contact.id
            document.mark_confirmed(builders.NOW)
            await uow.documents.add(document)
            await uow.document_facts.replace_found(
                document.id,
                [
                    DocumentFact(
                        kind=kind,
                        value=value,
                        role=role_of(kind),
                        origins=frozenset({FactOrigin.PATTERN}),
                        written=value,
                        position=TEXT.index(value),
                    )
                    for kind, value in (CUSTOMER, SITE)
                ],
            )
            await api.container.object_store.put(
                text_key(document.id), TEXT.encode(), content_type="text/plain"
            )
            await api.container.object_store.put(
                structure_key(document.id),
                json.dumps(grid_layout(TEXT)).encode(),
                content_type="application/json",
            )
        await uow.commit()
    return contact


async def test_admins_see_the_open_identifiers(api: Api) -> None:
    contact = await seeded(api)
    user, admin = await api.user(), await api.admin()
    assert (await api.client.get(URL, headers=auth(user))).status_code == 403
    found = await api.client.get(f"{URL}?source=learned", headers=auth(admin))
    assert found.status_code == 200
    page = found.json()
    assert page["items"] == [
        {
            "kind": "customer_number",
            "value": "12345678",
            "ref": api.container.refs.seal("12345678", context="customer_number"),
            "written": "12345678",
            "source": "learned",
            "contacts": [{"id": str(contact.id), "name": "Stadtwerke"}],
            "person": None,
            "documents": 2,
            "last": builders.NOW.date().isoformat(),
            # Two documents of its contact, at no other: confirm it.
            "recommendation": {
                "action": "confirm",
                "reason": {
                    "code": "recommend_confirm",
                    "params": {"count": 2, "name": "Stadtwerke"},
                    "subject": None,
                    "rule": None,
                    "field": None,
                },
            },
        }
    ]
    assert (page["total"], page["counts"], page["kinds"]) == (
        1,
        {"learned": 1, "suggested": 1},
        {"customer_number": 1},
    )
    # Over every source: the learned one and the domain suggested (it fits the contact's name).
    assert (page["recommended"], page["to_confirm"]) == (2, 2)
    summary = await api.client.get(f"{URL}/summary", headers=auth(admin))
    assert summary.json() == {"learned": 1, "suggested": 1}

    site = api.container.refs.seal(SITE[1], context="email_domain")
    detail = await api.client.get(f"{URL}/email_domain/{site}", headers=auth(admin))
    assert detail.status_code == 200
    assert detail.json()["identifier"]["ref"] == site
    (place, _) = detail.json()["places"]
    assert place["role"] == "contact"
    assert place["excerpt"] == {
        "before": "Kundennummer 12345678, service@",
        "match": "stadtwerke-nord.example",
        "after": "",
    }
    # Where the pages show it, the fact's own place marked.
    (occurrence,) = place["occurrences"]
    assert occurrence["own"] is True
    (location,) = occurrence["locations"]
    assert location["page"] == 1
    # The box is the word it stands in, the address.
    assert round(location["boxes"][0]["x"] * 80) == TEXT.index("service@")
    gone = api.container.refs.seal("nowhere.example", context="email_domain")
    missing = await api.client.get(f"{URL}/email_domain/{gone}", headers=auth(admin))
    assert (missing.status_code, missing.json()["reason"]["code"]) == (404, "identifier_not_open")
    for wrong in (f"customer_number/{site}", "email_domain/stadtwerke-nord.example"):
        refused = await api.client.get(f"{URL}/{wrong}", headers=auth(admin))
        assert (refused.status_code, refused.json()["reason"]["code"]) == (422, "ref_unknown")


async def test_open_identifiers_are_found_by_words_in_the_body(api: Api) -> None:
    await seeded(api)
    user, admin = await api.user(), await api.admin()
    search = f"{URL}/search"
    assert (await api.client.post(search, json={"q": "x"}, headers=auth(user))).status_code == 403
    found = await api.client.post(
        search, params={"source": "learned"}, json={"q": "1234 5678"}, headers=auth(admin)
    )
    assert found.status_code == 200, found.text
    assert [item["value"] for item in found.json()["items"]] == ["12345678"]
    none = await api.client.post(search, json={"q": "Gaswerke"}, headers=auth(admin))
    assert none.json()["items"] == []
    assert (await api.client.post(search, json={}, headers=auth(admin))).status_code == 422
    # The list takes no words.
    listed = await api.client.get(URL, params={"q": "Gaswerke"}, headers=auth(admin))
    assert listed.json()["total"] == 2


async def test_refs_name_a_value_without_showing_it(api: Api) -> None:
    user, admin = await api.user(), await api.admin()
    refs = f"{PREFIX}/identifiers/refs"
    made = await api.client.post(
        refs, json={"kind": "iban", "value": "de89 3704 0044 0532 0130 00"}, headers=auth(user)
    )
    assert made.status_code == 200, made.text
    ref = made.json()["ref"]
    assert made.json() == {"kind": "iban", "value": "DE89370400440532013000", "ref": ref}
    assert "DE89" not in ref
    again = await api.client.post(
        refs, json={"kind": "iban", "value": "DE89370400440532013000"}, headers=auth(user)
    )
    assert again.json()["ref"] == ref
    read = await api.client.get(f"{refs}/iban/{ref}", headers=auth(admin))
    assert read.json() == made.json()
    bad = await api.client.post(refs, json={"kind": "iban", "value": "DE00"}, headers=auth(user))
    assert bad.status_code == 422
    other = await api.client.get(f"{refs}/customer_number/{ref}", headers=auth(user))
    assert (other.status_code, other.json()["reason"]["code"]) == (422, "ref_unknown")
    assert (await api.client.get(f"{refs}/iban/{ref}")).status_code == 401


async def test_a_reference_opens_only_for_a_value_found_elsewhere(api: Api) -> None:
    """A reference in another user's address tells nothing: anyone but an admin learns
    only a value they find elsewhere, a fact of a document within their reach, an identifier
    of a contact as they see it, or one of their profile."""
    admin, jane, john = await api.admin(), await api.user(), await api.user()
    # Jane's documents carry the customer number, learned at a contact nobody else sees it at.
    await seeded(api, owner=jane)
    site = Identifier(IdentifierKind.EMAIL_DOMAIN, "muster-werke.example")
    iban = Identifier.parse(IdentifierKind.IBAN, "DE21123456780000012345")
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(
            Contact.create(name="Muster Werke", now=builders.NOW, identifiers=[site])
        )
        await uow.profiles.add(Profile(id=john.id, identifiers=[iban]))
        await uow.commit()
    refs = f"{PREFIX}/identifiers/refs"

    async def ref_of(kind: IdentifierKind, value: str) -> str:
        body = {"kind": kind.value, "value": value}
        made = await api.client.post(refs, json=body, headers=auth(john))
        assert made.status_code == 200, made.text
        return str(made.json()["ref"])

    for (kind, value), readers, others in (
        (CUSTOMER, (admin, jane), (john,)),
        (site.key, (admin, jane, john), ()),
        (iban.key, (admin, john), (jane,)),
    ):
        url = f"{refs}/{kind.value}/{await ref_of(kind, value)}"
        for reader in readers:
            read = await api.client.get(url, headers=auth(reader))
            assert read.json()["value"] == value, (value, reader.username)
        for other in others:
            refused = await api.client.get(url, headers=auth(other))
            assert (refused.status_code, refused.json()["reason"]["code"]) == (422, "ref_unknown")
            assert value not in refused.text


async def test_a_reference_is_checked_once_without_reading_every_contact(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The value is looked up at the contact that carries it, not in every contact, and a
    person's kind is refused before the reference is opened, in one check."""
    user = await api.user()
    number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "12345")
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(
            Contact.create(name="Muster Werke", now=builders.NOW, identifiers=[number])
        )
        await uow.commit()

    async def every_contact(self: object) -> list[Contact]:
        raise AssertionError("read every contact")

    monkeypatch.setattr(MemoryContactRepository, "list_all", every_contact)
    refs = f"{PREFIX}/identifiers/refs"
    known = api.container.refs.seal("12345", context="customer_number")
    read = await api.client.get(f"{refs}/customer_number/{known}", headers=auth(user))
    assert read.json()["value"] == "12345", read.text
    unknown = api.container.refs.seal("54321", context="customer_number")
    refused = await api.client.get(f"{refs}/customer_number/{unknown}", headers=auth(user))
    assert (refused.status_code, refused.json()["reason"]["code"]) == (422, "ref_unknown")
    broken = await api.client.get(f"{refs}/tax_id/{known}", headers=auth(user))
    assert (broken.status_code, broken.json()["reason"]["code"]) == (403, "fact_filter_of_person")


async def test_only_admins_turn_a_persons_number_into_its_reference_and_back(api: Api) -> None:
    """A reference in an address must tell nobody the value they could not find documents by:
    a person's kinds, as the `fact` filter, only for admins."""
    admin, user = await api.admin(), await api.user()
    refs = f"{PREFIX}/identifiers/refs"
    tax_id = {"kind": "tax_id", "value": "86095742719"}
    made = await api.client.post(refs, json=tax_id, headers=auth(admin))
    assert made.status_code == 200, made.text
    ref = made.json()["ref"]
    read = await api.client.get(f"{refs}/tax_id/{ref}", headers=auth(admin))
    assert read.json()["value"] == "86095742719"
    for response in (
        await api.client.post(refs, json=tax_id, headers=auth(user)),
        await api.client.get(f"{refs}/tax_id/{ref}", headers=auth(user)),
    ):
        assert response.status_code == 403, response.text
        assert response.json()["reason"]["code"] == "fact_filter_of_person"
        assert "86095742719" not in response.text


async def test_decisions_come_back_one_by_one(api: Api) -> None:
    contact = await seeded(api)
    admin = await api.admin()
    decided = await api.client.post(
        f"{URL}/decisions",
        json={
            "decisions": [
                {"kind": "customer_number", "value": "12345678", "action": "confirm"},
                {"kind": "meter_number", "value": "999", "action": "reject"},
            ]
        },
        headers=auth(admin),
    )
    assert decided.status_code == 200
    (done, failed) = decided.json()
    assert (done["done"], done["reason"]) == (True, None)
    assert (failed["done"], failed["reason"]["code"]) == (False, "identifier_not_open")
    async with api.container.unit_of_work() as uow:
        stored = await uow.contacts.get(contact.id)
    assert [(item.key, item.source) for item in stored.identifiers] == [
        (CUSTOMER, IdentifierSource.MANUAL)
    ]
    empty = await api.client.post(f"{URL}/decisions", json={"decisions": []}, headers=auth(admin))
    assert empty.status_code == 422


async def test_the_recommended_are_confirmed_at_once(api: Api) -> None:
    contact = await seeded(api)
    admin = await api.admin()
    only = await api.client.get(URL, params={"recommended": True}, headers=auth(admin))
    assert [item["value"] for item in only.json()["items"]] == [CUSTOMER[1], SITE[1]]
    done = await api.client.post(f"{URL}/recommended", headers=auth(admin))
    assert done.status_code == 200, done.text
    assert done.json() == [
        {"kind": "customer_number", "value": CUSTOMER[1], "done": True, "reason": None},
        {"kind": "email_domain", "value": SITE[1], "done": True, "reason": None},
    ]
    after = (await api.client.get(URL, headers=auth(admin))).json()
    assert (after["counts"]["learned"], after["counts"]["suggested"], after["to_confirm"]) == (
        0,
        0,
        0,
    )
    async with api.container.unit_of_work() as uow:
        stored = await uow.contacts.get(contact.id)
    assert any(item.value == CUSTOMER[1] and item.source.value == "manual"
               for item in stored.identifiers)  # fmt: skip
    user = await api.user()
    refused = await api.client.post(f"{URL}/recommended", headers=auth(user))
    assert refused.status_code == 403


async def test_more_recommended_than_a_request_may_name_are_confirmed_all(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit of a request's decisions does not hold back the button, which names none,
    also with more than 200 recommended."""
    monkeypatch.setattr(open_identifiers, "MAX_DECISIONS", 1)
    await seeded(api)
    admin = await api.admin()
    done = await api.client.post(f"{URL}/recommended", headers=auth(admin))
    assert done.status_code == 200, done.text
    assert [(item["value"], item["done"]) for item in done.json()] == [
        (CUSTOMER[1], True),
        (SITE[1], True),
    ]


async def test_where_an_identifier_stands_in_the_documents_the_caller_reads(api: Api) -> None:
    """The newest documents with the fact within the caller's reach, each place marked."""
    owner = await api.user()
    await seeded(api, owner)
    places = f"{PREFIX}/identifiers/places"
    customer = api.container.refs.seal(CUSTOMER[1], context="customer_number")
    found = await api.client.get(f"{places}/customer_number/{customer}", headers=auth(owner))
    assert found.status_code == 200, found.text
    listed = found.json()["places"]
    assert len(listed) == 2
    assert listed[0]["excerpt"]["match"] == "12345678"
    assert [item["own"] for item in listed[0]["occurrences"]] == [True]
    # Another user reads none of them; a person's kind is for admins; a broken reference.
    other = await api.user()
    nothing = await api.client.get(f"{places}/customer_number/{customer}", headers=auth(other))
    assert nothing.json() == {"places": []}
    tax = api.container.refs.seal("12345678911", context="tax_id")
    assert (await api.client.get(f"{places}/tax_id/{tax}", headers=auth(other))).status_code == 403
    broken = await api.client.get(f"{places}/iban/{customer}", headers=auth(other))
    assert (broken.status_code, broken.json()["reason"]["code"]) == (422, "ref_unknown")


async def test_where_an_identifier_stands_in_one_document(api: Api) -> None:
    owner = await api.user()
    await seeded(api, owner)
    async with api.container.unit_of_work() as uow:
        (first, *_) = await uow.documents.query_visible(owner.id, DocumentFilter(), limit=5)
    customer = api.container.refs.seal(CUSTOMER[1], context="customer_number")
    url = f"{PREFIX}/documents/{first.id}/places/customer_number/{customer}"
    found = await api.client.get(url, headers=auth(owner))
    assert found.status_code == 200, found.text
    assert found.json()["excerpt"]["match"] == "12345678"
    assert [item["own"] for item in found.json()["occurrences"]] == [True]
    # A document the caller does not read.
    stranger = await api.user()
    assert (await api.client.get(url, headers=auth(stranger))).status_code == 404


async def test_a_value_a_document_lacks_is_named_only_to_who_finds_it_elsewhere(
    api: Api,
) -> None:
    """A reference from another user's address tells nothing, as `GET /identifiers/refs`: the
    place of a value the own document lacks is refused as a reference that names
    nothing, unless the caller finds the value elsewhere (here: a contact's number entered by
    hand); then the document has no such fact."""
    owner = await api.user()
    await seeded(api, owner)
    async with api.container.unit_of_work() as uow:
        (first, *_) = await uow.documents.query_visible(owner.id, DocumentFilter(), limit=5)
    value = "12345"
    other = api.container.refs.seal(value, context="customer_number")
    url = f"{PREFIX}/documents/{first.id}/places/customer_number/{other}"
    refused = await api.client.get(url, headers=auth(owner))
    assert (refused.status_code, refused.json()["reason"]["code"]) == (422, "ref_unknown")
    assert value not in refused.text
    number = Identifier(IdentifierKind.CUSTOMER_NUMBER, value)
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(
            Contact.create(name="Muster Werke", now=builders.NOW, identifiers=[number])
        )
        await uow.commit()
    missing = await api.client.get(url, headers=auth(owner))
    assert (missing.status_code, missing.json()["reason"]["code"]) == (404, "fact_not_found")
    assert missing.json()["reason"]["params"]["value"] == value
