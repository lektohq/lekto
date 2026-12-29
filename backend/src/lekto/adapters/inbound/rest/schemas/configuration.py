"""The configuration of the API and the worker (`GET /configuration`)."""

from datetime import date, datetime
from typing import Literal

from pydantic import ConfigDict, Field

from lekto.adapters.inbound.schemas import ResponseBody, maybe
from lekto.core.domain.configuration import (
    ConfigurationOverview,
    ConfigurationView,
    SettingRow,
    SettingValue,
)


class SettingValueOut(ResponseBody):
    value: str | None = Field(
        description="The value as text, as the variable would be written (`true`, `PT30S`, "
        "`104857600`); null when not set, and always for a secret. Credentials in URLs are "
        "masked."
    )
    is_set: bool = Field(description="Whether it has a value; for a secret the only sign of it.")
    source: Literal["environment", "file", "default"] = Field(
        description="Where the value came from: the environment wins over the configuration "
        "file, the file over the default."
    )
    secret_file: str | None = Field(
        description="The file a secret was read from (`LEKTO_<NAME>_FILE`, `<name>_file`)."
    )

    @classmethod
    def of(cls, value: SettingValue) -> SettingValueOut:
        return cls(
            value=value.value,
            is_set=value.is_set,
            source=value.source,
            secret_file=value.secret_file,
        )


class SettingOut(ResponseBody):
    name: str = Field(
        description="The flat key in the configuration file; the variable is `LEKTO_` and the "
        "name in upper case.",
        examples=["storage_s3_bucket"],
    )
    key: str = Field(
        description="The setting's name as the configuration file nests it, its parts joined "
        "with dots: section, subsection where there is one, and the rest. The web UI names a "
        "setting so.",
        examples=["storage.s3.bucket"],
    )
    section: str | None = Field(
        description="The section of the configuration file the name starts with; null for "
        "`role`, `secret_key` and `public_url`.",
        examples=["storage"],
    )
    role: Literal["api", "worker", "both"] = Field(description="Which service reads it.")
    secret: bool
    default: str | None = Field(description="The default as text; null: none.")
    api: SettingValueOut = Field(description="The value in the API that answers.")
    worker: SettingValueOut | None = Field(
        description="The value in the worker that started last; null without its view."
    )
    differs: bool = Field(
        description="Whether the worker's value is not the API's (a secret: set or not, its "
        "file). Never for `role`, which each service has its own of, and for a setting only the "
        "API reads; for one only the worker reads, whose value is the worker's, only where the "
        "API sets it too."
    )

    @classmethod
    def of(cls, row: SettingRow) -> SettingOut:
        setting = row.setting
        return cls(
            name=setting.name,
            key=setting.key,
            section=setting.section,
            role=setting.role,
            secret=setting.secret,
            default=setting.default,
            api=SettingValueOut.of(setting.current),
            worker=maybe(SettingValueOut.of, row.worker),
            differs=row.differs,
        )


class ServiceOut(ResponseBody):
    host: str = Field(description="The host name of its process (in Docker: the container).")
    version: str = Field(description="Its version of Lekto.")
    config_file: str | None = Field(description="The configuration file it read; null: none.")
    time_zone: str | None = Field(
        default=None,
        description="The time zone it counts days and times of day in, as `TZ` names it "
        "(`Europe/Berlin`); null: `TZ` is not set, UTC.",
    )
    recorded_at: datetime | None = Field(
        description="When the worker kept its view, at its start; null for the API."
    )

    @classmethod
    def of(cls, view: ConfigurationView) -> ServiceOut:
        return cls(
            host=view.host,
            version=view.version,
            config_file=view.config_file,
            time_zone=view.time_zone,
            recorded_at=view.recorded_at,
        )


class DatesOut(ResponseBody):
    last_day: date | None = Field(
        description="The day the last run ran for, in the worker's time zone; null: none yet."
    )
    last_at: datetime | None = Field(description="When it ran.")
    next_at: datetime | None = Field(
        description=(
            "When the next run is due (`LEKTO_RULE_DATE_TIME` in the worker's time zone); a "
            "time past: it is due now. Null while none is queued: no worker has started."
        )
    )


class ConfigurationOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "api": {
                        "host": "lekto",
                        "version": "0.17.0",
                        "config_file": "/config/lekto.yaml",
                        "time_zone": "Europe/Berlin",
                        "recorded_at": None,
                    },
                    "worker": {
                        "host": "lekto",
                        "version": "0.17.0",
                        "config_file": "/config/lekto.yaml",
                        "time_zone": "Europe/Berlin",
                        "recorded_at": "2026-12-07T21:00:00Z",
                    },
                    "settings": [
                        {
                            "name": "log_level",
                            "key": "log.level",
                            "section": "log",
                            "role": "both",
                            "secret": False,
                            "default": "INFO",
                            "api": {
                                "value": "DEBUG",
                                "is_set": True,
                                "source": "file",
                                "secret_file": None,
                            },
                            "worker": {
                                "value": "INFO",
                                "is_set": True,
                                "source": "default",
                                "secret_file": None,
                            },
                            "differs": True,
                        }
                    ],
                    "dates": {
                        "last_day": "2026-12-07",
                        "last_at": "2026-12-07T06:00:00Z",
                        "next_at": "2026-12-08T06:00:00Z",
                    },
                }
            ]
        }
    )

    api: ServiceOut
    worker: ServiceOut | None = Field(
        description="The worker that started last; null while none has kept its view."
    )
    settings: list[SettingOut] = Field(description="Every setting, in the order of the reference.")
    dates: DatesOut = Field(
        description="The daily run of the rules by date and of `document.date_reached`."
    )

    @classmethod
    def of(cls, overview: ConfigurationOverview) -> ConfigurationOut:
        last = overview.dates_last
        return cls(
            api=ServiceOut.of(overview.api),
            worker=maybe(ServiceOut.of, overview.worker),
            settings=[SettingOut.of(row) for row in overview.rows],
            dates=DatesOut(
                last_day=None if last is None else last.day,
                last_at=None if last is None else last.at,
                next_at=overview.dates_next,
            ),
        )
