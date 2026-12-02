"""A contact or type made from a document's review names it (`from_document_id`), and so does an
identifier attached from its facts: judging again what proposed its name, or shows the
identifier, spares it (`services._rejudge`)."""

from datetime import timedelta

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.ids import new_id
from lekto.core.services._rejudge import REJUDGE_JOB
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post


async def test_a_contact_or_type_made_from_a_document_spares_it(api: Api) -> None:
    headers = auth(await api.admin())
    made_from = str(new_id())
    await post(api, "/contacts", {"name": "Muster Werke", "from_document_id": made_from}, headers)
    await post(
        api, "/document-types", {"name": "Fahrkarte", "from_document_id": made_from}, headers
    )
    await post(api, "/contacts", {"name": "Muster Bank"}, headers)
    async with api.container.unit_of_work() as uow:
        jobs = [
            await uow.jobs.claim(
                now=api.clock.now(), lease=timedelta(minutes=1), kinds=[REJUDGE_JOB]
            )
            for _ in range(4)
        ]
        await uow.commit()
    payloads = sorted(
        (job.payload["field"], job.payload["names"], job.payload["spared"])
        for job in jobs
        if job is not None
    )
    assert payloads == [
        ("contact", ["Muster Bank"], None),
        ("contact", ["Muster Werke"], made_from),
        ("document_type", ["Fahrkarte"], made_from),
    ]
    response = await api.client.post(
        f"{PREFIX}/contacts", json={"name": "Muster", "from_document_id": "x"}, headers=headers
    )
    assert response.status_code == 422


async def test_an_identifier_attached_from_a_document_spares_it(api: Api) -> None:
    headers = auth(await api.admin())
    contact = await post(api, "/contacts", {"name": "Muster Bank"}, headers)
    attached_from = str(new_id())
    number = {"kind": "customer_number", "value": "12345"}
    response = await api.client.post(
        f"{PREFIX}/contacts/{contact['id']}/identifiers",
        json=number | {"from_document_id": attached_from},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    async with api.container.unit_of_work() as uow:
        jobs = [
            await uow.jobs.claim(
                now=api.clock.now(), lease=timedelta(minutes=1), kinds=[REJUDGE_JOB]
            )
            for _ in range(3)
        ]
        await uow.commit()
    payloads = sorted(
        (job.payload["names"], job.payload["identifiers"], job.payload["spared"])
        for job in jobs
        if job is not None
    )
    assert payloads == [
        ([], [["customer_number", "12345"]], attached_from),
        (["Muster Bank"], [], None),
    ]
    response = await api.client.post(
        f"{PREFIX}/contacts/{contact['id']}/identifiers",
        json=number | {"from_document_id": "x"},
        headers=headers,
    )
    assert response.status_code == 422
