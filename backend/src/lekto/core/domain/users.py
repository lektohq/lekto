"""Users and roles. Passwords, TOTP and tokens belong to identity (`identity.py`), not to the
user; what is private about a person (aliases, birth date, e-mail, identifiers) to their
profile (`profiles.py`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Self

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.ids import SpaceId, UserId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight, holds
from lekto.core.domain.validation import require_name, require_utc

MAX_USERNAME = 150
"""Characters of a username; the REST schemas take their limit from here."""
MAX_DISPLAY_NAME = 150
"""Characters of a display name (and of an alias in the profile)."""


class Role(StrEnum):
    ADMIN = "admin"  # all rights: users, master data, every document and space (`permissions`)
    USER = "user"


@dataclass(kw_only=True)
class User:
    id: UserId
    username: str  # unique regardless of case
    role: Role
    created_at: datetime
    active: bool = True  # a deactivated user cannot sign in and reads nothing
    # How others see them ("Jane Doe"); public, unique regardless of case. None: the username.
    display_name: str | None = None
    # Whether the web UI's shortcuts of a single character key act for them; those with a
    # modifier always do. A preference of the account, not of the person.
    character_keys: bool = True
    version: int = 1
    # What the user may now as caller: the rights of the API token they act through; None for
    # every right of their role. Never stored; set by `_access.load_actor` for the caller only.
    rights: frozenset[TokenRight] | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        self.username = require_name(self.username, "username", max_length=MAX_USERNAME)
        self.created_at = require_utc(self.created_at, "created_at")
        self.display_name = display_name_of(self.display_name)

    @property
    def label(self) -> str:
        """What others read: the display name, else the username."""
        return self.display_name or self.username

    @classmethod
    def create(cls, *, username: str, role: Role, now: datetime) -> Self:
        return cls(id=UserId(new_id()), username=username, role=role, created_at=now)

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def is_active_admin(self) -> bool:
        return self.active and self.is_admin

    def may(self, right: TokenRight) -> bool:
        """Whether the user may do what `right` stands for now: active, the right among the
        rights they act with, and for an admin right an active admin. For a user who is not the
        caller (no rights set) an admin right is the role alone."""
        if not self.active or not holds(self.rights, right):
            return False
        return not right.for_admins or self.is_admin


@dataclass(frozen=True, kw_only=True)
class SeenUser:
    """A user as the caller may see them (`UserService.list_users`, `get`): everyone the id and
    the names; only an admin also the role, whether the account is active and when it was made
    (None for others)."""

    id: UserId
    username: str
    display_name: str | None
    role: Role | None = None
    active: bool | None = None
    created_at: datetime | None = None

    @property
    def label(self) -> str:
        """What others read: the display name, else the username."""
        return self.display_name or self.username

    @classmethod
    def of(cls, user: User, *, by_admin: bool) -> Self:
        if not by_admin:
            return cls(id=user.id, username=user.username, display_name=user.display_name)
        return cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            active=user.active,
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
