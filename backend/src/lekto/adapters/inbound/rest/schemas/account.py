"""Sign-in and the caller's own account: password, TOTP, sessions, API tokens, provider links.
Why it is built so: `.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, model_validator

from lekto.adapters.inbound.rest.schemas.common import Secret
from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.identity import (
    MAX_TOKEN_NAME,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    ApiToken,
    ExternalIdentity,
    LoginMethod,
    TokenScope,
)
from lekto.core.domain.ids import SpaceId
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.users import MAX_USERNAME, Role, SeenUser, User

MAX_ACCOUNT_PASSWORD = 1024
"""Characters of a user's password the API takes, as typed: more than a password may have
(`PASSWORD_MAX_LENGTH`), which the core counts after NFKC (`normalize_password`) and refuses
with its own reason (`password_too_long` with its bound). Not the password of a mailbox
(`MAX_PASSWORD` of the mailboxes)."""
MAX_TOTP_CODE = 16
"""Characters of a TOTP code as typed (six digits, spaces and all)."""
MAX_CODE = 64
"""Characters of a code as typed: a TOTP or recovery code."""

Password = Annotated[SecretStr, Field(min_length=1, max_length=MAX_ACCOUNT_PASSWORD)]


Code = Annotated[str, Field(min_length=1, max_length=MAX_CODE)]


class LoginRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"username": "alice", "password": "********", "code": "123456"}]
        },
    )

    username: str = Field(min_length=1, max_length=MAX_USERNAME, examples=["alice"])
    password: Password = Field(examples=["********"])
    code: str | None = Field(
        default=None, max_length=MAX_TOTP_CODE, description="TOTP code, if the account has TOTP."
    )
    recovery_code: str | None = Field(
        default=None, max_length=MAX_CODE, description="Instead of `code`: a recovery code."
    )


class UserOut(BaseModel):
    """A user. Others than admins see neither `role`, `roles` nor `created_at`."""

    id: UUID
    username: str = Field(examples=["alice"])
    display_name: str | None = Field(
        default=None,
        description='How others see the user ("Alice Example"); null or missing: the username.',
    )
    personal_space_id: UUID | None = Field(
        default=None,
        description=(
            "The user's personal space, where a document is handed over to them "
            "(`POST /documents/{id}/move`); in `GET /users` and `GET /users/{id}`."
        ),
    )
    role: Role | None = None
    roles: list[UUID] | None = Field(
        default=None,
        description="The roles the user has (`GET /roles`); for admins and the user themself.",
    )
    roles_from_provider: bool | None = Field(
        default=None,
        description=(
            "True: the identity provider gives the user's roles (`LEKTO_OIDC_GROUPS_CLAIM`), "
            "so they change there, not here (409 `roles_from_provider`); for admins in "
            "`GET /users` and `GET /users/{id}`, and in `GET /auth/me`."
        ),
    )
    active: bool = Field(
        description=(
            "False: the account is deactivated or deleted; it signs in to nothing and is offered "
            "for no choice (a member, a hand-over)."
        )
    )
    deleted_at: datetime | None = Field(
        default=None,
        description=(
            'When an admin deleted the user ("Jane Doe (deleted)" where history names them); '
            "null or missing: not deleted. An admin restores them (`POST /users/{id}/restore`)."
        ),
    )
    created_at: datetime | None = None

    @classmethod
    def seen(cls, user: SeenUser, personal_space: SpaceId | None) -> UserOut:
        """As the service lets the caller see them (`SeenUser`)."""
        return cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            personal_space_id=personal_space,
            role=user.role,
            roles=None if user.roles is None else sorted(user.roles),
            roles_from_provider=user.roles_from_provider,
            active=user.active,
            deleted_at=user.deleted_at,
            created_at=user.created_at,
        )

    @classmethod
    def of(cls, user: User, *, personal_space: SpaceId | None = None, **more: Any) -> Self:
        return cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            personal_space_id=personal_space,
            role=user.role,
            roles=sorted(user.roles),
            active=user.active,
            deleted_at=user.deleted_at,
            created_at=user.created_at,
            **more,
        )


class LinkOut(ResponseBody):
    """A link to an account at the identity provider."""

    issuer: str = Field(examples=["https://id.example.org/realms/home"])
    subject: str
    created_at: datetime

    @classmethod
    def of(cls, link: ExternalIdentity) -> LinkOut:
        return cls(issuer=link.issuer, subject=link.subject, created_at=link.created_at)


class SessionOut(ResponseBody):
    """A new session; its token is in the cookie only."""

    user: UserOut
    method: LoginMethod
    expires_at: datetime
    csrf_token: str = Field(
        description="Send as header `X-CSRF-Token` with every changing request.",
        examples=["3f5c0e…"],
    )


class PreferencesBody(RequestBody):
    """The caller's preferences of the web UI."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"character_keys": True}]})

    character_keys: bool = Field(
        description="Whether the web UI's shortcuts of a single character key (`J`, `/`) act; "
        "those with a modifier always do. On until the user turns them off."
    )

    @classmethod
    def of(cls, user: User) -> Self:
        return cls(character_keys=user.character_keys)


