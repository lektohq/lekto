"""Delivering events to webhooks.

Two steps, both idempotent and safe to repeat:

1. **Fan-out** (`on_event`, the event bus subscriber `webhooks.fanout`): for an event, queue one
   `webhooks.deliver` job for each active webhook that wants its type and whose owner has the
   document within their reach (`permissions.in_reach`: an admin's webhooks report what the
   admin reaches as a user, not every document; for an event only for its editors,
   `DocumentEvent.for_editors`, as its editor), and for a changed relation
   (`document.updated` with `relations`) its other document too. The job's dedup key is
   `<webhook>:<event>`: a repeated event adds no second job while the first is queued or
   running. `document.deleted` and `document.trashed` use the readers stored in the event (the
   document is out of sight then); `document.filed` is
   skipped while the document has no lane.
2. **Delivery** (`run_next_job`): each attempt checks the rights again against the current
   state: a user who lost access in the meantime gets nothing (`dropped`); for a changed
   relation, to both of its documents. Then it makes the
   body (thin, full with the document as it is now, or the webhook's template rendered), signs
   it with the webhook's secret(s) if it has any, sends it with the webhook's own headers,
   writes one delivery log row and settles the job: delivered, repeated later, or given up. A
   template that cannot be rendered into JSON gives up at once.

   | answer                                        | result                               |
   | --------------------------------------------- | ------------------------------------ |
   | 2xx                                           | delivered                            |
   | no answer, 5xx, 408, 425, 429                 | repeated, up to `max_attempts`       |
   | anything else (3xx, other 4xx)                | given up at once                     |

   Repetitions wait `retry_delay`, doubling, at most `max_retry_delay`. After `disable_after`
   given-up deliveries in a row the webhook is switched off (`disabled_reason`, the code
   `webhook_failing`), unless it takes tasks (`takes_tasks`): its events are given up one by
   one, and it goes on serving its model call and the rules that ask it.

A task's request (`domain.tasks`, payload with `task_id`) goes the same way, with these
differences: its body was made when the task was sent and waits encrypted with the task's token
(`TaskDesk`); it carries the headers `lekto-task-id`, `lekto-callback`, `lekto-task-token` and
`lekto-deadline`; it is repeated until the task's deadline, however often; and a request that
does not arrive fails the task (its node goes on as without an answer) instead of counting
towards switching the webhook off (a webhook that takes tasks is never switched off). Once
delivered, the request and its token are forgotten.

Secrets are decrypted only for signing; neither they nor the receiver's answer are logged or
stored.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-webhooks.md`.
"""

import copy
import json
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.codes import Code
from lekto.core.domain.errors import (
    MissingValueError,
    TooManyAttemptsError,
    ValidationError,
)
from lekto.core.domain.events import (
    DateReached,
    DocumentDeleted,
    DocumentEvent,
    DocumentFiled,
    DocumentTrashed,
    DocumentUpdated,
    DomainEvent,
)
from lekto.core.domain.ids import DocumentId, EventId, SpaceId, TaskId, UserId, WebhookId, new_id
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.json_value import JsonObject, as_object
from lekto.core.domain.links import Links
from lekto.core.domain.permissions import edits_in_reach, in_reach
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.tasks import (
    CALLBACK_HEADER,
    DEADLINE_HEADER,
    TASK_ID_HEADER,
    TASK_TOKEN_HEADER,
    Task,
    TaskStatus,
)
from lekto.core.domain.templates import RULE
from lekto.core.domain.webhooks import (
    MODEL_CALLS,
    RULE_SEND,
    TEST_EVENT,
    BodyFormat,
    DeliveryOutcome,
    Webhook,
    WebhookDelivery,
    event_body,
    headers_from_bytes,
    rendered_body,
    signed_headers,
)
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, SecretCipher
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.ports.webhook_sender import WebhookRequest, WebhookResponse, WebhookSender
from lekto.core.services._access import load_actor, may_reach
from lekto.core.services._jobs import JobRunner
from lekto.core.services._push_queue import queue_push
from lekto.core.services._templates import Names, document_json, event_values, webhook_values
from lekto.core.services.objects import load_codes
from lekto.core.services.tasks.settling import end_task
from lekto.core.services.webhooks.management import (
    headers_context,
    manageable_webhook,
    secret_context,
)
from lekto.core.services.webhooks.policy import WebhookPolicy

