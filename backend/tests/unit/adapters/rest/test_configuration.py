"""`GET /configuration`: the settings of the API beside the worker's, for admins."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest
from pydantic import TypeAdapter

from lekto.adapters.inbound.rest import PREFIX
from lekto.composition.configuration import configuration_view
from lekto.core.domain.date_trigger import DateRun
from tests import builders
from tests.api import auth
from tests.builders import NOW
from tests.unit.adapters.rest.support import Api

URL = f"{PREFIX}/configuration"


async def test_admins_see_the_settings_of_the_api_and_the_worker(api: Api) -> None:
    admin = await api.admin()
    answer = await api.client.get(URL, headers=auth(admin))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["worker"] is None  # no worker kept its view yet
    assert body["dates"] == {"last_day": None, "last_at": None, "next_at": None}
    assert body["api"]["recorded_at"] is None
    settings = {setting["name"]: setting for setting in body["settings"]}
    assert settings["log_level"] | {"api": None} == {
        "name": "log_level",
        "key": "log.level",
        "section": "log",
        "role": "both",
        "secret": False,
        "default": "INFO",
        "api": None,
        "worker": None,
        "differs": False,
    }
    assert settings["role"]["section"] is None
    assert settings["role"]["key"] == "role"
    assert settings["storage_s3_bucket"]["key"] == "storage.s3.bucket"
    assert settings["secret_key"]["secret"]
    assert settings["secret_key"]["api"]["value"] is None  # never the value of a secret

    await api.services.configuration.record()
    body = (await api.client.get(URL, headers=auth(admin))).json()
    assert body["worker"]["recorded_at"] is not None
    assert body["worker"]["host"] == body["api"]["host"]
    assert all(setting["worker"] == setting["api"] for setting in body["settings"])
    assert not any(setting["differs"] for setting in body["settings"])

    await api.services.dates.schedule()  # as the worker does when it starts
    dates = (await api.client.get(URL, headers=auth(admin))).json()["dates"]
    assert dates["last_day"] is None
    assert dates["next_at"] == api.services.dates.next_run().isoformat().replace("+00:00", "Z")


async def test_admins_see_the_last_run_of_the_rules_by_date(api: Api) -> None:
    admin = await api.admin()
    run = DateRun(day=date(2026, 12, 14), at=datetime(2026, 12, 14, 6, 0, 3, tzinfo=UTC))
    async with api.container.unit_of_work() as uow:
        await uow.instance.record_date_run(run)
        await uow.commit()

    answer = await api.client.get(URL, headers=auth(admin))

    assert answer.status_code == 200, answer.text
    dates = answer.json()["dates"]
    assert (dates["last_day"], dates["last_at"]) == ("2026-12-14", "2026-12-14T06:00:03Z")


async def test_a_worker_that_runs_the_rules_by_date_at_another_time_differs(api: Api) -> None:
    """The rule editor shows the API's time (`GET /rules/dates`); the worker runs at its own."""
    admin = await api.admin()
    worker = configuration_view(builders.settings_of(rule_date_time=time(5, 0)))
    async with api.container.unit_of_work() as uow:
        await uow.instance.record_worker_configuration(replace(worker, recorded_at=NOW))
        await uow.commit()

    shown = (await api.client.get(f"{PREFIX}/rules/dates", headers=auth(admin))).json()
    body = (await api.client.get(URL, headers=auth(admin))).json()

    own = builders.DEFAULT_SETTINGS.rule_date_time
    assert shown["time"] == f"{own:%H:%M}"
    (row,) = [row for row in body["settings"] if row["name"] == "rule_date_time"]
    assert (row["role"], row["api"]["value"], row["worker"]["value"]) == (
        "both",
        own.isoformat(),
        "05:00:00",
    )
    assert row["differs"]


@pytest.mark.parametrize(
    ("name", "value", "shown"),
    [
        ("cleanup_retention", timedelta(days=3), "P3D"),
        ("webhook_timeout", timedelta(seconds=30), "PT30S"),
    ],
)
async def test_a_worker_with_another_value_of_a_setting_both_read_differs(
    api: Api, name: str, value: timedelta, shown: str
) -> None:
    """The API reads them for the summaries of jobs and deliveries and for the test send of a
    webhook; the worker for the cleanup and the deliveries."""
    admin = await api.admin()
    worker = configuration_view(builders.settings_of(**{name: value}))
    async with api.container.unit_of_work() as uow:
        await uow.instance.record_worker_configuration(replace(worker, recorded_at=NOW))
        await uow.commit()

    body = (await api.client.get(URL, headers=auth(admin))).json()

    (row,) = [row for row in body["settings"] if row["name"] == name]
    own = TypeAdapter(timedelta).dump_python(getattr(builders.DEFAULT_SETTINGS, name), mode="json")
    assert (row["role"], row["api"]["value"], row["worker"]["value"]) == ("both", own, shown)
    assert row["differs"]


@pytest.mark.parametrize(
    "name",
    [
        "classifier_contact_threshold",
        "classifier_document_type_threshold",
        "classifier_topic_threshold",
        "classifier_space_threshold",
        "classifier_tag_threshold",
        "ocr_poor_reading_threshold",
        "master_data_contact_suggest_threshold",
    ],
)
async def test_a_worker_with_another_threshold_the_api_reads_too_differs(
    api: Api, name: str
) -> None:
    """The API shows the thresholds of the classifier, counts the poorly read pages of a
    document and learns an alias when a document is confirmed; the worker judges with them."""
    admin = await api.admin()
    worker = configuration_view(builders.settings_of(**{name: 0.5}))
    async with api.container.unit_of_work() as uow:
        await uow.instance.record_worker_configuration(replace(worker, recorded_at=NOW))
        await uow.commit()

    body = (await api.client.get(URL, headers=auth(admin))).json()

    (row,) = [row for row in body["settings"] if row["name"] == name]
    assert row["role"] == "both"
    assert row["worker"]["value"] != row["api"]["value"]
    assert row["differs"]


async def test_only_who_holds_the_system_right_sees_the_settings(api: Api) -> None:
    user = await api.user()
    answer = await api.client.get(URL, headers=auth(user))
    assert answer.status_code == 403
    reason = answer.json()["reason"]
    assert (reason["code"], reason["params"]) == ("right_missing", {"right": "manage:system"})
