"""Users and their built-in roles, admin and user; the roles an admin makes are in `roles.py`.
Passwords, TOTP and tokens belong to identity (`identity.py`), not to the
user; what is private about a person (aliases, birth date, e-mail, identifiers) to their
profile (`profiles.py`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Self

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.ids import RoleId, SpaceId, UserId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import ADMIN_RIGHTS, ROLE_RIGHTS, TokenRight, holds
from lekto.core.domain.validation import require_name, require_utc

MAX_USERNAME = 150
"""Characters of a username; the REST schemas take their limit from here."""
MAX_DISPLAY_NAME = 150
"""Characters of a display name (and of an alias in the profile)."""


class Role(StrEnum):
    """The built-in role: an admin holds every right (users, every document and space,
    `permissions`), a user those of the roles they have (`User.roles`)."""

    ADMIN = "admin"
    USER = "user"


@dataclass(kw_only=True)
class User:
    id: UserId
    username: str  # unique regardless of case
    role: Role
    created_at: datetime
    active: bool = True  # a deactivated user cannot sign in and reads nothing
    # When an admin deleted them; None while they are not. A deleted user is inactive, keeps
    # their names (taken) and stays where history names them; an admin restores them.
    deleted_at: datetime | None = None
    # How others see them ("Jane Doe"); public, unique regardless of case. None: the username.
    display_name: str | None = None
    # Whether the web UI's shortcuts of a single character key act for them; those with a
    # modifier always do. A preference of the account, not of the person.
    character_keys: bool = True
    # The roles an admin or the identity provider gave them (`roles.CustomRole`).
    roles: frozenset[RoleId] = frozenset()
    version: int = 1
    # What the user may now as caller: the rights of the API token they act through; None for
    # every right they hold. Never stored; set by `_access.load_actor` for the caller only.
    rights: frozenset[TokenRight] | None = field(default=None, compare=False, repr=False)
    # The rights their roles give now; never stored, the repository reads them with the user.
    granted: frozenset[TokenRight] = field(default=frozenset(), compare=False, repr=False)

    def __post_init__(self) -> None:
        self.username = require_name(self.username, "username", max_length=MAX_USERNAME)
        self.created_at = require_utc(self.created_at, "created_at")
        if self.deleted_at is not None:
            self.deleted_at = require_utc(self.deleted_at, "deleted_at")
        self.display_name = display_name_of(self.display_name)

    @property
    def label(self) -> str:
        """What others read: the display name, else the username."""
        return self.display_name or self.username

    @classmethod
    def create(cls, *, username: str, role: Role, now: datetime) -> Self:
        return cls(id=UserId(new_id()), username=username, role=role, created_at=now)

    @property
    def deleted(self) -> bool:
        return self.deleted_at is not None

    def delete(self, now: datetime) -> None:
        """Deleted: inactive, without roles, and deleted since `now` (`UserService.delete_user`)."""
        self.active = False
        self.roles = frozenset()
        self.deleted_at = require_utc(now, "deleted_at")

    def restore(self) -> None:
        """Back, still inactive, with the role `user` and no other, also a deleted admin: an
        admin activates them and gives the roles (`UserService.restore`)."""
        self.deleted_at = None
        self.role = Role.USER
        self.roles = frozenset()

    def require_undeleted(self) -> Self:
        """The user, unless deleted: ConflictError, an admin restores them first."""
        if self.deleted:
            raise ConflictError(because(ReasonCode.USER_DELETED, username=self.username))
        return self

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def is_active_admin(self) -> bool:
        return self.active and self.is_admin

    @property
    def held(self) -> frozenset[TokenRight]:
        """The rights of roles and admin rights the user holds now: an admin every one, another
        user what their roles give."""
        return ADMIN_RIGHTS | ROLE_RIGHTS if self.is_admin else self.granted

    def may(self, right: TokenRight) -> bool:
        """Whether the user may do what `right` stands for now: active, the right among the
        rights they act with, and a right of a role or an admin right among those they hold
        (`held`). For a user who is not the caller (no rights set) that is what they hold."""
        if not self.active or not holds(self.rights, right):
            return False
        return not (right.for_admins or right.for_roles) or holds(self.held, right)


@dataclass(frozen=True, kw_only=True)
class SeenUser:
    """A user as the caller may see them (`UserService.list_users`, `get`): everyone the id, the
    names, whether the account is active and when it was deleted, so that history names a
    deactivated or deleted user too; only an admin also the roles, whether the identity provider
    gives them (`ProviderGroups`) and when the account was made (None for others)."""

    id: UserId
    username: str
    display_name: str | None
    active: bool = True
    deleted_at: datetime | None = None
    role: Role | None = None
    roles: frozenset[RoleId] | None = None
    roles_from_provider: bool | None = None
    created_at: datetime | None = None

    @property
    def label(self) -> str:
        """What others read: the display name, else the username."""
        return self.display_name or self.username

    @classmethod
    def of(cls, user: User, *, by_admin: bool, from_provider: bool = False) -> Self:
        seen = cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            active=user.active,
            deleted_at=user.deleted_at,
        )
        if not by_admin:
            return seen
        return replace(
            seen,
            role=user.role,
            roles=user.roles,
            roles_from_provider=from_provider,
            created_at=user.created_at,
        )


def display_name_of(value: str | None) -> str | None:
    """A display name as stored: trimmed, at most `MAX_DISPLAY_NAME` characters; None for none
    (an empty one is none)."""
    if value is None or not value.strip():
        return None
    return require_name(value, "display name", max_length=MAX_DISPLAY_NAME)


# --- deleting a user ----------------------------------------------------------------------------


class Settle(StrEnum):
    """What becomes of a space that stops deleting its user."""

    REMOVE = "remove"  # an empty space goes with the user
    MOVE_TO = "move_to"  # its documents move into another space, then it goes with the user
    EDITOR = "editor"  # another user edits it; it stays with its documents


@dataclass(frozen=True)
class BlockingSpace:
    """A space that stops deleting a user until the deletion settles it: their personal space
    while it holds documents, or a shared space they alone edit. `choices`: how it may be
    settled."""

    id: SpaceId
    name: str
    personal: bool
    documents: int
    choices: tuple[Settle, ...]


@dataclass(frozen=True)
class Settlement:
    """How a deletion settles one blocking space: `move_to` names the space its documents go
    into, `editor` the user who edits it from then on."""

    how: Settle
    move_to: SpaceId | None = None
    editor: UserId | None = None

    def __post_init__(self) -> None:
        if (self.how is Settle.MOVE_TO) != (self.move_to is not None):
            raise ValidationError("move_to: the space the documents move into, and only then")
        if (self.how is Settle.EDITOR) != (self.editor is not None):
            raise ValidationError("editor: the user who edits the space, and only then")


class UserDeletionBlockedError(ConflictError):
    """Deleting the user needs a decision on each of `spaces` (`Settlement`)."""

    def __init__(self, spaces: tuple[BlockingSpace, ...]) -> None:
        names = [space.name for space in spaces]
        super().__init__(because(ReasonCode.USER_DELETION_BLOCKED, spaces=names))
        self.spaces = spaces
