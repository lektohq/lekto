"""PyYAML's text adapter passes the contract."""

import pytest

from lekto.adapters.outbound.pyyaml import PyYamlText
from tests.contracts.yaml_text import YamlTextContract


@pytest.fixture
def yaml_text() -> PyYamlText:
    return PyYamlText()


class TestPyYamlText(YamlTextContract):
    pass
