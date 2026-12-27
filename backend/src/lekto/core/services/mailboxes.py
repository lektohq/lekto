"""Setting up the mailboxes Lekto fetches from (`.knowledge/decisions/2026-11-04-mail.md`).

Only who manages the intake (`manage:intake`) sees and changes mailboxes (System, Intake channels,
Mail). The password is encrypted at once, bound to the mailbox, and never shown again; a change
without a password keeps the stored one, and so with the secret of an OAuth client. Testing a
connection signs in with what the form holds (for a mailbox being changed, with what is stored
unless a new password is given) and lists the folders. A mailbox with OAuth is fetched and tested
once someone signed in for it (`mail_sign_in`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-mail.md`.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import MailboxId, MailRuleId, new_id
from lekto.core.domain.intake import active as active_rules
from lekto.core.domain.mail import (
    Mailbox,
    MailboxChanges,
    MailLogin,
    MailSecurity,
    login_target,
)
from lekto.core.domain.mail_intake import MailOutcome, MailRecord
from lekto.core.domain.mail_oauth import MailOAuth, OAuthClient
from lekto.core.domain.mail_rules import MailFacts, MailRule, record_facts
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.mail_server import MailServer
from lekto.core.ports.repository import PAGE_SIZE
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import DocumentRef, ReadableDocuments, require_right
from lekto.core.services._channel import (
    by_name,
    check_fallback,
    log_page,
    next_rule,
    waiting_by_rule,
)
from lekto.core.services._mail_access import SIGN_IN_ERRORS, MailAccess
from lekto.core.services.mail_intake import schedule_fetch

MAX_PASSWORD = 1000
MAX_CLIENT_SECRET = 1000


@dataclass(frozen=True)
class OAuthSetting:
    """How a mailbox signs in with OAuth, as an admin sets it: the client and its secret (None
    keeps the stored one)."""

    client: OAuthClient
    secret: str | None = field(default=None, repr=False)


@dataclass(frozen=True, kw_only=True)
class ConnectionTest:
    """What a test of a connection found: the folders, the keywords of the inbox and whether
    the server stores keywords of Lekto's own; or why it failed."""

    folders: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    own_keywords: bool = False
    error: Reason | None = None


@dataclass(frozen=True)
class MailView:
    """A mail Lekto fetched, as the page of its mailbox shows it: its record, the documents
    it made as far as the caller may read them (`hidden` the others), and for a mail still
    waiting for a rule the rule that takes it at the next fetch (`next_rule`; none: no rule
    matches it now)."""

    record: MailRecord
    documents: tuple[DocumentRef, ...] = ()
    hidden: int = 0
    next_rule: MailRule | None = None


@dataclass(frozen=True)
class MailsPage:
    """A page of a mailbox's mails and how many match in all."""

    mails: tuple[MailView, ...]
    total: int


@dataclass(frozen=True)
class MailSummary:
    """What a mailbox's log holds: how many mails by outcome (of `rule`, if asked; outcomes
    without any left out), the mailbox's rules to choose, and how many waiting mails each
    active rule takes at the next fetch (rules without any left out)."""

    counts: Mapping[MailOutcome, int]
    rules: tuple[MailRule, ...]
    waiting: tuple[tuple[MailRule, int], ...]


