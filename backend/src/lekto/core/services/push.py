"""Notifications on a person's devices (web push; web/DESIGN.md, "App").

A device belongs to its owner alone: nobody else, admins included, learns that it exists
(NotFoundError). A browser's address at its push service is one device: subscribing again (after
another person signed in there) moves it to whoever subscribes. Each delivery is recorded on the
device: a push service that no longer knows it (404, 410) or failures in a row
(`GIVE_UP_AFTER`) make Lekto forget it. Without a VAPID key the server sends nothing and takes no
device (`push_off`). Devices are settings: no events.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import timedelta

from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.events import DomainEvent, ReviewRequired
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import ProposalId, PushDeviceId, RuleId, UserId, new_id
from lekto.core.domain.inbox import InboxTab
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.json_value import JsonObject, as_uuid
from lekto.core.domain.links import (
    DOCUMENT,
    DOCUMENTS,
    HOME,
    INBOX,
    INTAKE_FOLDER,
    JOBS,
    MAILBOX,
    NOTIFICATIONS,
    PROPOSALS,
    WEBHOOK,
    Links,
)
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.proposals import PROPOSAL_ID, PROPOSAL_KIND, ProposalStatus, proposal_right
from lekto.core.domain.push import (
    DEFAULT_KINDS,
    GIVE_UP_AFTER,
    MAX_DEVICES,
    SUBJECT_KEYS,
    WAITING_TAG,
    PushDevice,
    PushKind,
    PushMessage,
    PushParam,
    PushPreferences,
    offered,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.push import PushOutcome, PushResult, PushSender
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, may_reach
from lekto.core.services._jobs import STORE_ATTEMPTS, JobRunner, retrying
from lekto.core.services._push_queue import PUSH_JOB, RULE_PARAM, payload_push, queue_push
from lekto.core.services.inbox import InboxService, in_inbox

log = logging.getLogger(__name__)

SUBSCRIBER = "push"
"""The name of the event bus subscription that notes documents coming to wait."""

LEASE = timedelta(minutes=2)
RETRY = RetryPolicy(max_attempts=3, delay=timedelta(minutes=1))
"""A notification whose attempt failed: again after one minute, then two."""
TITLES = 3
"""Titles of documents a notification names at most."""
LINKED = 40
TITLE_SHOWN = 100
"""A rule's notification links its newest `LINKED` documents and shows `TITLE_SHOWN` characters
of a title: a push message carries 4 KB at most."""


@dataclass(frozen=True)
class PushChoice:
    """What a person is told about by their own choice, and the kinds there are for them to
    choose from by what they may do (`offered`)."""

    preferences: PushPreferences
    offered: frozenset[PushKind]


class PushService:
    job_kinds = (PUSH_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        sender: PushSender | None,
        inbox: InboxService,
        *,
        links: Links,
    ) -> None:
        """`links`: the pages of the web UI a notification opens."""
        self._links = links
        self._uow = uow
        self._clock = clock
        self._sender = sender
        self._inbox = inbox
        self._jobs = JobRunner(uow, clock)

    # --- what a person wants ----------------------------------------------------------------

    async def preferences(self, actor: Actor) -> PushChoice:
        async with self._uow() as uow:
            user = await load_actor(uow, Actor(actor.id))
            preferences = await uow.push_preferences.find(user.id) or PushPreferences(id=user.id)
        return PushChoice(preferences, offered(DEFAULT_KINDS, user.may))

    async def set_preferences(
        self, actor: Actor, *, kinds: frozenset[PushKind], titles: bool
    ) -> PushChoice:
        async with self._uow() as uow:
            user = await load_actor(uow, Actor(actor.id))
            preferences = await uow.push_preferences.find(user.id) or PushPreferences(id=user.id)
            preferences = replace(preferences, kinds=kinds, titles=titles)
            await uow.push_preferences.save(preferences)
            await uow.commit()
        return PushChoice(preferences, offered(DEFAULT_KINDS, user.may))

    # --- what causes a notification ---------------------------------------------------------

    async def on_event(self, event: DomainEvent) -> None:
        """The event bus subscriber: a document came to wait (yellow, red, or green under a
        review rules asked for) for its editors; each who has a device and wants it notes the
        document for their next notification."""
        if self._sender is None or not isinstance(event, ReviewRequired):
            return
        async with self._uow() as uow:
            document = await uow.documents.find(event.document_id)
            space = None if document is None else await uow.spaces.find(document.space_id)
            if document is None or space is None:
                return
            queued: list[UserId] = []
            for editor in sorted(space.editors):
                user = await uow.users.find(editor)
                if user is None or not user.active:
                    continue
                if not await uow.push_devices.list_for(editor):
                    continue
                preferences = await uow.push_preferences.find(editor) or PushPreferences(id=editor)
                if not preferences.wants(PushKind.WAITING):
                    continue
                preferences.note_waiting(document.id)
                await uow.push_preferences.save(preferences)
                queued.append(editor)
            await queue_push(uow, self._clock.now(), queued, PushKind.WAITING)
            await uow.commit()

    # --- sending ------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Claim and send a due notification; False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._run)

    async def _run(self, job: Job) -> None:
        try:
            user, kind, params = payload_push(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            # Another document noted for the user meanwhile changes their preferences: they
            # are read again.
            message = await retrying(
                lambda: self._message(user, kind, params), attempts=STORE_ATTEMPTS, backoff=True
            )
            sent = 0 if message is None else await self.send_to(user, message)
        except Exception as error:
            await self._jobs.failed(job, error, RETRY, "push job failed")
            return
        await self._jobs.end(job, result={"sent": sent})

    async def _message(
        self, user: UserId, kind: PushKind, params: JsonObject
    ) -> PushMessage | None:
        """What to tell `user` now, None if nothing (switched off, gone meanwhile). A rule's
        notifications kept for them are dropped then, not kept for when they switch it on."""
        async with self._uow() as uow:
            person = await uow.users.find(user)
            preferences = await uow.push_preferences.find(user) or PushPreferences(id=user)
            if person is None or not person.active or not preferences.wants(kind):
                if person is not None and kind is PushKind.RULE:
                    await self._forget_notices(uow, preferences, params)
                return None
            if kind not in offered((kind,), person.may):
                return None
            if kind is PushKind.PROPOSALS:
                return await _proposal_message(uow, self._links, person, preferences, params)
            if kind is PushKind.RULE:
                return await self._rule_message(uow, person, preferences, params)
            if kind is not PushKind.WAITING:
                return _notice(self._links, kind, params)
            pending = preferences.pending
            if pending:
                preferences.pending = ()
                await uow.push_preferences.save(preferences)
            documents = [d for d in [await uow.documents.find(id) for id in pending] if d]
            waiting = await in_inbox(uow, user, documents, all_users=False)
            still = [
                document
                for document in reversed(documents)
                if document.id in waiting
                and (document.lane in (Lane.YELLOW, Lane.RED) or document.under_review)
            ]
            await uow.commit()
        if not still:
            return None
        summary = await self._inbox.summary(Actor(user))
        count = summary.counts.get(InboxTab.REVIEW, 0) + summary.counts.get(InboxTab.INTERVENE, 0)
        one = still[0].id if len(still) == 1 else None
        return PushMessage(
            kind=PushKind.WAITING,
            params={
                PushParam.COUNT: max(count, len(still)),
                PushParam.NEW: len(still),
                PushParam.TITLES: [d.title for d in still[:TITLES]] if preferences.titles else [],
            },
            url=self._links.ui(DOCUMENT.format(id=one) if one is not None else INBOX),
            badge=summary.open,
            tag=WAITING_TAG,
            topic="waiting",
        )

    async def _forget_notices(
        self, uow: UnitOfWork, preferences: PushPreferences, params: JsonObject
    ) -> None:
        """Drop the notifications of the rule `params` name that are kept for the person."""
        rule = as_uuid(params.get(RULE_PARAM))
        if rule is not None and preferences.take_notices(RuleId(rule)):
            await uow.push_preferences.save(preferences)
            await uow.commit()

    async def _rule_message(
        self, uow: UnitOfWork, person: User, preferences: PushPreferences, params: JsonObject
    ) -> PushMessage | None:
        """What a rule notifies `person` of now (`rules.Notify`): one document with the title
        and text the rule wrote, several counted with the titles of the newest `TITLES`, the
        newest first, and a link to the newest `LINKED`; without `titles` neither the rule's name
        nor its words. Documents the person may no longer read, or that went, are left out; None
        if none is left. The count adds the notifications that gave way to `NOTICES_LIMIT`
        (`more`): those are numbers only and not read again; one document left among them is
        counted, not told."""
        rule = as_uuid(params.get(RULE_PARAM))
        if rule is None:
            return None
        notices = preferences.take_notices(RuleId(rule))
        if notices:
            await uow.push_preferences.save(preferences)
        kept = []
        for notice in notices:
            document = await uow.documents.find(notice.document_id)
            if document is not None and await may_reach(uow, person, document):
                kept.append((notice, document))
        await uow.commit()
        if not kept:
            return None
        titles = preferences.titles
        count = len(kept) + sum(notice.more for notice in notices)
        if count == 1:
            ((notice, document),) = kept
            words: JsonObject = (
                {
                    PushParam.RULE: notice.name,
                    PushParam.TITLE: notice.title,
                    PushParam.TEXT: notice.text,
                }
                if titles
                else {}
            )
            return PushMessage(
                kind=PushKind.RULE,
                params={PushParam.COUNT: 1, **words},
                url=self._links.ui(DOCUMENT.format(id=document.id)),
                tag=f"lekto-rule-{rule}",
            )
        named: JsonObject = (
            {
                PushParam.RULE: kept[-1][0].name,
                PushParam.TITLES: [_shown(d.title) for _, d in reversed(kept[-TITLES:])],
            }
            if titles
            else {}
        )
        ids = "&".join(f"ids={document.id}" for _, document in kept[-LINKED:])
        return PushMessage(
            kind=PushKind.RULE,
            params={PushParam.COUNT: count, **named},
            url=self._links.ui(f"{DOCUMENTS}?{ids}"),
            tag=f"lekto-rule-{rule}",
        )

    @property
    def enabled(self) -> bool:
        return self._sender is not None

    @property
    def public_key(self) -> str | None:
        """The key browsers subscribe with; None without push."""
        return None if self._sender is None else self._sender.public_key

    async def register(
        self,
        actor: Actor,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        name: str,
        locale: str,
        via: ViaToken | None = None,
    ) -> PushDevice:
        """Take a browser's subscription for `actor` (through the API token `via`, whose
        revocation deletes it); the same address again replaces it."""
        self._sender_or_off()
        now = self._clock.now()
        device = PushDevice(
            id=PushDeviceId(new_id()),
            user_id=actor.id,
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            name=name,
            locale=locale,
            created_at=now,
            api_token_id=None if via is None else via.id,
        )
        async with self._uow() as uow:
            known = await uow.push_devices.find_by_endpoint(endpoint)
            if known is not None:
                device = replace(
                    device,
                    id=known.id,
                    created_at=known.created_at,
                    version=known.version,
                )
                await uow.push_devices.update(device)
            else:
                if len(await uow.push_devices.list_for(actor.id)) >= MAX_DEVICES:
                    raise ConflictError(because(ReasonCode.PUSH_DEVICES_LIMIT, max=MAX_DEVICES))
                await uow.push_devices.add(device)
            await uow.commit()
        log.info("push device registered", extra={"user_id": str(actor.id)})
        return device

    async def devices(self, actor: Actor) -> list[PushDevice]:
        async with self._uow() as uow:
            return await uow.push_devices.list_for(actor.id)

    async def remove(self, actor: Actor, id: PushDeviceId) -> None:
        async with self._uow() as uow:
            await self._own(uow, actor, id)
            await uow.push_devices.remove(id)
            await uow.commit()

    async def test(self, actor: Actor, id: PushDeviceId) -> PushResult:
        """Send the device a test notification now."""
        self._sender_or_off()
        async with self._uow() as uow:
            device = await self._own(uow, actor, id)
        message = PushMessage(
            kind=PushKind.TEST, url=self._links.ui(NOTIFICATIONS), tag="lekto-test"
        )
        return await self.deliver(device, message)

    async def send_to(self, user: UserId, message: PushMessage) -> int:
        """Send `message` to every device of `user`; how many push services took it."""
        if self._sender is None:
            return 0
        async with self._uow() as uow:
            devices = await uow.push_devices.list_for(user)
        delivered = 0
        for device in devices:
            result = await self.deliver(device, message)
            delivered += result.outcome is PushOutcome.DELIVERED
        return delivered

    async def deliver(self, device: PushDevice, message: PushMessage) -> PushResult:
        """Send once and record the outcome on the device."""
        sender = self._sender_or_off()
        result = await sender.send(device, message)
        try:
            async with self._uow() as uow:
                current = await uow.push_devices.find(device.id)
                if current is None:
                    return result
                if result.outcome is PushOutcome.DELIVERED:
                    current.last_success_at = self._clock.now()
                    current.failures = 0
                    await uow.push_devices.update(current)
                elif result.outcome is PushOutcome.GONE or current.failures + 1 >= GIVE_UP_AFTER:
                    await uow.push_devices.remove(current.id)
                    log.info("push device forgotten", extra={"status": result.status_code})
                else:
                    current.failures += 1
                    await uow.push_devices.update(current)
                await uow.commit()
        except ConcurrencyError, NotFoundError:
            pass  # Changed or removed meanwhile: the next delivery records again.
        return result

    def _sender_or_off(self) -> PushSender:
        if self._sender is None:
            raise ConflictError(because(ReasonCode.PUSH_OFF))
        return self._sender

    @staticmethod
    async def _own(uow: UnitOfWork, actor: Actor, id: PushDeviceId) -> PushDevice:
        device = await uow.push_devices.find(id)
        if device is None or device.user_id != actor.id:
            raise NotFoundError("push device", id)
        return device


async def _proposal_message(
    uow: UnitOfWork,
    links: Links,
    person: User,
    preferences: PushPreferences,
    params: JsonObject,
) -> PushMessage | None:
    """A new proposal, with how many documents it holds by now (`documents`), each in its own
    notification; without `titles` neither its name nor who proposed it. None for who may no
    longer create its kind, or once it is decided or gone meanwhile."""
    if not person.may(proposal_right(params)):
        return None
    id = as_uuid(params.get(PROPOSAL_ID))
    proposal = None if id is None else await uow.proposals.find(ProposalId(id))
    if proposal is None or proposal.status is not ProposalStatus.OPEN:
        return None
    # Its own notification: a later proposal neither replaces it on the device nor at the push
    # service (no topic).
    told = params if preferences.titles else {PROPOSAL_KIND: params.get(PROPOSAL_KIND)}
    return PushMessage(
        kind=PushKind.PROPOSALS,
        params={
            **told,
            PROPOSAL_ID: str(proposal.id),
            PushParam.DOCUMENTS: len(proposal.documents),
        },
        url=links.ui(PROPOSALS),
        tag=f"lekto-proposal-{proposal.id}",
    )


_SUBJECT_PAGES: Mapping[PushKind, str] = {
    PushKind.MAILBOX_FAILED: MAILBOX,
    PushKind.FOLDER_FAILED: INTAKE_FOLDER,
    PushKind.WEBHOOK_DISABLED: WEBHOOK,
}
"""The page of the thing a notification is about."""


def _notice(links: Links, kind: PushKind, params: JsonObject) -> PushMessage:
    """A notification about one thing: a mailbox, an intake folder, a webhook, jobs."""
    if kind in _SUBJECT_PAGES:
        path = _SUBJECT_PAGES[kind].format(id=params.get(SUBJECT_KEYS[kind], ""))
    else:
        path = JOBS if kind is PushKind.JOB_FAILED else HOME
    return PushMessage(
        kind=kind, params=params, url=links.ui(path), tag=f"lekto-{kind.value}", topic=kind.value
    )


def _shown(title: str) -> str:
    return title if len(title) <= TITLE_SHOWN else title[: TITLE_SHOWN - 1] + "…"