class OidcFailure(StrEnum):
    """Why signing in or linking through the identity provider failed: the `error` in the
    address the browser comes back to."""

    DENIED = "denied"
    FAILED = "failed"
    CONFLICT = "conflict"
    PROVIDER = "provider"


class Me(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "user": {
                        "id": "01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b",
                        "username": "alice",
                        "role": "user",
                        "roles": [],
                        "roles_from_provider": False,
                        "active": True,
                        "created_at": "2026-01-10T09:00:00Z",
                    },
                    "authenticated_with": "token",
                    "csrf_token": None,
                    "session_expires_at": None,
                    "token_scope": "read",
                    "rights": ["documents:count", "documents:read"],
                    "has_password": True,
                    "totp_enabled": False,
                    "linked_accounts": [],
                    "lekto_version": "0.8.0",
                    "api_version": "0.2",
                    "instance_id": "6f1c2a9e-3b4d-4e8f-9a1b-2c3d4e5f6a7b",
                    "currency": "EUR",
                    "shortcut_url": "https://www.icloud.com/shortcuts/8d752558e38f4f64bf9c61faa4694a75",
                    "preferences": {"character_keys": True},
                }
            ]
        }
    )

    user: UserOut
    authenticated_with: Literal["session", "token"]
    csrf_token: str | None = Field(description="With a session: for `X-CSRF-Token`.")
    session_expires_at: datetime | None
    token_scope: TokenScope | None = Field(
        description="With an API token: the preset its rights match; null for rights chosen one "
        "by one."
    )
    rights: list[TokenRight] = Field(
        description="What the caller may: with an API token its rights the user holds now (an "
        "admin right only while the user is an active admin, a right of a role while a role "
        "gives it), with a session every right of the user."
    )
    has_password: bool
    totp_enabled: bool
    linked_accounts: list[LinkOut]
    lekto_version: str = Field(description="The version of Lekto that answers (its release).")
    api_version: str = Field(
        description="The version of this API, `MAJOR.MINOR` (as `info.version` of the OpenAPI "
        "document). During the beta `0.MINOR`, raised with every change; from the first release "
        "without beta MAJOR rises with a change that breaks a client, MINOR with one that adds."
    )
    instance_id: UUID = Field(
        description="The id of this instance: random, made once, kept in the database (a restore "
        "keeps it). Tells instances apart, e.g. for Home Assistant."
    )
    currency: str = Field(
        description="The currency of this instance, an ISO 4217 code (`LEKTO_LOCALE_CURRENCY`): "
        "of an amount that names none, and the one a client offers for a new amount."
    )
    shortcut_url: str | None = Field(
        description=(
            'The link that adds the shortcut "An Lekto senden" for iPhone, iPad and Mac '
            "(`LEKTO_UI_SHORTCUT_URL`); null: the server offers none."
        )
    )
    preferences: PreferencesBody = Field(description="The user's preferences of the web UI.")


class TotpBegin(RequestBody):
    model_config = ConfigDict(json_schema_extra={"examples": [{"password": "********"}]})

    password: Password = Field(
        description="The caller's password: a session alone sets up no second factor."
    )


class OidcLinkBegin(RequestBody):
    model_config = ConfigDict(json_schema_extra={"examples": [{"password": "********"}]})

    password: Password = Field(
        description="The caller's password: a session alone links no account of the provider."
    )


