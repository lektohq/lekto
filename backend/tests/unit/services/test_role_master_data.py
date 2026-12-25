"""Master data maintained through a role, by someone who is no admin: what comes back and what
stays of what they do not see (`.knowledge/plans/roles-and-proposals.md`)."""

from collections.abc import Awaitable

import pytest

from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.ids import FieldId, new_id
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.retention_periods import RetentionPeriod
from lekto.core.domain.rights import (
    CONTACTS,
    DOCUMENT_TYPES,
    FIELDS,
    TAGS,
    Actor,
    TokenRight,
    Upkeep,
)
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.profiles import ProfileChanges, ProfileService
from tests.contracts.images import image
from tests.unit.services.support import World

PNG = image((200, 100))
UPKEEP = (CONTACTS, DOCUMENT_TYPES, TAGS, FIELDS)


async def _maintainer(world: World, *rights: TokenRight) -> tuple[User, User]:
    """An admin, and a clerk with a role of `rights` (default: maintaining contacts)."""
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.give(admin, clerk, *(rights or [TokenRight.MANAGE_CONTACTS]))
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
    await world.give(admin, creator, TokenRight.MANAGE_CONTACTS_CREATE)
    work = await world.master_data.create_tag(Actor(admin.id), "Work", scope=TagScope.TOPIC)
    nord = await world.master_data.create_contact(Actor(admin.id), "Nord")

    async def choose(user: User) -> None:
        document = await world.arrive(user, f"%PDF-1.7 {user.id}".encode(), filename="x.pdf")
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

    await world.give(admin, clerk, TokenRight.MANAGE_FIELDS)
    made = await world.master_data.create_document_type(
        Actor(clerk.id), "Invoice", fields={gross.id: False}
    )
    assert made.name == "Invoice"


async def test_a_type_changes_its_fields_only_for_who_maintains_the_fields(world: World) -> None:
    """Also one that takes all of them off; without any the type changes."""
    admin, clerk = await _maintainer(world, TokenRight.MANAGE_DOCUMENT_TYPES)
    data, me = world.master_data, Actor(clerk.id)
    payslip = await data.create_document_type(Actor(admin.id), "Payslip")
    gross = await data.create_field(
        Actor(admin.id), "Gross", FieldType.AMOUNT, document_type_ids=[]
    )
    for fields in ({gross.id: True}, {}):
        with pytest.raises(PermissionDeniedError) as refused:
            await data.change_document_type(me, payslip.id, name="Mine", fields=fields)
        assert refused.value.reason == because(
            ReasonCode.RIGHT_MISSING, right=TokenRight.MANAGE_FIELDS
        )
    assert (await data.get_document_type(me, payslip.id)).name == "Payslip"
    assert (await data.change_document_type(me, payslip.id, name="Wages")).name == "Wages"

    await world.give(admin, clerk, TokenRight.MANAGE_FIELDS)
    await data.change_document_type(me, payslip.id, fields={gross.id: True})
    assert (await data.get_field(me, gross.id)).is_required_for(payslip.id)


async def test_who_maintains_the_fields_hears_how_many_documents_have_a_value(
    world: World,
) -> None:
    """All of them, not only those within their reach: the number of values that go with a
    template field they delete. It opens no other number of every user's documents."""
    admin, clerk = await _maintainer(world, TokenRight.MANAGE_FIELDS)
    owner = await world.user("owner")
    note = await world.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
    for number in range(2):
        document = await world.arrive(owner, f"%PDF-1.7 {number}".encode(), filename="x.pdf")
        changes = DocumentChanges(fields={note.id: str(number)})
        await world.documents.change_metadata(Actor(owner.id), document.id, changes)
    me = Actor(clerk.id)
    with_value = DocumentFilter(field=note.id)
    assert await world.documents.count(me, with_value) == 0
    assert await world.master_data.documents_with_value(me, note.id) == 2
    with pytest.raises(PermissionDeniedError):
        await world.documents.count(me, with_value, all_users=True)
    with pytest.raises(NotFoundError):
        await world.master_data.documents_with_value(me, FieldId(new_id()))


async def test_what_maintaining_covers_needs_its_right_also_when_creating(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    creator = await world.user("creator")
    await world.give(
        admin,
        creator,
        TokenRight.MANAGE_CONTACTS_CREATE,
        TokenRight.MANAGE_DOCUMENT_TYPES_CREATE,
        TokenRight.MANAGE_TAGS_CREATE,
        TokenRight.MANAGE_FIELDS_CREATE,
    )
    work = await world.master_data.create_tag(Actor(admin.id), "Work", scope=TagScope.TOPIC)
    number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "4711")
    kept = RetentionPeriod()
    data = world.master_data
    me = Actor(creator.id)
    refused = [
        (data.create_contact(me, "Nord", identifiers=[number]), TokenRight.MANAGE_CONTACTS),
        (data.create_contact(me, "Nord", topic_ids=[work.id]), TokenRight.MANAGE_CONTACTS),
        (
            data.create_document_type(me, "Payslip", title_pattern="{{ document_date }}"),
            TokenRight.MANAGE_DOCUMENT_TYPES,
        ),
        (
            data.create_document_type(me, "Payslip", retention=kept),
            TokenRight.MANAGE_DOCUMENT_TYPES,
        ),
        (data.create_tag(me, "Tax", retention=kept), TokenRight.MANAGE_TAGS),
        (
            data.create_tag(me, "Old", scope=TagScope.DOCUMENT_TYPE, retention=kept),
            TokenRight.MANAGE_DOCUMENT_TYPES,
        ),
        (
            data.create_field(
                me,
                "Note",
                FieldType.TEXT,
                assignment=Assignment.TEMPLATE,
                template="{{ resubmission_note | default: 'none' }}",
            ),
            TokenRight.MANAGE_FIELDS,
        ),
    ]
    for call, right in refused:
        with pytest.raises(PermissionDeniedError) as error:
            await call
        assert error.value.reason == because(ReasonCode.RIGHT_MISSING, right=right)
    assert not await data.list_contacts(Actor(admin.id))
    # The rest of each they create.
    assert (await data.create_contact(me, "Nord", aliases=["N"])).aliases == ["N"]
    await data.create_document_type(me, "Payslip", icon="receipt")
    await data.create_tag(me, "Tax")
    await data.create_field(me, "Note", FieldType.TEXT)


