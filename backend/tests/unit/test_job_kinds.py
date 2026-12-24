"""Every service runs the kinds of jobs it names (`job_kinds`, by which the worker wakes it),
and no other; under the full configuration each names some.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

from collections.abc import Sequence
from dataclasses import fields
from typing import Any

import pytest

from lekto.adapters.inbound.services import Services
from lekto.composition.container import build_services
from lekto.core.domain.jobs import JobKind
from lekto.core.services._jobs import JobRunner
from tests.builders import released_container


async def test_every_service_runs_the_kinds_it_names(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    async def run_next(self: JobRunner, kinds: Sequence[str], *args: Any) -> bool:
        asked.extend(kinds)
        return False

    monkeypatch.setattr(JobRunner, "run_next", run_next)
    services = build_services(released_container(monkeypatch))
    named = 0
    for field in fields(services):
        service = getattr(services, field.name)
        kinds = getattr(service, "job_kinds", None)
        if kinds is None:
            continue
        named += 1
        asked.clear()
        assert not await service.run_next_job()
        assert sorted(asked) == sorted(kinds), field.name
    assert named >= 10  # the services are found


def running(services: Services) -> dict[str, tuple[str, ...]]:
    """The kinds of jobs each service that runs jobs names, by its field."""
    return {
        field.name: tuple(getattr(services, field.name).job_kinds)
        for field in fields(services)
        if hasattr(getattr(services, field.name), "job_kinds")
    }


def test_under_the_full_configuration_every_service_that_runs_jobs_names_some(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A service that names none without a release feed or a release version, as the look for
    updates, names its kinds once both are given."""
    full = running(build_services(released_container(monkeypatch)))
    assert len(full) >= 10
    assert [name for name, kinds in full.items() if not kinds] == []


def test_every_kind_of_job_is_run_by_one_service(monkeypatch: pytest.MonkeyPatch) -> None:
    named = running(build_services(released_container(monkeypatch))).values()
    assert sorted(kind for kinds in named for kind in kinds) == sorted(JobKind)
