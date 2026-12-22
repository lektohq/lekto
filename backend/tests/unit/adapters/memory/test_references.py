"""The references of the in-memory rows (`REFERENCES`) and the cases of `CascadeContract`, and
what the contract cannot run: a removed user, and a unit that goes on with an emptied row."""

import hashlib

import pytest

from lekto.adapters.outbound.memory import MemoryDatabase, MemoryUnitOfWorkFactory
from lekto.adapters.outbound.memory.database import ROLES, USERS
from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete, Reference
from lekto.core.domain.documents import Sha256
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.identity import ApiToken
from lekto.core.domain.master_data import Contact
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.repository import UserRepository
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.cascades import NOT_RUN, SCENES, cascades, cases
from tests.contracts.webhooks import a_webhook


def test_every_cascade_has_a_case_or_a_reason() -> None:
    read = [item for item in REFERENCES if item.on_delete is not OnDelete.RESTRICT]
    without = [name for name in cascades() if name not in cases()]
    assert len(read) == len(cascades()) == len(cases()) + len(without)
    assert sorted(SCENES) == sorted(cases())
    # Each reason holds for a cascade, and each cascade without a case has one.
    assert {cascades()[name].target.name for name in without} == set(NOT_RUN)


def test_a_reference_says_how_it_is_emptied_where_it_is_set_to_null_and_nowhere_else() -> None:
    with pytest.raises(ValueError, match="SET_NULL"):
        Reference(USERS, ROLES, lambda user: user.roles, OnDelete.SET_NULL)
    for other in (OnDelete.CASCADE, OnDelete.RESTRICT):
        with pytest.raises(ValueError, match="SET_NULL"):
            Reference(USERS, ROLES, lambda user: user.roles, other, lambda user, _: user)


def test_no_port_removes_a_user() -> None:
    assert not hasattr(UserRepository, "remove")


async def test_what_names_a_removed_user_stays_without_them() -> None:
    """As the schema's foreign keys to the users say: the document, its version and relation name
    nobody, the contact loses the identifier."""
    factory = MemoryUnitOfWorkFactory(MemoryDatabase())
    owner = await builders.seed_user(factory)
    gone = builders.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    ours, theirs = (
        Identifier(IdentifierKind.CUSTOMER_NUMBER, value, user_id=user.id)
        for value, user in (("4711", owner), ("4712", gone))
    )
    contact.identifiers = [ours, theirs]
    async with factory() as uow:
        space = await uow.spaces.get_personal(owner.id)
        newer, older = builders.processed(gone, space), builders.processed(owner, space)
        await uow.users.add(gone)
        await uow.contacts.add(contact)
        await uow.documents.add(newer)
        await uow.documents.add(older)
        await uow.document_versions.add(
            DocumentVersion(
                document_id=newer.id,
                number=1,
                sha256=Sha256(hashlib.sha256(b"scan").hexdigest()),
                original_filename="scan.pdf",
                media_type="application/pdf",
                kind=VersionKind.RECEIVED,
                created_at=NOW,
                created_by=gone.id,
            )
        )
        await uow.document_relations.put(
            Relation(
                newer=newer.id,
                older=older.id,
                origin=RelationOrigin.PERSON,
                state=RelationState.SET,
                created_at=NOW,
                decided_by=gone.id,
                decided_at=NOW,
            )
        )
        await uow.commit()
    async with factory() as uow:
        await uow.users.remove(gone.id)
        await uow.commit()
    async with factory() as uow:
        assert (await uow.documents.get(newer.id)).uploaded_by is None
        assert (await uow.documents.get(older.id)).uploaded_by == owner.id
        (version,) = await uow.document_versions.of_document(newer.id)
        (relation,) = await uow.document_relations.of_document(newer.id)
        assert version.created_by is None and relation.decided_by is None
        assert (await uow.contacts.get(contact.id)).identifiers == [ours]


async def test_an_update_of_an_emptied_row_overwrites_no_change_of_another_unit() -> None:
    factory = MemoryUnitOfWorkFactory(MemoryDatabase())
    member = builders.user()
    role = CustomRole.create(name="Contacts", rights=[TokenRight.MANAGE_CONTACTS], now=NOW)
    member.roles = frozenset({role.id})
    async with factory() as uow:
        await uow.roles.add(role)
        await uow.users.add(member)
        await uow.commit()
    async with factory() as uow:
        await uow.roles.remove(role.id)
        stale = await uow.users.get(member.id)
        async with factory() as other:
            changed = await other.users.get(member.id)
            changed.display_name = "Erika Mustermann"
            await other.users.update(changed)
            await other.commit()
        await uow.users.update(stale)
        with pytest.raises(ConcurrencyError):
            await uow.commit()
    async with factory() as uow:
        assert (await uow.users.get(member.id)).display_name == "Erika Mustermann"


async def test_rows_only_touched_or_emptied_go_with_their_removed_target_for_good() -> None:
    """Also where the unit adds the target again, as in `AddedAgainContract`; only a user has
    rows a unit only touches, and rows it both empties and takes."""
    factory = MemoryUnitOfWorkFactory(MemoryDatabase())
    user = builders.user()
    used, revoked = (
        ApiToken.issue(
            user_id=user.id, name=name, rights=frozenset({TokenRight.DOCUMENTS_READ}), now=NOW
        )[0]
        for name in ("n8n", "Home Assistant")
    )
    webhook = a_webhook(user, api_token_id=revoked.id)
    async with factory() as uow:
        await uow.users.add(user)
        await uow.api_tokens.add(used)
        await uow.api_tokens.add(revoked)
        await uow.webhooks.add(webhook)
        await uow.commit()
    async with factory() as uow:
        await uow.api_tokens.touch(used.id, NOW + HOUR)
        await uow.api_tokens.remove(revoked.id)
        assert (await uow.webhooks.get(webhook.id)).api_token_id is None
        await uow.users.remove(user.id)
        await uow.users.add(user)
        await uow.commit()
    async with factory() as uow:
        assert await uow.users.find(user.id) is not None
        assert await uow.api_tokens.find(used.id) is None
        assert await uow.webhooks.find(webhook.id) is None
