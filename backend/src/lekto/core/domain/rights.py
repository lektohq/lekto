"""What a caller may do: the rights an API token carries, and who acts with which rights
(`.knowledge/plans/token-rights.md`).

A right of an area (`documents:read`, `rules:write`, …) opens the operations of that area; the
inbound adapters check it per operation. A right of a role (`manage:…`) opens what a user may
beyond the areas, given by their roles (`roles.py`), an admin each; an admin right (`admin:…`)
what only an admin may. The core checks both, and they count only while the user holds them.
A session has every right of its user, and so do the worker, the evaluation and the command
line; a token those of its rights its user holds.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from lekto.core.domain.ids import UserId


class TokenRight(StrEnum):
    DOCUMENTS_COUNT = "documents:count"  # numbers of the own reach only: inbox summary, count
    DOCUMENTS_READ = "documents:read"  # documents, inbox, search, events; includes the numbers
    DOCUMENTS_WRITE = "documents:write"
    DOCUMENTS_UPLOAD = "documents:upload"
    MASTER_DATA_READ = "master_data:read"
    MASTER_DATA_WRITE = "master_data:write"
    RULES_READ = "rules:read"
    RULES_WRITE = "rules:write"
    SPACES_READ = "spaces:read"
    SPACES_WRITE = "spaces:write"
    WEBHOOKS_READ = "webhooks:read"
    WEBHOOKS_WRITE = "webhooks:write"
    LENSES_READ = "lenses:read"
    LENSES_WRITE = "lenses:write"
    PUSH_READ = "push:read"
    PUSH_WRITE = "push:write"
    SYSTEM_READ = "system:read"
    SYSTEM_WRITE = "system:write"
    # What a role gives (`roles.py`), each on its own; an admin holds every one. Who maintains a
    # kind of master data (change, delete) may create it too.
    MANAGE_CONTACTS_CREATE = "manage:contacts_create"
    MANAGE_CONTACTS = "manage:contacts"  # with their identifiers, logos and topics
    MANAGE_DOCUMENT_TYPES_CREATE = "manage:document_types_create"
    MANAGE_DOCUMENT_TYPES = "manage:document_types"  # with title patterns and retention
    MANAGE_TAGS_CREATE = "manage:tags_create"
    MANAGE_TAGS = "manage:tags"  # with topics and retention
    MANAGE_FIELDS_CREATE = "manage:fields_create"
    MANAGE_FIELDS = "manage:fields"  # with the fields of templates
    MANAGE_INTAKE = "manage:intake"  # mailboxes, intake folders, their rules, fetching now
    MANAGE_SYSTEM = "manage:system"  # runs over all documents, index, training, configuration
    MANAGE_PRIVATE_WEBHOOKS = "manage:private_webhooks"  # a webhook to an address not public
    # What only an admin may; only for an active admin.
    ADMIN_COUNT_ALL = "admin:count_all"  # count every user's documents (`all_users` of numbers)
    ADMIN_DOCUMENTS_ALL = "admin:documents_all"  # reach every space: read, and change with write
    ADMIN_MANAGE = "admin:manage"  # users, roles, global rules, migration

    @property
    def for_admins(self) -> bool:
        return self in ADMIN_RIGHTS

    @property
    def for_roles(self) -> bool:
        return self in ROLE_RIGHTS


ADMIN_RIGHTS = frozenset(
    {TokenRight.ADMIN_COUNT_ALL, TokenRight.ADMIN_DOCUMENTS_ALL, TokenRight.ADMIN_MANAGE}
)
ROLE_RIGHTS = frozenset(right for right in TokenRight if right.value.startswith("manage:"))
AREA_RIGHTS = frozenset(TokenRight) - ADMIN_RIGHTS - ROLE_RIGHTS
READ_RIGHTS = frozenset(
    right
    for right in AREA_RIGHTS
    if right.value.endswith(":read") or right is TokenRight.DOCUMENTS_COUNT
)


class Upkeep(NamedTuple):
    """The rights of a role over a kind of master data."""

    create: TokenRight
    maintain: TokenRight  # change and delete, which includes creating


CONTACTS = Upkeep(TokenRight.MANAGE_CONTACTS_CREATE, TokenRight.MANAGE_CONTACTS)
DOCUMENT_TYPES = Upkeep(TokenRight.MANAGE_DOCUMENT_TYPES_CREATE, TokenRight.MANAGE_DOCUMENT_TYPES)
TAGS = Upkeep(TokenRight.MANAGE_TAGS_CREATE, TokenRight.MANAGE_TAGS)
FIELDS = Upkeep(TokenRight.MANAGE_FIELDS_CREATE, TokenRight.MANAGE_FIELDS)

_IMPLIED = {
    TokenRight.DOCUMENTS_COUNT: TokenRight.DOCUMENTS_READ,
    **{kind.create: kind.maintain for kind in (CONTACTS, DOCUMENT_TYPES, TAGS, FIELDS)},
}
"""A right that another one includes: who may read the documents may count them; who maintains
a kind of master data may create it."""


def holds(rights: frozenset[TokenRight] | None, right: TokenRight) -> bool:
    """Whether `rights` (None: every right) include `right`, also through a right that includes
    it."""
    if rights is None or right in rights:
        return True
    implied_by = _IMPLIED.get(right)
    return implied_by is not None and implied_by in rights


@dataclass(frozen=True)
class Actor:
    """Who calls a service, and with which rights: those of the API token they act through;
    None for every right of their user (a session, the worker)."""

    id: UserId
    rights: frozenset[TokenRight] | None = None

    @property
    def in_session(self) -> bool:
        """Whether the caller acts with every right of their user (a session, the worker) and
        not through an API token."""
        return self.rights is None

    def may(self, right: TokenRight) -> bool:
        """Whether the caller's rights include `right`; a right of a role or an admin right
        counts only while the user holds it, which the core checks with the user (`User.may`)."""
        return holds(self.rights, right)
