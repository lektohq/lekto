"""Where document content goes: document text (or the pages: for the vision model, and with
`LEKTO_LLM_PAGE_IMAGES` for the language model) goes to the language model, embedding, vision
model and search endpoints. Those outside the local network are reported at start, and so is a
search index used without a key (`.knowledge/architecture/lekto-reasons-composition.md`)."""

from lekto.composition.settings import ENV_PREFIX, Settings
from lekto.core.domain.addresses import is_localhost, is_public, literal

# Host names without a dot (Docker service names) stay in the local network.
_LOCAL_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa")


def is_local_host(host: str) -> bool:
    """Whether `host` is a local name or an address that is not public (`is_public`)."""
    host = host.strip("[]").lower().rstrip(".")
    address = literal(host)
    if address is not None:
        return not is_public(address)
    return is_localhost(host) or "." not in host or host.endswith(_LOCAL_SUFFIXES)


def external_endpoints(settings: Settings) -> dict[str, str]:
    """The configured endpoints that are not local: variable name to host."""
    found: dict[str, str] = {}
    for name in ("llm_base_url", "embedding_base_url", "vision_base_url", "meilisearch_url"):
        url = getattr(settings, name)
        if url is not None and url.host is not None and not is_local_host(url.host):
            found[_variable(name)] = url.host
    return found


def unguarded_search(settings: Settings) -> str | None:
    """The variable of the key Lekto uses the search index without, None with a key or without
    an index (`.knowledge/closed/m13-hardening.md`)."""
    key = "meilisearch_api_key"  # read by its name, the name of its variable
    if settings.meilisearch_url is None or getattr(settings, key) is not None:
        return None
    return _variable(key)


def _variable(setting: str) -> str:
    """The variable of `setting`, a field of the settings, for a report."""
    return ENV_PREFIX + setting.upper()
