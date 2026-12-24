"""`/jobs`: the background jobs, for the page "System"."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.jobs import (
    JobDurationsOut,
    JobOut,
    JobPageOut,
    JobsSummaryOut,
)
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.ids import JobId
from lekto.core.domain.jobs import OPEN_STATES, JobState
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.repository import PAGE_SIZE
from lekto.core.services.jobs import JOBS_PAGE_LIMIT

MAX_JOB_KIND = 100
"""Characters of a job kind to filter by (`kind`, as `contacts.logo`)."""
SYSTEM_AREA = area(TokenRight.SYSTEM_READ, TokenRight.SYSTEM_WRITE)
router = APIRouter(route_class=SYSTEM_AREA, prefix="/jobs", tags=["jobs"], dependencies=PROTECTED)

WHO = (
    "Every user sees the jobs; a job names a document only to those who may read it, and its "
    "error only to who may retry it (`manage:system`)."
)


@router.get(
    "/summary",
    summary="Jobs by kind and state",
    description=(
        "How many jobs of each kind are running, due, planned, failed and done (failed and "
        "done ones within the retention period, `LEKTO_CLEANUP_RETENTION`), and when a worker last "
        "claimed one. Cheap enough to ask every few seconds."
    ),
    response_model=JobsSummaryOut,
    responses=problem_responses(401),
)
async def summary(user: CurrentUser, context: Context) -> JobsSummaryOut:
    return JobsSummaryOut.of(await context.services.jobs.summary(user))


@router.get(
    "",
    summary="List jobs",
    description=(
        "The jobs in the given states (without `state`: the open ones, running, due and "
        "planned), of one kind if given: running ones first, longest running first; then due "
        "and planned ones by when they are due; then failed and done ones, latest first. " + WHO
    ),
    response_model=JobPageOut,
    responses=problem_responses(401, 422),
)
async def list_jobs(
    user: CurrentUser,
    context: Context,
    state: Annotated[list[JobState] | None, Query(description="Repeat for several.")] = None,
    kind: Annotated[str | None, Query(max_length=MAX_JOB_KIND)] = None,
    offset: Annotated[int, Query(ge=0, le=MAX_POSITION)] = 0,
    limit: Annotated[int, Query(ge=1, le=JOBS_PAGE_LIMIT)] = PAGE_SIZE,
) -> JobPageOut:
    page = await context.services.jobs.list(
        user,
        states=frozenset(state) if state else OPEN_STATES,
        kind=kind,
        offset=offset,
        limit=limit,
    )
    return JobPageOut.of(page, offset)


@router.get(
    "/durations",
    summary="How long jobs wait and run",
    description=(
        "For each kind, how long its jobs done within the retention period waited (from due "
        "to started) and ran (from started to done): median and 90th percentile. Jobs from "
        "before the jobs kept their times are left out."
    ),
    response_model=JobDurationsOut,
    responses=problem_responses(401),
)
async def durations(user: CurrentUser, context: Context) -> JobDurationsOut:
    return JobDurationsOut.of(await context.services.jobs.durations(user))


@router.post(
    "/{id}/retry",
    summary="Try a failed job again",
    description=(
        needs(TokenRight.MANAGE_SYSTEM)
        + " Queues the failed job again, due now, without its attempts; its last "
        "error stays until it runs. 409 if it did not fail, if the same work is queued or "
        "running already, or for a failed processing step: that one is repeated at its "
        "document (`POST /documents/{id}/retry`)."
    ),
    response_model=JobOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def retry(id: UUID, user: CurrentUser, context: Context) -> JobOut:
    return JobOut.of(await context.services.jobs.retry(user, JobId(id)))