log = logging.getLogger(__name__)

SUBSCRIBER = "webhooks.fanout"
DELIVER_JOB = "webhooks.deliver"
"""Payload: a `Delivery`."""


@dataclass(frozen=True)
class Delivery:
    """The payload of a `DELIVER_JOB`: the webhook, the event (its id, type and time) and its
    document; a rule's request (`RULE_SEND`) also `rule` (`id`, `name`), a task's request
    `task_id`, an update that relates another document `related_id`, an event that says more
    than its document `details` (`DateReached.details`), an event only the editors of its
    document hear of `editors` (`DocumentEvent.for_editors`)."""

    webhook_id: WebhookId
    event_id: EventId
    type: str
    occurred_at: datetime
    document_id: DocumentId | None
    rule: JsonObject | None = None
    task_id: TaskId | None = None
    related_id: DocumentId | None = None
    details: JsonObject | None = None
    editors: bool = False

    def to_json(self) -> JsonObject:
        payload: JsonObject = {
            "webhook_id": str(self.webhook_id),
            "event_id": str(self.event_id),
            "type": self.type,
            "occurred_at": self.occurred_at.isoformat(),
            "document_id": None if self.document_id is None else str(self.document_id),
        }
        if self.rule is not None:
            payload["rule"] = self.rule
        if self.task_id is not None:
            payload["task_id"] = str(self.task_id)
        if self.related_id is not None:
            payload["related_id"] = str(self.related_id)
        if self.details is not None:
            payload["details"] = self.details
        if self.editors:
            payload["editors"] = True
        return payload

    @classmethod
    def from_json(cls, payload: JsonObject) -> Delivery:
        """KeyError, TypeError or ValueError for a payload that is none."""

        def optional[T](key: str, kind: Callable[[UUID], T]) -> T | None:
            value = payload.get(key)
            return None if value is None else kind(UUID(str(value)))

        return cls(
            webhook_id=WebhookId(UUID(str(payload["webhook_id"]))),
            event_id=EventId(UUID(str(payload["event_id"]))),
            type=str(payload["type"]),
            occurred_at=datetime.fromisoformat(str(payload["occurred_at"])),
            document_id=optional("document_id", DocumentId),
            rule=as_object(payload.get("rule")),
            task_id=optional("task_id", TaskId),
            related_id=optional("related_id", DocumentId),
            details=as_object(payload.get("details")),
            editors=payload.get("editors") is True,
        )


TASK_RETRY = RetryPolicy(
    max_attempts=1 << 30, delay=timedelta(seconds=15), max_delay=timedelta(minutes=5)
)
"""How a task's request is repeated: until its deadline, waiting 15 seconds, doubling, at most
5 minutes."""

_RETRY_STATUS = frozenset({408, 425, 429})
ATTEMPT_LEASE_MARGIN = timedelta(seconds=60)
"""Time a delivery job may take beyond the timeout of its attempt (less than
`WORK_LEASE_MARGIN` of the jobs that move files)."""


