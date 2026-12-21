"""Profiles over HTTP: display names, private data, identifiers of persons, and the persons a
document names.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from collections.abc import AsyncIterator
from uuid import UUID

import httpx2
import pytest

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.outbound.memory import FakeParser
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.identity import TokenScope
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.labels import grid_layout
from lekto.core.domain.pipeline import Node
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from tests.api import auth, bearer
from tests.person_numbers import tax_id
from tests.unit.adapters.rest.support import (
    OWN_PROFILE,
    Api,
    api_with,
    change_profile,
    read_profile,
    upload,
)

TAX_ID = tax_id()
TEXT = f"""\
Finanzamt Musterstadt
Frau Erika Mustermann
Steuer-ID {TAX_ID[:2]} {TAX_ID[2:5]} {TAX_ID[5:8]} {TAX_ID[8:]}
Kundennummer K-4711
"""


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    async with api_with(adapters={"parser": FakeParser(TEXT, grid_layout(TEXT))}) as made:
        yield made


async def patch(api: Api, path: str, body: object, headers: dict[str, str]) -> httpx2.Response:
    return await api.client.patch(f"{PREFIX}{path}", json=body, headers=headers)


async def get(api: Api, path: str, headers: dict[str, str]) -> httpx2.Response:
    return await api.client.get(f"{PREFIX}{path}", headers=headers)


async def test_the_own_profile_and_the_display_name_others_see(api: Api) -> None:
    erika, bob = await api.user("erika"), await api.user("bob")
    empty = await read_profile(api, erika)
    assert empty.status_code == 200, empty.text
    assert empty.json() == {
        "user_id": str(erika.id),
        "display_name": None,
        "aliases": [],
        "birth_date": None,
        "email": None,
        "identifiers": [],
        "numbers": [],
    }
    body = {
        "display_name": "Erika Mustermann",
        "aliases": ["E. Mustermann"],
        "birth_date": "1980-06-15",
        "email": "Erika@Mail.Example",
        "identifiers": [{"kind": "tax_id", "value": TAX_ID}],
    }
    changed = await change_profile(api, erika, body)
    assert changed.status_code == 200, changed.text
    assert changed.json()["email"] == "erika@mail.example"
    assert changed.json()["identifiers"] == [{"kind": "tax_id", "value": TAX_ID}]
    # Only what is given changes.
    kept = await change_profile(api, erika, {"birth_date": None})
    assert kept.json()["aliases"] == ["E. Mustermann"]
    assert kept.json()["birth_date"] is None

    users = (await get(api, "/users", auth(bob))).json()
    listed = next(item for item in users if item["id"] == str(erika.id))
    assert listed["display_name"] == "Erika Mustermann"
    assert "aliases" not in listed and "email" not in listed
    me = (await get(api, "/auth/me", auth(erika))).json()
    assert me["user"]["display_name"] == "Erika Mustermann"


async def test_only_the_user_and_admins_see_a_profile(api: Api) -> None:
    erika, bob, admin = await api.user("erika"), await api.user("bob"), await api.admin()
    path = f"/users/{erika.id}/profile"
    assert (await read_profile(api, bob, path)).status_code == 403
    assert (await change_profile(api, bob, {"display_name": "X"}, path)).status_code == 403
    assert (await read_profile(api, erika, path)).status_code == 200
    changed = await change_profile(api, admin, {"display_name": "Erika Mustermann"}, path)
    assert changed.status_code == 200, changed.text
    assert (await read_profile(api, admin, path)).json()["display_name"] == "Erika Mustermann"
    assert (await read_profile(api, admin, f"/users/{UUID(int=1)}/profile")).status_code == 404


async def test_a_profile_needs_a_session_and_an_admin_token_fills_name_email_and_aliases(
    api: Api,
) -> None:
    erika, admin = await api.user("erika"), await api.admin()
    private = {"aliases": ["E. Mustermann"], "birth_date": "1980-06-15", "email": "a@x.example"}
    assert (await change_profile(api, erika, private)).status_code == 200
    # Her own token reads and changes nothing of it.
    assert (await get(api, OWN_PROFILE, auth(erika))).status_code == 403
    assert (await patch(api, OWN_PROFILE, {"display_name": "A"}, auth(erika))).status_code == 403
    path = f"/users/{erika.id}/profile"
    assert (await get(api, path, auth(erika))).status_code == 403
    # An admin's token (a migration, a script) sees and sets the display name, e-mail and
    # aliases alone.
    seen = (await get(api, path, auth(admin))).json()
    assert seen["email"] == "a@x.example" and seen["aliases"] == ["E. Mustermann"]
    assert seen["birth_date"] is None and seen["identifiers"] == []
    filled = await patch(
        api, path, {"display_name": "Erika Mustermann", "aliases": ["E. M."]}, auth(admin)
    )
    assert filled.status_code == 200, filled.text
    refused = await patch(api, path, {"birth_date": None}, auth(admin))
    assert refused.status_code == 403
    assert refused.json()["reason"]["code"] == "session_needed_profile"
    after = (await read_profile(api, erika)).json()
    assert after["aliases"] == ["E. M."] and after["birth_date"] == "1980-06-15"
    _, read_only = await api.services.auth.create_api_token(Actor(admin.id), "r", TokenScope.READ)
    assert (await patch(api, path, {"email": None}, bearer(read_only))).status_code == 403


async def test_display_names_are_unique_and_never_another_users_username(api: Api) -> None:
    erika, bob = await api.user("erika"), await api.user("bob")
    assert (
        await change_profile(api, erika, {"display_name": "Erika B", "aliases": ["Ann"]})
    ).is_success
    # Another user's display name, or username, is taken.
    for body in ({"display_name": "erika b"}, {"display_name": "ERIKA"}):
        taken = await change_profile(api, bob, body)
        assert taken.status_code == 409, body
    # Her own username she may take.
    assert (await change_profile(api, erika, {"display_name": "erika"})).status_code == 200
    # Aliases are private: another user's alias, or display name, is no conflict.
    assert (await change_profile(api, bob, {"aliases": ["ERIKA B"]})).status_code == 200
    assert (await change_profile(api, bob, {"display_name": "Ann"})).status_code == 200
    twice = await change_profile(api, bob, {"display_name": "Bobby", "aliases": ["bobby"]})
    assert twice.status_code == 422
    # The same alias twice stands once, and a line break is a space.
    kept = await change_profile(api, bob, {"aliases": ["Nord", "nord", "Nord\nAG"]})
    assert kept.status_code == 200, kept.text
    assert kept.json()["aliases"] == ["Nord", "Nord AG"]
    admin = await api.admin()
    created = await api.client.post(
        f"{PREFIX}/users", json={"username": "carla", "display_name": "Ann"}, headers=auth(admin)
    )
    assert created.status_code == 409
    # A new username that is another user's display name.
    created = await api.client.post(
        f"{PREFIX}/users", json={"username": "ann"}, headers=auth(admin)
    )
    assert created.status_code == 409
    created = await api.client.post(
        f"{PREFIX}/users", json={"username": "carla", "display_name": "Carla"}, headers=auth(admin)
    )
    assert created.status_code == 201, created.text
    assert created.json()["display_name"] == "Carla"


async def test_identifiers_of_persons_and_of_contacts(api: Api) -> None:
    erika, admin = await api.user("erika"), await api.admin()
    wrong = await change_profile(
        api, erika, {"identifiers": [{"kind": "meter_number", "value": "12345678"}]}
    )
    assert wrong.status_code == 422
    invalid = await change_profile(api, erika, {"identifiers": [{"kind": "tax_id", "value": "1"}]})
    assert invalid.status_code == 422
    future = await change_profile(api, erika, {"birth_date": "2999-01-01"})
    assert future.status_code == 422

    iban = "DE89370400440532013000"
    bank = await api.services.master_data.create_contact(Actor(admin.id), "Bank")
    mine = await change_profile(api, erika, {"identifiers": [{"kind": "iban", "value": iban}]})
    assert mine.status_code == 200, mine.text
    # A contact carries no IBAN: neither hers nor any other.
    refused = await api.client.post(
        f"{PREFIX}/contacts/{bank.id}/identifiers",
        json={"kind": "iban", "value": iban},
        headers=auth(admin),
    )
    assert refused.status_code == 422
    # A contact's customer number names the user it belongs to.
    named = await api.client.post(
        f"{PREFIX}/contacts/{bank.id}/identifiers",
        json={"kind": "customer_number", "value": "K-4711", "user_id": str(erika.id)},
        headers=auth(admin),
    )
    assert named.status_code == 200, named.text
    assert named.json()["identifiers"][0]["user_id"] == str(erika.id)
    # Her contract only she and admins see.
    bob = await api.user("bob")
    assert (await get(api, f"/contacts/{bank.id}", auth(erika))).json()["identifiers"][0][
        "user_id"
    ] == str(erika.id)
    for listed in (
        (await get(api, "/contacts", auth(bob))).json()[0],
        (await get(api, f"/contacts/{bank.id}", auth(bob))).json(),
    ):
        assert listed["identifiers"] == []
    unknown = await api.client.post(
        f"{PREFIX}/contacts/{bank.id}/identifiers",
        json={"kind": "customer_number", "value": "K-4712", "user_id": str(UUID(int=1))},
        headers=auth(admin),
    )
    assert unknown.status_code == 404
    personal_kind = await api.client.post(
        f"{PREFIX}/contacts/{bank.id}/identifiers",
        json={"kind": "tax_id", "value": TAX_ID},
        headers=auth(admin),
    )
    assert personal_kind.status_code == 422


async def test_the_persons_a_document_names(api: Api) -> None:
    erika, reader, admin = await api.user("erika"), await api.user("reader"), await api.admin()
    await change_profile(
        api,
        erika,
        {"display_name": "Erika Mustermann", "identifiers": [{"kind": "tax_id", "value": TAX_ID}]},
    )
    shared = await api.services.spaces.create(Actor(erika.id), "Shared")
    await api.services.spaces.set_member(Actor(erika.id), shared.id, reader.id, SpaceRole.READ)
    document = await upload(api, auth(erika), space=str(shared.id))

    facts = (await get(api, f"/documents/{document}/facts", auth(erika))).json()
    (person,) = facts["persons"]
    assert person["user_id"] == str(erika.id)
    assert person["name"] == "Erika Mustermann"
    assert person["strength"] == "hard"
    assert person["evidence"] == ["tax_id", "name"]
    assert person["spans"]
    # Her tax ID is no unknown identifier, the customer number is.
    assert [item["kind"] for item in facts["identifiers"]] == ["customer_number"]
    assert (await get(api, f"/documents/{document}/facts", auth(admin))).json()["persons"]
    read = await get(api, f"/documents/{document}/facts", auth(reader))
    assert read.status_code == 200, read.text
    assert read.json()["persons"] is None

    # The facts signal keeps ids and kinds for the judge, never the values.
    async with api.container.unit_of_work() as uow:
        log = await uow.processing_log.list_for(DocumentId(UUID(document)))
    (output,) = [run.result.output for run in log if run.node is Node.SIGNAL_FACTS]
    assert output["persons"] == [
        {"user_id": str(erika.id), "strength": "hard", "evidence": ["tax_id", "name"]}
    ]
    assert TAX_ID not in str(output)


async def test_a_deleted_user_takes_their_profile_along_and_keeps_their_name(api: Api) -> None:
    erika, admin = await api.user("erika"), await api.admin()
    await change_profile(api, erika, {"display_name": "E. Mustermann", "aliases": ["Ann"]})
    bank = await api.services.master_data.create_contact(
        Actor(admin.id),
        "Bank",
        identifiers=[
            Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K-4711", user_id=UserId(erika.id))
        ],
    )
    async with api.sign_in(admin) as session:
        deleted = await session.client.delete(f"{PREFIX}/users/{erika.id}", headers=session.headers)
    assert deleted.status_code == 204, deleted.text
    async with api.container.unit_of_work() as uow:
        assert await uow.profiles.find(erika.id) is None
        contact = await uow.contacts.get(bank.id)
    assert contact.identifiers == []  # her number went with her
    # The display name stays hers: history names her by it.
    bob = await api.user("bob")
    reused = await change_profile(api, bob, {"display_name": "E. Mustermann"})
    assert reused.status_code == 409, reused.text
    shown = await api.client.get(f"{PREFIX}/users/{erika.id}", headers=auth(bob))
    assert shown.json()["display_name"] == "E. Mustermann"
    assert shown.json()["deleted_at"] is not None


async def test_what_is_private_finds_a_person_only_for_them_and_admins(api: Api) -> None:
    erika, bob, admin = await api.user("erika"), await api.user("bob"), await api.admin()
    # The text has her alias and her tax ID, not her display name.
    await change_profile(
        api,
        erika,
        {
            "display_name": "Jane Doe",
            "aliases": ["Erika Mustermann"],
            "identifiers": [{"kind": "tax_id", "value": TAX_ID}],
        },
    )
    document = await upload(api, auth(bob))  # into his personal space
    facts = (await get(api, f"/documents/{document}/facts", auth(bob))).json()
    assert facts["persons"] == []
    log = (await get(api, f"/documents/{document}/log", auth(bob))).json()
    (entry,) = [item for item in log if item["node"] == "signal_facts"]
    assert entry["output"]["persons"] == []
    # He shares his space with her: she sees herself, as the admin does.
    personal = (await api.services.spaces.list_spaces(Actor(bob.id)))[0]
    await api.services.spaces.set_member(Actor(bob.id), personal.id, erika.id, SpaceRole.EDIT)
    for viewer in (erika, admin):
        (person,) = (await get(api, f"/documents/{document}/facts", auth(viewer))).json()["persons"]
        assert (person["strength"], person["evidence"]) == ("hard", ["tax_id", "alias"])
    # Named by her display name, anyone who edits the space sees that, and nothing more.
    await change_profile(api, erika, {"display_name": "Erika Mustermann", "aliases": []})
    (person,) = (await get(api, f"/documents/{document}/facts", auth(bob))).json()["persons"]
    assert (person["strength"], person["evidence"]) == ("weak", ["name"])
