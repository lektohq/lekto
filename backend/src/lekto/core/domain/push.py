"""Notifications on a person's devices through web push (RFC 8030; web/DESIGN.md, "App").

A browser subscribes at its push service (Apple's, Google's, Mozilla's, Microsoft's) and hands
Lekto the address there (`endpoint`) and two keys (`p256dh`, `auth`). Lekto encrypts each message
for the browser (RFC 8291) and signs its request for the push service (VAPID, RFC 8292); the push
service sees neither the content nor whom it is for. The address must be one of a known push
service's: Lekto sends nothing to an address a caller made up.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit
from uuid import UUID

from lekto.core.domain.encoding import from_base64url
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import ApiTokenId, DocumentId, PushDeviceId, RuleId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue, as_int, as_object, as_uuid
from lekto.core.domain.proposals import PROPOSAL_RIGHTS
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.validation import require_name, require_utc

# The hosts of the push services browsers use, each with its subdomains: Safari (Apple), Chrome
# and Edge on Android and elsewhere (Google), Firefox (Mozilla), Edge on Windows (Microsoft).
PUSH_SERVICES = (
    "push.apple.com",
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "notify.windows.com",
)

MAX_DEVICES = 20
"""The devices one person receives notifications on."""

LOCALES = ("de", "en")
"""The languages of the web UI, and so of its notifications."""
DEFAULT_LOCALE = "en"
"""The language of a device that asks for none of them."""

MAX_ENDPOINT = 2000
MAX_DEVICE_NAME = 100

GIVE_UP_AFTER = 20
"""Failed deliveries in a row after which a device is forgotten."""


def push_service_of(endpoint: str) -> str | None:
    """The known push service an address belongs to (its host suffix), None for any other."""
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return None
    return next((s for s in PUSH_SERVICES if host == s or host.endswith(f".{s}")), None)


def _key(value: str, length: int) -> bytes | None:
    try:
        raw = from_base64url(value)
    except ValueError:
        return None
    return raw if len(raw) == length else None


@dataclass(kw_only=True)
class PushDevice:
    """A browser that receives a person's notifications. `name` says which ("iPhone",
    "Mac · Safari"); `locale` the language its notifications speak (the web UI's when it
    subscribed: the service worker words them); `last_success_at` when a message last reached its
    push service; `failures` the failed deliveries since. `api_token_id`: the API token it was
    registered through, if any; revoking the token deletes it, as its webhooks."""

    id: PushDeviceId
    user_id: UserId
    endpoint: str
    p256dh: str
    auth: str
    name: str
    created_at: datetime
    locale: str = DEFAULT_LOCALE
    last_success_at: datetime | None = None
    failures: int = 0
    api_token_id: ApiTokenId | None = None
    version: int = 1

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "device name", max_length=MAX_DEVICE_NAME)
        self.created_at = require_utc(self.created_at, "created_at")
        if self.locale not in LOCALES:
            self.locale = DEFAULT_LOCALE
        if len(self.endpoint) > MAX_ENDPOINT or push_service_of(self.endpoint) is None:
            raise ValidationError(because(ReasonCode.PUSH_ENDPOINT_REFUSED))
        public = _key(self.p256dh, 65)
        if public is None or public[0] != 4 or _key(self.auth, 16) is None:
            raise ValidationError(because(ReasonCode.PUSH_KEYS_INVALID))

    @property
    def public_key(self) -> bytes:
        """The browser's public key (P-256, uncompressed)."""
        key = _key(self.p256dh, 65)
        assert key is not None
        return key

    @property
    def auth_secret(self) -> bytes:
        key = _key(self.auth, 16)
        assert key is not None
        return key


class PushKind(StrEnum):
    """What a notification is about; the service worker words it in the device's language."""

    TEST = "test"
    WAITING = "waiting"
    MAILBOX_FAILED = "mailbox_failed"
    FOLDER_FAILED = "folder_failed"  # an intake folder, or a file in it, could not be read
    WEBHOOK_DISABLED = "webhook_disabled"
    JOB_FAILED = "job_failed"
    RULE = "rule"  # a rule notifies the person (`rules.Notify`), in its own words
    PROPOSALS = "proposals"  # a name was proposed that the person may create


