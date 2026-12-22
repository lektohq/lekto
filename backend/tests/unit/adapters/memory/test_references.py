"""The references of the in-memory rows (`REFERENCES`) against the foreign keys of the SQL schema
and against the cases of `CascadeContract`, and what the contract cannot run: a removed user, and a
unit that goes on with an emptied row."""

import hashlib
from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest

from lekto.adapters.outbound.memory import MemoryDatabase, MemoryUnitOfWorkFactory
from lekto.adapters.outbound.memory import database as memory
from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete, Reference
from lekto.adapters.outbound.sql.tables import metadata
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

# The SQL tables with a foreign key, or the target of one, that the memory keeps as a table.
TABLES: dict[str, memory.Table[Any]] = {
    "api_tokens": memory.API_TOKENS,
    "bulk_operations": memory.BULK_OPERATIONS,
    "contacts": memory.CONTACTS,
    "credentials": memory.CREDENTIALS,
    "date_event_marks": memory.DATE_EVENT_MARKS,
    "document_facts": memory.DOCUMENT_FACTS,
    "document_relations": memory.DOCUMENT_RELATIONS,
    "document_types": memory.DOCUMENT_TYPES,
    "document_versions": memory.DOCUMENT_VERSIONS,
    "documents": memory.DOCUMENTS,
    "external_identities": memory.EXTERNAL_IDENTITIES,
    "field_definitions": memory.FIELDS,
    "field_verdicts": memory.FIELD_VERDICTS,
    "first_runs": memory.FIRST_RUNS,
    "folder_origins": memory.FOLDER_ORIGINS,
    "folder_records": memory.FOLDER_RECORDS,
    "folder_rules": memory.FOLDER_RULES,
    "folder_sightings": memory.FOLDER_SIGHTINGS,
    "inbox_confirmations": memory.CONFIRMATIONS,
    "inbox_seen": memory.SEEN_MARKS,
    "intake_folders": memory.INTAKE_FOLDERS,
    "known_devices": memory.KNOWN_DEVICES,
    "lenses": memory.LENSES,
    "mail_origins": memory.MAIL_ORIGINS,
    "mail_records": memory.MAIL_RECORDS,
    "mail_rules": memory.MAIL_RULES,
    "mailboxes": memory.MAILBOXES,
    "proposals": memory.PROPOSALS,
    "push_devices": memory.PUSH_DEVICES,
    "push_preferences": memory.PUSH_PREFERENCES,
    "roles": memory.ROLES,
    "rule_applications": memory.RULE_APPLICATIONS,
    "rule_date_marks": memory.RULE_DATE_MARKS,
    "rule_versions": memory.RULE_VERSIONS,
    "rules": memory.RULES,
    "sessions": memory.SESSIONS,
    "spaces": memory.SPACES,
    "tags": memory.TAGS,
    "user_profiles": memory.PROFILES,
    "users": memory.USERS,
    "webhook_deliveries": memory.WEBHOOK_DELIVERIES,
    "webhooks": memory.WEBHOOKS,
}

# The SQL tables whose rows the memory holds in an aggregate's row: the aggregate's SQL table,
# and the column that says which of its rows, a key that takes the part with it.
PARTS = {
    "contact_aliases": ("contacts", "contact_id"),  # `Contact.aliases`
    "contact_groups": ("contacts", "contact_id"),  # `Contact.group_ids`
    "contact_identifiers": ("contacts", "contact_id"),  # `Contact.identifiers`
    "contact_topics": ("contacts", "contact_id"),  # `Contact.topic_ids`
    "document_fields": ("documents", "document_id"),  # `Document.fields`
    "document_questions": ("documents", "document_id"),  # `questions(document)`, derived
    "document_tags": ("documents", "document_id"),  # `Document.tag_ids`
    "document_type_groups": ("document_types", "document_type_id"),  # `DocumentType.group_ids`
    "field_document_types": ("field_definitions", "field_id"),  # its `document_type_ids`
    "proposal_documents": ("proposals", "proposal_id"),  # `Proposal.documents`
    "recovery_codes": ("credentials", "user_id"),  # `Credential.recovery_codes`
    "space_members": ("spaces", "space_id"),  # `Space.members`
    "title_pattern_rules": ("rules", "rule_id"),  # `Rule.managed_by`
    "user_aliases": ("user_profiles", "user_id"),  # `Profile.aliases`
    "user_declined_identifiers": ("user_profiles", "user_id"),  # `Profile.declined`
    "user_identifiers": ("user_profiles", "user_id"),  # `Profile.identifiers`
    "user_roles": ("users", "user_id"),  # `User.roles`
}

# A profile has its user's id, and these parts of it have their key to the user: the user's
# removal takes the profile (`user_profiles.user_id`) and them.
KEY_OF_AGGREGATE = {"user_profiles": "users"}

# The foreign keys no reference stands for.
WITHOUT_REFERENCE = {
    "event_retries.seq": "a retry lies in its subscriber's state, the outbox is a list",
    "event_retries.subscriber": "a retry lies in its subscriber's state, not in a table",
    "processing_log.document_id": "the log is a list, the commit checks it by hand",
}

