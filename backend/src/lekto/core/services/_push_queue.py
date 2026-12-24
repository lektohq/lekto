"""Queueing a notification (web push), for every service that has something to tell: the push
service sends it (`services.push`)."""

from collections.abc import Iterable
from datetime import datetime, timedelta

from lekto.core.domain.ids import UserId
from lekto.core.domain.jobs import JobKind, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.push import KIND_RIGHTS, PushKind
from lekto.core.ports.unit_of_work import UnitOfWork

PUSH_JOB = JobKind.PUSH_SEND
"""A notification for one person and one kind, sent `PUSH_DELAY` after what caused it."""

PUSH_DELAY = timedelta(seconds=60)
"""The quiet before a notification: what comes meanwhile goes into the same one."""

RULE_PARAM = "rule_id"
"""Key of the rule in the params of the notification of a rule (`PushKind.RULE`)."""


def push_payload(user: UserId, kind: PushKind, params: JsonObject | None) -> JsonObject:
    """The payload of a `PUSH_JOB`: whom, of what, with which values."""
    return {"user_id": str(user), "kind": kind.value, "params": params or {}}


def payload_push(payload: JsonObject) -> tuple[UserId, PushKind, JsonObject]:
    """What a `push_payload` holds; KeyError or ValueError for a payload that is none."""
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise ValueError(f"params {params!r}")
    return UserId(payload_id(payload, "user_id")), PushKind(str(payload["kind"])), params


async def queue_push(
    uow: UnitOfWork,
    now: datetime,
    users: Iterable[UserId],
    kind: PushKind,
    params: JsonObject | None = None,
    *,
    about: str | None = None,
) -> None:
    """Queue a notification of `kind` for each of `users`, due after the quiet; one queued for
    the same person and kind (and the same `about`, such as a rule's id) takes it in (the first
    one's `params` stay)."""
    for user in users:
        key = f"push:{kind.value}:{user}" if about is None else f"push:{kind.value}:{about}:{user}"
        await uow.jobs.enqueue(
            PUSH_JOB,
            push_payload(user, kind, params),
            run_at=now + PUSH_DELAY,
            coalesce_key=key,
        )


async def holders(uow: UnitOfWork, kind: PushKind) -> list[UserId]:
    """Whom notifications of `kind`, one about the system (`KIND_RIGHTS`), go to: who holds its
    right now, an admin or a role gives it."""
    right = KIND_RIGHTS[kind]
    return [user.id for user in await uow.users.list_all() if user.may(right)]
