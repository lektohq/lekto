"""The release workflow's `image_tags.py` and the core read and order a version alike. The script
runs without Lekto installed, so it has its own copy of both."""

import importlib.util
import itertools
import sys
from pathlib import Path
from types import ModuleType

import pytest

from lekto.core.domain import releases

SCRIPT = Path(__file__).resolve().parents[3] / ".github" / "scripts" / "image_tags.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("image_tags", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


image_tags = load()
VERSIONS = (
    "0.9.9",
    "v0.10.0-rc-1",
    "v0.10.0-rc.1",
    "0.10.0",
    "v1.0.0-alpha",
    "v1.0.0-alpha.1",
    "v1.0.0-alpha.beta",
    "v1.0.0-beta",
    "v1.0.0-beta.2",
    "v1.0.0-beta.11",
    "v1.0.0-rc.1",
    "v1.0.0",
    " v1.0.1 ",
    "v1.10.0",
    "v1.10.0--",
)
NO_VERSIONS = (
    "",
    "latest",
    "v1.2",
    "1.2.0.beta1",
    "v1.2.0+build.5",
    "v01.2.3",
    "vv1.0.0",
    "V1.0.0",
    "v1.0.0-",
    "v1.0.0-rc_1",
)


def test_both_use_one_expression() -> None:
    assert image_tags._VERSION.pattern == releases._VERSION.pattern


@pytest.mark.parametrize("tag", VERSIONS)
def test_both_read_a_version_alike(tag: str) -> None:
    script, core = image_tags.Version(tag), releases.Version.parse(tag)

    assert core is not None
    assert (script.text, script.core, script.pre) == (core.text, core.core, core.pre)
    assert script.beta is not core.stable


@pytest.mark.parametrize("tag", NO_VERSIONS)
def test_both_refuse_what_is_no_version(tag: str) -> None:
    with pytest.raises(ValueError):
        image_tags.Version(tag)
    assert releases.Version.parse(tag) is None


def test_both_order_alike() -> None:
    compared = 0
    for first, second in itertools.product(VERSIONS, repeat=2):
        script = image_tags.Version(first), image_tags.Version(second)
        core = releases.Version.parse(first), releases.Version.parse(second)
        assert core[0] is not None and core[1] is not None
        assert (script[0] < script[1], script[0] == script[1]) == (
            core[0] < core[1],
            core[0] == core[1],
        ), (first, second)
        compared += 1
    assert compared == len(VERSIONS) ** 2
