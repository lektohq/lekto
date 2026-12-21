"""The job of an intake channel, held once for both: the worker's start queues every enabled
channel, a paused one is not read, a deleted one's job ends, a run that breaks shows at the
channel and the next tries again, a run whose claim was lost stores nothing, a stopped run leaves
no document without its origin, more than a run takes comes at once, what a rule names pauses it
when it goes, and a document rule sees where a document came from. `test_mail_intake.py` and
`test_folder_intake.py` run the cases each for its channel (`IntakeSuite`); what only one channel
has stays there.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.adapters.outbound.regex import RegexPatternMatcher
from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import ConcurrencyError, ValidationError
from lekto.core.domain.ids import DocumentId, SpaceId
from lekto.core.domain.jobs import JobState, JobStatus
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import Condition, RuleScope
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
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

    async def test_a_rule_switched_off_during_a_run_takes_nothing_more(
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