class PushParam(StrEnum):
    """What a notification says besides its kind, by the names the service worker reads
    (`web/src/lib/push-text.ts`); a proposal's: `proposals.PROPOSAL_KIND` and those beside it."""

    COUNT = "count"  # the documents it is about
    NEW = "new"  # those of them that came since the last one
    DOCUMENTS = "documents"  # those a proposal holds
    TITLES = "titles"
    RULE = "rule"  # the rule's name
    TITLE = "title"  # as the rule wrote it, as `TEXT`
    TEXT = "text"
    NAME = "name"  # of the mailbox, the intake folder or the webhook
    FILE = "file"  # the file that could not be read


SUBJECT_KEYS: Mapping[PushKind, str] = {
    PushKind.MAILBOX_FAILED: "mailbox_id",
    PushKind.FOLDER_FAILED: "folder_id",
    PushKind.WEBHOOK_DISABLED: "webhook_id",
}
"""Key of the id in the params of a notification about one thing."""

WAITING_TAG = "lekto-waiting"
"""Tag of the notification that says what waits; the app closes it by this one
(`web/src/lib/push-device.ts`)."""


def subject_params(kind: PushKind, id: UUID, name: str) -> JsonObject:
    """The params of a notification of `kind` about one thing: its id and its name."""
    return {SUBJECT_KEYS[kind]: str(id), PushParam.NAME: name}


@dataclass(frozen=True, kw_only=True)
class PushMessage:
    """A notification as data: its `kind` and `params` (the service worker words it), `url` to
    open on a tap (a path of the web UI), `badge` the number on the app's icon (None: leave it),
    `tag` replaces an earlier notification with the same tag on the device, `topic` a message the
    push service still holds (at most 32 characters of `[A-Za-z0-9_-]`)."""

    kind: PushKind
    url: str
    params: Mapping[str, object] = field(default_factory=dict)
    badge: int | None = None
    tag: str | None = None
    topic: str | None = None
    urgency: str = "normal"
    ttl_seconds: int = 24 * 60 * 60

    def payload(self, locale: str) -> dict[str, object]:
        """What the service worker gets, as JSON."""
        return {
            "kind": self.kind.value,
            "params": dict(self.params),
            "url": self.url,
            "badge": self.badge,
            "tag": self.tag,
            "locale": locale,
        }


PENDING_LIMIT = 50
"""Documents that came to wait since the last notification, kept for the next one at most."""

KIND_RIGHTS: Mapping[PushKind, TokenRight] = {
    PushKind.MAILBOX_FAILED: TokenRight.MANAGE_INTAKE,
    PushKind.FOLDER_FAILED: TokenRight.MANAGE_INTAKE,
    PushKind.JOB_FAILED: TokenRight.MANAGE_SYSTEM,
}
"""What only those are told about who hold the right: an admin, or a role gives it."""


def offered(kinds: Iterable[PushKind], may: Callable[[TokenRight], bool]) -> frozenset[PushKind]:
    """Those of `kinds` a person who `may` is told about at all: all but those of `KIND_RIGHTS`
    without their right, and proposals without the right to decide one."""
    rights = {
        **{kind: frozenset({right}) for kind, right in KIND_RIGHTS.items()},
        PushKind.PROPOSALS: PROPOSAL_RIGHTS,
    }
    return frozenset(kind for kind in kinds if kind not in rights or any(map(may, rights[kind])))


DEFAULT_KINDS = frozenset(
    {
        PushKind.WAITING,
        PushKind.RULE,
        PushKind.MAILBOX_FAILED,
        PushKind.FOLDER_FAILED,
        PushKind.WEBHOOK_DISABLED,
        PushKind.JOB_FAILED,
        PushKind.PROPOSALS,
    }
)


NOTICES_LIMIT = 100
"""Notifications of one rule kept for a person's next notification of it, at most; the newest
stay."""