class PasswordChange(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"current_password": "********", "new_password": "********", "revoke_tokens": False}
            ]
        },
    )

    current_password: Password
    new_password: Password = Field(
        description=f"{PASSWORD_MIN_LENGTH} to {PASSWORD_MAX_LENGTH} characters, not the username."
    )
    revoke_tokens: bool = Field(
        default=False, description="Also revoke all API tokens. Other sessions end anyway."
    )


class SessionsEnded(ResponseBody):
    ended: int


class TotpSetupOut(ResponseBody):
    """Shown once. Confirm with a code to turn TOTP on."""

    secret: Secret = Field(examples=["JBSWY3DPEHPK3PXP"])
    otpauth_uri: Secret = Field(
        description="The same secret as an address for an authenticator app.",
        examples=["otpauth://totp/Lekto:alice?secret=JBSWY3DPEHPK3PXP"],
    )


class CodeIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"code": "123456"}]},
    )

    code: Code = Field(description="A TOTP code; where noted, a recovery code works too.")


class RecoveryCodes(ResponseBody):
    """Shown once; each works once instead of a TOTP code."""

    recovery_codes: list[str] = Field(examples=[["ABCD-EFGH-IJKL-MNOP"]])


class TokenCreate(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"name": "scanner", "scope": "read_write", "expires_at": "2027-01-01T00:00:00Z"},
                {"name": "Home Assistant", "rights": ["documents:read", "admin:count_all"]},
            ]
        },
    )

    name: str = Field(min_length=1, max_length=MAX_TOKEN_NAME, examples=["scanner"])
    scope: TokenScope | None = Field(
        default=None,
        description="A preset of rights: `read`, `read_write` (both with the rights the caller "
        "holds beyond the areas: an admin's admin rights, the rights of their roles) or "
        "`upload`. Either this or `rights`.",
    )
    rights: list[TokenRight] | None = Field(
        default=None,
        max_length=len(TokenRight),
        description="The rights one by one; admin rights only for an admin, a right of a role "
        "(`manage:…`) only for who holds it. Either this or `scope`.",
    )
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if (self.scope is None) == (self.rights is None):
            raise ValueError("give either scope or rights")
        return self

    def chosen(self) -> TokenScope | frozenset[TokenRight]:
        """The preset or the rights the token is to carry."""
        return self.scope if self.scope is not None else frozenset(self.rights or ())


class TokenOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-6666-7c1e-b6a3-2f4d5e6f7a8b",
                    "name": "scanner",
                    "scope": "upload",
                    "rights": ["documents:upload"],
                    "created_at": "2026-04-01T10:00:00Z",
                    "expires_at": "2027-01-01T00:00:00Z",
                    "last_used_at": "2026-04-02T07:30:00Z",
                }
            ]
        }
    )

    id: UUID
    name: str
    scope: TokenScope | None = Field(
        description="The preset the rights match; null for rights chosen one by one."
    )
    rights: list[TokenRight]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None

    @classmethod
    def of(cls, token: ApiToken, /, *, held: frozenset[TokenRight], **more: Any) -> Self:
        """`token` of a user who holds `held` beyond the areas (whose presets carry them)."""
        return cls(
            id=token.id,
            name=token.name,
            scope=TokenScope.matching(token.rights, held=held),
            rights=sorted(token.rights),
            created_at=token.created_at,
            expires_at=token.expires_at,
            last_used_at=token.last_used_at,
            **more,
        )


class TokenCreated(TokenOut):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-6666-7c1e-b6a3-2f4d5e6f7a8b",
                    "name": "scanner",
                    "scope": "upload",
                    "rights": ["documents:upload"],
                    "created_at": "2026-04-01T10:00:00Z",
                    "expires_at": "2027-01-01T00:00:00Z",
                    "last_used_at": None,
                    "token": "lekto_<token shown once>",
                }
            ]
        }
    )

    token: Secret = Field(
        description="The token itself; shown only now.", examples=["lekto_<token shown once>"]
    )


class OidcInfo(ResponseBody):
    enabled: bool
    display_name: str | None = Field(examples=["Single sign-on"])


class AuthorizationUrl(ResponseBody):
    authorization_url: str = Field(description="Send the browser there.")


class Removed(ResponseBody):
    removed: int
