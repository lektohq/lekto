"""Roles beside admin and user (`users.Role`): a name and rights of roles
(`TokenRight.for_roles`), such as creating contacts or managing the intake. An admin makes
them and gives users as many as they need; or the identity provider does, by its groups
(`services/oidc.py`). A role gives rights in the system only: spaces are shared with persons.
Deleting a role takes its rights from its users at once.

Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Self

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import RoleId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.validation import require_name, require_utc

MAX_ROLE_NAME = 100
"""Characters of a role's name; the REST schemas take their limit from here."""


@dataclass(kw_only=True)
class CustomRole:
    id: RoleId
    name: str  # unique regardless of case; an identity provider's group of the same name gives it
    rights: frozenset[TokenRight]  # rights of roles only; none is allowed
    created_at: datetime
    version: int = 1

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "role name", max_length=MAX_ROLE_NAME)
        self.rights = role_rights(self.rights)
        self.created_at = require_utc(self.created_at, "created_at")

    @classmethod
    def create(cls, *, name: str, rights: Iterable[TokenRight], now: datetime) -> Self:
        return cls(id=RoleId(new_id()), name=name, rights=frozenset(rights), created_at=now)


def role_rights(rights: Iterable[TokenRight]) -> frozenset[TokenRight]:
    """`rights` as a role gives them: ValidationError for one that is no right of a role."""
    chosen = frozenset(rights)
    for right in sorted(chosen):
        if not right.for_roles:
            raise ValidationError(because(ReasonCode.ROLE_RIGHT_INVALID, right=right.value))
    return chosen