class WebhookDeliveryService:
    job_kinds = (DELIVER_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        cipher: SecretCipher,
        sender: WebhookSender,
        policy: WebhookPolicy,
        templates: TemplateRenderer,
        *,
        zone: ZoneInfo,
        links: Links | None = None,
        store: ObjectStore | None = None,
    ) -> None:
        """`templates` renders the bodies of webhooks with a template; `zone` (`TZ`): of the day
        a document came in; `links`
        (`LEKTO_PUBLIC_URL`) makes the link to a document in the web UI; `store`: where the
        codes on its pages are (`facts.girocode`)."""
        self._uow = uow
        self._clock = clock
        self._cipher = cipher
        self._sender = sender
        self._policy = policy
        self._templates = templates
        self._zone = zone
        self._links = links
        self._store = store
        self._retry = RetryPolicy(
            max_attempts=self._policy.max_attempts,
            delay=self._policy.retry_delay,
            max_delay=self._policy.max_retry_delay,
        )
        self._jobs = JobRunner(uow, clock)
        # When each user sent test requests, for the limit per window (this process only; a
        # second API instance would count on its own).
        self._test_requests: dict[UserId, deque[datetime]] = {}

    # --- fan-out --------------------------------------------------------------------------------

    async def on_event(self, event: DomainEvent) -> None:
        """The event bus subscriber: queue a delivery per matching webhook."""
        if not isinstance(event, DocumentEvent):
            return
        async with self._uow() as uow:
            webhooks = await uow.webhooks.list_active_for(event.type)
            if not webhooks:
                return
            owners = await _owners_who_may_read(uow, event, {w.owner_id for w in webhooks})
            queued = 0
            for webhook in webhooks:
                if webhook.owner_id not in owners:
                    continue
                delivery = Delivery(
                    webhook.id,
                    event.id,
                    event.type,
                    event.occurred_at,
                    event.document_id,
                    related_id=event.related if isinstance(event, DocumentUpdated) else None,
                    details=dict(event.details()) if isinstance(event, DateReached) else None,
                    editors=event.for_editors,
                )
                job = await uow.jobs.enqueue(
                    DELIVER_JOB,
                    delivery.to_json(),
                    run_at=self._clock.now(),
                    dedup_key=f"{webhook.id}:{event.id}",
                )
                queued += job is not None
            await uow.commit()
        if queued:
            log.debug("webhook deliveries queued", extra={"event": event.type, "count": queued})

    # --- delivery -------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Claim and run a due delivery. Returns False if none was due."""
        lease = self._policy.timeout + ATTEMPT_LEASE_MARGIN
        return await self._jobs.run_next(self.job_kinds, lease, self._run_claimed)

    async def _private(self, uow: UnitOfWork, webhook: Webhook) -> bool:
        """Whether the webhook may reach an address that is not public: by its owner, as
        `LEKTO_WEBHOOK_PRIVATE_TARGETS` says, at the time of sending."""
        owner = await uow.users.find(webhook.owner_id)
        return self._policy.private_targets.allow(
            owner is not None and owner.may(TokenRight.MANAGE_PRIVATE_WEBHOOKS)
        )

    async def send_test(self, actor: Actor, id: WebhookId) -> WebhookDelivery:
        """Owner or admin: send a `webhook.test` request now, once, and return the log row. Works
        for a switched-off webhook too; does not count towards switching it off. Each user gets
        `policy.test_requests` per `policy.test_window`; beyond that TooManyAttemptsError says
        when the next one may go."""
        async with self._uow() as uow:
            webhook = await manageable_webhook(uow, await load_actor(uow, actor), id)
            now = self._clock.now()
            self._count_test_request(actor, now)
            event_id = EventId(new_id())
            body = await self._body(uow, webhook, event_id, TEST_EVENT, now, None)
            private = await self._private(uow, webhook)
        try:
            secrets, own = self._decrypt(webhook, now)
        except DecryptionError, ValueError:
            response = _unusable_secret(id)
        else:
            response = (
                body
                if isinstance(body, WebhookResponse)
                else await self._send(webhook, secrets, own, event_id, body, private=private)
            )
        outcome = (
            DeliveryOutcome.DELIVERED
            if _is_success(response)
            else DeliveryOutcome.DROPPED
            if response.refused
            else DeliveryOutcome.GAVE_UP
        )
        delivery = _row(webhook, event_id, TEST_EVENT, None, 1, now, response, outcome)
        async with self._uow() as uow:
            await uow.webhooks.add_delivery(delivery)
            await uow.commit()
        return delivery

    def _count_test_request(self, actor: Actor, now: datetime) -> None:
        window, limit = self._policy.test_window, self._policy.test_requests
        sent = self._test_requests.setdefault(actor.id, deque())
        while sent and sent[0] <= now - window:
            sent.popleft()
        if len(sent) >= limit:
            seconds = int(window.total_seconds())
            too_many = because(ReasonCode.WEBHOOK_TESTS_TOO_MANY, max=limit, seconds=seconds)
            raise TooManyAttemptsError(sent[0] + window - now, too_many)
        sent.append(now)

    async def _run_claimed(self, job: Job) -> None:
        try:
            delivery = Delivery.from_json(job.payload)
        except (KeyError, TypeError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            if delivery.task_id is not None:
                await self._attempt_task(
                    job,
                    delivery.webhook_id,
                    delivery.task_id,
                    delivery.type,
                    delivery.document_id,
                )
            else:
                await self._attempt(
                    job,
                    delivery.webhook_id,
                    delivery.event_id,
                    delivery.type,
                    delivery.occurred_at,
                    delivery.document_id,
                    delivery.rule,
                    delivery.related_id,
                    delivery.details,
                    editors=delivery.editors,
                )
        except Exception as error:
            if not await self._jobs.claim_lost(job, error):
                await self._jobs.failed(job, error, self._retry, "webhook job failed")

    async def _attempt(
        self,
        job: Job,
        webhook_id: WebhookId,
        event_id: EventId,
        event_type: str,
        occurred_at: datetime,
        document_id: DocumentId | None,
        rule: JsonObject | None = None,
        related: DocumentId | None = None,
        details: JsonObject | None = None,
        *,
        editors: bool = False,
    ) -> None:
        codes = await self._codes(webhook_id, document_id)
        now = self._clock.now()
        async with self._uow() as uow:
            webhook = await uow.webhooks.find(webhook_id)
            if webhook is None:
                # Deleted since: the job ends without a log row.
                await uow.jobs.complete(job, now=now)
                await uow.commit()
                return
            reason = await _reason_to_drop(uow, webhook, event_type, document_id, editors=editors)
            if reason is None and related is not None:
                reason = await _reason_to_drop(uow, webhook, event_type, related)
            body = (
                None
                if reason is not None
                else await self._body(
                    uow,
                    webhook,
                    event_id,
                    event_type,
                    occurred_at,
                    document_id,
                    rule,
                    codes,
                    details,
                )
            )
            private = await self._private(uow, webhook)
        attempt = job.tries
        if reason is not None:
            response = _not_sent(reason)
            await self._settle_attempt(
                job,
                webhook_id,
                event_id,
                event_type,
                document_id,
                attempt,
                now,
                response,
                DeliveryOutcome.DROPPED,
            )
            return
        assert body is not None
        try:
            secrets, own = self._decrypt(webhook, now)
        except DecryptionError, ValueError:
            response = _unusable_secret(webhook_id)
            outcome = DeliveryOutcome.GAVE_UP
        else:
            if isinstance(body, WebhookResponse):
                response, outcome = body, DeliveryOutcome.GAVE_UP
            else:
                response = await self._send(webhook, secrets, own, event_id, body, private=private)
                outcome = self._outcome(response, attempt)
        await self._settle_attempt(
            job, webhook_id, event_id, event_type, document_id, attempt, now, response, outcome
        )

    async def _attempt_task(
        self,
        job: Job,
        webhook_id: WebhookId,
        task_id: TaskId,
        event_type: str,
        document_id: DocumentId | None,
    ) -> None:
        """One attempt of a task's request: its webhook's headers, the task's and the body
        made when it was sent. A task that ended or was delivered meanwhile needs nothing."""
        now = self._clock.now()
        async with self._uow() as uow:
            task = await uow.tasks.find(task_id)
            webhook = await uow.webhooks.find(webhook_id)
            reason = (
                None
                if webhook is None or task is None
                else await _reason_to_drop(
                    uow,
                    webhook,
                    event_type,
                    document_id,
                    asked_in=None if task.step is None else task.step.space_id,
                )
            )
            private = webhook is not None and await self._private(uow, webhook)
        if task is None or task.status is not TaskStatus.OPEN or task.encrypted_request is None:
            await self._jobs.end(job)
            return
        attempt = job.tries
        if webhook is None:
            response = _not_sent(because(ReasonCode.DELIVERY_WEBHOOK_DELETED))
            outcome = DeliveryOutcome.GAVE_UP
        elif reason is not None:
            response = _not_sent(reason)
            outcome = DeliveryOutcome.DROPPED
        else:
            try:
                secrets, own = self._decrypt(webhook, now)
                request = TaskRequestText.decrypt(self._cipher, task)
            except DecryptionError, ValueError:
                response, outcome = _unusable_secret(webhook_id), DeliveryOutcome.GAVE_UP
            else:
                response = await self._send(
                    webhook,
                    secrets,
                    {**own, **request.headers(task)},
                    EventId(task.id),
                    request.body,
                    private=private,
                )
                outcome = self._task_outcome(response, attempt, task)
        await self._settle_task_attempt(job, task, event_type, attempt, now, response, outcome)

    def _task_outcome(self, response: WebhookResponse, attempt: int, task: Task) -> DeliveryOutcome:
        if _is_success(response):
            return DeliveryOutcome.DELIVERED
        if response.refused:  # the task fails
            return DeliveryOutcome.GAVE_UP
        next_attempt = TASK_RETRY.next_run(attempt, self._clock.now())
        if (
            _is_temporary(response)
            and next_attempt is not None
            and task.deadline is not None
            and next_attempt < task.deadline
        ):
            return DeliveryOutcome.RETRYING
        return DeliveryOutcome.GAVE_UP

    async def _settle_task_attempt(
        self,
        job: Job,
        task: Task,
        event_type: str,
        attempt: int,
        started: datetime,
        response: WebhookResponse,
        outcome: DeliveryOutcome,
    ) -> None:
        """One transaction: log row (if the webhook is still there), the task (delivered, or
        failed: its node goes on as without an answer), the job. If the task changed at the
        same moment (answered at once), read it again (`JobRunner.storing`)."""

        async def store() -> None:
            now = self._clock.now()
            next_attempt = (
                TASK_RETRY.next_run(attempt, now) if outcome is DeliveryOutcome.RETRYING else None
            )
            async with self._uow() as uow:
                webhook = await uow.webhooks.find(task.webhook_id)
                if webhook is not None:
                    await uow.webhooks.add_delivery(
                        _row(
                            webhook,
                            EventId(task.id),
                            event_type,
                            task.document_id,
                            attempt,
                            started,
                            response,
                            outcome,
                            next_attempt,
                        )
                    )
                current = await uow.tasks.find(task.id)
                if current is not None and current.status is TaskStatus.OPEN:
                    if outcome is DeliveryOutcome.DELIVERED:
                        current.delivered()
                        await uow.tasks.update(current)
                    elif next_attempt is None:
                        name = webhook.name if webhook is not None else str(task.webhook_id)
                        error = response.error or _status_text(response)
                        current.fail(
                            because(ReasonCode.TASK_UNDELIVERED, webhook=name, error=error), now
                        )
                        await end_task(uow, current, now)
                if next_attempt is not None:
                    await uow.jobs.reschedule(
                        job, run_at=next_attempt, error=response.error or _status_text(response)
                    )
                else:
                    await uow.jobs.complete(job, now=now)
                await uow.commit()

        await self._jobs.storing(job, store)

    async def _codes(self, id: WebhookId, document: DocumentId | None) -> tuple[Code, ...]:
        """The codes on the document's pages for a template that writes facts: read from the
        store before the transaction that sends, not within it (as `running.prepare`)."""
        if document is None or self._store is None:
            return ()
        async with self._uow() as uow:
            webhook = await uow.webhooks.find(id)
        template = None if webhook is None else webhook.body_template
        if template is None or "fact" not in template:
            return ()
        return await load_codes(self._store, document) or ()

    def _outcome(self, response: WebhookResponse, attempt: int) -> DeliveryOutcome:
        if _is_success(response):
            return DeliveryOutcome.DELIVERED
        if response.refused:  # not sent, not tried again, not counted against the webhook
            return DeliveryOutcome.DROPPED
        if _is_temporary(response) and attempt < self._policy.max_attempts:
            return DeliveryOutcome.RETRYING
        return DeliveryOutcome.GAVE_UP

    async def _body(
        self,
        uow: UnitOfWork,
        webhook: Webhook,
        event_id: EventId,
        event_type: str,
        occurred_at: datetime,
        document_id: DocumentId | None,
        rule: JsonObject | None = None,
        codes: tuple[Code, ...] = (),
        details: JsonObject | None = None,
    ) -> bytes | WebhookResponse:
        """The body of the request, made with the document as it is now (and `rule`, the rule
        that sends it, `codes`, those on its pages: `_codes`, and `details`, what the event says
        beyond its document); for a template that cannot be rendered into JSON the answer that
        gives up (without sending), naming why."""
        document = None
        if webhook.body is not BodyFormat.THIN and document_id is not None:
            document = await uow.documents.find(document_id)
        match webhook.body:
            case BodyFormat.THIN | BodyFormat.FULL:
                data = (
                    None
                    if document is None
                    else await document_json(
                        await Names.load(uow), document, self._links, zone=self._zone
                    )
                )
                return event_body(
                    event_id=event_id,
                    type=event_type,
                    occurred_at=occurred_at,
                    document_id=document_id,
                    document=data,
                    full=webhook.body is BodyFormat.FULL,
                    rule=rule,
                    details=details,
                )
        assert webhook.body_template is not None
        values = event_values(event_id, event_type, occurred_at, details)
        if document is not None:
            owner = await uow.users.find(webhook.owner_id)
            space = await uow.spaces.get(document.space_id)
            editor = owner is not None and edits_in_reach(owner, document, space)
            values |= await webhook_values(
                await Names.load(uow), document, self._links, codes, zone=self._zone, editor=editor
            )
        elif document_id is not None:
            values["document_id"] = str(document_id)
        if rule is not None:
            values[RULE] = {key: str(value) for key, value in rule.items() if value is not None}
        try:
            return rendered_body(self._templates.render(webhook.body_template, values))
        except MissingValueError as missing:
            error = f"the template writes a missing value: {missing.path}"
        except (ValidationError, ValueError) as invalid:
            error = str(invalid)
        return WebhookResponse(status_code=None, duration_ms=0, error=error)

    async def _send(
        self,
        webhook: Webhook,
        secrets: list[str],
        own: dict[str, str],
        event_id: EventId,
        body: bytes,
        *,
        private: bool,
    ) -> WebhookResponse:
        """`own`: the webhook's own headers; Lekto's (content type, id, timestamp, signature)
        cannot be among them (`validate_header_names`). `private`: the target may be an address
        that is not public."""
        headers = {
            **own,
            "Content-Type": "application/json",
            **signed_headers(secrets, str(event_id), int(self._clock.now().timestamp()), body),
        }
        return await self._sender.send(
            WebhookRequest(
                url=webhook.url,
                headers=headers,
                body=body,
                timeout=self._policy.timeout,
                private=private,
            )
        )

    def _decrypt(self, webhook: Webhook, now: datetime) -> tuple[list[str], dict[str, str]]:
        """The secrets that sign now, and the webhook's own headers with their values."""
        context = secret_context(webhook.id)
        secrets = [
            self._cipher.decrypt(encrypted, context=context).decode("ascii")
            for encrypted in webhook.encrypted_secrets(now)
        ]
        own: dict[str, str] = {}
        if webhook.encrypted_headers is not None:
            values = headers_from_bytes(
                self._cipher.decrypt(webhook.encrypted_headers, context=headers_context(webhook.id))
            )
            own = {name: values[name] for name in webhook.header_names}
        return secrets, own

    # --- result ---------------------------------------------------------------------------------

    async def _settle_attempt(
        self,
        job: Job,
        webhook_id: WebhookId,
        event_id: EventId,
        event_type: str,
        document_id: DocumentId | None,
        attempt: int,
        started: datetime,
        response: WebhookResponse,
        outcome: DeliveryOutcome,
    ) -> None:
        """One transaction: log row, counter of the webhook, job. If the webhook is changed at
        the same moment, read it again and retry (`JobRunner.storing`)."""
        switched_off: bool | None = None
        owner: UserId | None = None

        async def store() -> None:
            nonlocal switched_off, owner
            now = self._clock.now()
            next_attempt = (
                self._retry.next_run(attempt, now) if outcome is DeliveryOutcome.RETRYING else None
            )
            off: bool | None = None
            async with self._uow() as uow:
                webhook = await uow.webhooks.find(webhook_id)
                if webhook is not None:
                    delivery = _row(
                        webhook,
                        event_id,
                        event_type,
                        document_id,
                        attempt,
                        started,
                        response,
                        outcome,
                        next_attempt,
                    )
                    await uow.webhooks.add_delivery(delivery)
                    off = await self._count(uow, webhook, outcome, now)
                    if off is not None:
                        await uow.webhooks.update(webhook)
                    if off:
                        await queue_push(
                            uow,
                            now,
                            [webhook.owner_id],
                            PushKind.WEBHOOK_DISABLED,
                            {"webhook_id": str(webhook.id), "name": webhook.name},
                        )
                if next_attempt is not None:
                    await uow.jobs.reschedule(
                        job, run_at=next_attempt, error=response.error or _status_text(response)
                    )
                else:
                    await uow.jobs.complete(job, now=self._clock.now())
                await uow.commit()
            # Only what was stored counts.
            switched_off, owner = off, None if webhook is None else webhook.owner_id

        await self._jobs.storing(job, store)
        if switched_off:
            log.warning(
                "webhook switched off after repeated failures",
                extra={"webhook_id": str(webhook_id), "owner_id": str(owner)},
            )

    async def _count(
        self, uow: UnitOfWork, webhook: Webhook, outcome: DeliveryOutcome, now: datetime
    ) -> bool | None:
        """Update the failure counter. None: nothing changed; else whether it switched the
        webhook off. Whether it takes tasks is looked up only when the streak reaches the
        limit."""
        match outcome:
            case DeliveryOutcome.DELIVERED:
                if webhook.failed_streak == 0:
                    return None
                webhook.delivered()
                return False
            case DeliveryOutcome.GAVE_UP:
                limit = self._policy.disable_after
                due = webhook.active and webhook.failed_streak + 1 >= limit
                tasks = due and await takes_tasks(uow, webhook)
                return webhook.gave_up(disable_after=limit, now=now, takes_tasks=tasks)
            case _:
                return None


async def takes_tasks(uow: UnitOfWork, webhook: Webhook) -> bool:
    """Whether `webhook` takes tasks: it serves as a model call, or a rule's step asks it (a
    rule not deleted, enabled or not)."""
    if webhook.model_call is not None:
        return True
    rules = await uow.rules.list_for(spaces=None, include_global=True)
    return any(ask.webhook_id == webhook.id for rule in rules for ask in rule.definition.asks)


# --- a rule's request and a task's ---------------------------------------------------------------


async def queue_rule_send(
    uow: UnitOfWork,
    *,
    webhook_id: WebhookId,
    document_id: DocumentId,
    rule: JsonObject,
    now: datetime,
) -> None:
    """Queue the request a rule sends through a webhook (`rules.SendWebhook`) about a document,
    in the unit of work that stores what the rules did: it goes only if that is committed.
    `rule`: its `id` and `name`. The rights are checked again before every attempt."""
    event_id = EventId(new_id())
    delivery = Delivery(webhook_id, event_id, RULE_SEND, now, document_id, rule=rule)
    await uow.jobs.enqueue(
        DELIVER_JOB, delivery.to_json(), run_at=now, dedup_key=f"{webhook_id}:{event_id}"
    )


async def queue_task_delivery(uow: UnitOfWork, task: Task, now: datetime) -> None:
    """Queue the delivery of a task that was just sent (`TaskDesk`), in its unit of work."""
    delivery = Delivery(
        task.webhook_id, EventId(task.id), task.kind.value, now, task.document_id, task_id=task.id
    )
    await uow.jobs.enqueue(DELIVER_JOB, delivery.to_json(), run_at=now, dedup_key=f"task:{task.id}")


@dataclass(frozen=True)
class TaskRequestText:
    """A task's request as it waits, encrypted, until it is delivered: the body, the one-time
    token, where the consumer answers and by when (the headers `lekto-*`)."""

    body: bytes
    token: str
    callback: str
    deadline: str

    def headers(self, task: Task) -> dict[str, str]:
        return {
            TASK_ID_HEADER: str(task.id),
            CALLBACK_HEADER: self.callback,
            TASK_TOKEN_HEADER: self.token,
            DEADLINE_HEADER: self.deadline,
        }

    def encrypt(self, cipher: SecretCipher, task: Task) -> bytes:
        plain = {
            "body": self.body.decode("utf-8"),
            "token": self.token,
            "callback": self.callback,
            "deadline": self.deadline,
        }
        return cipher.encrypt(json.dumps(plain).encode("utf-8"), context=_task_context(task))

    @classmethod
    def decrypt(cls, cipher: SecretCipher, task: Task) -> TaskRequestText:
        """DecryptionError or ValueError if it cannot be read."""
        assert task.encrypted_request is not None
        data = json.loads(cipher.decrypt(task.encrypted_request, context=_task_context(task)))
        return cls(
            body=str(data["body"]).encode("utf-8"),
            token=str(data["token"]),
            callback=str(data["callback"]),
            deadline=str(data["deadline"]),
        )


def _task_context(task: Task) -> bytes:
    return f"task:{task.id}".encode()


# --- rights -------------------------------------------------------------------------------------


async def _owners_who_may_read(
    uow: UnitOfWork, event: DocumentEvent, owners: set[UserId]
) -> set[UserId]:
    """Those of `owners` who are to hear of the event."""
    if isinstance(event, DocumentDeleted | DocumentTrashed):
        return owners & set(event.readers)
    document = await uow.documents.find(event.document_id)
    if document is None:
        return set()
    if isinstance(event, DocumentFiled) and document.lane is None:
        return set()
    space = await uow.spaces.get(document.space_id)
    # A relation: only who has its other document within reach too.
    related = None
    if isinstance(event, DocumentUpdated) and event.related is not None:
        related = await uow.documents.find(event.related)
        if related is None:
            return set()
    reached = edits_in_reach if event.for_editors else in_reach
    allowed: set[UserId] = set()
    for owner in owners:
        user = await uow.users.find(owner)
        if user is None or not reached(user, document, space):
            continue
        if related is None or await may_reach(uow, user, related):
            allowed.add(owner)
    return allowed


# Events about a document out of sight (deleted, in the trash): who hears of them is fixed in
# the event.
_READERS_FIXED = frozenset({DocumentDeleted.type, DocumentTrashed.type})


async def _reason_to_drop(
    uow: UnitOfWork,
    webhook: Webhook,
    event_type: str,
    document_id: DocumentId | None,
    *,
    editors: bool = False,
    asked_in: SpaceId | None = None,
) -> Reason | None:
    """Why the request must not be sent now; None if it may. `editors`: only an editor of the
    document hears of the event. `asked_in`: a rule's ask, made in that space while the document
    is processed (`TaskStep.space_id`); the owner must reach the document there."""
    if not webhook.active:
        return because(ReasonCode.DELIVERY_WEBHOOK_OFF)
    owner = await uow.users.find(webhook.owner_id)
    if owner is None or not owner.active:
        return because(ReasonCode.DELIVERY_OWNER_INACTIVE)
    if event_type in _READERS_FIXED or document_id is None:
        return None  # the readers were fixed with the event
    document = await uow.documents.find(document_id)
    unavailable = because(ReasonCode.DELIVERY_DOCUMENT_UNAVAILABLE)
    if document is None:
        return unavailable
    if event_type in MODEL_CALLS:  # the webhook of a model call sees every document, an admin's
        return None if owner.is_active_admin else because(ReasonCode.DELIVERY_OWNER_NO_ADMIN)
    if asked_in is not None:
        # The chain of spaces has it there; it is stored there only when the run ends.
        document = copy.copy(document)
        document.space_id = asked_in
    if not await may_reach(uow, owner, document, editing=editors):
        return unavailable  # the same reason as for a document that is gone
    return None


def _not_sent(reason: Reason) -> WebhookResponse:
    """The answer of a request Lekto did not send, and why."""
    return WebhookResponse(status_code=None, duration_ms=0, error=reason.text, reason=reason)


# --- answers ------------------------------------------------------------------------------------


def _unusable_secret(webhook_id: WebhookId) -> WebhookResponse:
    """The answer of a request that was not sent: the webhook's secret or header values cannot
    be decrypted."""
    log.error("webhook secret unusable", extra={"webhook_id": str(webhook_id)})
    return _not_sent(because(ReasonCode.DELIVERY_SECRET_UNUSABLE))


def _is_success(response: WebhookResponse) -> bool:
    return response.status_code is not None and 200 <= response.status_code < 300


def _is_temporary(response: WebhookResponse) -> bool:
    status = response.status_code
    return status is None or status >= 500 or status in _RETRY_STATUS


def _status_text(response: WebhookResponse) -> str:
    return f"HTTP {response.status_code}"


def _row(
    webhook: Webhook,
    event_id: EventId,
    event_type: str,
    document_id: DocumentId | None,
    attempt: int,
    started: datetime,
    response: WebhookResponse,
    outcome: DeliveryOutcome,
    next_attempt: datetime | None = None,
) -> WebhookDelivery:
    return WebhookDelivery.record(
        webhook_id=webhook.id,
        event_id=event_id,
        event_type=event_type,
        document_id=document_id,
        attempt=attempt,
        started_at=started,
        duration_ms=response.duration_ms,
        outcome=outcome,
        status_code=response.status_code,
        error=response.error,
        next_attempt_at=next_attempt,
        reason=response.reason,
    )
