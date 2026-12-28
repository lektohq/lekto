"""Mailboxes Lekto fetches from."""

from dataclasses import replace
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import ConfigDict, Field, SecretStr

from lekto.adapters.inbound.rest.schemas.intake import (
    ChannelSettings,
    ChannelStatusOut,
    FallbackReason,
    IntakeRuleRefOut,
    LogPageOut,
    LogSummaryOut,
    RuleWaitingOut,
    every,
    minutes,
    status_head,
)
from lekto.adapters.inbound.schemas import (
    DocumentRefOut,
    ReasonOut,
    RequestBody,
    ResponseBody,
    maybe,
)
from lekto.core.domain.changes import UNSET
from lekto.core.domain.ids import DocumentTypeId
from lekto.core.domain.intake import Fallback
from lekto.core.domain.mail import (
    DEFAULT_FOLDER,
    DEFAULT_INTERVAL,
    MAX_FOLDER,
    MAX_FOLDERS,
    MAX_HOST,
    MAX_NAME,
    MAX_PORT,
    MAX_USERNAME,
    MIN_PORT,
    FetchStart,
    MailAction,
    Mailbox,
    MailboxChanges,
    MailSecurity,
    StepOutcome,
)
from lekto.core.domain.mail_intake import KEPT_RECORDS, MailOutcome
from lekto.core.domain.mail_oauth import (
    DEFAULT_TENANT,
    KNOWN_PROVIDERS,
    MAX_CLIENT_ID,
    MAX_SCOPE,
    MAX_SCOPES,
    MAX_TENANT,
    MailOAuth,
    OAuthClient,
    OAuthProvider,
)
from lekto.core.domain.validation import MAX_URL_LENGTH
from lekto.core.services.mailboxes import (
    MAX_CLIENT_SECRET,
    MAX_PASSWORD,
    ConnectionTest,
    MailsPage,
    MailSummary,
    MailView,
    OAuthSetting,
)

SECURITY_HELP = (
    "`tls`: TLS from the start (IMAPS, usually port 993); `starttls`: TLS after the greeting "
    "(usually 143); `none`: no encryption, for a server in one's own network."
)
START_HELP = (
    "Which mails the mailbox takes: `since_setup`, those that came after it was set up; "
    "`since_date`, those from the day `since` on, which begins in the zone of `TZ`; `unread`, the "
    "unread ones; `all`, every one, however old, read or unread."
)
FALLBACK_HELP = (
    "What a mail no mail rule takes brings in: `nothing`, or `everything` for the person "
    "`fallback_user_id`."
)
BODY_TYPE_HELP = "The document type of a mail's text where a rule does not set one; none: open."


type FolderName = Annotated[str, Field(min_length=1, max_length=MAX_FOLDER)]


# What signs in to a mail server, alike in creating, changing and testing a mailbox.
Host = Annotated[str, Field(min_length=1, max_length=MAX_HOST)]
Port = Annotated[int, Field(ge=MIN_PORT, le=MAX_PORT)]
Username = Annotated[str, Field(min_length=1, max_length=MAX_USERNAME)]
MailPassword = Annotated[SecretStr, Field(min_length=1, max_length=MAX_PASSWORD)]


PROVIDER_HELP = (
    "Who signs in: `google` or `microsoft`, whose addresses, permissions and mail server Lekto "
    "knows, or `custom` with those of your own."
)
TENANT_HELP = (
    f"With `microsoft`: the id or domain of the directory, or `{DEFAULT_TENANT}` (the default) for "
    "accounts of any one and personal ones."
)
AUTHORIZE_HELP = "With `custom`: the https address of the sign-in page (authorization endpoint)."
TOKEN_HELP = "With `custom`: the https address Lekto gets its tokens from (token endpoint)."
SCOPES_HELP = (
    "With `custom`: the permissions Lekto asks for (scopes), also the one for a refresh token "
    "where the provider wants it."
)
KNOWN_SERVERS = " and ".join(
    f"`{known.mail_host}` with `{provider}`" for provider, known in KNOWN_PROVIDERS.items()
)
SERVER_HELP = f"Left out only with `oauth` of a provider whose server Lekto knows: {KNOWN_SERVERS}."


