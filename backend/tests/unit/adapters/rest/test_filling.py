"""Another type for a finished document has its fields read in the background
(`services.filling`); trying the change reads nothing."""

from uuid import UUID

from lekto.core.domain.fields import FieldType
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.rights import Actor
from lekto.core.services._filling import FILL_JOB, FillJob
from tests.builders import queued_jobs
from tests.unit.adapters.rest.support import DOCUMENTS, Api, build_scene


async def test_another_type_of_a_finished_document_queues_its_fields(api: Api) -> None:
    scene = await build_scene(api)
    admin = Actor(scene.people["admin"].id)
    kind = await api.services.master_data.create_document_type(admin, "Rechnung")
    number = await api.services.master_data.create_field(
        admin, "Rechnungsnummer", FieldType.TEXT, document_type_ids=[kind.id]
    )
    url, headers = f"{DOCUMENTS}/{scene.green}", scene.headers["owner"]
    body = {"document_type_id": str(kind.id)}

    async def queued() -> list[FillJob]:
        jobs = await queued_jobs(api.container.unit_of_work, FILL_JOB, now=api.clock.now())
        return [FillJob.from_json(job.payload) for job in jobs]

    tried = await api.client.post(f"{url}/dry-run", json=body, headers=headers)
    assert tried.status_code == 200, tried.text
    assert await queued() == []
    changed = await api.client.patch(url, json=body, headers=headers)
    assert changed.status_code == 200, changed.text
    [job] = await queued()
    assert (job.document_id, job.fields) == (DocumentId(UUID(scene.green)), (number.id,))
