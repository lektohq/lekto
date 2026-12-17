"""The client's way to Lekto (pylekto underneath): what it repeats, how long it waits and what
a refusal says."""

from collections.abc import Callable

import httpx2
import pytest
from pylekto import LektoUnsupportedError

from lekto_migration.lekto import (
    ApiError,
    Lekto,
    TooOldError,
    UnreadableAnswerError,
    hides,
    known,
)
from tests import fake_lekto
from tests.fake_lekto import FakeLekto


def answering(
    *answers: Callable[[httpx2.Request], httpx2.Response],
) -> tuple[httpx2.MockTransport, list[httpx2.Request]]:
    """A transport that gives the answers in turn, then those of an empty Lekto."""
    sent: list[httpx2.Request] = []
    rest = FakeLekto().transport()
    queue = list(answers)

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        if queue:
            return queue.pop(0)(request)
        return rest.handle_request(request)

    return httpx2.MockTransport(handle), sent


def status(code: int, **headers: str) -> Callable[[httpx2.Request], httpx2.Response]:
    body = {"title": "error", "status": code, "detail": f"status {code}"}
    return lambda request: httpx2.Response(code, json=body, headers=headers)


def dropped(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("refused", request=request)


def calling(transport: httpx2.MockTransport, waited: list[float] | None = None) -> Lekto:
    async def sleep(seconds: float) -> None:
        if waited is not None:
            waited.append(seconds)

    return Lekto("http://lekto", fake_lekto.TOKEN, transport=transport, sleep=sleep)


async def test_server_errors_and_a_dropped_connection_are_repeated() -> None:
    waited: list[float] = []
    transport, sent = answering(status(503), dropped, status(502))
    lekto = calling(transport, waited)
    assert [u["username"] for u in await lekto.users()] == ["root"]
    assert (len(sent), waited) == (4, [1.0, 3.0, 10.0])
    await lekto.close()


async def test_too_many_requests_waits_as_long_as_lekto_says() -> None:
    waited: list[float] = []
    transport, _ = answering(
        status(429, **{"Retry-After": "7"}), status(429, **{"Retry-After": "600"}), status(429)
    )
    lekto = calling(transport, waited)
    await lekto.users()
    assert waited == [7.0, 60.0, 5.0]  # at most a minute; five without a number
    await lekto.close()


async def test_what_is_still_failing_after_the_repeats_is_an_api_error() -> None:
    transport, _ = answering(*[dropped] * 4)
    lekto = calling(transport)
    with pytest.raises(ApiError, match=r"HTTP 0: Lekto is not reachable: ConnectError"):
        await lekto.users()
    await lekto.close()
    transport, sent = answering(*[status(503)] * 4)
    lekto = calling(transport)
    with pytest.raises(ApiError) as raised:
        await lekto.users()
    assert (raised.value.status, raised.value.detail, len(sent)) == (503, "status 503", 4)
    await lekto.close()


async def test_a_server_error_that_will_not_pass_is_not_repeated() -> None:
    transport, sent = answering(status(501))
    lekto = calling(transport)
    with pytest.raises(ApiError, match="HTTP 501"):
        await lekto.users()
    assert len(sent) == 1
    await lekto.close()


async def test_a_request_lekto_does_not_take_yet_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    """pylekto refuses it before sending: a `TooOldError`, no `ApiError`."""
    transport, sent = answering()
    lekto = calling(transport)
    message = "GET /users needs Lekto 0.99.0 or newer; this is Lekto 0.19.0"

    async def refused() -> None:
        raise LektoUnsupportedError(message)

    monkeypatch.setattr(lekto._lekto.users, "list", refused)
    with pytest.raises(TooOldError, match=rf"^{message}: update Lekto$"):
        await lekto.users()
    assert sent == []
    await lekto.close()


async def test_an_answer_pylekto_cannot_read_names_the_lekto_this_client_knows() -> None:
    """Most likely another API: said in Lekto versions, not in the API's."""
    transport, _ = answering(lambda request: httpx2.Response(200, json=[{"no": "user"}]))
    lekto = calling(transport)
    with pytest.raises(UnreadableAnswerError) as raised:
        await lekto.users()
    assert str(raised.value).endswith(f"(this client knows {known()})")
    await lekto.close()


@pytest.mark.parametrize(
    ("api_version", "hiding"),
    [
        ("0.21", True),
        ("0.22", True),
        ("1.0", True),
        ("0.20", False),
        ("0.16", False),
        (None, False),
        ("zero", False),
    ],
)
def test_lekto_hides_documents_from_api_0_21_on(api_version: str | None, hiding: bool) -> None:
    """Lekto 0.23.0 brought hiding; a version this client cannot read hides none."""
    assert hides(api_version) is hiding


async def test_a_refusal_is_not_repeated_and_names_a_duplicate() -> None:
    existing = "00000000-0000-0000-0000-000000000042"

    def conflict(request: httpx2.Request) -> httpx2.Response:
        body = {"title": "Conflict", "status": 409, "existing_document_id": existing}
        return httpx2.Response(409, json=body)

    transport, sent = answering(conflict)
    lekto = calling(transport)
    with pytest.raises(ApiError) as raised:
        await lekto.create_contact("Muster Energie")
    assert (raised.value.status, raised.value.detail, raised.value.existing) == (
        409,
        "Conflict",
        existing,
    )
    assert len(sent) == 1
    await lekto.close()


async def test_a_value_pylekto_refuses_is_not_sent() -> None:
    transport, sent = answering()
    lekto = calling(transport)
    with pytest.raises(ApiError, match="not sent") as raised:
        await lekto.align(fake_lekto.ADMIN["id"], {"no_such_value": 1})
    assert (raised.value.status, sent) == (422, [])
    await lekto.close()


def test_the_stand_in_keeps_the_display_name_of_a_deleted_user() -> None:
    stand_in = FakeLekto()
    id = stand_in.add_user("johndoe")
    stand_in.users[id]["display_name"] = "John Doe"
    stand_in.delete_user(id)
    assert stand_in.users[id].get("display_name") == "John Doe"


async def test_the_stand_in_keeps_a_deleted_user_as_lekto_does() -> None:
    """Inactive, out of every space, without a personal space; nothing changes them."""
    stand_in = FakeLekto()
    id = stand_in.add_user("johndoe")
    lekto = calling(stand_in.transport())
    shared = await lekto.create_space("Shared", {id: "edit"})
    stand_in.delete_user(id)
    user = next(u for u in await lekto.users() if u["id"] == id)
    assert (user["active"], user["personal_space_id"]) == (False, None)
    spaces = await lekto.spaces()
    assert [s["name"] for s in spaces if s["id"] == shared["id"]] == ["Shared"]
    assert all(m["user_id"] != id for s in spaces for m in s["members"])
    refused = [
        lekto.set_active(id, True),
        lekto.change_profile(id, {"email": "johndoe@example.com"}),
    ]
    for call in refused:
        with pytest.raises(ApiError) as raised:
            await call
        assert raised.value.status == 409
    for call, status in (
        (lekto.create_space("Other", {id: "edit"}), 404),
        (lekto.set_member(shared["id"], id, "read"), 404),
    ):
        with pytest.raises(ApiError) as raised:
            await call
        assert raised.value.status == status
    await lekto.close()
    async with httpx2.AsyncClient(
        transport=stand_in.transport(),
        base_url=f"http://lekto{fake_lekto.PREFIX}",
        headers={"authorization": f"Bearer {fake_lekto.TOKEN}"},
    ) as client:
        for method, path in (
            ("POST", f"/users/{id}/password"),
            ("GET", f"/users/{id}/removal"),
            ("DELETE", f"/users/{id}"),
        ):
            assert (await client.request(method, path)).status_code == 409
