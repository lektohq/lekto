"""Mailboxes: the intake channel mail (`.knowledge/decisions/2026-11-04-mail.md`).

Admins set up mailboxes that Lekto fetches from, every `interval`: a server, an account, the
folders to look in, and from when on. The password is stored encrypted (`SecretCipher`, bound
to the mailbox's id) and never shown again. What a mail brings in, for whom and where, the mail
rules decide; a mail no rule takes goes by the mailbox's `fallback`: nothing, or everything for
one person. When that person is deleted or deactivated, Lekto sets the fallback to nothing and
keeps why (`fallback_reason`) until an admin chooses the fallback anew. The mail text becomes
a document of the type `body_type_id` where a rule does not say otherwise.

Instead of a password a mailbox may sign in with OAuth 2.0 (`oauth`, `domain.mail_oauth`): Lekto
fetches only once someone signed in for it at the provider. The access given is good for the
server, the user and the client it was given for; with another one someone signs in again.

`status` is what the last fetches found: when Lekto last tried and last succeeded, why the last
attempt failed (a reason), and how many mails and documents it has taken.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from enum import StrEnum

from lekto.core.domain.changes import UNSET, Unset
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import DocumentTypeId, MailboxId, UserId, new_id
from lekto.core.domain.intake import MAX_NAME as MAX_NAME
from lekto.core.domain.intake import ChannelStatus, Fallback, IntakeChannel, IntakeChannelChanges
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail_oauth import MailOAuth, OAuthGrant
from lekto.core.domain.mail_traits import (
    COLOR_BITS,
    FLAGGED,
    SEEN,
    FlagColor,
    check_mail_value,
    flag_bits,
)
from lekto.core.domain.reasons import Reason
from lekto.core.domain.validation import require_utc

MAX_HOST = 255
MIN_PORT, MAX_PORT = 1, 65535
MAX_USERNAME = 320
MAX_FOLDERS = 20
MAX_FOLDER = 1000  # characters of a folder's name
DEFAULT_INTERVAL = timedelta(minutes=5)
DEFAULT_FOLDER = "INBOX"


def folder_order(names: Iterable[str]) -> tuple[str, ...]:
    """The folders of an account as they are listed: the inbox first, the others by name."""
    return tuple(sorted(names, key=lambda name: (name != DEFAULT_FOLDER, name.casefold())))


class MailSecurity(StrEnum):
    """How the connection is secured: TLS from the start (IMAPS, port 993), TLS after the
    greeting (STARTTLS, port 143), or none (a server in one's own network)."""

    TLS = "tls"
    STARTTLS = "starttls"
    NONE = "none"


class FetchStart(StrEnum):
    """Which mails a mailbox takes: those that came after it was set up, those from a day on,
    the unread ones (whenever they came), or all, whenever they came, read or not."""

    SINCE_SETUP = "since_setup"
    SINCE_DATE = "since_date"
    UNREAD = "unread"
    ALL = "all"


class MailAction(StrEnum):
    """A step on a mail on the server once Lekto has taken it (an ordered list of them): marked
    read or unread, flagged in a colour or not, a keyword added or removed; then at most one that
    ends it, moved to a folder or to the trash."""

    READ = "read"
    UNREAD = "unread"
    FLAG = "flag"  # with a colour (`mail_traits.FlagColor`)
    UNFLAG = "unflag"
    ADD_KEYWORD = "add_keyword"  # with the keyword
    REMOVE_KEYWORD = "remove_keyword"  # with the keyword
    MOVE = "move"  # with the folder
    TRASH = "trash"


ENDING = frozenset({MailAction.MOVE, MailAction.TRASH})
"""The steps after which the mail is gone from its folder: last, and at most one."""
MAX_STEPS = 10


def step_flags(step: MailStep) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The IMAP flags a step adds and removes (none for a move or the trash): a flag's colour
    as Apple Mail's bits, the other bits taken away."""
    match step.action:
        case MailAction.READ:
            return (SEEN,), ()
        case MailAction.UNREAD:
            return (), (SEEN,)
        case MailAction.FLAG:
            bits = flag_bits(FlagColor(str(step.value)))
            return (FLAGGED, *bits), tuple(bit for bit in COLOR_BITS if bit not in bits)
        case MailAction.UNFLAG:
            return (), (FLAGGED, *COLOR_BITS)
        case MailAction.ADD_KEYWORD:
            return (str(step.value),), ()
        case MailAction.REMOVE_KEYWORD:
            return (), (str(step.value),)
    return (), ()


@dataclass(frozen=True)
class MailStep:
    """One step on a mail on the server; `value`: the colour of `FLAG`, the keyword of
    `ADD_KEYWORD` and `REMOVE_KEYWORD`, the folder of `MOVE`, none for the others."""

    action: MailAction
    value: str | None = None

    def __post_init__(self) -> None:
        value = None if self.value is None else self.value.strip()
        match self.action:
            case MailAction.FLAG:
                check_mail_value("flag", value, label="flag")
            case MailAction.ADD_KEYWORD | MailAction.REMOVE_KEYWORD:
                check_mail_value("keyword", value, label=self.action.value)
            case MailAction.MOVE:
                if not value or len(value) > MAX_FOLDER:
                    raise ValidationError("move: the folder to move the mail to")
            case _:
                if value is not None:
                    raise ValidationError(f"{self.action} takes no value")
        object.__setattr__(self, "value", value)


def step_to_json(step: MailStep) -> JsonObject:
    """A step in the JSON form it is stored in: at a rule (`steps_to_json`) and a record."""
    data: JsonObject = {"action": step.action.value}
    if step.value is not None:
        data["value"] = step.value
    return data


def step_from_json(data: JsonObject) -> MailStep:
    """The step of a `step_to_json`, as stored; a rule's are checked by `steps_from_json`."""
    value = data.get("value")
    return MailStep(MailAction(str(data["action"])), None if value is None else str(value))


@dataclass(frozen=True)
class StepOutcome:
    """A step done on a mail on the server, and why the server refused it (none: done)."""

    step: MailStep
    failed: Reason | None = None


def check_steps(steps: tuple[MailStep, ...]) -> None:
    """At most `MAX_STEPS`, none twice, and one that ends it only last. ValidationError
    otherwise."""
    if len(steps) > MAX_STEPS:
        raise ValidationError(f"after: at most {MAX_STEPS} steps")
    if len(set(steps)) != len(steps):
        raise ValidationError("after: a step twice")
    if any(step.action in ENDING for step in steps[:-1]):
        raise ValidationError("after: moving or trashing comes last, once")


@dataclass(frozen=True)
class MailLogin:
    """Where and as whom to sign in to a mail server (IMAP): with the password, or with
    `access_token` where there is one (OAuth 2.0)."""

    host: str
    port: int
    security: MailSecurity
    username: str
    password: str = field(default="", repr=False)
    access_token: str | None = field(default=None, repr=False)


def login_target(host: str, port: int, security: MailSecurity, username: str) -> tuple[object, ...]:
    """Where a stored password or access may go: only to the server, port, encryption and user
    it was given for."""
    return (host.strip().lower(), port, security, username.strip())


@dataclass(frozen=True, kw_only=True)
class MailboxStatus(ChannelStatus):
    """What the fetches of a mailbox found; nothing before the first."""

    mails: int = 0  # mails taken in
    skipped_at: datetime | None = None  # when a mail was last left out, too large
    skipped: Reason | None = None  # which and why
    step_failed_at: datetime | None = None  # when a step on a mail on the server last failed
    step_failed: Reason | None = None  # which, on which mail, and the server's answer
    keywords: tuple[str, ...] = ()  # the keywords its folders knew at the last fetch
    own_keywords: bool | None = None  # whether the server stores Lekto's own; none: not known
    held: bool = False  # it reads no further until a rule takes mails (`mail_intake.room_left`)


@dataclass(frozen=True, kw_only=True)
class MailboxChanges(IntakeChannelChanges):
    """A change of a mailbox; parts left UNSET stay as they are. `since` counts only with
    `SINCE_DATE`, `fallback_user_id` only with `EVERYTHING`: otherwise they are cleared."""

    host: str | Unset = UNSET
    port: int | Unset = UNSET
    security: MailSecurity | Unset = UNSET
    username: str | Unset = UNSET
    folders: tuple[str, ...] | Unset = UNSET
    start: FetchStart | Unset = UNSET
    since: date | Unset | None = UNSET
    body_type_id: DocumentTypeId | Unset | None = UNSET
    oauth: MailOAuth | Unset | None = UNSET


@dataclass(kw_only=True)
class Mailbox(IntakeChannel[MailboxChanges, MailboxStatus]):
    id: MailboxId
    host: str
    port: int
    security: MailSecurity
    username: str
    encrypted_password: bytes = field(repr=False)  # empty with `oauth`
    folders: tuple[str, ...]
    start: FetchStart
    since: date | None  # with `SINCE_DATE`
    body_type_id: DocumentTypeId | None
    oauth: MailOAuth | None = None  # how it signs in without a password

    @classmethod
    def create(
        cls,
        *,
        name: str,
        host: str,
        port: int,
        security: MailSecurity,
        username: str,
        encrypted_password: bytes = b"",
        oauth: MailOAuth | None = None,
        folders: tuple[str, ...] = (DEFAULT_FOLDER,),
        interval: timedelta = DEFAULT_INTERVAL,
        start: FetchStart = FetchStart.SINCE_SETUP,
        since: date | None = None,
        fallback: Fallback = Fallback.NOTHING,
        fallback_user_id: UserId | None = None,
        body_type_id: DocumentTypeId | None = None,
        enabled: bool = True,
        now: datetime,
        id: MailboxId | None = None,
    ) -> Mailbox:
        require_utc(now, "now")
        mailbox = cls(
            id=id or MailboxId(new_id()),
            name=name,
            host=host,
            port=port,
            security=security,
            username=username,
            encrypted_password=encrypted_password,
            oauth=oauth,
            folders=folders,
            interval=interval,
            start=start,
            since=since,
            fallback=fallback,
            fallback_user_id=fallback_user_id,
            body_type_id=body_type_id,
            enabled=enabled,
            status=MailboxStatus(),
            created_at=now,
            updated_at=now,
        )
        mailbox._normalise()
        return mailbox

    @property
    def target(self) -> tuple[object, ...]:
        """Where its stored password or access may go (`login_target`)."""
        return login_target(self.host, self.port, self.security, self.username)

    @property
    def signed_in(self) -> bool:
        """Whether Lekto has what it signs in with: the password, or the access someone signed
        in for."""
        return self.oauth is None or self.oauth.grant is not None

    @property
    def ready(self) -> bool:
        return self.enabled and self.signed_in

    def change(self, changes: MailboxChanges, *, now: datetime) -> None:
        """As every channel's; the access goes when the server, the user or the client it was
        given for changes, the password once the mailbox signs in with OAuth."""
        before = (self.target, None if self.oauth is None else self.oauth.client)
        super().change(changes, now=now)
        if self.oauth is None:
            return
        self.encrypted_password = b""
        if (self.target, self.oauth.client) != before:
            self.oauth = self.oauth.without_grant()

    def set_password(self, encrypted: bytes, *, now: datetime) -> None:
        require_utc(now, "now")
        self.encrypted_password = encrypted
        self.updated_at = now

    def sign_in(self, grant: OAuthGrant) -> None:
        """Someone signed in at the provider: the access counts from now on, and why the last
        fetch failed no longer does. ValidationError without `oauth`."""
        self.renew(grant)
        self.status = replace(self.status, error=None)

    def renew(self, grant: OAuthGrant) -> None:
        """The access with new tokens (no change of the settings: `updated_at` stays)."""
        if self.oauth is None:
            raise ValidationError("oauth: the mailbox signs in with a password")
        self.oauth = replace(self.oauth, grant=grant)

    def _normalise(self) -> None:
        self._normalise_name()
        self._normalise_oauth()
        self.host = self.host.strip()
        if not self.host or any(character.isspace() for character in self.host):
            raise ValidationError("host: a server name or address")
        if len(self.host) > MAX_HOST:
            raise ValidationError(f"host: at most {MAX_HOST} characters")
        if not MIN_PORT <= self.port <= MAX_PORT:
            raise ValidationError(f"port: {MIN_PORT} to {MAX_PORT}")
        self.username = self.username.strip()
        if not self.username or len(self.username) > MAX_USERNAME:
            raise ValidationError(f"username: 1 to {MAX_USERNAME} characters")
        folders = tuple(dict.fromkeys(folder.strip() for folder in self.folders))
        if not folders or "" in folders or len(folders) > MAX_FOLDERS:
            raise ValidationError(f"folders: 1 to {MAX_FOLDERS}, none empty")
        if any(len(folder) > MAX_FOLDER for folder in folders):
            raise ValidationError(f"folders: a name of at most {MAX_FOLDER} characters")
        self.folders = folders
        self._check_interval()
        if self.start is not FetchStart.SINCE_DATE:
            self.since = None
        elif self.since is None:
            raise ValidationError("since: a day when the mailbox starts from a day")
        self._normalise_fallback()

    def _normalise_oauth(self) -> None:
        """With OAuth never without encryption, and at a known provider its own mail server,
        whatever was given."""
        if self.oauth is None:
            return
        if (known := self.oauth.client.known) is not None:
            self.host, self.port = known.mail_host, known.mail_port
            self.security = MailSecurity.TLS
        if self.security is MailSecurity.NONE:
            raise ValidationError("security: `tls` or `starttls` with OAuth")


def password_context(id: MailboxId) -> bytes:
    """Binds an encrypted password to its mailbox."""
    return b"mailbox-password:" + id.bytes
