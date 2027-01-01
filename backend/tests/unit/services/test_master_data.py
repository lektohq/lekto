"""Master data: contacts with their names and identifiers, document types, fields and tags.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import threading

import pytest

from lekto.core.domain import names
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.events import DocumentUpdated
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.ids import ContactId, DocumentTypeId, FieldId, TagId, new_id
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    AddTags,
    ConditionField,
    Operator,
    Rule,
    RuleDefinition,
    RuleScope,
)
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services import master_data
from lekto.core.services.master_data import (
    ValuedDocuments,
    learn_alias,
    replace_learned_identifiers,
)
from tests import builders
from tests.conditions import all_, cond
from tests.unit.services.support import World

SUGGEST = builders.DEFAULT_SETTINGS.master_data_contact_suggest_threshold

MANUAL, LEARNED = IdentifierSource.MANUAL, IdentifierSource.LEARNED
REJECTED = IdentifierSource.REJECTED


async def test_admin_maintains_master_data(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    contact = await service.create_contact(Actor(admin.id), "Stadtwerke")
    invoice = await service.create_document_type(Actor(admin.id), "Invoice")
    tag = await service.create_tag(Actor(admin.id), "Tax")
    total = await service.create_field(
        Actor(admin.id), "Total", FieldType.AMOUNT, document_type_ids=[invoice.id]
    )
    period = await service.create_field(
        Actor(admin.id), "Period", FieldType.CHOICE, choices=["monthly", "yearly"]
    )
    assert (await service.change_contact(Actor(admin.id), contact.id, name="SWK")).name == "SWK"
    assert (
        await service.change_document_type(Actor(admin.id), invoice.id, name="Bill")
    ).name == "Bill"
    assert (await service.change_tag(Actor(admin.id), tag.id, name="Taxes")).name == "Taxes"
    assert (await service.change_field(Actor(admin.id), total.id, name="Sum")).name == "Sum"
    async with world.uow() as uow:
        assert (await uow.contacts.get(contact.id)).name == "SWK"
        assert (await uow.fields.get(total.id)).document_type_ids == frozenset({invoice.id})
        assert (await uow.fields.get(period.id)).is_global


async def test_no_two_fields_share_a_key_in_templates(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    gross = await service.create_field(Actor(admin.id), "LA_Brutto", FieldType.AMOUNT)
    assert gross.key == "la_brutto"
    with pytest.raises(ConflictError, match=r"field\.la_brutto"):
        await service.create_field(Actor(admin.id), "LA Brutto", FieldType.AMOUNT)
    net = await service.create_field(Actor(admin.id), "LA Netto", FieldType.AMOUNT)
    with pytest.raises(ConflictError, match=r"field\.la_brutto"):
        await service.change_field(Actor(admin.id), net.id, name="la-brutto")
    # The field keeps its own key when only the case of its name changes.
    assert (
        await service.change_field(Actor(admin.id), gross.id, name="LA_BRUTTO")
    ).key == "la_brutto"


async def test_only_admins_change_master_data(world: World) -> None:
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    contact = await service.create_contact(Actor(admin.id), "Bank")
    with pytest.raises(PermissionDeniedError):
        await service.create_contact(Actor(user.id), "Other bank")
    with pytest.raises(PermissionDeniedError):
        await service.change_contact(Actor(user.id), contact.id, name="Mine")
    with pytest.raises(PermissionDeniedError):
        await service.create_document_type(Actor(user.id), "Letter")
    with pytest.raises(PermissionDeniedError):
        await service.create_tag(Actor(user.id), "x")
    with pytest.raises(PermissionDeniedError):
        await service.create_field(Actor(user.id), "x", FieldType.TEXT)


async def test_contact_aliases_and_type_descriptions(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    example = await service.create_contact(Actor(admin.id), "Nord Versicherungsgruppe", ["Nord AG"])
    other = await service.create_contact(Actor(admin.id), "Muster")
    changed = await service.change_contact(
        Actor(admin.id),
        example.id,
        aliases=["Nord Krankenversicherung AG", "nord krankenversicherung ag"],
    )
    assert changed.aliases == ["Nord Krankenversicherung AG"]
    assert (
        await service.change_contact(Actor(admin.id), example.id, name="Nord")
    ).aliases == changed.aliases
    # A name or an alias of one contact is never a name or an alias of another.
    for change in (
        service.change_contact(Actor(admin.id), other.id, aliases=["Nord"]),
        service.change_contact(Actor(admin.id), other.id, name="nord krankenversicherung ag"),
        service.create_contact(Actor(admin.id), "Other", ["Nord Krankenversicherung AG"]),
        # As classification compares names: legal forms and punctuation do not count.
        service.create_contact(Actor(admin.id), "Other", ["Nord Krankenversicherung"]),
        service.create_contact(Actor(admin.id), "Nord Krankenversicherung GmbH"),
    ):
        with pytest.raises(ConflictError):
            await change
    pay = await service.create_document_type(Actor(admin.id), "Pay slip", " Entgeltbescheinigung ")
    assert pay.description == "Entgeltbescheinigung"
    kept = await service.change_document_type(Actor(admin.id), pay.id, name="Payslip")
    assert kept.description == "Entgeltbescheinigung"
    assert (
        await service.change_document_type(Actor(admin.id), pay.id, description="")
    ).description is None


NUMBER = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K-4711")
DOMAIN = Identifier.parse(IdentifierKind.EMAIL_DOMAIN, "stadtwerke.example")


async def test_contact_identifiers(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    utility = await service.create_contact(Actor(admin.id), "Stadtwerke", identifiers=[NUMBER])
    other = await service.create_contact(Actor(admin.id), "Bank")
    assert utility.identifiers == [NUMBER]
    # A value another contact entered by hand is a conflict.
    with pytest.raises(ConflictError):
        await service.change_contact(Actor(admin.id), other.id, identifiers=[NUMBER])
    with pytest.raises(ConflictError):
        await service.create_contact(Actor(admin.id), "Other", identifiers=[NUMBER])
    # Rejected and entered ones are replaced on their own.
    changed = await service.change_contact(
        Actor(admin.id), utility.id, rejected_identifiers=[DOMAIN]
    )
    assert [item.source for item in changed.identifiers] == [MANUAL, REJECTED]
    changed = await service.change_contact(Actor(admin.id), utility.id, identifiers=[])
    assert changed.identifiers == [Identifier(DOMAIN.kind, DOMAIN.value, REJECTED)]
    # Entered by hand elsewhere, a rejected (or learned) value moves.
    moved = await service.change_contact(Actor(admin.id), other.id, identifiers=[DOMAIN])
    assert moved.identifiers == [DOMAIN]
    async with world.uow() as uow:
        assert (await uow.contacts.get(utility.id)).identifiers == []


async def test_an_identifier_names_an_active_user(world: World) -> None:
    """A deleted user is named by none; a deactivated one by no new identifier, while one that
    named them before stays when the contact changes."""
    admin = await world.user(role=Role.ADMIN)
    gone, leaving = await world.user(), await world.user()
    service = world.master_data
    theirs = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=leaving.id)
    employer = await service.create_contact(Actor(admin.id), "Employer", identifiers=[theirs])
    await world.users.delete_user(Actor(admin.id), gone.id)
    await world.users.update(Actor(admin.id), leaving.id, active=False)

    with pytest.raises(NotFoundError):
        await service.create_contact(
            Actor(admin.id),
            "Insurer",
            identifiers=[Identifier(IdentifierKind.CUSTOMER_NUMBER, "K0815", user_id=gone.id)],
        )
    with pytest.raises(NotFoundError):
        await service.create_contact(
            Actor(admin.id),
            "Insurer",
            identifiers=[Identifier(IdentifierKind.CUSTOMER_NUMBER, "K0815", user_id=leaving.id)],
        )
    changed = await service.change_contact(
        Actor(admin.id), employer.id, name="Employer GmbH", identifiers=[theirs]
    )
    assert [item.user_id for item in changed.identifiers] == [leaving.id]


async def test_a_customer_number_from_before_145_is_the_same_as_a_contract_number(
    world: World,
) -> None:
    """A customer number is a contract number of its value: one entered by hand on another
    contact is a conflict, a learned one moves."""
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    customer = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "12345")
    contract = Identifier.parse(IdentifierKind.CONTRACT_NUMBER, "12345")
    insurer = await service.create_contact(Actor(admin.id), "Versicherer", identifiers=[customer])
    with pytest.raises(ConflictError):
        await service.create_contact(Actor(admin.id), "Other", identifiers=[contract])
    learned = Identifier(contract.kind, contract.value, LEARNED)
    bank = await service.create_contact(Actor(admin.id), "Bank")
    async with world.uow() as uow:
        await replace_learned_identifiers(uow, {bank.id: [learned]}, now=builders.NOW)
        await uow.commit()
    async with world.uow() as uow:
        assert (await uow.contacts.get(bank.id)).identifiers == [learned]
    await service.change_contact(Actor(admin.id), insurer.id, identifiers=[customer])
    async with world.uow() as uow:
        assert (await uow.contacts.get(bank.id)).identifiers == []


async def test_training_replaces_the_learned_identifiers(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    utility = await service.create_contact(Actor(admin.id), "Stadtwerke")
    bank = await service.create_contact(Actor(admin.id), "Bank", identifiers=[NUMBER])
    learned = [Identifier(DOMAIN.kind, DOMAIN.value, LEARNED)]
    taken = [Identifier(NUMBER.kind, NUMBER.value, LEARNED)]
    async with world.uow() as uow:
        assert (
            await replace_learned_identifiers(
                uow, {utility.id: [*learned, *taken]}, now=builders.NOW
            )
            == 1
        )
        await uow.commit()
    async with world.uow() as uow:
        assert (await uow.contacts.get(utility.id)).identifiers == learned
        assert (await uow.contacts.get(bank.id)).identifiers == [NUMBER]
        # The value moves to another contact in one go.
        assert await replace_learned_identifiers(uow, {bank.id: learned}, now=builders.NOW) == 1
        await uow.commit()
    async with world.uow() as uow:
        assert (await uow.contacts.get(utility.id)).identifiers == []
        assert (await uow.contacts.get(bank.id)).identifiers == [NUMBER, *learned]


async def test_required_fields_and_title_patterns(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    payslip = await service.create_document_type(
        Actor(admin.id), "Lohnnachweis", title_pattern="Lohn {{ document_date | date: '%Y-%m' }}"
    )
    other = await service.create_document_type(Actor(admin.id), "Brief")
    period = await service.create_field(
        Actor(admin.id),
        "Zeitraum",
        FieldType.TEXT,
        document_type_ids=[payslip.id, other.id],
        required_document_type_ids=[payslip.id],
    )
    assert period.is_required_for(payslip.id) and not period.is_required_for(other.id)
    note = await service.create_field(Actor(admin.id), "Notiz", FieldType.TEXT, required=True)
    assert note.is_required_for(None)
    # A pattern names fields of the type only.
    changed = await service.change_document_type(
        Actor(admin.id), payslip.id, title_pattern="Lohn {{ field.zeitraum }} {{ field.notiz }}"
    )
    assert changed.title_pattern == "Lohn {{ field.zeitraum }} {{ field.notiz }}"
    with pytest.raises(ValidationError, match=r"field\.betrag"):
        await service.change_document_type(
            Actor(admin.id), payslip.id, title_pattern="{{ field.betrag }}"
        )
    with pytest.raises(ValidationError, match="invalid template"):
        await service.change_document_type(
            Actor(admin.id), payslip.id, title_pattern="{{ contact | }}"
        )
    with pytest.raises(ValidationError):
        await service.create_document_type(
            Actor(admin.id), "Neu", title_pattern="{{ field.zeitraum }}"
        )
    # Renamed, the field is renamed in the patterns; narrowed, it stays required for the rest.
    await service.change_field(Actor(admin.id), period.id, name="Abrechnungszeitraum")
    async with world.uow() as uow:
        assert (await uow.document_types.get(payslip.id)).title_pattern == (
            "Lohn {{ field.abrechnungszeitraum }} {{ field.notiz }}"
        )
    narrowed = await service.change_field(
        Actor(admin.id), period.id, document_type_ids=[payslip.id]
    )
    assert narrowed.required_types == frozenset({payslip.id})
    # Not narrowed past a type whose pattern uses it, not deleted while a pattern does.
    with pytest.raises(ConflictError, match="the title pattern of 'Lohnnachweis'"):
        await service.change_field(Actor(admin.id), note.id, document_type_ids=[other.id])
    with pytest.raises(ConflictError, match="title patterns of 'Lohnnachweis'"):
        await service.delete_field(Actor(admin.id), note.id)
    optional = await service.change_field(Actor(admin.id), period.id, required_document_type_ids=[])
    assert not optional.is_required_for(payslip.id)
    with pytest.raises(ValidationError):
        await service.change_field(Actor(admin.id), period.id, required=True)


async def test_names_are_compared_outside_the_event_loop_and_only_when_they_change(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An identifier changes no name."""
    threads: list[int] = []
    key = names.match_key

    def keyed(name: str) -> str:
        threads.append(threading.get_ident())
        return key(name)

    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    nord = await service.create_contact(Actor(admin.id), "Nord Versicherungsgruppe")
    await service.create_contact(Actor(admin.id), "Muster Bank", ["Muster"])
    monkeypatch.setattr(master_data, "match_key", keyed)
    renamed = await service.change_contact(Actor(admin.id), nord.id, aliases=["Nord Leben"])
    assert renamed.aliases == ["Nord Leben"] and threads
    with pytest.raises(ConflictError):
        await service.change_contact(Actor(admin.id), nord.id, aliases=["Muster AG"])  # too close
    async with world.uow() as uow:
        assert await learn_alias(uow, nord.id, "Nord Kranken", threshold=SUGGEST) is not None
    assert threading.get_ident() not in threads
    threads.clear()
    number = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "12345")
    await service.add_identifier(Actor(admin.id), nord.id, number)
    assert threads == []


