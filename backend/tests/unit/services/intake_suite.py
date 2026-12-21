"""The job of an intake channel, held once for both: the worker's start queues every enabled
channel, a paused one is not read, a deleted one's job ends, a run that breaks shows at the
channel and the next tries again, a run whose claim was lost stores nothing, a stopped run leaves
no document without its origin, more than a run takes comes at once, what a rule names pauses it
when it goes, and a document rule sees where a document came from. Setting up a channel's rules
(who may, what a rule names, a rule switched on, the dry run), the fallback person of a channel
and the log of a channel are held here too. `test_mail_intake.py` and `test_folder_intake.py` run
the cases each for its channel (`IntakeSuite`); what only one channel has stays there.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from lekto.adapters.outbound.regex import RegexPatternMatcher
from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import (
    ConcurrencyError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.ids import DocumentId, SpaceId
from lekto.core.domain.intake import Decider
from lekto.core.domain.jobs import JobState, JobStatus
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import Condition, RuleScope
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
from lekto.core.ports.repository import PAGE_LIMIT
from lekto.core.services._channel import LEASE, MAX_PER_RUN
from lekto.core.services._push_queue import PUSH_JOB
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.rules.management import RuleService
from lekto.core.services.rules.nodes import ApplyRulesNode
from tests.builders import TEMPLATES, drain, incoming
from tests.unit.services.rules_support import ZONE, add_tags, all_of, definition
from tests.unit.services.support import World


class IntakeSuite:
    """The cases of a channel's job. An heir gives the channel: how to set one up, put something
    in it to read, run its service, and what its records, status and reasons are."""

    kind: str  # the kind of the channel's job
    lease = LEASE  # how long a run holds its job
    max_per_run = MAX_PER_RUN  # how many things a run takes at most
    origin_repository: Any  # the memory repository of the channel's origins (a class)
    rule_repository: Any  # the memory repository of the channel's rules (a class)
    record_repository: Any  # the memory repository of the channel's log (a class)
    fallback_takes_waiting: bool  # whether the fallback takes a thing that waits for a rule
    run_failed: ReasonCode  # why a run that broke failed
    space_unreachable: ReasonCode  # why a rule whose space is out of reach is paused
    person_gone: ReasonCode  # why a rule whose person is gone is paused

    # --- the channel ----------------------------------------------------------------------------

    async def setup(self, world: World, *, everything: bool = True) -> tuple[User, User, Any]:
        """An admin, a person and a channel whose fallback takes everything for the person, or
        nothing."""
        raise NotImplementedError

    async def another(self, world: World, admin: User, *, enabled: bool) -> Any:
        """A second channel, set up by `admin`."""
        raise NotImplementedError

    def key(self, channel: Any) -> str:
        """The dedup key of the channel's one job."""
        raise NotImplementedError

    async def pause(self, world: World, admin: User, channel: Any) -> None:
        raise NotImplementedError

    async def delete(self, world: World, admin: User, channel: Any) -> None:
        raise NotImplementedError

    async def read_now(self, world: World, admin: User, channel: Any) -> None:
        """Ask for the channel's run at once."""
        raise NotImplementedError

    def service(self, world: World, pipeline: PipelineService | None = None) -> Any:
        raise NotImplementedError

    def drop(self, world: World, number: int = 0) -> str:
        """Put one thing into the channel that makes one document; its document's file name."""
        raise NotImplementedError

    def drop_several(self, world: World) -> int:
        """Put into the channel what makes more than one document; how many."""
        raise NotImplementedError

    def drop_for_the_rule(self, world: World) -> None:
        """Put into the channel a thing that the conditions of `document_rule` hold for."""
        raise NotImplementedError

    def document_rule(self, channel: Any) -> list[Condition]:
        """The conditions of a document rule on where a document came from."""
        raise NotImplementedError

    async def ready(self, world: World, service: Any) -> None:
        """Bring what was put into the channel to where the next run takes it."""
        raise NotImplementedError

    async def rule(
        self,
        world: World,
        admin: User,
        channel: Any,
        person: User,
        name: str,
        space: SpaceId | None,
    ) -> None:
        """A rule of the channel that takes everything for `person` into `space`."""
        raise NotImplementedError

    async def rules(self, world: World, admin: User) -> list[Any]:
        raise NotImplementedError

    async def delete_rule(self, world: World, admin: User, rule: Any) -> None:
        raise NotImplementedError

    def rule_service(self, world: World) -> Any:
        """The service of the channel's rules."""
        raise NotImplementedError

    async def make_rule(
        self, world: World, actor: User, channel: Any, person: User, **changes: Any
    ) -> Any:
        """A rule of the channel `actor` makes for `person`, with `changes` (name, priority,
        space_id, enabled)."""
        raise NotImplementedError

    async def change_rule(self, world: World, actor: User, rule: Any, **changes: Any) -> Any:
        raise NotImplementedError

    async def dry_run(
        self, world: World, actor: User, channel: Any, person: User, **changes: Any
    ) -> list[Any]:
        """A dry run of a rule for `person` with `changes`, and `rule`, the stored one it stands
        in for."""
        raise NotImplementedError

    def never(self) -> Any:
        """Conditions of a rule that hold for nothing put into the channel."""
        raise NotImplementedError

    def only(self, *numbers: int) -> Any:
        """Conditions of a rule that hold for what `drop` put into the channel under one of
        `numbers`, and for nothing else."""
        raise NotImplementedError

    async def fallback_for(self, world: World, admin: User, channel: Any, person: User) -> None:
        """Let the channel's fallback take everything for `person`."""
        raise NotImplementedError

    async def another_for(self, world: World, admin: User, person: User) -> Any:
        """A second channel whose fallback takes everything for `person`."""
        raise NotImplementedError

    async def log(self, world: World, actor: User, channel: Any, **filters: Any) -> Any:
        """A page of the channel's log (`outcomes`, `rule`, `offset`, `limit`)."""
        raise NotImplementedError

    def entries(self, page: Any) -> list[Any]:
        """The entries of a page of the log."""
        raise NotImplementedError

    def documents(self, entry: Any) -> list[DocumentId]:
        """The documents an entry of the log shows."""
        raise NotImplementedError

    async def summary(self, world: World, actor: User, channel: Any, **filters: Any) -> Any:
        raise NotImplementedError

    def outcome(self, value: str) -> Any:
        """The channel's outcome of `value`."""
        raise NotImplementedError

    async def status(self, world: World, channel: Any) -> Any:
        raise NotImplementedError

    def taken(self, status: Any) -> int:
        """How many things the channel's runs took, as its status counts them."""
        raise NotImplementedError

    async def outcomes(self, world: World, channel: Any) -> list[str]:
        """The outcomes of the channel's records."""
        raise NotImplementedError

    async def origin(self, world: World, document: DocumentId) -> Any:
        raise NotImplementedError

    # --- helpers --------------------------------------------------------------------------------

    async def read(self, world: World, service: Any) -> None:
        await self.ready(world, service)
        await drain(service)

    async def queued(self, world: World, *states: JobState) -> list[Any]:
        async with world.uow() as uow:
            return await uow.jobs.find(
                now=world.clock.now(),
                states=list(states or (JobState.DUE, JobState.PLANNED)),
                kind=self.kind,
                limit=5,
            )

    # --- the cases ------------------------------------------------------------------------------

    async def test_the_worker_start_queues_the_job_of_every_enabled_channel(
        self, world: World
    ) -> None:
        admin, _, channel = await self.setup(world)
        paused = await self.another(world, admin, enabled=False)
        service = self.service(world)
        await self.read(world, service)  # the next run is queued after the interval
        async with world.uow() as uow:  # a worker that died took the queued job with it
            world.clock.advance(channel.interval)
            job = await uow.jobs.claim(now=world.clock.now(), lease=self.lease, kinds=[self.kind])
            assert job is not None
            await uow.jobs.complete(job, now=world.clock.now())
            await uow.commit()
        assert await self.queued(world) == []
        await service.schedule()
        queued = await self.queued(world)
        assert [job.dedup_key for job in queued] == [self.key(channel)]  # not the paused one
        assert paused.enabled is False

    async def test_a_paused_channel_is_not_read(self, world: World) -> None:
        admin, person, channel = await self.setup(world)
        service = self.service(world)
        self.drop(world)
        await self.pause(world, admin, channel)

        await self.read(world, service)

        assert await world.visible(person.id) == []
        assert (await self.status(world, channel)).last_attempt_at is None  # no run at all
        assert await self.queued(world, JobState.PLANNED) == []
        with pytest.raises(ValidationError):
            await self.read_now(world, admin, channel)

    async def test_the_job_of_a_deleted_channel_ends(self, world: World) -> None:
        admin, _, channel = await self.setup(world)
        await self.delete(world, admin, channel)
        service = self.service(world)
        world.clock.advance(channel.interval)
        assert await service.run_next_job()  # ran and ended
        assert await self.queued(world) == []

    async def test_a_run_that_breaks_shows_at_the_channel_and_the_next_tries_again(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An error the run does not expect (the database gone for a moment) ends it with the
        error at the channel; the job does not stay running, and the next run takes the thing."""
        _, person, channel = await self.setup(world)
        service = self.service(world)
        name = self.drop(world)
        add = self.origin_repository.add

        async def fails(self: Any, origin: Any) -> None:
            raise RuntimeError("the database went away")

        monkeypatch.setattr(self.origin_repository, "add", fails)
        await self.read(world, service)
        status = await self.status(world, channel)
        assert status.error is not None
        assert status.error.code is self.run_failed
        assert await self.queued(world, JobState.RUNNING) == []
        planned = await self.queued(world, JobState.PLANNED)
        assert [job.dedup_key for job in planned] == [self.key(channel)]

        monkeypatch.setattr(self.origin_repository, "add", add)
        world.clock.advance(channel.interval)
        await self.read(world, service)
        names = [document.original_filename for document in await world.visible(person.id)]
        assert names == [name]

    async def test_a_channel_that_fails_again_tells_nobody_again(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Who holds `manage:intake` hears of a channel that fails after it worked, not of every
        run that fails again."""
        _, _, channel = await self.setup(world)
        service = self.service(world)
        self.drop(world)

        async def fails(self: Any, origin: Any) -> None:
            raise RuntimeError("the database went away")

        def pushes() -> list[Any]:
            return [job for job in world.database.jobs.values() if job.kind == PUSH_JOB]

        monkeypatch.setattr(self.origin_repository, "add", fails)
        await self.read(world, service)
        assert pushes() != []
        for job in pushes():  # sent
            del world.database.jobs[job.id]
        world.clock.advance(channel.interval)
        await self.read(world, service)

        status = await self.status(world, channel)
        assert status.error is not None
        assert status.error.code is self.run_failed
        assert pushes() == []

    async def test_a_run_whose_claim_was_lost_stores_nothing(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Another worker took the job after its lease ran out: what this one found is not
        stored at the channel, and no ConcurrencyError reaches the worker's loop."""
        _, _, channel = await self.setup(world)
        service = self.service(world)
        self.drop(world)
        await self.ready(world, service)
        receive = PipelineService.receive
        lease, kind = self.lease, self.kind
        taken: list[Any] = []

        async def overtaken(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
            if not taken:
                async with world.uow() as uow:
                    world.clock.advance(2 * lease)
                    taken.append(
                        await uow.jobs.claim(now=world.clock.now(), lease=lease, kinds=[kind])
                    )
                    await uow.commit()
            return await receive(self, *args, **kwargs)

        monkeypatch.setattr(PipelineService, "receive", overtaken)
        before = await self.status(world, channel)
        assert await service.run_next_job()  # ran, and left the job to the other worker
        assert taken and taken[0] is not None
        async with world.uow() as uow:
            job = await uow.jobs.get(taken[0].id)
        assert job.status is JobStatus.RUNNING  # still the other worker's, not completed here
        assert await self.status(world, channel) == before

    async def test_a_stopped_run_leaves_no_document_without_its_origin(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The worker stops after the first document: the next run takes the rest, and each
        thing becomes its documents once."""
        _, person, channel = await self.setup(world)
        service = self.service(world)
        expected = self.drop_several(world)
        receive = PipelineService.receive
        calls = 0

        async def stops_at_the_second(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise asyncio.CancelledError("the worker stopped")
            return await receive(self, *args, **kwargs)

        monkeypatch.setattr(PipelineService, "receive", stops_at_the_second)
        with pytest.raises(asyncio.CancelledError, match="stopped"):
            await self.read(world, service)
        (first,) = await world.visible(person.id)
        assert await self.origin(world, first.id) is not None

        monkeypatch.setattr(PipelineService, "receive", receive)
        world.clock.advance(self.lease)  # the stopped run's job comes again
        await self.read(world, service)

        documents = await world.visible(person.id)
        assert len(documents) == expected
        assert all([await self.origin(world, document.id) for document in documents])
        assert set(await self.outcomes(world, channel)) == {"taken"}

    async def test_a_document_a_stopped_run_made_is_its_things_own(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The worker stops after a document was made and before its thing was recorded: the
        next run records the thing as taken with that document, not as one Lekto had before."""
        _, person, channel = await self.setup(world)
        service = self.service(world)
        self.drop(world)
        receive = PipelineService.receive

        async def stops_after(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
            await receive(self, *args, **kwargs)
            raise asyncio.CancelledError("the worker stopped")

        monkeypatch.setattr(PipelineService, "receive", stops_after)
        with pytest.raises(asyncio.CancelledError, match="stopped"):
            await self.read(world, service)
        (made,) = await world.visible(person.id)
        assert await self.outcomes(world, channel) == []

        monkeypatch.setattr(PipelineService, "receive", receive)
        world.clock.advance(self.lease)  # the stopped run's job comes again
        await self.read(world, service)

        assert [document.id for document in await world.visible(person.id)] == [made.id]
        assert await self.outcomes(world, channel) == ["taken"]

    async def test_more_than_a_run_takes_comes_in_the_next_run_at_once(self, world: World) -> None:
        _, person, channel = await self.setup(world)
        for number in range(self.max_per_run + 5):
            self.drop(world, number)
        service = self.service(world)
        await self.ready(world, service)
        assert await service.run_next_job()
        assert len(await world.visible(person.id)) == self.max_per_run
        (job,) = await self.queued(world, JobState.DUE)
        assert job.run_at == world.clock.now()  # the rest at once, not after the interval
        assert await service.run_next_job()
        assert len(await world.visible(person.id)) == self.max_per_run + 5
        assert self.taken(await self.status(world, channel)) == self.max_per_run + 5

    async def test_a_channel_paused_during_its_run_gets_no_next_run(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run that ends at a channel switched off meanwhile queues none."""
        admin, person, channel = await self.setup(world)
        service = self.service(world)
        self.drop(world)
        await self.ready(world, service)
        receive = PipelineService.receive
        suite = self

        async def pauses_while_reading(
            self: PipelineService, *args: Any, **kwargs: Any
        ) -> Document:
            await suite.pause(world, admin, channel)
            return await receive(self, *args, **kwargs)

        monkeypatch.setattr(PipelineService, "receive", pauses_while_reading)
        await drain(service)

        assert len(await world.visible(person.id)) == 1  # the run itself went on
        assert await self.queued(world) == []

    async def test_things_left_over_wait_for_the_interval_when_the_run_failed(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With more than a run takes, the next comes at once, not after a run that ended in an
        error."""
        _, _, channel = await self.setup(world)
        for number in range(self.max_per_run + 5):
            self.drop(world, number)
        service = self.service(world)
        await self.ready(world, service)
        read = service._read

        async def breaks_at_the_end(*args: Any) -> None:
            await read(*args)
            raise RuntimeError("the database went away")

        monkeypatch.setattr(service, "_read", breaks_at_the_end)
        assert await service.run_next_job()

        status = await self.status(world, channel)
        assert status.error is not None
        assert status.error.code is self.run_failed
        assert await self.queued(world, JobState.DUE) == []
        (job,) = await self.queued(world, JobState.PLANNED)
        assert job.run_at == world.clock.now() + channel.interval

    async def test_a_deactivated_fallback_person_takes_nothing(self, world: World) -> None:
        admin, person, channel = await self.setup(world)
        await world.users.update(Actor(admin.id), person.id, active=False)
        self.drop(world)
        await self.read(world, self.service(world))
        assert await self.outcomes(world, channel) == ["no_rule"]

    async def test_deleting_what_a_rule_names_pauses_it_at_once(self, world: World) -> None:
        """Without a thing coming in: a deleted space or person, or a deactivated person, pauses
        the rules that name them in the same transaction."""
        admin, person, channel = await self.setup(world)
        leaving, gone = await world.user(), await world.user()
        household = await world.spaces.create(
            Actor(admin.id),
            "Haushalt",
            members={person.id: SpaceRole.EDIT, admin.id: SpaceRole.EDIT},
        )
        for name, user, space in (
            ("Space", person, household.id),
            ("Inaktiv", leaving, None),
            ("Gelöscht", gone, None),
            ("Bleibt", person, None),
        ):
            await self.rule(world, admin, channel, user, name, space)
        await world.spaces.delete(Actor(admin.id), household.id)
        await world.users.update(Actor(admin.id), leaving.id, active=False)
        await world.users.delete_user(Actor(admin.id), gone.id)

        reasons = {
            rule.name: (rule.enabled, rule.disabled_reason and rule.disabled_reason.code)
            for rule in await self.rules(world, admin)
        }
        assert reasons == {
            "Space": (False, self.space_unreachable),
            "Inaktiv": (False, self.person_gone),
            "Gelöscht": (False, self.person_gone),
            "Bleibt": (True, None),
        }

    async def test_a_document_rule_looks_at_where_a_document_came_from(self, world: World) -> None:
        admin, person, channel = await self.setup(world)
        tag = await world.master_data.create_tag(Actor(admin.id), "Eingang")
        matcher = RegexPatternMatcher(0.2)
        rules = RuleService(world.uow, world.clock, TEMPLATES, matcher, zone=ZONE, language="en")
        await rules.create(
            Actor(admin.id),
            RuleScope.GLOBAL,
            definition("Eingang", all_of(*self.document_rule(channel)), add_tags(tag.id)),
        )
        step = ApplyRulesNode(
            world.uow,
            world.object_store,
            matcher,
            TEMPLATES,
            max_text=200_000,
            pipeline_version="test",
            zone=UTC_ZONE,
        )
        pipeline = world.pipeline({Node.APPLY_RULES: step})
        uploaded = await pipeline.receive(
            Actor(person.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
        )
        self.drop_for_the_rule(world)
        await self.read(world, self.service(world, pipeline))
        await world.drain(pipeline)
        by_channel = {document.channel: document for document in await world.visible(person.id)}
        (came,) = [channel for channel in by_channel if channel is not Channel.API]
        assert tag.id in by_channel[came].tag_ids
        assert tag.id not in by_channel[Channel.API].tag_ids
        assert uploaded.id == by_channel[Channel.API].id

    async def test_a_run_holds_its_job_for_the_lease(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both channels' runs hold their job for the same lease, and take as many things."""
        assert timedelta(minutes=30) == LEASE
        assert MAX_PER_RUN == 50
        await self.setup(world)
        service = self.service(world)
        self.drop(world)
        await self.ready(world, service)
        receive = PipelineService.receive
        kind = self.kind
        held: list[Any] = []

        async def looks(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
            async with world.uow() as uow:
                (job,) = await uow.jobs.find(
                    now=world.clock.now(), states=[JobState.RUNNING], kind=kind, limit=5
                )
            held.append(job.locked_until)
            return await receive(self, *args, **kwargs)

        monkeypatch.setattr(PipelineService, "receive", looks)
        started = world.clock.now()
        assert await service.run_next_job()
        assert held == [started + LEASE]

    async def test_reading_now_brings_the_next_run_forward(self, world: World) -> None:
        admin, person, channel = await self.setup(world)
        service = self.service(world)
        await self.read(world, service)  # the next run waits for the interval
        name = self.drop(world)
        await self.ready(world, service)
        await drain(service)
        assert await world.visible(person.id) == []

        await self.read_now(world, admin, channel)
        await drain(service)
        await self.ready(world, service)  # a file stands still at the run after
        await drain(service)

        names = [document.original_filename for document in await world.visible(person.id)]
        assert names == [name]

    async def test_a_rule_deleted_during_a_run_takes_nothing_more(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run asks the channel's rules anew for each thing: a rule deleted after the first
        thing takes the next no more."""
        admin, person, channel = await self.setup(world, everything=False)
        await self.rule(world, admin, channel, person, "Alles", None)
        (rule,) = await self.rules(world, admin)
        service = self.service(world)
        self.drop(world, 0)
        self.drop(world, 1)
        await self.ready(world, service)
        receive = PipelineService.receive
        suite = self

        async def deletes_after(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
            document = await receive(self, *args, **kwargs)
            if await suite.rules(world, admin):
                await suite.delete_rule(world, admin, rule)
            return document

        monkeypatch.setattr(PipelineService, "receive", deletes_after)
        await drain(service)

        assert len(await world.visible(person.id)) == 1
        assert sorted(await self.outcomes(world, channel)) == ["no_rule", "taken"]

    async def test_pausing_a_rule_tries_again_while_it_changed_meanwhile(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A rule whose person is gone at the run is paused, again while the rule changed
        meanwhile, as often as a job stores its result (`_jobs.STORE_ATTEMPTS`)."""
        admin, person, channel = await self.setup(world)
        await self.rule(world, admin, channel, person, "Alles", None)
        async with world.uow() as uow:  # gone without the rule being paused at once
            await uow.users.update(replace(await uow.users.get(person.id), active=False))
            await uow.commit()
        update = self.rule_repository.update
        refused = 0

        async def changed_meanwhile(self: Any, rule: Any) -> None:
            nonlocal refused
            if refused < 7:
                refused += 1
                raise ConcurrencyError("the rule changed meanwhile")
            await update(self, rule)

        monkeypatch.setattr(self.rule_repository, "update", changed_meanwhile)
        self.drop(world)
        await self.read(world, self.service(world))

        assert (await self.status(world, channel)).error is None
        (rule,) = await self.rules(world, admin)
        assert rule.enabled is False
        assert rule.disabled_reason is not None
        assert rule.disabled_reason.code is self.person_gone
        assert await self.outcomes(world, channel) == ["no_rule"]

    async def test_a_rule_switched_off_during_a_run_keeps_its_own_state(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A rule whose person is gone is paused with the reason, unless it was switched off
        meanwhile: then it stays as it was."""
        admin, person, channel = await self.setup(world, everything=False)
        await self.rule(world, admin, channel, person, "Alles", None)
        async with world.uow() as uow:  # gone without the rule being paused at once
            await uow.users.update(replace(await uow.users.get(person.id), active=False))
            await uow.commit()
        find = self.rule_repository.find

        async def switched_off_meanwhile(self: Any, id: Any) -> Any:
            found = await find(self, id)
            if found is not None:
                found.enabled = False  # the rule as it stands when the run comes to pause it
            return found

        monkeypatch.setattr(self.rule_repository, "find", switched_off_meanwhile)
        self.drop(world)
        await self.read(world, self.service(world))

        (rule,) = await self.rules(world, admin)
        assert rule.disabled_reason is None

    async def test_only_who_manages_the_intake_sets_up_rules(self, world: World) -> None:
        admin, person, channel = await self.setup(world)
        user = await world.user()
        rules = self.rule_service(world)
        with pytest.raises(PermissionDeniedError):
            await rules.list_rules(Actor(user.id))
        with pytest.raises(PermissionDeniedError):
            await self.make_rule(world, user, channel, person)
        with pytest.raises(PermissionDeniedError):
            await self.dry_run(world, user, channel, person)

        made = await self.make_rule(world, admin, channel, person, name="Alles")
        assert (await rules.get(Actor(admin.id), made.id)).name == "Alles"
        with pytest.raises(PermissionDeniedError):
            await rules.get(Actor(user.id), made.id)
        changed = await self.change_rule(world, admin, made, priority=7)
        assert changed.priority == 7
        assert [item.id for item in await rules.list_rules(Actor(admin.id))] == [made.id]
        with pytest.raises(PermissionDeniedError):
            await rules.delete(Actor(user.id), made.id)
        await rules.delete(Actor(admin.id), made.id)
        assert await rules.list_rules(Actor(admin.id)) == []
        with pytest.raises(NotFoundError):
            await rules.get(Actor(admin.id), made.id)

    async def test_a_rule_needs_a_channel_that_exists(self, world: World) -> None:
        admin, person, _ = await self.setup(world)
        gone = SimpleNamespace(id=uuid4())
        with pytest.raises(NotFoundError):
            await self.make_rule(world, admin, gone, person, enabled=False)
        assert await self.rules(world, admin) == []

    async def test_a_rule_takes_only_for_an_active_person_into_a_space_they_file_into(
        self, world: World
    ) -> None:
        admin, person, channel = await self.setup(world)
        other = await world.user()
        theirs = await world.spaces.create(Actor(other.id), "Fremd")
        with pytest.raises(ValidationError, match="space_id: a space the person files into"):
            await self.make_rule(world, admin, channel, person, space_id=theirs.id)
        made = await self.make_rule(world, admin, channel, person, name="Alles")
        with pytest.raises(ValidationError, match="space_id: a space the person files into"):
            await self.change_rule(world, admin, made, space_id=theirs.id)
        await world.users.update(Actor(admin.id), other.id, active=False)
        with pytest.raises(ValidationError, match="user_id: no such active user"):
            await self.make_rule(world, admin, channel, other)

    async def test_a_rule_switched_on_brings_the_next_run_forward(self, world: World) -> None:
        """It takes what waits for a rule at once; not for a paused channel."""
        admin, person, channel = await self.setup(world, everything=False)
        service = self.service(world)
        await self.read(world, service)  # the next run after the interval
        assert await self.queued(world, JobState.DUE) == []

        off = await self.make_rule(world, admin, channel, person, name="Aus", enabled=False)
        assert await self.queued(world, JobState.DUE) == []
        await self.change_rule(world, admin, off, enabled=True)
        (due,) = await self.queued(world, JobState.DUE)
        assert due.run_at == world.clock.now()
        await drain(service)
        assert await self.queued(world, JobState.DUE) == []

        await self.make_rule(world, admin, channel, person, name="Neu")
        (due,) = await self.queued(world, JobState.DUE)
        assert due.run_at == world.clock.now()
        await drain(service)
        await self.change_rule(world, admin, off, name="An")  # on before: no run for it
        assert await self.queued(world, JobState.DUE) == []

        await self.pause(world, admin, channel)
        await self.change_rule(world, admin, off, enabled=False)
        await self.change_rule(world, admin, off, enabled=True)
        assert await self.queued(world, JobState.DUE) == []

    async def test_a_page_of_the_log_holds_at_most_the_page_limit(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        admin, _, channel = await self.setup(world)
        self.drop(world)
        await self.read(world, self.service(world))
        page = self.record_repository.page
        asked: list[int] = []

        async def seen(self: Any, *args: Any, **kwargs: Any) -> Any:
            asked.append(kwargs["limit"])
            return await page(self, *args, **kwargs)

        monkeypatch.setattr(self.record_repository, "page", seen)

        await self.log(world, admin, channel, limit=PAGE_LIMIT + 50)

        assert asked == [PAGE_LIMIT]

    async def test_the_things_waiting_for_a_rule_are_listed_by_rule_in_the_order_of_the_rules(
        self, world: World
    ) -> None:
        admin, person, channel = await self.setup(world, everything=False)
        for number in range(3):
            self.drop(world, number)
        await self.read(world, self.service(world))
        first = await self.make_rule(
            world, admin, channel, person, name="Zuerst", priority=2, conditions=self.only(1, 2)
        )
        second = await self.make_rule(
            world, admin, channel, person, name="Danach", priority=1, conditions=self.only(0)
        )

        summary = await self.summary(world, admin, channel)

        assert [(item.id, count) for item, count in summary.waiting] == [
            (first.id, 2),
            (second.id, 1),
        ]

    async def test_a_dry_run_shows_who_would_decide_and_stands_in_for_a_stored_rule(
        self, world: World
    ) -> None:
        admin, person, channel = await self.setup(world, everything=False)
        self.drop(world)
        await self.read(world, self.service(world))  # waits for a rule
        stored = await self.make_rule(world, admin, channel, person, name="Vorher", priority=5)

        (item,) = await self.dry_run(world, admin, channel, person, name="Neu", priority=1)
        assert (item.matches, item.decider, item.rule, item.rule_id, item.waiting) == (
            True,
            Decider.OTHER,
            "Vorher",
            stored.id,
            True,
        )
        (edited,) = await self.dry_run(
            world, admin, channel, person, name="Neu", priority=1, rule=stored.id
        )
        assert (edited.decider, edited.rule, edited.rule_id) == (Decider.RULE, None, None)

    async def test_a_dry_run_lists_the_latest_thing_first_as_the_log_does(
        self, world: World
    ) -> None:
        admin, person, channel = await self.setup(world, everything=False)
        service = self.service(world)
        self.drop(world, 0)
        await self.read(world, service)
        world.clock.advance(channel.interval)
        self.drop(world, 1)
        await self.read(world, service)

        items = await self.dry_run(world, admin, channel, person, name="Neu")

        shown = [entry.record.id for entry in self.entries(await self.log(world, admin, channel))]
        assert len(shown) == 2
        assert [item.record.id for item in items] == shown

    async def test_the_fallback_takes_only_for_an_active_person(self, world: World) -> None:
        admin, _, _ = await self.setup(world)
        gone = await world.user()
        await world.users.update(Actor(admin.id), gone.id, active=False)
        with pytest.raises(ValidationError, match="fallback_user_id: no such active user"):
            await self.another_for(world, admin, gone)

    async def test_the_log_shows_each_thing_its_documents_and_the_rule_that_waits(
        self, world: World
    ) -> None:
        admin, person, channel = await self.setup(world, everything=False)
        service = self.service(world)
        self.drop(world, 0)
        self.drop(world, 1)
        await self.read(world, service)
        off = await self.make_rule(world, admin, channel, person, name="Aus", enabled=False)
        rule = await self.make_rule(world, admin, channel, person, name="Post")
        no_rule, taken = self.outcome("no_rule"), self.outcome("taken")

        summary = await self.summary(world, admin, channel)
        assert summary.counts == {no_rule: 2}
        assert [item.name for item in summary.rules] == ["Aus", "Post"]
        assert [(item.id, count) for item, count in summary.waiting] == [(rule.id, 2)]
        page = await self.log(world, admin, channel)
        assert page.total == 2
        assert [entry.next_rule and entry.next_rule.id for entry in self.entries(page)] == [
            rule.id,
            rule.id,
        ]
        for limit, offset, shown in ((1, 0, 1), (0, 0, 1), (5, -3, 2), (1, -1, 1), (5, 1, 1)):
            page = await self.log(world, admin, channel, limit=limit, offset=offset)
            assert (len(self.entries(page)), page.total) == (shown, 2)
        assert (await self.log(world, admin, channel, outcomes=[taken])).total == 0
        assert (await self.log(world, admin, channel, outcomes=[])).total == 2  # every outcome
        with pytest.raises(PermissionDeniedError):
            await self.log(world, person, channel)
        with pytest.raises(PermissionDeniedError):
            await self.summary(world, person, channel)

        await drain(service)  # the rule takes what waits

        page = await self.log(world, admin, channel, outcomes=[taken])
        assert page.total == 2
        made = {document.id for document in await world.visible(person.id)}
        assert {item for entry in self.entries(page) for item in self.documents(entry)} == made
        assert all(entry.next_rule is None for entry in self.entries(page))
        assert (await self.log(world, admin, channel, rule=off.id)).total == 0
        by_rule = await self.summary(world, admin, channel, rule=rule.id)
        assert (by_rule.counts, by_rule.waiting) == ({taken: 2}, ())

    async def test_a_dry_run_shows_the_fallback_where_it_takes_what_waits(
        self, world: World
    ) -> None:
        """A thing that waits for a rule: the folder's fallback takes it at the next run, a
        mailbox's never."""
        admin, person, channel = await self.setup(world, everything=False)
        self.drop(world)
        await self.read(world, self.service(world))  # waits for a rule
        await self.fallback_for(world, admin, channel, person)

        (item,) = await self.dry_run(world, admin, channel, person, conditions=self.never())

        expected = Decider.FALLBACK if self.fallback_takes_waiting else Decider.NOTHING
        assert (item.matches, item.decider, item.waiting) == (False, expected, True)