class MailOAuthIn(RequestBody):
    """Signing in with OAuth 2.0 (XOAUTH2) in place of the password: the client registered at the
    provider. Who manages the intake then signs in once with the browser
    (`POST /mailboxes/{id}/oauth/sign-in`)."""

    provider: OAuthProvider = Field(description=PROVIDER_HELP)
    client_id: str = Field(min_length=1, max_length=MAX_CLIENT_ID)
    client_secret: (
        Annotated[SecretStr, Field(min_length=1, max_length=MAX_CLIENT_SECRET)] | None
    ) = Field(
        default=None,
        description=(
            "Stored encrypted, never shown again; left out, the stored one stays (422 "
            "`mail_oauth_secret_again` for another client or provider)."
        ),
    )
    tenant: str | None = Field(default=None, max_length=MAX_TENANT, description=TENANT_HELP)
    authorize_url: str | None = Field(
        default=None, max_length=MAX_URL_LENGTH, description=AUTHORIZE_HELP
    )
    token_url: str | None = Field(default=None, max_length=MAX_URL_LENGTH, description=TOKEN_HELP)
    scopes: list[Annotated[str, Field(min_length=1, max_length=MAX_SCOPE)]] = Field(
        default_factory=list, max_length=MAX_SCOPES, description=SCOPES_HELP
    )

    def setting(self) -> OAuthSetting:
        return OAuthSetting(
            client=OAuthClient(
                provider=self.provider,
                client_id=self.client_id,
                tenant=self.tenant,
                authorize_url=self.authorize_url,
                token_url=self.token_url,
                scopes=tuple(self.scopes),
            ),
            secret=plain(self.client_secret),
        )


class MailOAuthOut(ResponseBody):
    """How the mailbox signs in with OAuth, without its secret and its tokens."""

    provider: OAuthProvider = Field(description=PROVIDER_HELP)
    client_id: str
    tenant: str | None = Field(description=TENANT_HELP)
    authorize_url: str | None = Field(description=AUTHORIZE_HELP)
    token_url: str | None = Field(description=TOKEN_HELP)
    scopes: list[str] = Field(description=SCOPES_HELP)
    signed_in_at: datetime | None = Field(
        description=(
            "When someone last signed in for it; null: nobody yet, or the server, the user or the "
            "client changed since. Lekto fetches the mailbox only once someone did."
        )
    )

    @classmethod
    def of(cls, oauth: MailOAuth) -> Self:
        client = oauth.client
        return cls(
            provider=client.provider,
            client_id=client.client_id,
            tenant=client.tenant,
            authorize_url=client.authorize_url,
            token_url=client.token_url,
            scopes=list(client.scopes),
            signed_in_at=None if oauth.grant is None else oauth.grant.granted_at,
        )


class MailOAuthInfo(ResponseBody):
    """What signing in to mailboxes with OAuth needs."""

    redirect_uri: str | None = Field(
        description="Where a provider sends the browser back; null without `LEKTO_PUBLIC_URL`."
    )


class MailSignInFailure(StrEnum):
    """Why signing in for a mailbox failed: the `error` in the address the browser comes back
    to."""

    DENIED = "denied"
    FAILED = "failed"
    CLIENT = "client"
    NOT_LASTING = "not_lasting"
    PROVIDER = "provider"


def plain(secret: SecretStr | None) -> str | None:
    """The secret as the service takes it; it stays one until here."""
    return None if secret is None else secret.get_secret_value()


class _Settings(ChannelSettings):
    """What a mailbox does, beside where it signs in."""

    fallback: Fallback | None = Field(default=None, description=FALLBACK_HELP)
    folders: list[FolderName] | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_FOLDERS,
        description="The folders to look in, by their full names as `/mailboxes/test` lists them.",
    )
    start: FetchStart | None = Field(default=None, description=START_HELP)
    since: date | None = Field(default=None, description="With `start: since_date`.")
    body_type_id: UUID | None = Field(default=None, description=BODY_TYPE_HELP)

    def settings(self) -> MailboxChanges:
        """The settings given; nullable ones also when given as null."""
        return MailboxChanges(
            **self.shared_changes(),
            folders=UNSET if self.folders is None else tuple(self.folders),
            start=UNSET if self.start is None else self.start,
            since=self.given("since", self.since),
            body_type_id=self.given("body_type_id", self.body_type_id, DocumentTypeId),
        )


class MailboxCreate(_Settings):
    __doc__ = f"""A new mailbox; what is left out gets the default (folder `{DEFAULT_FOLDER}`,
    {every(DEFAULT_INTERVAL)}, since it was set up, nothing without a rule, no type for the mail
    text, enabled)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Household",
                    "host": "imap.example.org",
                    "port": 993,
                    "security": "tls",
                    "username": "household@example.org",
                    "password": "app-password",
                    "folders": ["INBOX", "Rechnungen"],
                }
            ]
        },
    )

    name: str = Field(min_length=1, max_length=MAX_NAME)
    host: Host | None = Field(default=None, description=SERVER_HELP)
    port: Port | None = Field(default=None, description="Left out as `host`.")
    security: MailSecurity | None = Field(
        default=None, description=f"{SECURITY_HELP} Never `none` with `oauth`. Left out as `host`."
    )
    username: Username
    password: MailPassword | None = Field(
        default=None, description="Stored encrypted, never shown again. This or `oauth`."
    )
    oauth: MailOAuthIn | None = Field(
        default=None, description="Signing in with OAuth, with its secret. This or `password`."
    )


class MailboxPatch(_Settings):
    """What changes; what is left out stays. `since`, `fallback_user_id` and `body_type_id`
    given as null clear it."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"enabled": False}]})

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME)
    host: Host | None = None
    port: Port | None = None
    security: MailSecurity | None = Field(default=None, description=SECURITY_HELP)
    username: Username | None = None
    password: MailPassword | None = Field(
        default=None,
        description="A new password, also in place of `oauth`; left out, the stored one stays.",
    )
    oauth: MailOAuthIn | None = Field(
        default=None,
        description="Signing in with OAuth, whole, also in place of the password; or left out.",
    )

    def changes(self) -> MailboxChanges:
        return replace(
            self.settings(),
            name=UNSET if self.name is None else self.name,
            host=UNSET if self.host is None else self.host,
            port=UNSET if self.port is None else self.port,
            security=UNSET if self.security is None else self.security,
            username=UNSET if self.username is None else self.username,
        )