async def test_a_conflict_names_to_who_maintains_contacts_only_what_they_see(world: World) -> None:
    """Another person's value, or one a contact holds that the clerk does not see, is only
    taken for them; an admin hears whose it is."""
    admin, clerk = await _maintainer(world)
    erika = await world.user("erika")
    iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
    await ProfileService(world.uow, world.clock, zone=world.zone).update(
        Actor(erika.id), erika.id, ProfileChanges(identifiers=[iban])
    )
    await _with_hidden(world, admin)
    bakery = await world.master_data.create_contact(Actor(admin.id), "Bakery")
    hidden = Identifier(IdentifierKind.CUSTOMER_NUMBER, "4711")
    # Her IBAN as a customer number (`of_person`).
    account = Identifier(IdentifierKind.CUSTOMER_NUMBER, "DE89370400440532013000")
    for given, told in (
        (account, ReasonCode.IDENTIFIER_OF_PERSON),
        (hidden, ReasonCode.IDENTIFIER_OF_CONTACT),
    ):
        with pytest.raises(ConflictError) as refused:
            await world.master_data.add_identifier(Actor(clerk.id), bakery.id, given)
        assert refused.value.reason.code is ReasonCode.IDENTIFIER_TAKEN
        assert "contact" not in refused.value.reason.params
        with pytest.raises(ConflictError) as refused:
            await world.master_data.add_identifier(Actor(admin.id), bakery.id, given)
        assert refused.value.reason.code is told


@pytest.mark.parametrize("held", [right for kind in UPKEEP for right in kind])
async def test_a_right_reaches_its_own_kind_of_master_data_alone(
    world: World, held: TokenRight
) -> None:
    """Creating needs the right to create or to maintain the kind, changing, deleting, the
    fields of a type and the export as a preset the one to maintain it. A group goes with what
    it groups, a topic with the tags."""
    admin, clerk = await _maintainer(world, held)
    data, boss, me = world.master_data, Actor(admin.id), Actor(clerk.id)
    contact = await data.create_contact(boss, "ACME")
    kind = await data.create_document_type(boss, "Invoice")
    tags = {scope: await data.create_tag(boss, f"Old {scope}", scope=scope) for scope in TagScope}
    field = await data.create_field(boss, "Amount", FieldType.TEXT, document_type_ids=[kind.id])
    contacts, types, labels, fields = UPKEEP
    calls: list[tuple[Upkeep, bool, Awaitable[object]]] = [
        (contacts, True, data.create_contact(me, "Nord")),
        (types, True, data.create_document_type(me, "Payslip")),
        (fields, True, data.create_field(me, "Note", FieldType.TEXT)),
        (contacts, False, data.change_contact(me, contact.id, name="Nord Ltd")),
        (types, False, data.change_document_type(me, kind.id, name="Bill")),
        (fields, False, data.assign_fields(me, kind.id, {field.id: True})),
        (fields, False, data.documents_with_value(me, field.id)),
        (
            contacts,
            False,
            world.presets.export(me, PresetKind.CONTACT_GROUP, tags[TagScope.CONTACT].id),
        ),
        (types, False, world.presets.export(me, PresetKind.DOCUMENT_TYPE, kind.id)),
        (labels, False, world.presets.export(me, PresetKind.TAG, tags[TagScope.DOCUMENT].id)),
        (fields, False, world.presets.export(me, PresetKind.FIELD, field.id)),
    ]
    for scope, upkeep in {
        TagScope.DOCUMENT: labels,
        TagScope.TOPIC: labels,
        TagScope.CONTACT: contacts,
        TagScope.DOCUMENT_TYPE: types,
    }.items():
        calls.append((upkeep, True, data.create_tag(me, f"New {scope}", scope=scope)))
        calls.append((upkeep, False, data.change_tag(me, tags[scope].id, name=f"Mine {scope}")))
    for upkeep, creating, call in calls:
        if held is upkeep.maintain or (creating and held is upkeep.create):
            await call
            continue
        with pytest.raises(PermissionDeniedError) as error:
            await call
        assert error.value.reason == because(
            ReasonCode.RIGHT_MISSING, right=upkeep.create if creating else upkeep.maintain
        )