@dataclass(frozen=True)
class PendingNotice:
    """A rule's notification about a document (`rules.Notify`), kept for the person's next
    notification of the rule: one document's tells its title and text, several are counted.
    `more`: how many earlier notifications of the rule gave way to `NOTICES_LIMIT`; they stay
    in the count."""

    rule_id: RuleId
    name: str
    document_id: DocumentId
    title: str
    text: str
    more: int = 0

    def to_json(self) -> JsonObject:
        return {
            "rule_id": str(self.rule_id),
            "name": self.name,
            "document_id": str(self.document_id),
            "title": self.title,
            "text": self.text,
            "more": self.more,
        }

    @classmethod
    def from_json(cls, data: JsonValue) -> PendingNotice | None:
        item = as_object(data) or {}
        rule, document = as_uuid(item.get("rule_id")), as_uuid(item.get("document_id"))
        name, title, text = item.get("name"), item.get("title"), item.get("text")
        more = as_int(item.get("more", 0))
        if rule is None or document is None:
            return None
        return cls(
            rule_id=RuleId(rule),
            name=name if isinstance(name, str) else "",
            document_id=DocumentId(document),
            title=title if isinstance(title, str) else "",
            text=text if isinstance(text, str) else "",
            more=more if more is not None and more > 0 else 0,
        )


@dataclass(kw_only=True)
class PushPreferences:
    """What a person wants to be told about (`kinds`; a test always comes), whether the titles
    of documents stand in a notification (`titles`), the documents that came to wait in their
    inbox since the last notification (`pending`), and what rules notified them of since each
    rule's last notification (`notices`; the newest `NOTICES_LIMIT` of each rule). Its id is the
    user's."""

    id: UserId
    kinds: frozenset[PushKind] = DEFAULT_KINDS
    titles: bool = True
    pending: tuple[DocumentId, ...] = ()
    notices: tuple[PendingNotice, ...] = ()
    version: int = 1

    def __post_init__(self) -> None:
        self.kinds = frozenset(kind for kind in self.kinds if kind is not PushKind.TEST)
        self.pending = tuple(dict.fromkeys(self.pending))[-PENDING_LIMIT:]
        self.notices = _limited(tuple(self.notices))

    def note_notice(self, notice: PendingNotice) -> None:
        """Keep a rule's notification for the next one of the rule; one about the same document
        before gives way (the earlier ones it stood for stay counted). Past `NOTICES_LIMIT` the
        rule's oldest give way to the newest."""
        kept: list[PendingNotice] = []
        for item in self.notices:
            if (item.rule_id, item.document_id) == (notice.rule_id, notice.document_id):
                notice = replace(notice, more=notice.more + item.more)
            else:
                kept.append(item)
        self.notices = _limited((*kept, notice))

    def take_notices(self, rule: RuleId) -> tuple[PendingNotice, ...]:
        """The notifications of `rule` kept, in order (the first carries what gave way before it);
        they are no longer kept."""
        taken = tuple(item for item in self.notices if item.rule_id == rule)
        self.notices = tuple(item for item in self.notices if item.rule_id != rule)
        return taken

    def wants(self, kind: PushKind) -> bool:
        return kind is PushKind.TEST or kind in self.kinds

    def note_waiting(self, document: DocumentId) -> None:
        self.pending = tuple(
            dict.fromkeys((*(d for d in self.pending if d != document), document))
        )[-PENDING_LIMIT:]


def _limited(notices: tuple[PendingNotice, ...]) -> tuple[PendingNotice, ...]:
    """`notices` with at most `NOTICES_LIMIT` of each rule: its oldest give way, and the oldest
    that stays counts them (and those they stood for) in its `more`."""
    result = list(notices)
    for rule in {notice.rule_id for notice in notices}:
        places = [index for index, notice in enumerate(result) if notice.rule_id == rule]
        excess = len(places) - NOTICES_LIMIT
        if excess <= 0:
            continue
        gone, first = places[:excess], places[excess]
        carried = sum(result[index].more + 1 for index in gone)
        result[first] = replace(result[first], more=result[first].more + carried)
        for index in reversed(gone):
            del result[index]
    return tuple(result)