class MailboxService:
    def __init__(
        self, uow: UnitOfWorkFactory, clock: Clock, access: MailAccess, server: MailServer
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._access = access
        self._server = server

    async def list_mailboxes(self, actor: Actor) -> list[Mailbox]:
        """By name, as every list sorts names (`sort_key`): `Ärzte` beside `Arzt`, in every
        database alike."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return by_name(await uow.mailboxes.list_all())

    async def get(self, actor: Actor, id: MailboxId) -> Mailbox:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.mailboxes.get(id)

    async def create(
        self,
        actor: Actor,
        *,
        name: str,
        username: str,
        host: str | None = None,
        port: int | None = None,
        security: MailSecurity | None = None,
        password: str | None = None,
        oauth: OAuthSetting | None = None,
        changes: MailboxChanges | None = None,
    ) -> Mailbox:
        """A new mailbox with the defaults of `Mailbox.create`, then `changes` (folders, interval,
        from when on, fallback, type of the mail text, enabled). It signs in with `password` or
        with `oauth`, one of them. `host`, `port` and `security` may be missing for a provider
        whose server Lekto knows, and only then."""
        if (password is None) == (oauth is None):
            raise ValidationError("password or oauth: one of them")
        known = None if oauth is None else oauth.client.known
        if known is None and (host is None or port is None or security is None):
            raise ValidationError("host, port, security: required")
        id = MailboxId(new_id())
        now = self._clock.now()
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = Mailbox.create(
                id=id,
                name=name,
                # At a known provider its own server takes their place.
                host=host or "",
                port=port or 0,
                security=security or MailSecurity.TLS,
                username=username,
                encrypted_password=b"" if password is None else self._password(id, password),
                oauth=None if oauth is None else self._oauth(id, oauth, stored=None),
                now=now,
            )
            if changes is not None:
                mailbox.change(changes, now=now)
            await _check_references(uow, mailbox)
            await uow.mailboxes.add(mailbox)
            if mailbox.ready:
                await schedule_fetch(uow, mailbox, now)
            await uow.commit()
            return mailbox

    async def change(
        self,
        actor: Actor,
        id: MailboxId,
        changes: MailboxChanges,
        *,
        password: str | None = None,
        oauth: OAuthSetting | None = None,
    ) -> Mailbox:
        """`password` and `oauth` None keep how it signs in; one of them given sets it, in place
        of the other. The access someone signed in for goes with a change of the server, the user
        or the client."""
        if password is not None and oauth is not None:
            raise ValidationError("password or oauth: one of them")
        now = self._clock.now()
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = await uow.mailboxes.get(id)
            before = mailbox.target
            if password is not None:
                changes = replace(changes, oauth=None)
            elif oauth is not None:
                changes = replace(changes, oauth=self._oauth(id, oauth, stored=mailbox.oauth))
            mailbox.change(changes, now=now)
            if password is not None:
                mailbox.set_password(self._password(id, password), now=now)
            elif mailbox.oauth is None and mailbox.target != before:
                raise ValidationError(because(ReasonCode.MAIL_PASSWORD_AGAIN))
            await _check_references(uow, mailbox)
            await uow.mailboxes.update(mailbox)
            if mailbox.ready:
                await schedule_fetch(uow, mailbox, now)  # what changed counts at once
            await uow.commit()
            return mailbox

    async def delete(self, actor: Actor, id: MailboxId) -> None:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.mailboxes.remove(id)
            await uow.commit()

    async def test_connection(
        self,
        actor: Actor,
        *,
        host: str,
        port: int,
        security: MailSecurity,
        username: str,
        password: str | None = None,
        mailbox_id: MailboxId | None = None,
    ) -> ConnectionTest:
        """Sign in and list the folders. Without `password`, with what is stored for
        `mailbox_id`: its password or the access someone signed in for (ValidationError if neither
        is given, or for another server, port, encryption or user)."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            stored = None if mailbox_id is None else await uow.mailboxes.get(mailbox_id)
        if password is None:
            if stored is None:
                raise ValidationError("password: required without a mailbox")
            if login_target(host, port, security, username) != stored.target:
                raise ValidationError(
                    because(
                        ReasonCode.MAIL_PASSWORD_AGAIN
                        if stored.oauth is None
                        else ReasonCode.MAIL_SIGN_IN_FIRST
                    )
                )
        try:
            if password is None:
                assert stored is not None
                account = await self._access.account(stored)
            else:
                account = await self._server.account(
                    MailLogin(
                        host=host.strip(),
                        port=port,
                        security=security,
                        username=username.strip(),
                        password=password,
                    )
                )
        except SIGN_IN_ERRORS as error:
            return ConnectionTest(error=error.reason)
        return ConnectionTest(
            folders=account.folders,
            keywords=account.keywords,
            own_keywords=account.own_keywords,
        )

    async def mails(
        self,
        actor: Actor,
        id: MailboxId,
        *,
        outcomes: Collection[MailOutcome] | None = None,
        rule: MailRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> MailsPage:
        """The mails the mailbox fetched, the latest first, `offset` in; only `outcomes` and
        those `rule` took where given (`manage:intake`). NotFoundError for no such mailbox."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = await uow.mailboxes.get(id)
            active = active_rules(await uow.mail_rules.of_mailbox(mailbox.id))
            readable = ReadableDocuments(uow, user)

            async def view(record: MailRecord) -> MailView:
                refs = [
                    await readable.ref(origin.document_id)
                    for origin in await uow.mail_origins.of_record(record.id)
                ]
                shown = tuple(ref for ref in refs if ref is not None)
                return MailView(
                    record,
                    shown,
                    hidden=len(refs) - len(shown),
                    next_rule=await next_rule(active, record, _facts, MailRule.matches),
                )

            views, total = await log_page(
                uow.mail_records,
                mailbox.id,
                view,
                outcomes=outcomes,
                rule=rule,
                offset=offset,
                limit=limit,
            )
        return MailsPage(views, total)

    async def mail_summary(
        self, actor: Actor, id: MailboxId, *, rule: MailRuleId | None = None
    ) -> MailSummary:
        """How many of the mailbox's mails by outcome (of those `rule` took, if given), its
        rules, and how many waiting mails each active rule takes at the next fetch
        (`manage:intake`)."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = await uow.mailboxes.get(id)
            counts = await uow.mail_records.counts(mailbox.id, rule=rule)
            rules = await uow.mail_rules.of_mailbox(mailbox.id)
            waiting = await uow.mail_records.waiting(mailbox.id)
        return MailSummary(
            counts,
            tuple(rules),
            await waiting_by_rule(active_rules(rules), waiting, _facts, MailRule.matches),
        )

    def _password(self, id: MailboxId, password: str) -> bytes:
        """The password, encrypted for the mailbox."""
        if not password or len(password) > MAX_PASSWORD:
            raise ValidationError(f"password: 1 to {MAX_PASSWORD} characters")
        return self._access.encrypt_password(id, password)

    def _oauth(
        self, id: MailboxId, setting: OAuthSetting, *, stored: MailOAuth | None
    ) -> MailOAuth:
        """The sign-in `setting` describes; without a secret, with the stored one, which goes only
        where it was given for. The access stays (`Mailbox.change` drops it where it no longer
        counts)."""
        client, secret = setting.client, setting.secret
        if secret is not None:
            secret = secret.strip()
            if not secret or len(secret) > MAX_CLIENT_SECRET:
                raise ValidationError(f"client_secret: 1 to {MAX_CLIENT_SECRET} characters")
            encrypted = self._access.encrypt_secret(id, secret)
        elif stored is None:
            raise ValidationError("client_secret: required")
        elif stored.client.secret_target != client.secret_target:
            raise ValidationError(because(ReasonCode.MAIL_OAUTH_SECRET_AGAIN))
        else:
            encrypted = stored.encrypted_secret
        return MailOAuth(
            client=client,
            encrypted_secret=encrypted,
            grant=None if stored is None else stored.grant,
        )


async def _check_references(uow: UnitOfWork, mailbox: Mailbox) -> None:
    """The person a fallback takes everything for, and the type of the mail text, exist."""
    await check_fallback(uow, mailbox)
    if (
        mailbox.body_type_id is not None
        and await uow.document_types.find(mailbox.body_type_id) is None
    ):
        raise ValidationError("body_type_id: no such document type")


async def _facts(record: MailRecord) -> MailFacts:
    """The facts of a mail waiting for a rule, as its record keeps them (its flags of the fetch:
    the fetch reads them anew)."""
    return record_facts(record)
