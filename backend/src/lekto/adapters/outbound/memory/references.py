"""The foreign keys of the SQL schema as the in-memory rows hold them: which rows of
which table a row refers to, and what removing one of those does. The unit of work refuses to
remove a row a `RESTRICT` reference still points to, removes what a `CASCADE` one points from
with it, empties a `SET_NULL` one, and refuses a commit that leaves a reference pointing to no
row.

What a row embeds refers as the row (a space's members, a contact's identifiers, a document's
tags and fields). The processing log, a store outside the tables, checks its references at the
commit. Why they are built so:
`.knowledge/architecture/lekto-reasons-memory.md`."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any
from uuid import UUID

from lekto.adapters.outbound.memory.database import (
    API_TOKENS,
    BULK_OPERATIONS,
    CONFIRMATIONS,
    CONTACTS,
    CREDENTIALS,
    DATE_EVENT_MARKS,
    DOCUMENT_FACTS,
    DOCUMENT_RELATIONS,
    DOCUMENT_TYPES,
    DOCUMENT_VERSIONS,
    DOCUMENTS,
    EXTERNAL_IDENTITIES,
    FIELD_VERDICTS,
    FIELDS,
    FIRST_RUNS,
    FOLDER_ORIGINS,
    FOLDER_RECORDS,
    FOLDER_RULES,
    FOLDER_SIGHTINGS,
    INTAKE_FOLDERS,
    KNOWN_DEVICES,
    LENSES,
    MAIL_ORIGINS,
    MAIL_RECORDS,
    MAIL_RULES,
    MAILBOXES,
    PROFILES,
    PROPOSALS,
    PUSH_DEVICES,
    PUSH_PREFERENCES,
    ROLES,
    RULE_APPLICATIONS,
    RULE_DATE_MARKS,
    RULE_VERSIONS,
    RULES,
    SEEN_MARKS,
    SESSIONS,
    SPACES,
    TAGS,
    USERS,
    WEBHOOK_DELIVERIES,
    WEBHOOKS,
    Table,
)


class OnDelete(Enum):
    """What removing the row a reference points to does (the foreign key's ON DELETE)."""

    RESTRICT = "restrict"  # refused while the reference points to it
    CASCADE = "cascade"  # the referring row goes with it
    SET_NULL = "set null"  # the reference is emptied


@dataclass(frozen=True)
class Reference:
    """Rows of `table` refer to rows of `target` by the ids `ids` gives (None: none). `empty`
    gives a row that refers to some of the removed ids as it is without them; a `SET_NULL`
    reference has it, no other."""

    table: Table[Any]
    target: Table[Any]
    ids: Callable[[Any], Iterable[UUID | None]]
    on_delete: OnDelete = OnDelete.RESTRICT
    empty: Callable[[Any, set[UUID]], Any] | None = None

    def __post_init__(self) -> None:
        if (self.empty is not None) != (self.on_delete is OnDelete.SET_NULL):
            raise ValueError("a SET_NULL reference, and no other, says how it is emptied")


def _one(read: Callable[[Any], UUID | None]) -> Callable[[Any], Iterable[UUID | None]]:
    return lambda row: (read(row),)


_RESTRICT, _CASCADE, _SET_NULL = OnDelete.RESTRICT, OnDelete.CASCADE, OnDelete.SET_NULL

REFERENCES: tuple[Reference, ...] = (
    # The users': as the schema's keys; no user row is removed (`UserRepository`), deleting one
    # removes what goes with them (`UserService.delete_user`).
    Reference(PROFILES, USERS, _one(lambda profile: profile.id), _CASCADE),
    # A removed role goes from its users.
    Reference(
        USERS,
        ROLES,
        lambda user: user.roles,
        _SET_NULL,
        lambda user, gone: replace(user, roles=user.roles - gone),
    ),
    Reference(SPACES, USERS, _one(lambda space: space.personal_of)),
    Reference(SPACES, USERS, lambda space: space.members),
    Reference(CREDENTIALS, USERS, _one(lambda credential: credential.user_id), _CASCADE),
    Reference(SESSIONS, USERS, _one(lambda session: session.user_id), _CASCADE),
    Reference(API_TOKENS, USERS, _one(lambda token: token.user_id), _CASCADE),
    Reference(KNOWN_DEVICES, USERS, _one(lambda device: device.user_id), _CASCADE),
    Reference(PUSH_DEVICES, USERS, _one(lambda device: device.user_id), _CASCADE),
    Reference(PUSH_PREFERENCES, USERS, _one(lambda preferences: preferences.id), _CASCADE),
    Reference(EXTERNAL_IDENTITIES, USERS, _one(lambda identity: identity.user_id), _CASCADE),
    Reference(WEBHOOKS, USERS, _one(lambda webhook: webhook.owner_id), _CASCADE),
    Reference(LENSES, USERS, _one(lambda lens: lens.owner_id), _CASCADE),
    Reference(BULK_OPERATIONS, USERS, _one(lambda operation: operation.user_id), _CASCADE),
    Reference(RULE_APPLICATIONS, USERS, _one(lambda application: application.user_id), _CASCADE),
    Reference(MAILBOXES, USERS, _one(lambda mailbox: mailbox.fallback_user_id)),
    Reference(INTAKE_FOLDERS, USERS, _one(lambda folder: folder.fallback_user_id)),
    Reference(
        CONTACTS,
        USERS,
        lambda contact: (item.user_id for item in contact.identifiers),
        _SET_NULL,  # the identifier goes, the contact stays (`remove_identifiers_of`)
        lambda contact, gone: replace(
            contact, identifiers=[item for item in contact.identifiers if item.user_id not in gone]
        ),
    ),
    Reference(
        DOCUMENTS,
        USERS,
        _one(lambda document: document.uploaded_by),
        _SET_NULL,
        lambda document, _: replace(document, uploaded_by=None),
    ),
    Reference(
        DOCUMENT_RELATIONS,
        USERS,
        _one(lambda row: row.relation.decided_by),
        _SET_NULL,
        lambda row, _: replace(row, relation=replace(row.relation, decided_by=None)),
    ),
    Reference(
        DOCUMENT_VERSIONS,
        USERS,
        _one(lambda row: row.version.created_by),
        _SET_NULL,
        lambda row, _: replace(row, version=replace(row.version, created_by=None)),
    ),
    # The API tokens': revoking one deletes both first (the service does).
    Reference(
        PUSH_DEVICES,
        API_TOKENS,
        _one(lambda device: device.api_token_id),
        _SET_NULL,
        lambda device, _: replace(device, api_token_id=None),
    ),
    Reference(
        WEBHOOKS,
        API_TOKENS,
        _one(lambda webhook: webhook.api_token_id),
        _SET_NULL,
        lambda webhook, _: replace(webhook, api_token_id=None),
    ),
    # The master data's.
    Reference(TAGS, TAGS, _one(lambda tag: tag.parent_id)),
    Reference(CONTACTS, TAGS, lambda contact: contact.group_ids),
    Reference(CONTACTS, TAGS, lambda contact: contact.topic_ids),
    Reference(CONTACTS, TAGS, lambda contact: (item.topic_id for item in contact.identifiers)),
    Reference(DOCUMENT_TYPES, TAGS, lambda kind: kind.group_ids),
    Reference(FIELDS, DOCUMENT_TYPES, lambda field: field.document_type_ids or ()),
    Reference(MAILBOXES, DOCUMENT_TYPES, _one(lambda mailbox: mailbox.body_type_id)),
    # `title_pattern_rules` keeps a type's rule; its cascade empties the rule's `managed_by`.
    Reference(
        RULES,
        DOCUMENT_TYPES,
        _one(lambda rule: rule.managed_by),
        _SET_NULL,
        lambda rule, _: replace(rule, managed_by=None),
    ),
    # The documents'.
    Reference(DOCUMENTS, SPACES, _one(lambda document: document.space_id)),
    Reference(DOCUMENTS, CONTACTS, _one(lambda document: document.contact_id)),
    Reference(DOCUMENTS, DOCUMENT_TYPES, _one(lambda document: document.document_type_id)),
    Reference(DOCUMENTS, TAGS, _one(lambda document: document.topic_id)),
    Reference(DOCUMENTS, TAGS, lambda document: document.tag_ids),
    Reference(DOCUMENTS, FIELDS, lambda document: document.fields),
    Reference(DOCUMENT_FACTS, DOCUMENTS, _one(lambda row: row.id), _CASCADE),
    Reference(DOCUMENT_RELATIONS, DOCUMENTS, _one(lambda row: row.relation.newer), _CASCADE),
    Reference(DOCUMENT_RELATIONS, DOCUMENTS, _one(lambda row: row.relation.older), _CASCADE),
    Reference(DOCUMENT_VERSIONS, DOCUMENTS, _one(lambda row: row.version.document_id), _CASCADE),
    Reference(MAIL_ORIGINS, DOCUMENTS, _one(lambda origin: origin.document_id), _CASCADE),
    Reference(FOLDER_ORIGINS, DOCUMENTS, _one(lambda origin: origin.document_id), _CASCADE),
    Reference(DATE_EVENT_MARKS, DOCUMENTS, _one(lambda row: row.mark.document_id), _CASCADE),
    Reference(SEEN_MARKS, DOCUMENTS, _one(lambda row: row.document_id), _CASCADE),
    # As the schema's key; no user row is removed: deleting a user removes their marks
    # (`InboxRepository.remove_for_user`).
    Reference(SEEN_MARKS, USERS, _one(lambda row: row.user_id), _CASCADE),
    # A confirmation names who confirmed without a reference: the record outlives the account.
    Reference(CONFIRMATIONS, DOCUMENTS, _one(lambda row: row.id), _CASCADE),
    Reference(FIRST_RUNS, DOCUMENTS, _one(lambda row: row.id), _CASCADE),
    Reference(FIELD_VERDICTS, DOCUMENTS, _one(lambda row: row.verdict.document_id), _CASCADE),
    # A document deleted for good goes from its proposals.
    Reference(
        PROPOSALS,
        DOCUMENTS,
        lambda row: (item.document_id for item in row.documents),
        _SET_NULL,
        lambda row, gone: replace(
            row, documents=tuple(item for item in row.documents if item.document_id not in gone)
        ),
    ),
    Reference(PROPOSALS, USERS, lambda row: (item.user_id for item in row.documents)),
    Reference(PROPOSALS, USERS, _one(lambda row: row.decided_by)),
    # The rules', mailboxes', intake folders' and webhooks'.
    Reference(RULES, SPACES, _one(lambda rule: rule.space_id), _CASCADE),
    Reference(RULE_VERSIONS, RULES, _one(lambda row: row.item.rule_id), _CASCADE),
    Reference(RULE_APPLICATIONS, RULES, _one(lambda application: application.rule_id), _CASCADE),
    Reference(RULE_DATE_MARKS, RULES, _one(lambda row: row.mark.rule_id), _CASCADE),
    Reference(RULE_DATE_MARKS, DOCUMENTS, _one(lambda row: row.mark.document_id), _CASCADE),
    Reference(MAIL_RECORDS, MAILBOXES, _one(lambda record: record.mailbox_id), _CASCADE),
    Reference(MAIL_RULES, MAILBOXES, _one(lambda rule: rule.mailbox_id), _CASCADE),
    Reference(FOLDER_RECORDS, INTAKE_FOLDERS, _one(lambda record: record.folder_id), _CASCADE),
    Reference(FOLDER_RULES, INTAKE_FOLDERS, _one(lambda rule: rule.folder_id), _CASCADE),
    Reference(FOLDER_SIGHTINGS, INTAKE_FOLDERS, _one(lambda row: row.folder_id), _CASCADE),
    Reference(WEBHOOK_DELIVERIES, WEBHOOKS, _one(lambda row: row.item.webhook_id), _CASCADE),
)
"""Every foreign key of the SQL schema between rows the memory keeps as tables (`tables.py`)."""
