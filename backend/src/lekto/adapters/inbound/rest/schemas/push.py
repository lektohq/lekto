"""Bodies and answers of `/push`. Why it is built so:
`.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from datetime import datetime
from typing import Literal, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.push import (
    DEFAULT_KINDS,
    LOCALES,
    MAX_DEVICE_NAME,
    MAX_ENDPOINT,
    PushDevice,
    PushKind,
)
from lekto.core.ports.push import PushOutcome, PushResult
from lekto.core.services.push import PushChoice

MAX_PUBLIC_KEY = 200
"""Characters of a browser's public key (base64url of 65 bytes: 87)."""
MAX_AUTH_SECRET = 100
"""Characters of a browser's auth secret (base64url of 16 bytes: 22)."""
Locale = Literal[LOCALES]  # type: ignore[valid-type]
"""The languages notifications speak (`push.LOCALES`)."""


class PushSettingsOut(ResponseBody):
    enabled: bool = Field(description="Whether the server sends notifications (a VAPID key).")
    public_key: str | None = Field(
        description=(
            "The key a browser subscribes with (`applicationServerKey`: P-256, uncompressed, "
            "base64url); null without notifications."
        )
    )


class PushKeysIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    p256dh: str = Field(
        max_length=MAX_PUBLIC_KEY, description="The browser's public key (base64url)."
    )
    auth: str = Field(
        max_length=MAX_AUTH_SECRET, description="The browser's auth secret (base64url)."
    )


class PushDeviceIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "endpoint": "https://web.push.apple.com/QGuQyavXutnMH9Byyn6xHn",
                    "keys": {
                        "p256dh": (
                            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7"
                            "Vd8pZGH6SRpkNtoIAiw4"
                        ),
                        "auth": "BTBZMqHH6r4Tts7J_aSIgg",
                    },
                    "name": "iPhone",
                    "locale": "de",
                }
            ]
        },
    )

    endpoint: str = Field(
        max_length=MAX_ENDPOINT,
        description="The subscription's address at the push service (`PushSubscription.endpoint`).",
    )
    keys: PushKeysIn
    name: str = Field(min_length=1, max_length=MAX_DEVICE_NAME, description="Which device it is.")
    locale: Locale = Field(description="The language the device's notifications speak.")


class PushDeviceOut(ResponseBody):
    id: UUID
    name: str
    locale: str
    endpoint: str = Field(
        description="The address at the push service: a browser finds its own device by it."
    )
    created_at: datetime
    last_success_at: datetime | None = Field(
        description="When a message last reached the push service."
    )

    @classmethod
    def of(cls, device: PushDevice) -> PushDeviceOut:
        return cls(
            id=device.id,
            name=device.name,
            locale=device.locale,
            endpoint=device.endpoint,
            created_at=device.created_at,
            last_success_at=device.last_success_at,
        )


class PushTestOut(ResponseBody):
    outcome: PushOutcome = Field(
        description=(
            "`delivered`: the push service took it; `gone`: it no longer knows the device, which "
            "is forgotten; `failed`: no answer or a refusal."
        )
    )

    @classmethod
    def of(cls, result: PushResult) -> PushTestOut:
        return cls(outcome=result.outcome)


NoticeKind = Literal[tuple(kind.value for kind in PushKind if kind in DEFAULT_KINDS)]  # type: ignore[valid-type]
"""What a person may be told about (`push.DEFAULT_KINDS`)."""


class PushPreferencesBody(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"kinds": ["waiting", "webhook_disabled"], "titles": True}]
        },
    )

    kinds: list[NoticeKind] = Field(  # type: ignore[valid-type]
        max_length=len(get_args(NoticeKind)),
        description=(
            "What the caller is told about: `waiting` (documents wait in their inbox), `rule` "
            "(a rule notifies them, in its own words), `webhook_disabled` (one of their webhooks "
            "was switched off), with `manage:intake` `mailbox_failed` (a mailbox fails to fetch) "
            "and `folder_failed` (an intake folder fails to read), with `manage:system` "
            "`job_failed` (a job was given up), and `proposals` (a name was proposed) with the "
            "right to create its kind. An admin holds these rights, a role may give them."
        ),
    )
    titles: bool = Field(
        description=(
            "Whether a notification names the documents' titles; without them, a rule's "
            "notification names neither the rule nor its words."
        )
    )

    def kinds_domain(self) -> frozenset[PushKind]:
        return frozenset(PushKind(kind) for kind in self.kinds)


class PushPreferencesOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "kinds": ["waiting", "webhook_disabled"],
                    "titles": True,
                    "offered": ["rule", "waiting", "webhook_disabled"],
                }
            ]
        },
    )

    kinds: list[NoticeKind] = Field(  # type: ignore[valid-type]
        description="What the caller is told about, as chosen; of a kind that is not `offered` "
        "nothing comes."
    )
    titles: bool = Field(description="Whether a notification names the documents' titles.")
    offered: list[NoticeKind] = Field(  # type: ignore[valid-type]
        description="The kinds there are for the caller by the rights they hold: those a client "
        "offers to choose from."
    )

    @classmethod
    def of(cls, choice: PushChoice) -> PushPreferencesOut:
        return cls(
            kinds=sorted(choice.preferences.kinds),
            titles=choice.preferences.titles,
            offered=sorted(choice.offered),
        )
