"""Where document content goes: language model, embedding, vision model and search endpoints
outside the local network are reported at start, because document text (or the pages, for the
vision model) leaves the system there; so is a search index used without a key."""

import ipaddress

from lekto.composition.settings import Settings

# Host names that stay in the local network: Docker service names have no dot.
_LOCAL_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa", ".localhost")


def is_local_host(host: str) -> bool:
    """True for loopback, private and link-local addresses and local names."""
    host = host.strip("[]").lower().rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost" or "." not in host or host.endswith(_LOCAL_SUFFIXES)
    return address.is_private or address.is_loopback or address.is_link_local


def external_endpoints(settings: Settings) -> dict[str, str]:
    """The configured endpoints that are not local: variable name to host."""
    found: dict[str, str] = {}
    for name in ("llm_base_url", "embedding_base_url", "vlm_base_url", "meilisearch_url"):
        url = getattr(settings, name)
        if url is not None and url.host is not None and not is_local_host(url.host):
            found[f"LEKTO_{name.upper()}"] = url.host
    return found


def unguarded_search(settings: Settings) -> bool:
    """Whether Lekto uses the search index without a key: a Meilisearch without a master key
    hands the text of every document to anyone who reaches it (M13 2-01,
    `.knowledge/closed/m13-hardening.md`)."""
    return settings.meilisearch_url is not None and settings.meilisearch_api_key is None
