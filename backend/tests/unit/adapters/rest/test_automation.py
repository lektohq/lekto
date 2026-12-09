"""`/automation`: the numbers of the page "System" about the automation, for every user.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from datetime import timedelta
from uuid import UUID, uuid4

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.classification import CONTACT, field_key
from lekto.core.domain.documents import Channel
from lekto.core.domain.first_runs import Decision, FieldVerdict, FirstRun, Verdict
from lekto.core.domain.ids import FieldId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.pipeline import Node
from lekto.core.domain.users import User
from tests import builders
from tests.api import auth, bearer
from tests.builders import NOW
from tests.unit.adapters.rest.support import Api, post

AUTOMATION = f"{PREFIX}/automation"


async def seed(api: Api) -> None:
    """A green document of the web whose contact a person took over, and a migrated one."""
    owner = await api.user()
    async with api.container.unit_of_work() as uow:
        space = await uow.spaces.get_personal(owner.id)
        for channel in (Channel.WEB, Channel.MIGRATION):
            document = builders.processed(owner, space, content=channel.value)
            document.channel = channel
            await uow.documents.add(document)
            await uow.processing_facts.add_first_run(
                FirstRun(
                    document_id=document.id,
                    started_at=NOW - timedelta(minutes=2),
                    stopped_at=NOW - timedelta(minutes=1),
                    steps={Node.RECEIVE: timedelta(seconds=2)},
                )
            )
            await uow.processing_facts.add_verdicts(
                [
                    FieldVerdict(
                        document_id=document.id,
                        field=CONTACT,
                        verdict=Verdict.TAKEN,
                        decided_at=NOW,
                        decision=Decision.CHANGE,
                        signals={Node.SIGNAL_LLM: True},
                    )
                ]
            )
        await uow.commit()


async def test_every_user_sees_the_automation_of_every_intake_channel(api: Api) -> None:
    await seed(api)
    user = await api.user()

    response = await api.client.get(AUTOMATION, headers=auth(user))

    assert response.status_code == 200
    body = response.json()
    assert (body["channels"], body["period"]) == (["api", "folder", "mail", "web"], "12m")
    assert body["lanes"] == {"green": 1, "yellow": 0, "red": 0}
    assert body["flow"] == [{"first_lane": "green", "lane": "green", "count": 1}]
    assert (body["decided"], body["untouched"]) == (1, 0)
    assert len(body["months"]) == 12
    assert body["months"][-1] == {
        "start": "2026-10-01",
        "lanes": {"green": 1, "yellow": 0, "red": 0},
    }
    assert body["duration"] == {"count": 1, "median_ms": 60000.0, "p90_ms": 60000.0}
    assert body["steps"] == [{"node": "receive", "count": 1, "median_ms": 2000.0, "p90_ms": 2000.0}]
    assert body["fields"] == [
        {
            "field": "contact",
            "name": None,
            "verdicts": {"taken": 1, "accepted": 0, "corrected": 0, "added": 0},
            "early": 0,
        }
    ]


async def test_channels_period_and_time_zone_are_chosen(api: Api) -> None:
    await seed(api)
    user = await api.user()
    query = "?channel=web&channel=migration&period=all&tz=Europe/Berlin"

    body = (await api.client.get(AUTOMATION + query, headers=auth(user))).json()

    assert (body["channels"], body["period"], body["since"]) == (
        ["migration", "web"],
        "all",
        None,
    )
    assert body["lanes"]["green"] == 2
    bad = await api.client.get(f"{AUTOMATION}?tz=Mars/Olympus", headers=auth(user))
    assert bad.status_code == 422
    assert (await api.client.get(f"{AUTOMATION}?period=1y", headers=auth(user))).status_code == 422


async def test_the_signals_hit_rates(api: Api) -> None:
    await seed(api)
    user = await api.user()

    body = (await api.client.get(f"{AUTOMATION}/signals", headers=auth(user))).json()

    assert body["signals"] == [
        {"field": "contact", "signal": "signal_llm", "hits": 1, "misses": 0, "decided": 1}
    ]


async def test_the_decisions_in_lekto_and_over_a_token_are_told_apart(api: Api) -> None:
    await seed(api)  # a person decided in Lekto itself
    user = await api.user()

    for via, decided, verdicts in (
        ("session", 1, {"taken": 1, "accepted": 0, "corrected": 0, "added": 0}),
        ("token", 0, None),
    ):
        body = (await api.client.get(f"{AUTOMATION}?via={via}", headers=auth(user))).json()
        signals = (
            await api.client.get(f"{AUTOMATION}/signals?via={via}", headers=auth(user))
        ).json()
        assert (body["via"], signals["via"]) == (via, via)
        assert body["lanes"]["green"] == 1 and body["untouched"] == 0  # every decision counts
        assert body["decided"] == decided
        assert [item["verdicts"] for item in body["fields"]] == ([verdicts] if verdicts else [])
        assert len(signals["signals"]) == decided
    every = (await api.client.get(AUTOMATION, headers=auth(user))).json()
    assert every["via"] is None
    assert (await api.client.get(f"{AUTOMATION}?via=x", headers=auth(user))).status_code == 422


async def test_signed_out_nobody_sees_them(api: Api) -> None:
    assert (await api.client.get(AUTOMATION)).status_code == 401


async def test_admins_see_the_holders_against_their_decisions(api: Api) -> None:
    user, admin = await api.user(), await api.admin()
    refused = await api.client.get(f"{PREFIX}/automation/holders", headers=auth(user))
    assert refused.status_code == 403
    response = await api.client.get(f"{PREFIX}/automation/holders", headers=auth(admin))
    assert response.status_code == 200, response.text
    body = response.json()
    zero = {"right": 0, "learned_rejected": 0, "refused_confirmed": 0, "unclear": 0, "unread": 0}
    # The kinds a contact carries with a holder: no IBAN.
    assert [item["kind"] for item in body["kinds"]] == ["email_domain"]
    assert body["recommendation"] == zero  # nothing decided yet
    cases = f"{PREFIX}/automation/holders/cases"
    none = await api.client.get(
        cases,
        params={"measure": "email_domain", "outcome": "learned_rejected"},
        headers=auth(admin),
    )
    assert none.json() == {"cases": []}
    recommended = await api.client.get(
        cases, params={"measure": "recommendation", "outcome": "unclear"}, headers=auth(admin)
    )
    assert recommended.status_code == 200
    for params in ({"measure": "nonsense", "outcome": "right"}, {"measure": "email_domain"}):
        assert (await api.client.get(cases, params=params, headers=auth(admin))).status_code == 422
    assert (
        await api.client.get(
            cases, params={"measure": "email_domain", "outcome": "right"}, headers=auth(user)
        )
    ).status_code == 403


async def add_verdicts(
    api: Api, rows: list[tuple[User, FieldId, Verdict, JsonValue, JsonValue, timedelta]]
) -> None:
    """A document of each user in their personal space, with a verdict on `field` decided
    `age` ago (the value read and the value kept, none of them for an early one)."""
    async with api.container.unit_of_work() as uow:
        verdicts = []
        for number, (user, field, verdict, read, kept, age) in enumerate(rows):
            space = await uow.spaces.get_personal(user.id)
            document = builders.processed(user, space, content=f"values {number}")
            await uow.documents.add(document)
            verdicts.append(
                FieldVerdict(
                    document_id=document.id,
                    field=field_key(field),
                    verdict=verdict,
                    decided_at=NOW - age,
                    decision=Decision.INBOX,
                    read=read,
                    kept=kept,
                    quote="SUMME EUR 38,50" if read else None,
                )
            )
        await uow.processing_facts.add_verdicts(verdicts)
        await uow.commit()


async def test_the_values_of_a_field_count_every_verdict_and_show_what_the_caller_reads(
    api: Api,
) -> None:
    admin, owner, other = await api.admin(), await api.user(), await api.user()
    total = await post(api, "/fields", {"name": "Total", "data_type": "amount"}, auth(admin))
    hours = await post(api, "/fields", {"name": "Hours", "data_type": "number"}, auth(admin))
    field, elsewhere = FieldId(UUID(total["id"])), FieldId(UUID(hours["id"]))
    amount: JsonValue = {"amount": "38.50", "currency": "EUR"}
    corrected: JsonValue = {"amount": "85.00", "currency": "EUR"}
    minutes = [timedelta(minutes=number) for number in range(4)]
    await add_verdicts(
        api,
        [
            (owner, field, Verdict.TAKEN, amount, amount, minutes[0]),
            (owner, field, Verdict.CORRECTED, amount, corrected, minutes[1]),
            (other, field, Verdict.TAKEN, amount, amount, minutes[2]),
            (owner, field, Verdict.EARLY, None, None, minutes[3]),
            # Another field's verdict and one from before the last 90 days count for nothing.
            (owner, elsewhere, Verdict.TAKEN, amount, amount, timedelta(minutes=5)),
            (owner, field, Verdict.TAKEN, amount, amount, timedelta(days=91)),
        ],
    )

    response = await api.client.get(f"{PREFIX}/fields/{total['id']}/values", headers=auth(owner))
    assert response.status_code == 200, response.text
    body = response.json()
    # Counted over every document, early decisions aside; shown only the owner's own.
    assert body["counts"] == {"taken": 2, "corrected": 1}
    assert [(item["verdict"], item["read"], item["kept"]) for item in body["latest"]] == [
        ("taken", amount, amount),
        ("corrected", amount, corrected),
    ]
    assert body["latest"][0]["quote"] == "SUMME EUR 38,50"
    missing = await api.client.get(f"{PREFIX}/fields/{uuid4()}/values", headers=auth(owner))
    assert missing.status_code == 404


async def test_the_values_of_a_field_show_the_latest_twenty(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    total = await post(api, "/fields", {"name": "Total", "data_type": "amount"}, auth(admin))
    field = FieldId(UUID(total["id"]))
    amount: JsonValue = {"amount": "38.50", "currency": "EUR"}
    await add_verdicts(
        api,
        [(owner, field, Verdict.TAKEN, amount, amount, timedelta(minutes=n)) for n in range(21)],
    )

    response = await api.client.get(f"{PREFIX}/fields/{total['id']}/values", headers=auth(owner))
    body = response.json()
    assert body["counts"] == {"taken": 21}
    assert len(body["latest"]) == 20


async def test_the_values_of_a_field_need_the_right_to_read_documents(api: Api) -> None:
    """They carry titles, dates, values and quotes of documents: a token that reads master data
    alone gets none, one that reads documents alone gets them."""
    admin, owner = await api.admin(), await api.user()
    total = await post(api, "/fields", {"name": "Salary", "data_type": "amount"}, auth(admin))
    amount: JsonValue = {"amount": "4321.09", "currency": "EUR"}
    field = FieldId(UUID(total["id"]))
    await add_verdicts(api, [(owner, field, Verdict.TAKEN, amount, amount, timedelta(minutes=1))])

    async def token(right: str) -> dict[str, str]:
        async with api.sign_in(owner) as session:
            created = await session.client.post(
                f"{PREFIX}/auth/tokens",
                json={"name": right, "rights": [right]},
                headers=session.headers,
            )
        return bearer(created.json()["token"])

    url = f"{PREFIX}/fields/{total['id']}/values"
    refused = await api.client.get(url, headers=await token("master_data:read"))
    assert refused.status_code == 403, refused.text
    allowed = await api.client.get(url, headers=await token("documents:read"))
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["latest"][0]["read"] == amount