class MailboxStatusOut(ChannelStatusOut):
    """What the fetches found."""

    mails: int = Field(description="Mails taken in.")
    documents: int = Field(description="Documents made from them.")
    skipped_at: datetime | None = Field(
        description="When a mail was last left out because it was too large."
    )
    skipped: ReasonOut | None = Field(description="Which mail that was, and why.")
    step_failed_at: datetime | None = Field(
        description="When a step of a mail rule on a mail on the server last failed."
    )
    step_failed: ReasonOut | None = Field(
        description="Which step, on which mail, and what the server answered."
    )
    keywords: list[str] = Field(
        description="The keywords its folders knew at the last fetch, to choose in a rule."
    )
    own_keywords: bool | None = Field(
        description="Whether the server stores keywords of Lekto's own; null before a fetch."
    )
    held: bool = Field(
        description=(
            f"Whether it reads no further until a mail rule is switched on: {KEPT_RECORDS} mails "
            "are read that no rule and no fallback takes, and a rule could not take the oldest "
            "of them any more."
        )
    )


class MailboxOut(ResponseBody):
    """A mailbox, without its password."""

    id: UUID
    name: str
    host: str
    port: int
    security: MailSecurity
    username: str
    oauth: MailOAuthOut | None = Field(
        description="How it signs in with OAuth; null: with a password."
    )
    folders: list[str]
    interval_minutes: int
    start: FetchStart
    since: date | None
    fallback: Fallback
    fallback_user_id: UUID | None
    fallback_reason: FallbackReason
    body_type_id: UUID | None
    enabled: bool
    status: MailboxStatusOut
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, mailbox: Mailbox) -> MailboxOut:
        status = mailbox.status
        return cls(
            id=mailbox.id,
            name=mailbox.name,
            host=mailbox.host,
            port=mailbox.port,
            security=mailbox.security,
            username=mailbox.username,
            oauth=maybe(MailOAuthOut.of, mailbox.oauth),
            folders=list(mailbox.folders),
            interval_minutes=minutes(mailbox.interval),
            start=mailbox.start,
            since=mailbox.since,
            fallback=mailbox.fallback,
            fallback_user_id=mailbox.fallback_user_id,
            fallback_reason=(maybe(ReasonOut.of, mailbox.fallback_reason)),
            body_type_id=mailbox.body_type_id,
            enabled=mailbox.enabled,
            status=MailboxStatusOut(
                **status_head(status),
                mails=status.mails,
                documents=status.documents,
                skipped_at=status.skipped_at,
                skipped=maybe(ReasonOut.of, status.skipped),
                step_failed_at=status.step_failed_at,
                step_failed=(maybe(ReasonOut.of, status.step_failed)),
                keywords=list(status.keywords),
                own_keywords=status.own_keywords,
                held=status.held,
            ),
            created_at=mailbox.created_at,
            updated_at=mailbox.updated_at,
        )


class ConnectionTestBody(RequestBody):
    """Where and as whom to sign in. Without `password`, with what is stored for `mailbox_id`: its
    password, or the access someone signed in for (OAuth)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "host": "imap.example.org",
                    "port": 993,
                    "security": "tls",
                    "username": "household@example.org",
                    "password": "app-password",
                }
            ]
        },
    )

    host: Host
    port: Port
    security: MailSecurity = Field(description=SECURITY_HELP)
    username: Username
    password: MailPassword | None = None
    mailbox_id: UUID | None = Field(
        default=None, description="The mailbox being changed, for what is stored for it."
    )


class ConnectionTestOut(ResponseBody):
    """The folders the account has (`INBOX` first), the keywords its inbox knows and whether
    the server stores keywords of Lekto's own; or why signing in failed."""

    ok: bool
    folders: list[str]
    keywords: list[str] = Field(
        description="Keywords (tags) the inbox knows, without the clients' own (a forward, spam)."
    )
    own_keywords: bool = Field(
        description="Whether the server stores keywords of Lekto's own (PERMANENTFLAGS `\\*`)."
    )
    error: ReasonOut | None

    @classmethod
    def of(cls, test: ConnectionTest) -> ConnectionTestOut:
        return cls(
            ok=test.error is None,
            folders=list(test.folders),
            keywords=list(test.keywords),
            own_keywords=test.own_keywords,
            error=maybe(ReasonOut.of, test.error),
        )