# Where a reference reads a key's id, if not at the attribute named as the column.
READ_AS = {
    "contact_groups.tag_id": "group_ids",
    "contact_identifiers.topic_id": "identifiers.topic_id",
    "contact_identifiers.user_id": "identifiers.user_id",
    "contact_topics.tag_id": "topic_ids",
    "date_event_marks.document_id": "mark.document_id",
    "document_facts.document_id": "id",
    "document_fields.field_id": "fields",
    "document_relations.decided_by": "relation.decided_by",
    "document_relations.newer_id": "relation.newer",
    "document_relations.older_id": "relation.older",
    "document_tags.tag_id": "tag_ids",
    "document_type_groups.tag_id": "group_ids",
    "document_versions.created_by": "version.created_by",
    "document_versions.document_id": "version.document_id",
    "field_document_types.document_type_id": "document_type_ids",
    "field_verdicts.document_id": "verdict.document_id",
    "first_runs.document_id": "id",
    "inbox_confirmations.document_id": "id",
    "proposal_documents.document_id": "documents.document_id",
    "proposal_documents.user_id": "documents.user_id",
    "push_preferences.user_id": "id",
    "rule_date_marks.document_id": "mark.document_id",
    "rule_date_marks.rule_id": "mark.rule_id",
    "rule_versions.rule_id": "item.rule_id",
    "space_members.user_id": "members",
    "title_pattern_rules.document_type_id": "managed_by",
    "user_profiles.user_id": "id",
    "user_roles.role_id": "roles",
    "webhook_deliveries.webhook_id": "item.webhook_id",
}

# What the memory does for a key's ON DELETE. On a part, a cascade takes the entry out of the
# aggregate, which stays: the reference is emptied.
ON_DELETE = {"CASCADE": OnDelete.CASCADE, "SET NULL": OnDelete.SET_NULL, None: OnDelete.RESTRICT}
ON_DELETE_OF_A_PART = ON_DELETE | {"CASCADE": OnDelete.SET_NULL}


class _Read:
    """Stands for a row: records the attributes a reference reads from it."""

    def __init__(self, path: str = "") -> None:
        self.path = path

    def __getattr__(self, name: str) -> _Read:
        return _Read(f"{self.path}.{name}".lstrip("."))

    def __iter__(self) -> Iterator[_Read]:
        yield self


def _read_by(reference: Reference) -> str:
    row: Any = _Read()
    (read,) = reference.ids(row)
    assert isinstance(read, _Read)
    return read.path


def test_every_foreign_key_has_its_reference_and_every_reference_its_key() -> None:
    expected: dict[tuple[str, str, str, str], list[str]] = {}
    keys: list[str] = []  # the keys between tables that need a reference
    parts: list[str] = []  # those on a part that need one
    owners, without, read_as = [], [], []
    used: set[str] = set()
    of_aggregate: set[str] = set()  # the entries of `KEY_OF_AGGREGATE` a part's key met
    for table in metadata.sorted_tables:
        for constraint in table.foreign_key_constraints:
            (column,) = constraint.column_keys
            where = f"{table.name}.{column}"
            if where in WITHOUT_REFERENCE:
                without.append(where)
                continue
            source, owner = PARTS.get(table.name, (table.name, None))
            target = constraint.referred_table.name
            assert source in TABLES, f"{where}: {source} is in neither TABLES nor PARTS"
            assert target in TABLES, f"{where}: {target} is not in TABLES"
            used |= {source, target}
            if column == owner:
                if target != source:
                    assert target == KEY_OF_AGGREGATE.get(source), f"{where}: not to {source}"
                    of_aggregate.add(source)
                assert constraint.ondelete == "CASCADE", f"{where}: the part stays"
                owners.append(table.name)
                continue
            (parts if table.name in PARTS else keys).append(where)
            if where in READ_AS:
                read_as.append(where)
            effects = ON_DELETE_OF_A_PART if table.name in PARTS else ON_DELETE
            key = (
                TABLES[source].name,
                READ_AS.get(where, column),
                TABLES[target].name,
                effects[constraint.ondelete].name,
            )
            expected.setdefault(key, []).append(where)

    found = Counter(
        (item.table.name, _read_by(item), item.target.name, item.on_delete.name)
        for item in REFERENCES
    )
    wanted = Counter({key: len(places) for key, places in expected.items()})
    missing = [f"{', '.join(expected[key])}: no Reference{key}" for key in wanted - found]
    extra = [f"Reference{key}: no foreign key of its own" for key in found - wanted]
    assert not missing + extra, "\n".join(missing + extra)

    # No entry without a match, and no part without the key to its aggregate.
    for name, entries, met in (
        ("TABLES", TABLES, used),
        ("PARTS", PARTS, owners),
        ("WITHOUT_REFERENCE", WITHOUT_REFERENCE, without),
        ("READ_AS", READ_AS, read_as),
        ("KEY_OF_AGGREGATE", KEY_OF_AGGREGATE, of_aggregate),
    ):
        unmet = sorted(set(entries) - set(met))
        assert not unmet, f"{name}: no foreign key for {unmet}"
    # It read the schema.
    assert len(keys) >= 50 and len(parts) >= 13 and len(owners) >= 17 and len(without) >= 3


def test_every_cascade_has_a_case_or_a_reason() -> None:
    read = [item for item in REFERENCES if item.on_delete is not OnDelete.RESTRICT]
    without = [name for name in cascades() if name not in cases()]
    assert len(read) == len(cascades()) == len(cases()) + len(without)
    assert sorted(SCENES) == sorted(cases())
    # Each reason holds for a cascade, and each cascade without a case has one.
    assert {cascades()[name].target.name for name in without} == set(NOT_RUN)


def test_a_reference_says_how_it_is_emptied_where_it_is_set_to_null_and_nowhere_else() -> None:
    with pytest.raises(ValueError, match="SET_NULL"):
        Reference(memory.USERS, memory.ROLES, lambda user: user.roles, OnDelete.SET_NULL)
    for other in (OnDelete.CASCADE, OnDelete.RESTRICT):
        with pytest.raises(ValueError, match="SET_NULL"):
            Reference(
                memory.USERS, memory.ROLES, lambda user: user.roles, other, lambda user, _: user
            )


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
