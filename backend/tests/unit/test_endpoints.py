from typing import Any

import pytest
from pydantic import SecretStr

from lekto.composition.endpoints import external_endpoints, is_local_host, unguarded_search
from lekto.composition.settings import Settings
from lekto.core.domain.addresses import is_public


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "127.0.0.1",
        "::1",
        "[::1]",
        "127.128.129.23",
        "192.168.1.2",
        "172.16.0.1",
        "fd00::1",
        "169.254.1.1",
        "ollama",
        "host.docker.internal",
        "macmini.local",
        "nas.lan",
        "nas.home.arpa",
    ],
)
def test_local_hosts(host: str) -> None:
    assert is_local_host(host)


@pytest.mark.parametrize(
    "host", ["api.openai.com", "api.example.com", "8.8.8.8", "2001:4860:4860::8888"]
)
def test_external_hosts(host: str) -> None:
    assert not is_local_host(host)


@pytest.mark.parametrize(
    "address",
    ["100.64.0.7", "192.88.99.1", "224.0.0.1", "10.0.0.5", "2002:c000:204::1", "1.1.1.1"],
)
def test_an_address_is_local_where_it_is_not_public(address: str) -> None:
    """One rule with webhooks and logos; 100.64.0.0/10 is also what Tailscale gives."""
    assert is_local_host(address) is not is_public(address)


def test_external_endpoints() -> None:
    values: dict[str, Any] = {
        "llm_base_url": "http://ollama:11434/v1",
        "llm_model": "m",
        "embedding_base_url": "https://api.example.com/v1",
        "embedding_model": "e",
    }
    settings = Settings(**values)
    assert external_endpoints(settings) == {"LEKTO_EMBEDDING_BASE_URL": "api.example.com"}
    assert external_endpoints(Settings()) == {}


def test_search_index_content_leaves_the_network() -> None:
    external: dict[str, Any] = {"meilisearch_url": "https://search.example.com"}
    assert external_endpoints(Settings(**external)) == {
        "LEKTO_MEILISEARCH_URL": "search.example.com"
    }
    local: dict[str, Any] = {"meilisearch_url": "http://meilisearch:7700"}
    assert external_endpoints(Settings(**local)) == {}


def test_page_images_for_the_vision_model_leave_the_network() -> None:
    """Only when a person asks, but then the pages themselves."""
    external: dict[str, Any] = {
        "vision_base_url": "https://chat.example.com/api",
        "vision_model": "v",
    }
    assert external_endpoints(Settings(**external)) == {"LEKTO_VISION_BASE_URL": "chat.example.com"}
    local: dict[str, Any] = {"vision_base_url": "http://ollama:11434/v1", "vision_model": "v"}
    assert external_endpoints(Settings(**local)) == {}


def test_a_search_index_without_a_key() -> None:
    url: dict[str, Any] = {"meilisearch_url": "http://meilisearch:7700"}
    assert unguarded_search(Settings(**url)) == "LEKTO_MEILISEARCH_API_KEY"
    assert unguarded_search(Settings(**url, meilisearch_api_key=SecretStr("a-key"))) is None
    assert unguarded_search(Settings()) is None  # no search index at all
