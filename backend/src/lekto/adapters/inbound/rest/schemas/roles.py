"""Roles, made by admins."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator

from lekto.adapters.inbound.rest.schemas.common import each_once
from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.ids import UserId
from lekto.core.domain.rights import ROLE_RIGHTS, TokenRight
from lekto.core.domain.roles import MAX_ROLE_NAME
from lekto.core.domain.validation import MAX_REFERENCES
from lekto.core.services.roles import RoleView

RIGHTS_NOTE = (
    "The rights of roles (`manage:…`), each on its own: creating a kind of master data "
    "(`manage:contacts_create`, `manage:document_types_create`, `manage:tags_create`, "
    "`manage:fields_create`), maintaining it, which includes creating (`manage:contacts` with "
    "identifiers, logos and topics at the contact, `manage:document_types`, `manage:tags`, "
    "`manage:fields`), the intake (`manage:intake`: mailboxes, folders, their rules), the "
    "system (`manage:system`: runs over all documents, index, training, settings) and a webhook "
    "to an address that is not public (`manage:private_webhooks`). Another right: 422 "
    "(`role_right_invalid`)."
)


class RoleOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-7777-7c1e-b6a3-2f4d5e6f7a8b",
                    "name": "Master data",
                    "rights": ["manage:contacts", "manage:tags_create"],
                    "members": ["01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b"],
                    "created_at": "2026-12-18T09:00:00Z",
                }
            ]
        }
    )

    id: UUID
    name: str
    rights: list[TokenRight] = Field(description=RIGHTS_NOTE)
    members: list[UUID] = Field(description="The users who have the role.")
    created_at: datetime

    @classmethod
    def of(cls, view: RoleView) -> Self:
        return cls(
            id=view.role.id,
            name=view.role.name,
            rights=sorted(view.role.rights),
            members=sorted(view.members),
            created_at=view.role.created_at,
        )


def _once[T](items: list[T] | None, what: str) -> list[T] | None:
    return None if items is None else each_once(items, lambda item: item, what)


class RoleCreate(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Master data", "rights": ["manage:contacts"], "members": []}]
        },
    )

    name: str = Field(
        min_length=1,
        max_length=MAX_ROLE_NAME,
        description="Unique regardless of case (409). With `LEKTO_OIDC_GROUPS_CLAIM`, the group "
        "at the identity provider of the same name gives it.",
    )
    rights: list[TokenRight] = Field(
        default_factory=list, max_length=len(ROLE_RIGHTS), description=RIGHTS_NOTE
    )
    members: list[UUID] = Field(
        default_factory=list,
        max_length=MAX_REFERENCES,
        description="The users who have it.",
    )

    @field_validator("rights")
    @classmethod
    def _each_right_once(cls, rights: list[TokenRight] | None) -> list[TokenRight] | None:
        return _once(rights, "right")

    @field_validator("members")
    @classmethod
    def _each_member_once(cls, members: list[UUID] | None) -> list[UUID] | None:
        return _once(members, "member")

    def member_ids(self) -> frozenset[UserId]:
        return frozenset(UserId(id) for id in self.members)


class RolePatch(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"rights": ["manage:contacts", "manage:intake"]}]},
    )

    name: str | None = Field(default=None, min_length=1, max_length=MAX_ROLE_NAME)
    rights: list[TokenRight] | None = Field(
        default=None, max_length=len(ROLE_RIGHTS), description=RIGHTS_NOTE
    )
    members: list[UUID] | None = Field(
        default=None,
        max_length=MAX_REFERENCES,
        description="Exactly these users have it from now on.",
    )

    @field_validator("rights")
    @classmethod
    def _each_right_once(cls, rights: list[TokenRight] | None) -> list[TokenRight] | None:
        return _once(rights, "right")

    @field_validator("members")
    @classmethod
    def _each_member_once(cls, members: list[UUID] | None) -> list[UUID] | None:
        return _once(members, "member")

    def member_ids(self) -> frozenset[UserId] | None:
        return None if self.members is None else frozenset(UserId(id) for id in self.members)
