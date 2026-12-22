"""Another contact's identifier that a new one takes: one entered by hand is a conflict, which
names the contact only to whoever sees that identifier; a learned or rejected one gives way.
The same on both ways of giving one, to a contact and to one's own profile."""

from collections.abc import Awaitable, Callable

import pytest

from lekto.core.domain.errors import ConflictError
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.master_data import Contact
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from lekto.core.services.profiles import ProfileChanges, ProfileService, new_profile_hints
from tests import builders
from tests.unit.services.support import World

IBAN = "DE89370400440532013000"

type Give = Callable[[World, User], Awaitable[None]]


async def _to_a_contact(world: World, viewer: User) -> None:
    taker = await world.master_data.create_contact(Actor(viewer.id), "Taker")
    given = Identifier(IdentifierKind.CUSTOMER_NUMBER, IBAN)
    await world.master_data.add_identifier(Actor(viewer.id), taker.id, given)


async def _to_the_profile(world: World, viewer: User) -> None:
    service = ProfileService(world.uow, world.clock, zone=world.zone)
    given = Identifier(IdentifierKind.IBAN, IBAN)
    await service.update(Actor(viewer.id), viewer.id, ProfileChanges(identifiers=[given]))


WAYS: dict[str, tuple[Give, ReasonCode]] = {
    "contact": (_to_a_contact, ReasonCode.IDENTIFIER_OF_CONTACT),
    "profile": (_to_the_profile, ReasonCode.PROFILE_IDENTIFIER_OF_CONTACT),
}


async def _viewer(world: World, role: Role = Role.USER) -> User:
    """A user who may maintain contacts."""
    admin = await world.user("admin", role=Role.ADMIN)
    viewer = await world.user("viewer", role=role)
    rights = [TokenRight.MANAGE_CONTACTS]
    await world.roles.create(Actor(admin.id), "Master data", rights, [viewer.id])
    return viewer


async def _held(
    world: World, source: IdentifierSource, *, of: User | None = None, name: str = "Holder"
) -> Contact:
    held = Identifier(
        IdentifierKind.CONTRACT_NUMBER, IBAN, source=source, user_id=None if of is None else of.id
    )
    contact = Contact.create(name=name, now=builders.NOW)
    contact.identifiers = [held]  # as stored: `create` takes every one as entered
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    return contact


async def _identifiers(world: World, contact: Contact) -> list[Identifier]:
    async with world.uow() as uow:
        return (await uow.contacts.get(contact.id)).identifiers


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("role", [Role.USER, Role.ADMIN])
async def test_a_contact_is_named_to_whoever_sees_its_identifier(
    world: World, way: str, role: Role
) -> None:
    give, named = WAYS[way]
    viewer = await _viewer(world, role)
    holder = await _held(world, IdentifierSource.MANUAL)
    with pytest.raises(ConflictError) as refused:
        await give(world, viewer)
    assert refused.value.reason.code is named
    assert refused.value.reason.params == {"value": IBAN, "contact": "Holder"}
    assert len(await _identifiers(world, holder)) == 1


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("role", [Role.USER, Role.ADMIN])
async def test_an_identifier_the_viewer_does_not_see_is_only_taken(
    world: World, way: str, role: Role
) -> None:
    give, named = WAYS[way]
    viewer = await _viewer(world, role)
    # It names another user: they alone see it, and admins.
    await _held(world, IdentifierSource.MANUAL, of=await world.user("erika"))
    with pytest.raises(ConflictError) as refused:
        await give(world, viewer)
    if role is Role.ADMIN:
        assert refused.value.reason.code is named
    else:
        assert refused.value.reason.code is ReasonCode.IDENTIFIER_TAKEN
        assert refused.value.reason.params == {"value": IBAN}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("source", [IdentifierSource.LEARNED, IdentifierSource.REJECTED])
async def test_a_learned_or_rejected_identifier_gives_way(
    world: World, way: str, source: IdentifierSource
) -> None:
    give, _ = WAYS[way]
    viewer = await _viewer(world)
    holder = await _held(world, source)
    await give(world, viewer)
    assert await _identifiers(world, holder) == []


async def test_what_gave_way_before_a_refused_hint_stays_given_way(world: World) -> None:
    """A new user's hints are stored in part: each contact that gives way is stored as it does,
    so one that came before the conflict stays changed."""
    user = await world.user("john")
    # A contact's number of an address: its letters and digits.
    number = "JOHNEXAMPLECOM"
    contacts = [Contact.create(name=name, now=builders.NOW) for name in ("Alpha", "Beta")]
    contacts[0].identifiers = [
        Identifier(IdentifierKind.CUSTOMER_NUMBER, number, source=IdentifierSource.LEARNED)
    ]
    contacts[1].identifiers = [Identifier(IdentifierKind.CONTRACT_NUMBER, number)]
    async with world.uow() as uow:
        for contact in contacts:
            await uow.contacts.add(contact)
        await new_profile_hints(uow, user, None, "john@example.com")
        await uow.commit()
    async with world.uow() as uow:
        assert await uow.profiles.find(user.id) is None
    assert await _identifiers(world, contacts[0]) == []
    assert await _identifiers(world, contacts[1]) != []