class MailStepOut(ResponseBody):
    action: MailAction
    value: str | None
    failed: ReasonOut | None = Field(description="Why the server refused it; null: done.")

    @classmethod
    def of(cls, item: StepOutcome) -> MailStepOut:
        return cls(
            action=item.step.action,
            value=item.step.value,
            failed=maybe(ReasonOut.of, item.failed),
        )


class MailOut(ResponseBody):
    """A mail the mailbox fetched and what became of it."""

    id: UUID
    folder: str
    subject: str = Field(description="Empty once Lekto let go of what the head said.")
    sender: str
    sent_at: datetime | None
    arrived_at: datetime = Field(description="When it arrived at the server.")
    fetched_at: datetime
    size: int = Field(description="Bytes.")
    outcome: MailOutcome = Field(
        description=(
            "`taken`: documents made; `nothing`: taken, nothing in it to take; `no_rule`: no rule "
            "took it and the fallback takes nothing; `known`: its Message-ID came before; "
            "`too_large`; `failed`."
        )
    )
    reason: ReasonOut | None = Field(description="Why it was left out or failed.")
    rule: str | None = Field(description="The rule that took it, by its name then.")
    rule_id: UUID | None = Field(description="That rule; null for the fallback or no rule.")
    decided_at: datetime | None = Field(
        description="When a rule or the fallback took it; later than `fetched_at`: afterwards."
    )
    later: bool = Field(description="A rule switched on after it came took it.")
    documents: list[DocumentRefOut] = Field(description="Those the caller may read.")
    documents_hidden: int = Field(description="Its documents the caller may not read, or gone.")
    steps: list[MailStepOut] = Field(description="The steps on the server, in order.")
    gone_at: datetime | None = Field(
        description="When a fetch found it gone from its folder while no rule had taken it."
    )
    forgotten: bool = Field(description="Lekto let go of what its head said (an old mail).")
    waiting: bool = Field(description="No rule took it yet, and one switched on later may.")
    next_rule: IntakeRuleRefOut | None = Field(
        description="For a waiting mail: the rule that takes it at the next fetch."
    )

    @classmethod
    def of(cls, view: MailView) -> MailOut:
        record = view.record
        return cls(
            id=record.id,
            folder=record.folder,
            subject=record.subject,
            sender=record.sender,
            sent_at=record.sent_at,
            arrived_at=record.arrived_at,
            fetched_at=record.fetched_at,
            size=record.size,
            outcome=record.outcome,
            reason=maybe(ReasonOut.of, record.reason),
            rule=record.rule,
            rule_id=record.rule_id,
            decided_at=record.decided_at,
            later=record.later,
            documents=[DocumentRefOut.of(ref) for ref in view.documents],
            documents_hidden=view.hidden,
            steps=[MailStepOut.of(item) for item in record.steps],
            gone_at=record.gone_at,
            forgotten=record.forgotten_at is not None,
            waiting=record.waiting,
            next_rule=maybe(IntakeRuleRefOut.of, view.next_rule),
        )


class MailPageOut(LogPageOut[MailOut]):
    total: int = Field(description="How many mails match in all.")

    @classmethod
    def of(cls, page: MailsPage, offset: int) -> MailPageOut:
        return cls.page([MailOut.of(view) for view in page.mails], page.total, offset)


class MailWaitingOut(RuleWaitingOut):
    mails: int = Field(description="Waiting mails it takes at the next fetch.")


class MailSummaryOut(LogSummaryOut[MailOutcome, MailWaitingOut]):
    """What the log of a mailbox holds."""

    counts: dict[MailOutcome, int] = Field(
        description="Mails by outcome (of `rule_id`, if given); outcomes without any left out."
    )
    rules: list[IntakeRuleRefOut] = Field(description="The mailbox's rules, to narrow the log.")
    waiting: list[MailWaitingOut] = Field(
        description=(
            "Mails no rule took yet that an active rule takes at the next fetch, by rule (those "
            "without any left out)."
        )
    )
    kept: int = Field(
        description=f"Mails whose head Lekto keeps, the latest {KEPT_RECORDS}: only these wait."
    )

    @classmethod
    def of(cls, summary: MailSummary) -> MailSummaryOut:
        return cls.summing(
            summary, lambda rule, count: MailWaitingOut(rule=rule, mails=count), KEPT_RECORDS
        )