async def test_learn_alias(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    example = await service.create_contact(Actor(admin.id), "Nord Versicherungsgruppe")
    other = await service.create_contact(Actor(admin.id), "Muster", ["Nord Kranken"])
    async with world.uow() as uow:

        async def learn(alias: str) -> str | None:
            return await learn_alias(uow, example.id, alias, threshold=SUGGEST)

        assert await learn("Nord Krankenversicherung AG") == "Nord Krankenversicherung AG"
        assert await learn("nord versicherungsgruppe") is None  # its name
        assert await learn("MUSTER") is None  # another contact's name
        assert await learn("Muster SE") is None  # the same, compared
        assert await learn("Max Mustermann") is None  # unrelated
        assert await learn("GmbH") is None  # nothing to compare
        # A contact's line of the prompt is its name: the contact's own, and another's.
        assert await learn("Nord Versicherungsgruppe (also written as: Nord KV)") is None
        assert await learn("Muster (also written as: Nord Kranken)") is None
        assert await learn("Nord\nKranken") == "Nord Kranken"  # moves, on one line
        await uow.commit()
    async with world.uow() as uow:
        assert (await uow.contacts.get(example.id)).aliases == [
            "Nord Krankenversicherung AG",
            "Nord Kranken",
        ]
        assert (await uow.contacts.get(other.id)).aliases == []


async def test_names_are_unique_per_kind(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    await service.create_tag(Actor(admin.id), "Insurance")
    await service.create_contact(Actor(admin.id), "Insurance")
    with pytest.raises(ConflictError):
        await service.create_tag(Actor(admin.id), "insurance")
    other = await service.create_tag(Actor(admin.id), "Car")
    with pytest.raises(ConflictError):
        await service.change_tag(Actor(admin.id), other.id, name="INSURANCE")
    assert (await service.change_tag(Actor(admin.id), other.id, name="CAR")).name == "CAR"


async def test_field_needs_existing_document_types(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    with pytest.raises(NotFoundError):
        await world.master_data.create_field(
            Actor(admin.id), "Total", FieldType.NUMBER, document_type_ids=[DocumentTypeId(new_id())]
        )


async def test_everyone_reads_master_data_sorted(world: World) -> None:
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    for name in ("b", "A", "c"):
        await world.master_data.create_tag(Actor(admin.id), name)
    tags = await world.master_data.list_tags(Actor(user.id))
    assert [tag.name for tag in tags] == ["A", "b", "c"]
    assert (await world.master_data.get_tag(Actor(user.id), tags[0].id)).name == "A"
    contact = await world.master_data.create_contact(Actor(admin.id), "ACME")
    assert await world.master_data.list_contacts(Actor(user.id)) == [contact]
    invoice = await world.master_data.create_document_type(Actor(admin.id), "Invoice")
    assert await world.master_data.get_document_type(Actor(user.id), invoice.id) == invoice
    note = await world.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
    assert await world.master_data.list_fields(Actor(user.id)) == [note]
    with pytest.raises(NotFoundError):
        await world.master_data.get_contact(Actor(user.id), ContactId(new_id()))


async def test_fields_are_listed_by_position_then_by_name(world: World) -> None:
    admin, user = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    for name in ("net", "Gross"):
        await service.create_field(Actor(admin.id), name, FieldType.AMOUNT)
    period = await service.create_field(Actor(admin.id), "Period", FieldType.PERIOD, position=5)
    payout = await service.create_field(Actor(admin.id), "Payout", FieldType.AMOUNT)
    assert [f.name for f in await service.list_fields(Actor(user.id))] == [
        "Gross",
        "net",
        "Payout",
        "Period",
    ]
    await service.change_field(Actor(admin.id), payout.id, position=-1)
    await service.change_field(Actor(admin.id), period.id, name="Service period")
    assert [f.name for f in await service.list_fields(Actor(user.id))] == [
        "Payout",
        "Gross",
        "net",
        "Service period",
    ]


async def test_only_unused_master_data_is_deleted_by_admins(world: World) -> None:
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    contact = await world.master_data.create_contact(Actor(admin.id), "ACME")
    tag = await world.master_data.create_tag(Actor(admin.id), "tax")
    invoice = await world.master_data.create_document_type(Actor(admin.id), "Invoice")
    bound = await world.master_data.create_field(
        Actor(admin.id), "Amount", FieldType.AMOUNT, document_type_ids=[invoice.id]
    )
    unused = await world.master_data.create_tag(Actor(admin.id), "unused")
    document = await world.arrive(owner, filename="x.pdf")
    await world.documents.change_metadata(
        Actor(owner.id),
        document.id,
        DocumentChanges(contact_id=contact.id, tag_ids=frozenset({tag.id})),
    )
    with pytest.raises(PermissionDeniedError):
        await world.master_data.delete_tag(Actor(owner.id), unused.id)
    for delete in (
        world.master_data.delete_contact(Actor(admin.id), contact.id),
        world.master_data.delete_tag(Actor(admin.id), tag.id),
        world.master_data.delete_document_type(Actor(admin.id), invoice.id),  # a field uses it
    ):
        with pytest.raises(ConflictError):
            await delete
    await world.master_data.delete_tag(Actor(admin.id), unused.id)
    await world.master_data.delete_field(Actor(admin.id), bound.id)
    await world.master_data.delete_document_type(Actor(admin.id), invoice.id)
    assert [t.name for t in await world.master_data.list_tags(Actor(admin.id))] == ["tax"]
    with pytest.raises(NotFoundError):
        await world.master_data.delete_tag(Actor(admin.id), unused.id)


async def test_a_field_counts_every_document_with_a_value(world: World) -> None:
    """Whoever may read them, here an admin who reads none, and those in the trash, told
    apart; one without a value is left out."""
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    space = await world.personal_space(owner)
    note = await world.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
    count = world.master_data.documents_with_value
    assert await count(Actor(admin.id), note.id) == ValuedDocuments(total=0, trashed=0)
    documents: list[Document] = []
    async with world.uow() as uow:
        for number, value in enumerate(("a", "b", None, "c")):
            document = builders.run_pipeline(builders.document(owner, space, content=str(number)))
            if value is not None:
                changes = DocumentChanges(fields={note.id: value})
                document.apply_changes(changes, {note.id: note}, world.clock.now())
            await uow.documents.add(document)
            documents.append(document)
        await uow.commit()
    for gone in documents[2:]:
        await world.documents.delete(Actor(owner.id), gone.id)
    seen = await world.documents.count(Actor(admin.id), DocumentFilter(field=note.id))
    assert seen == 0
    assert await count(Actor(admin.id), note.id) == ValuedDocuments(total=3, trashed=1)


async def test_field_definitions_change_without_breaking_values(world: World) -> None:
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    invoice = await world.master_data.create_document_type(Actor(admin.id), "Invoice")
    letter = await world.master_data.create_document_type(Actor(admin.id), "Letter")
    kind = await world.master_data.create_field(
        Actor(admin.id), "Kind", FieldType.CHOICE, choices=["a", "b"]
    )
    document = await world.arrive(owner, filename="x.pdf")
    await world.documents.change_metadata(
        Actor(owner.id),
        document.id,
        DocumentChanges(document_type_id=invoice.id, fields={kind.id: "a"}),
    )
    change = world.master_data.change_field

    with pytest.raises(PermissionDeniedError):
        await change(Actor(owner.id), kind.id, name="Sort")
    changed = await change(Actor(admin.id), kind.id, name="Sort", choices=["a", "b", "c"])
    assert changed.name == "Sort" and changed.choices == ("a", "b", "c")
    await change(Actor(admin.id), kind.id, choices=["c", "a"])  # b is unused
    with pytest.raises(ConflictError):
        await change(Actor(admin.id), kind.id, choices=["c"])  # a is in use
    with pytest.raises(ConflictError):
        await change(Actor(admin.id), kind.id, document_type_ids=[letter.id])  # narrower
    await change(Actor(admin.id), kind.id, document_type_ids=[invoice.id, letter.id])
    await change(Actor(admin.id), kind.id, document_type_ids=[invoice.id])  # values all inside
    await change(Actor(admin.id), kind.id, document_type_ids=None)
    with pytest.raises(NotFoundError):
        await change(Actor(admin.id), kind.id, document_type_ids=[DocumentTypeId(new_id())])
    stored = await world.master_data.get_field(Actor(owner.id), kind.id)
    assert stored.choices == ("c", "a") and stored.document_type_ids is None
    document_now = await world.documents.get(Actor(owner.id), document.id)
    assert document_now.fields == {kind.id: "a"}


async def test_tags_nest_within_their_scope(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health", parent_id=insurance.id)
    status = await service.create_tag(Actor(admin.id), "To pay", assignment=Assignment.MANUAL)
    group = await service.create_tag(Actor(admin.id), "Insurance", scope=TagScope.CONTACT)
    assert (group.assignment, group.shown) == (Assignment.MANUAL, False)
    assert (status.assignment, status.shown) == (Assignment.MANUAL, True)
    with pytest.raises(ConflictError):  # names are unique per scope
        await service.create_tag(Actor(admin.id), "insurance", scope=TagScope.CONTACT)
    with pytest.raises(ValidationError, match="another scope"):
        await service.create_tag(Actor(admin.id), "Car", parent_id=group.id)
    with pytest.raises(ValidationError, match="below it"):
        await service.change_tag(Actor(admin.id), insurance.id, parent_id=health.id)
    with pytest.raises(ValidationError, match="by hand"):
        await service.change_tag(Actor(admin.id), group.id, assignment=Assignment.AUTO)
    with pytest.raises(NotFoundError):
        await service.create_tag(Actor(admin.id), "Car", parent_id=TagId(new_id()))
    moved = await service.change_tag(
        Actor(admin.id), status.id, parent_id=insurance.id, shown=False
    )
    assert (moved.parent_id, moved.shown, moved.name) == (insurance.id, False, "To pay")
    top = await service.change_tag(Actor(admin.id), moved.id, parent_id=None)
    assert top.parent_id is None and top.scope is TagScope.DOCUMENT
    assert [tag.name for tag in await service.list_tags(Actor(admin.id), TagScope.CONTACT)] == [
        "Insurance"
    ]
    assert len(await service.list_tags(Actor(admin.id))) == 4


async def test_contacts_and_types_are_in_groups_of_their_scope(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    insurer = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
    health = await service.create_tag(
        Actor(admin.id), "Health insurer", scope=TagScope.CONTACT, parent_id=insurer.id
    )
    bills = await service.create_tag(Actor(admin.id), "Bills", scope=TagScope.DOCUMENT_TYPE)
    tag = await service.create_tag(Actor(admin.id), "Tax")
    contact = await service.create_contact(
        Actor(admin.id), "Nord", group_ids=[insurer.id, health.id]
    )
    assert contact.group_ids == {health.id}  # a child and its parent leave the child
    with pytest.raises(ValidationError, match="contact group"):
        await service.change_contact(Actor(admin.id), contact.id, group_ids=[bills.id])
    with pytest.raises(ValidationError):
        await service.create_contact(Actor(admin.id), "Süd", group_ids=[tag.id])
    with pytest.raises(NotFoundError):
        await service.create_contact(Actor(admin.id), "Süd", group_ids=[TagId(new_id())])
    changed = await service.change_contact(Actor(admin.id), contact.id, group_ids=[insurer.id])
    assert changed.group_ids == {insurer.id}
    assert (
        await service.change_contact(Actor(admin.id), contact.id, name="Nord AG")
    ).group_ids == {insurer.id}
    kind = await service.create_document_type(Actor(admin.id), "Invoice", group_ids=[bills.id])
    assert kind.group_ids == {bills.id}
    with pytest.raises(ValidationError, match="not a document type group"):
        await service.change_document_type(Actor(admin.id), kind.id, group_ids=[insurer.id])
    assert (
        await service.change_document_type(Actor(admin.id), kind.id, group_ids=[])
    ).group_ids == (frozenset())


async def test_a_tag_is_deleted_only_without_tags_below_it_and_unused(world: World) -> None:
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health", parent_id=insurance.id)
    insurer = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
    bills = await service.create_tag(Actor(admin.id), "Bills", scope=TagScope.DOCUMENT_TYPE)
    ruled = await service.create_tag(Actor(admin.id), "Ruled")
    used = await service.create_tag(Actor(admin.id), "Used")
    contact = await service.create_contact(Actor(admin.id), "Nord", group_ids=[insurer.id])
    kind = await service.create_document_type(Actor(admin.id), "Invoice", group_ids=[bills.id])
    condition = cond(ConditionField.TAGS, Operator.CONTAINS, str(ruled.id))
    rule = Rule.create(
        scope=RuleScope.GLOBAL,
        space_id=None,
        definition=RuleDefinition(
            name="Tag it",
            conditions=all_(condition),
            actions=(AddTags(frozenset({health.id})),),
        ),
        by=admin.id,
        now=world.clock.now(),
    )
    async with world.uow() as uow:
        await uow.rules.add(rule)
        await uow.commit()
    document = await world.arrive(owner, filename="x.pdf")
    await world.documents.change_metadata(
        Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({used.id}))
    )
    for tag, reason in (
        (insurance, "below it"),
        (insurer, "contacts are in"),
        (bills, "document types are in"),
        (ruled, "rules 'Tag it'"),
        (health, "rules 'Tag it'"),
        (used, "in use"),
    ):
        with pytest.raises(ConflictError, match=reason):
            await service.delete_tag(Actor(admin.id), tag.id)
    await service.change_contact(Actor(admin.id), contact.id, group_ids=[])
    await service.delete_document_type(Actor(admin.id), kind.id)
    await service.delete_tag(Actor(admin.id), insurer.id)
    await service.delete_tag(Actor(admin.id), bills.id)
    async with world.uow() as uow:
        await uow.rules.update(_deleted(await uow.rules.get(rule.id), world))
        await uow.commit()
    await service.delete_tag(Actor(admin.id), health.id)
    await service.delete_tag(Actor(admin.id), insurance.id)
    assert {tag.name for tag in await service.list_tags(Actor(admin.id))} == {"Ruled", "Used"}


def _deleted(rule: Rule, world: World) -> Rule:
    rule.delete(world.clock.now())
    return rule


async def test_documents_carry_document_tags_normalised(world: World) -> None:
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health", parent_id=insurance.id)
    paid = await service.create_tag(Actor(admin.id), "Paid", assignment=Assignment.MANUAL)
    group = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
    document = await world.arrive(owner, filename="x.pdf")
    with pytest.raises(ValidationError, match="not a document tag"):
        await world.documents.change_metadata(
            Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({group.id}))
        )
    changed = (
        await world.documents.change_metadata(
            Actor(owner.id),
            document.id,
            DocumentChanges(tag_ids=frozenset({insurance.id, health.id, paid.id})),
        )
    ).document
    assert changed.tag_ids == {health.id, paid.id}
    parent_only = (
        await world.documents.change_metadata(
            Actor(owner.id), document.id, DocumentChanges(tag_ids=frozenset({insurance.id}))
        )
    ).document
    assert parent_only.tag_ids == {insurance.id}


async def test_a_tag_move_announces_each_document_it_changes(world: World) -> None:
    """How the tags are normalised the persistence suites test (`ServicesOverPersistence`);
    here what the move tells: an update of each document whose tags changed."""
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health")
    space = await world.personal_space(owner)
    async with world.uow() as uow:
        for tags in ({insurance.id, health.id}, {insurance.id}, {health.id}):
            document = builders.run_pipeline(builders.document(owner, space))
            document.tag_ids = set(tags)
            await uow.documents.add(document)
        await uow.commit()
    world.database.outbox.clear()
    await service.change_tag(Actor(admin.id), health.id, parent_id=insurance.id)
    await builders.drain(service)
    assert world.event_types() == [DocumentUpdated.type]


async def test_only_a_new_parent_of_a_tag_or_group_normalises(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health", parent_id=insurance.id)
    work = await service.create_tag(Actor(admin.id), "Work", scope=TagScope.TOPIC)
    jobs = await service.create_tag(Actor(admin.id), "Jobs", scope=TagScope.TOPIC)
    await service.change_tag(Actor(admin.id), health.id, parent_id=None, name="Gesundheit")
    await service.change_tag(Actor(admin.id), jobs.id, parent_id=work.id)
    await service.change_tag(Actor(admin.id), insurance.id, shown=False)
    assert not await service.run_next_job()
    await service.change_tag(Actor(admin.id), insurance.id, parent_id=health.id)
    assert await service.run_next_job()
    # A tag gone meanwhile: the job ends without changing anything.
    async with world.uow() as uow:
        await uow.jobs.enqueue(
            master_data.NORMALISE_JOB, {"tag_id": str(new_id())}, run_at=world.clock.now()
        )
        await uow.commit()
    assert await service.run_next_job()
    assert not [job for job in world.jobs_of(master_data.NORMALISE_JOB) if job.status.is_active]


async def test_each_step_of_the_normalising_sees_the_tree_as_it_is(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tag moved back while the job pages: the later steps leave its documents alone."""
    monkeypatch.setattr(world.master_data, "_normalise_batch", 2)
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    service = world.master_data
    insurance = await service.create_tag(Actor(admin.id), "Insurance")
    health = await service.create_tag(Actor(admin.id), "Health")
    space = await world.personal_space(owner)
    documents = []
    async with world.uow() as uow:
        for number in range(4):
            document = builders.run_pipeline(builders.document(owner, space, content=str(number)))
            document.tag_ids = {insurance.id, health.id}
            await uow.documents.add(document)
            documents.append(document)
        await uow.commit()
    await service.change_tag(Actor(admin.id), health.id, parent_id=insurance.id)
    assert await service.run_next_job()  # the first two by id
    await service.change_tag(Actor(admin.id), health.id, parent_id=None)
    await builders.drain(service)
    async with world.uow() as uow:
        stored = {
            document.id: (await uow.documents.get(document.id)).tag_ids for document in documents
        }
    newest = sorted(stored, reverse=True)  # the first step took the highest ids
    assert [stored[id] for id in newest] == [{health.id}] * 2 + [{insurance.id, health.id}] * 2


async def test_groups_and_topics_count_their_contacts_and_types(world: World) -> None:
    """Each contact (type) once at its group or topic and at those above it."""
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    insurer = await service.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
    health = await service.create_tag(
        Actor(admin.id), "Health insurer", scope=TagScope.CONTACT, parent_id=insurer.id
    )
    bank = await service.create_tag(Actor(admin.id), "Bank", scope=TagScope.CONTACT)
    insurance = await service.create_tag(Actor(admin.id), "Insurance", scope=TagScope.TOPIC)
    dental = await service.create_tag(
        Actor(admin.id), "Dental", scope=TagScope.TOPIC, parent_id=insurance.id
    )
    bills = await service.create_tag(Actor(admin.id), "Bills", scope=TagScope.DOCUMENT_TYPE)
    medical = await service.create_tag(
        Actor(admin.id), "Medical", scope=TagScope.DOCUMENT_TYPE, parent_id=bills.id
    )
    await service.create_contact(
        Actor(admin.id),
        "Nord",
        group_ids=[insurer.id, health.id],
        topic_ids=[insurance.id, dental.id],
    )
    await service.create_contact(
        Actor(admin.id), "Süd", group_ids=[health.id], topic_ids=[dental.id]
    )
    await service.create_contact(Actor(admin.id), "Plain")
    await service.create_document_type(Actor(admin.id), "Invoice", group_ids=[medical.id])
    await service.create_document_type(Actor(admin.id), "Receipt", group_ids=[bills.id])
    members = await service.tag_members(Actor(admin.id))
    assert members.contacts == {insurer.id: 2, health.id: 2, insurance.id: 2, dental.id: 2}
    assert bank.id not in members.contacts
    assert members.document_types == {bills.id: 2, medical.id: 1}


async def test_tags_and_types_carry_icons_and_colours(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    tag = await service.create_tag(Actor(admin.id), "Health", icon="heart-pulse", color="#B45309")
    assert (tag.icon, tag.color) == ("heart-pulse", "#b45309")
    # Left out, they stay; None removes one.
    renamed = await service.change_tag(Actor(admin.id), tag.id, name="Health care")
    assert (renamed.icon, renamed.color) == ("heart-pulse", "#b45309")
    changed = await service.change_tag(Actor(admin.id), tag.id, icon=None, color="pink")
    assert (changed.icon, changed.color) == (None, "pink")
    with pytest.raises(ValidationError):
        await service.change_tag(Actor(admin.id), tag.id, color="purple")
    with pytest.raises(ValidationError):
        await service.create_tag(Actor(admin.id), "X", icon="Heart Pulse")

    kind = await service.create_document_type(Actor(admin.id), "Invoice", icon="receipt")
    assert kind.icon == "receipt"
    kept = await service.change_document_type(Actor(admin.id), kind.id, description="Bills")
    assert kept.icon == "receipt"
    gone = await service.change_document_type(Actor(admin.id), kind.id, icon=None)
    assert gone.icon is None
    async with world.uow() as uow:
        assert (await uow.tags.get(tag.id)).color == "pink"
        assert (await uow.document_types.get(kind.id)).icon is None
    user = await world.user()
    with pytest.raises(PermissionDeniedError):
        await service.change_tag(Actor(user.id), tag.id, icon="house")


async def test_a_document_type_comes_with_its_fields_or_not_at_all(world: World) -> None:
    """A new type and its fields in one transaction; its pattern may name them."""
    admin = await world.user(role=Role.ADMIN)
    service = world.master_data
    other = await service.create_document_type(Actor(admin.id), "Brief")
    amount = await service.create_field(
        Actor(admin.id), "Betrag", FieldType.AMOUNT, document_type_ids=[other.id]
    )
    invoice = await service.create_document_type(
        Actor(admin.id),
        "Rechnung",
        title_pattern="Rechnung {{ field.betrag }}",
        fields={amount.id: True},
    )
    async with world.uow() as uow:
        stored = await uow.fields.get(amount.id)
    assert stored.document_type_ids == frozenset({other.id, invoice.id})
    assert stored.is_required_for(invoice.id) and not stored.is_required_for(other.id)
    # A field that does not exist, or a pattern naming a field it does not get: nothing is made.
    with pytest.raises(NotFoundError):
        await service.create_document_type(
            Actor(admin.id), "Mahnung", fields={FieldId(new_id()): False}
        )
    with pytest.raises(ValidationError, match=r"field\.betrag"):
        await service.create_document_type(
            Actor(admin.id), "Mahnung", title_pattern="{{ field.betrag }}", fields={}
        )
    async with world.uow() as uow:
        assert await uow.document_types.find_by_name("Mahnung") is None


async def test_a_document_type_changes_with_its_fields(world: World) -> None:
    """Its fields are set before the pattern is checked: a new pattern may name one that comes
    with it, and one the pattern before named goes with it. Left out, they stay."""
    admin = await world.user(role=Role.ADMIN)
    service, me = world.master_data, Actor(admin.id)
    letter = await service.create_document_type(me, "Brief")
    amount, number = [
        await service.create_field(me, name, FieldType.TEXT, document_type_ids=[letter.id])
        for name in ("Betrag", "Nummer")
    ]
    invoice = await service.create_document_type(
        me, "Rechnung", title_pattern="{{ field.nummer }}", fields={number.id: True}
    )

    async def of_the_invoice() -> dict[str, bool]:
        async with world.uow() as uow:
            return {
                item.name: item.is_required_for(invoice.id)
                for item in await uow.fields.list_all()
                if item.applies_to(invoice.id)
            }

    await service.change_document_type(
        me, invoice.id, title_pattern="{{ field.betrag }}", fields={amount.id: False}
    )
    assert await of_the_invoice() == {"Betrag": False}
    await service.change_document_type(me, invoice.id, name="Bill")
    assert await of_the_invoice() == {"Betrag": False}
    # The pattern that stays names it.
    with pytest.raises(ConflictError) as refused:
        await service.change_document_type(me, invoice.id, fields={})
    assert refused.value.reason == because(
        ReasonCode.TITLE_PATTERN_USES_FIELD, type="Bill", key="betrag"
    )
    # None at all, once the pattern goes too.
    await service.change_document_type(me, invoice.id, title_pattern=None, fields={})
    assert await of_the_invoice() == {}


async def test_holders_of_an_identifier_are_those_the_caller_sees(world: World) -> None:
    """Whose an identifier is, in the service for REST and MCP alike: a
    value as written finds its normal form; a person's number only for admins and the person."""
    admin, erika, bob = (
        await world.user(role=Role.ADMIN),
        await world.user("erika"),
        await world.user("bob"),
    )
    utility = await world.master_data.create_contact(Actor(admin.id), "Stadtwerke")
    employer = await world.master_data.create_contact(Actor(admin.id), "Arbeitgeber")
    kind = IdentifierKind.CUSTOMER_NUMBER
    async with world.uow() as uow:
        for contact, number, user in ((utility, "KD12345678", None), (employer, "P4711", erika.id)):
            stored = await uow.contacts.get(contact.id)
            stored.set_identifiers([Identifier(kind, number, user_id=user)])
            await uow.contacts.update(stored)
        await uow.commit()

    async def holders(user: User, written: str) -> list[str]:
        return [
            contact.name
            for contact in await world.master_data.holders_of(Actor(user.id), kind, written)
        ]

    assert await holders(bob, " kd-12 345 678 ") == ["Stadtwerke"]
    assert await holders(admin, "p-4711") == ["Arbeitgeber"]
    assert await holders(erika, "p-4711") == ["Arbeitgeber"]
    assert await holders(bob, "p-4711") == []
