"""`GET /configuration`: the settings of the API beside the worker's, for admins."""

from lekto.adapters.inbound.rest import PREFIX
from tests.api import auth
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


async def test_only_admins_see_the_settings(api: Api) -> None:
    user = await api.user()
    answer = await api.client.get(URL, headers=auth(user))
    assert answer.status_code == 403
    assert answer.json()["reason"]["params"]["action"] == "read_configuration"
