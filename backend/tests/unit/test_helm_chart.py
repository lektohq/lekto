"""The Helm chart sets a variable only where its value differs from Lekto's default, of which it
keeps a copy (`docker/helm/lekto/templates/_helpers.tpl`, `values.yaml`): each copy is what
`Settings` and the image (`ENV` of the `Dockerfile`) have, and the times to stop follow each other,
in Kubernetes and in the Compose examples."""

import re
from datetime import timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import yaml

from lekto.composition.settings import ENV_PREFIX, FILE_SUFFIX, Settings, variable_of
from tests.builders import settings_of

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "docker" / "helm" / "lekto"
COMPOSE = ("compose.yml", "compose.postgres.yml")

# `"LEKTO_TRASH_DAYS" (list $values.trash.days 30)`
SETTING = re.compile(r'^ +"([A-Z0-9_]+)" \(list \$values\.([\w.]+) ("[^"]*"|\S+)\)$', re.MULTILINE)
NAMES_OF_THE_CHART = {"LEKTO_CONFIG_FILE": ""}
"""What the chart sets besides the settings and the variables of the image, with its default."""


@cache
def helpers() -> str:
    return (CHART / "templates" / "_helpers.tpl").read_text(encoding="utf-8")


@cache
def values() -> dict[str, Any]:
    read: dict[str, Any] = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    return read


@cache
def of_the_image() -> dict[str, str]:
    """The `ENV` of the image: name and value."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    block = re.findall(r"^ENV ((?:.*\\\n)*.*)$", dockerfile, re.MULTILINE)[-1]
    return dict(re.findall(r"(\w+)=(\S+)", block))


def text(value: object) -> str:
    """A value of the chart as Helm writes it (`toString`)."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def at(path: str) -> str:
    """The value of `values.yaml` at `path` (`trash.days`)."""
    found: Any = values()
    for part in path.split("."):
        found = found[part]
    return text(found)


def copies() -> list[tuple[str, str, str]]:
    """Each variable with its place in the values and the copy of its default."""
    found = [(name, path, copy.strip('"')) for name, path, copy in SETTING.findall(helpers())]
    # The models': `"LLM" (dict "type" "openai-compatible" …)` and the names of their fields.
    block = helpers().split('{{- define "lekto.modelEnv" -}}')[1]
    pair = re.compile(r'"(\w+)" ("[^"]*"|[\d.]+)')
    defaults, models = block.split("{{- $models := dict")
    common = dict(pair.findall(defaults.split("{{- $defaults")[0]))
    of_model = {
        name: dict(pair.findall(given))
        for name, given in re.findall(r'"(\w+)" \(dict (.*)\)', defaults.split("$defaults")[1])
    }
    for model, path, fields in re.findall(
        r'"(\w+)" \(dict "path" "([\w.]+)" .*? "fields" \(dict(.*?)\)\)', models, re.DOTALL
    ):
        for field, suffix in (common | dict(pair.findall(fields))).items():
            name = f"{ENV_PREFIX}{model}_{suffix.strip('"')}"
            found.append((name, f"{path}.{field}", of_model[model].get(field, "").strip('"')))
    return found


def shipped(name: str) -> object:
    """What holds where the chart sets nothing: of the image, else of `Settings`."""
    if name in of_the_image():
        return of_the_image()[name]
    if name in NAMES_OF_THE_CHART:
        return NAMES_OF_THE_CHART[name]
    field = name.removeprefix(ENV_PREFIX).lower()
    if field not in Settings.model_fields and name.endswith(FILE_SUFFIX):
        assert field.removesuffix("_file") in Settings.model_fields, name
        return None
    return getattr(settings_of(), field)


def test_the_copies_are_found() -> None:
    names = [name for name, _, _ in copies()]
    assert len(names) == len(set(names)) and len(names) >= 105
    assert {"PUID", "LEKTO_TRASH_DAYS", "LEKTO_LLM_MAX_TEXT", "LEKTO_VISION_READ"} <= set(names)
    assert "LEKTO_OIDC_SCOPES" in names


@pytest.mark.parametrize(("name", "path", "copy"), copies(), ids=lambda value: value)
def test_a_default_of_the_chart_is_lektos(name: str, path: str, copy: str) -> None:
    assert at(path) == copy, f"{path} in values.yaml and _helpers.tpl"
    default = shipped(name)
    field = name.removeprefix(ENV_PREFIX).lower()
    if copy == "":
        assert default in (None, "")
    elif name in of_the_image():
        assert copy == default
    else:
        assert getattr(settings_of(**{field: copy}), field) == default


def test_the_scripts_of_the_image_know_the_same_user() -> None:
    scripts = ROOT / "deploy" / "image" / "rootfs"
    for script in ("etc/s6-overlay/scripts/init-lekto", "usr/local/bin/lekto-run"):
        fallbacks = dict(
            re.findall(r"\$\{(PUID|PGID):-(\d+)\}", (scripts / script).read_text(encoding="utf-8"))
        )
        assert fallbacks == {name: of_the_image()[name] for name in ("PUID", "PGID")}, script


def test_each_time_to_stop_is_longer_than_the_one_inside() -> None:
    """The worker finishes its jobs, s6 waits for the services, then the container is killed."""
    worker = settings_of().worker_shutdown_timeout
    image = of_the_image()
    s6 = timedelta(milliseconds=int(image["S6_SERVICES_GRACETIME"]))
    last = timedelta(milliseconds=int(image["S6_KILL_GRACETIME"]))
    assert worker < s6, f"{variable_of('worker_shutdown_timeout')} and S6_SERVICES_GRACETIME"
    assert s6 + last < timedelta(seconds=values()["terminationGracePeriodSeconds"])
    for name in COMPOSE:
        compose = (ROOT / "docker" / name).read_text(encoding="utf-8")
        (seconds,) = re.findall(r"^ +stop_grace_period: (\d+)s$", compose, re.MULTILINE)
        assert s6 + last < timedelta(seconds=int(seconds)), name
