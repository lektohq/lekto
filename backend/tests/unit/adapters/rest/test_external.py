"""`/external/tasks/{id}/result`: the consumer of a task answers it with the task's token;
`/external/tasks/{id}/files/{name}`: a file of its document by a signed link."""

from datetime import timedelta
from uuid import UUID

import pytest
from httpx2 import Response
from pydantic import ValidationError as SchemaError

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.schemas.external import TaskAnswer
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identity import hash_token
from lekto.core.domain.ids import DocumentId, RuleId, TaskId, WebhookId, new_id
from lekto.core.domain.pipeline import Node
from lekto.core.domain.tasks import (
    MAX_ANSWER_BYTES,
    Task,
    TaskKind,
    TaskStatus,
    TaskStep,
    parse_answer,
)
from lekto.core.services.objects import structure_key
from lekto.core.services.tasks.files import file_link
from tests import builders
from tests.api import auth, bearer
from tests.unit.adapters.rest.support import Api, upload

TOKEN = "lkt_the-token-of-the-task"


async def a_task(api: Api) -> Task:
    """An open task of a document, whose token is `TOKEN`."""
    user = await api.user()
    document = DocumentId(UUID(await upload(api, auth(user))))
    task = Task.create(
        kind=TaskKind.ASK,
        document_id=document,
        node=Node.APPLY_RULES,
        run=1,
        webhook_id=WebhookId(new_id()),
        owner_id=user.id,
        step=TaskStep(RuleId(new_id()), 1, "Invoices", "accounting"),
        timeout=timedelta(minutes=5),
        now=api.clock.now(),
    )
    task.open(hash_token(TOKEN), b"\x01request", api.clock.now())
    async with api.container.unit_of_work() as uow:
        await uow.tasks.add(task)
        await uow.commit()
    return task


def code(response: Response) -> str:
    """The code of a problem's reason."""
    return str(response.json()["reason"]["code"])


def url(task: Task | TaskId) -> str:
    id = task.id if isinstance(task, Task) else task
    return f"{PREFIX}/external/tasks/{id}/result"


async def stored(api: Api, task: Task) -> Task:
    async with api.container.unit_of_work() as uow:
        found = await uow.tasks.find(task.id)
    assert found is not None
    return found


async def test_an_answer_with_the_task_s_token_is_taken_once(api: Api) -> None:
    task = await a_task(api)
    answer = {"status": "ok", "producer": "flow", "answer": {"paid": True}}
    response = await api.client.post(url(task), json=answer, headers=bearer(TOKEN))
    assert (response.status_code, response.content) == (204, b"")
    assert (await stored(api, task)).answer == {"paid": True}
    again = await api.client.post(url(task), json=answer, headers=bearer(TOKEN))
    assert again.status_code == 409, again.text
    assert code(again) == "task_over"


async def test_without_the_right_token_nothing_happens(api: Api) -> None:
    task = await a_task(api)
    answer = {"status": "ok", "answer": 1}
    for headers in ({}, bearer("lkt_wrong"), auth(await api.user())):
        response = await api.client.post(url(task), json=answer, headers=headers)
        assert response.status_code == 401, response.text
        assert code(response) in ("task_token_invalid", "invalid_credentials")
    unknown = await api.client.post(url(TaskId(new_id())), json=answer, headers=bearer(TOKEN))
    assert unknown.status_code == 401
    api.clock.advance(timedelta(minutes=5))
    late = await api.client.post(url(task), json=answer, headers=bearer(TOKEN))
    assert late.status_code == 401
    assert code(late) == "task_token_invalid"
    assert (await stored(api, task)).status is TaskStatus.OPEN


async def test_an_envelope_that_is_not_valid_uses_the_token_up(api: Api) -> None:
    task = await a_task(api)
    response = await api.client.post(
        url(task), json={"status": "ok", "answer": 1, "extra": 2}, headers=bearer(TOKEN)
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "unknown keys: extra"
    assert code(response) == "task_invalid"
    assert (await stored(api, task)).status is TaskStatus.FAILED
    again = await api.client.post(
        url(task), json={"status": "ok", "answer": 1}, headers=bearer(TOKEN)
    )
    assert again.status_code == 409


async def test_a_too_large_answer_is_not_read(api: Api) -> None:
    task = await a_task(api)
    body = b'{"status": "ok", "answer": "' + b"x" * MAX_ANSWER_BYTES + b'"}'
    response = await api.client.post(
        url(task),
        content=body,
        headers={**bearer(TOKEN), "content-type": "application/json"},
    )
    assert response.status_code == 413, response.text
    assert code(response) == "task_too_large"
    assert (await stored(api, task)).status is TaskStatus.FAILED


async def test_a_file_of_the_document_by_its_signed_link(api: Api) -> None:
    task = await a_task(api)
    assert task.deadline is not None
    await api.container.object_store.put(
        structure_key(task.document_id), b'{"pages": []}', content_type="application/json"
    )
    link = file_link(builders.LINKS, api.container.cipher, task, "content.json", task.deadline)
    path = link.removeprefix(builders.PUBLIC_URL)
    response = await api.client.get(path)
    assert (response.status_code, response.content) == (200, b'{"pages": []}')
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    altered = await api.client.get(path.replace("content.json", "pages/1.webp"))
    assert altered.status_code == 401
    assert code(altered) == "task_link_invalid"
    unsigned = await api.client.get(path.split("?")[0])
    assert unsigned.status_code == 401
    assert code(unsigned) == "task_link_invalid"


ENVELOPES: list[dict[str, object]] = [
    {"status": "ok", "answer": {"paid": True}},
    {"status": "ok", "answer": None, "producer": "my-flow 1.2"},
    {"status": "error", "reason": "the accounting system is down"},
    {"status": "error", "reason": "down\nfor now", "producer": "flow"},
    {"status": "ok"},
    {"status": "error"},
    {"status": "error", "reason": "   "},
    {"status": "ok", "answer": 1, "reason": "why"},
    {"status": "error", "reason": "down", "answer": {}},
    {"status": "ok", "answer": 1, "producer": ""},
    {"status": "ok", "answer": 1, "producer": "   "},
    {"status": "ok", "answer": 1, "producer": "line\nbreak"},
    {"status": "ok", "answer": 1, "producer": "tab\there"},
    {"status": "ok", "answer": 1, "producer": "next\x85line"},
    {"status": "ok", "answer": 1, "producer": "next\u2028line"},
    {"status": "ok", "answer": 1, "producer": "\u00a0"},
    {"status": "ok", "answer": 1, "producer": "x" * 101},
    {"status": "ok", "answer": 1, "extra": 1},
    {"status": "other", "answer": 1},
    {"answer": 1},
]


@pytest.mark.parametrize("envelope", ENVELOPES, ids=[str(e)[:60] for e in ENVELOPES])
def test_the_published_envelope_judges_as_the_reader_does(envelope: dict[str, object]) -> None:
    try:
        parse_answer(envelope)  # type: ignore[arg-type]
        read = True
    except ValidationError:
        read = False
    try:
        TaskAnswer.model_validate(envelope)
        described = True
    except SchemaError:
        described = False
    assert described == read
