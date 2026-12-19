"""Master data maintained through a role, by someone who is no admin: what comes back and what
stays of what they do not see (`.knowledge/plans/roles-and-proposals.md`)."""

import pytest

from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import ConflictError, PermissionDeniedError, ValidationError
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from tests.builders import incoming
from tests.contracts.images import image
from tests.unit.services.support import World

PNG = image((200, 100))


async def _maintainer(world: World, *rights: TokenRight) -> tuple[User, User]:
    """An admin, and a clerk with a role of `rights` (default: maintaining contacts)."""
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    given = list(rights) or [TokenRight.MANAGE_CONTACTS]
    await world.roles.create(Actor(admin.id), "Master data", given, [clerk.id])
    return admin, clerk


async def _with_hidden(world: World, admin: User) -> tuple[Identifier, Identifier]:
    """A contact ACME with a customer number of another person and a rejected contract number,
    which only an admin sees."""
    other = await world.user("other")
    theirs = Identifier(IdentifierKind.CUSTOMER_NUMBER, "4711", user_id=other.id)
    acme = await world.master_data.create_contact(Actor(admin.id), "ACME", identifiers=[theirs])
    rejected = Identifier(IdentifierKind.CONTRACT_NUMBER, "V-1", IdentifierSource.REJECTED)
    await world.master_data.reject_identifier(Actor(admin.id), acme.id, rejected.key)
    return theirs, rejected


async def test_what_a_maintainer_changes_comes_back_as_they_see_it(world: World) -> None:
    admin, clerk = await _maintainer(world)
    await _with_hidden(world, admin)
    acme = (await world.master_data.list_contacts(Actor(admin.id)))[0]
    domain = Identifier(IdentifierKind.EMAIL_DOMAIN, "acme.example")

    renamed = await world.master_data.change_contact(Actor(clerk.id), acme.id, name="ACME Ltd")
    assert not renamed.identifiers
    added = await world.master_data.add_identifier(Actor(clerk.id), acme.id, domain)
    assert [item.key for item in added.identifiers] == [domain.key]
    with_logo = await world.logos.upload(Actor(clerk.id), acme.id, PNG)
    assert [item.key for item in with_logo.identifiers] == [domain.key]
    made = await world.master_data.create_contact(Actor(clerk.id), "Nord", identifiers=[])
    assert not made.identifiers

    # An admin sees all of them, in the answer too.
    again = await world.master_data.change_contact(Actor(admin.id), acme.id, name="ACME")
    assert len(again.identifiers) == 3


async def test_a_maintainer_s_save_keeps_the_identifiers_they_do_not_see(world: World) -> None:
    admin, clerk = await _maintainer(world)
    theirs, rejected = await _with_hidden(world, admin)
    acme = (await world.master_data.list_contacts(Actor(admin.id)))[0]
    domain = Identifier(IdentifierKind.EMAIL_DOMAIN, "acme.example")

    # As the web sends the dialog: the rows the clerk sees, no rejected ones.
    await world.master_data.change_contact(
        Actor(clerk.id), acme.id, identifiers=[domain], rejected_identifiers=[]
    )
    kept = await world.master_data.get_contact(Actor(admin.id), acme.id)
    assert {(item.key, item.source, item.user_id) for item in kept.identifiers} == {
        (domain.key, IdentifierSource.MANUAL, None),
        (theirs.key, IdentifierSource.MANUAL, theirs.user_id),
        (rejected.key, IdentifierSource.REJECTED, None),
    }

    # Entering a value they cannot see takes the place of the hidden one.
    await world.master_data.change_contact(
        Actor(clerk.id), acme.id, identifiers=[domain, Identifier(*rejected.key)]
    )
    kept = await world.master_data.get_contact(Actor(admin.id), acme.id)
    assert {(item.key, item.source) for item in kept.identifiers} == {
        (domain.key, IdentifierSource.MANUAL),
        (theirs.key, IdentifierSource.MANUAL),
        (rejected.key, IdentifierSource.MANUAL),
    }

    # An admin replaces all of them.
    await world.master_data.change_contact(
        Actor(admin.id), acme.id, identifiers=[], rejected_identifiers=[]
    )
    assert not (await world.master_data.get_contact(Actor(admin.id), acme.id)).identifiers


async def test_who_maintains_contacts_enables_a_topic_by_choosing_it(world: World) -> None:
    admin, clerk = await _maintainer(world)
    creator = await world.user("creator")
    await world.roles.create(
        Actor(admin.id), "New contacts", [TokenRight.MANAGE_CONTACTS_CREATE], [creator.id]
    )
    work = await world.master_data.create_tag(Actor(admin.id), "Work", scope=TagScope.TOPIC)
    nord = await world.master_data.create_contact(Actor(admin.id), "Nord")

    async def choose(user: User) -> None:
        document = await world.pipeline().receive(
            Actor(user.id), incoming(f"%PDF-1.7 {user.id}".encode()), filename="x.pdf"
        )
        await world.drain()
        changes = DocumentChanges(contact_id=nord.id, topic_id=work.id)
        await world.documents.change_metadata(Actor(user.id), document.id, changes)

    with pytest.raises(ValidationError, match="who maintains contacts"):
        await choose(creator)
    await choose(clerk)
    assert (await world.master_data.get_contact(Actor(admin.id), nord.id)).topic_ids == {work.id}


async def test_a_type_comes_with_its_fields_only_from_who_maintains_the_fields(
    world: World,
) -> None:
    admin, clerk = await _maintainer(world, TokenRight.MANAGE_DOCUMENT_TYPES)
    gross = await world.master_data.create_field(
        Actor(admin.id), "Gross", FieldType.AMOUNT, document_type_ids=[]
    )
    with pytest.raises(PermissionDeniedError):
        await world.master_data.create_document_type(
            Actor(clerk.id), "Payslip", fields={gross.id: True}
        )
    assert not await world.master_data.list_document_types(Actor(admin.id))
    await world.master_data.create_document_type(Actor(clerk.id), "Payslip", fields={})

    await world.roles.create(Actor(admin.id), "Fields", [TokenRight.MANAGE_FIELDS], [clerk.id])
    made = await world.master_data.create_document_type(
        Actor(clerk.id), "Invoice", fields={gross.id: False}
    )
    assert made.name == "Invoice"


async def test_who_only_creates_contacts_takes_no_identifier_from_another(world: World) -> None:
    admin, creator = await _maintainer(world, TokenRight.MANAGE_CONTACTS_CREATE)
    clerk = await world.user("maintainer")
    await world.roles.create(Actor(admin.id), "Contacts", [TokenRight.MANAGE_CONTACTS], [clerk.id])
    _, rejected = await _with_hidden(world, admin)
    acme = (await world.master_data.list_contacts(Actor(admin.id)))[0]
    number = Identifier(*rejected.key)

    with pytest.raises(ConflictError):
        await world.master_data.create_contact(Actor(creator.id), "Nord", identifiers=[number])
    kept = await world.master_data.get_contact(Actor(admin.id), acme.id)
    assert rejected.key in {item.key for item in kept.identifiers}
    assert [item.name for item in await world.master_data.list_contacts(Actor(admin.id))] == [
        "ACME"
    ]

    # Who maintains contacts takes it over.
    await world.master_data.create_contact(Actor(clerk.id), "Nord", identifiers=[number])
    moved = await world.master_data.get_contact(Actor(admin.id), acme.id)
    assert rejected.key not in {item.key for item in moved.identifiers}
