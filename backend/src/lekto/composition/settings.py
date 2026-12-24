"""Configuration: environment variables prefixed `LEKTO_`, and a configuration file below them
(`.knowledge/architecture/lekto-reasons-composition.md`).

A setting comes from the environment, else from the configuration file that `LEKTO_CONFIG_FILE`
names (`config_file`), else its default. Secrets can also be passed as `LEKTO_<NAME>_FILE`
(Docker secrets), in the file as `<name>_file`: the content of the file named is the value.
Setting both is an error.
"""

import difflib
import functools
import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time, timedelta
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AnyHttpUrl,
    BeforeValidator,
    ByteSize,
    Field,
    PrivateAttr,
    SecretStr,
    ValidationError,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from lekto.adapters.outbound.crypto import decode_key
from lekto.adapters.outbound.liquid import language_name
from lekto.adapters.outbound.webpush.sender import private_key_of as vapid_key_of
from lekto.composition.config_file import read_config_file
from lekto.composition.errors import ConfigurationError
from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.identifiers import DOMAIN
from lekto.core.domain.identity import ProviderGroups
from lekto.core.domain.trash import DEFAULT_DAYS as DEFAULT_TRASH_DAYS
from lekto.core.services.documents import TEXT_MAX
from lekto.core.services.rules.retroactive import MAX_APPLY_DOCUMENTS

ENV_PREFIX = "LEKTO_"
FILE_SUFFIX = "_FILE"
# The variable that names the configuration file (`lekto --config FILE` sets it); no setting.
CONFIG_FILE_VARIABLE = ENV_PREFIX + "CONFIG_FILE"
# The time zone Lekto counts days and times of day in (`time_zone`): no setting of its own, the
# variable every program reads.
TIME_ZONE_VARIABLE = "TZ"
# Settings only their variable sets (`LEKTO_ROLE`, which the image's `stage2-hook` reads); a
# configuration file that names one is refused.
ENVIRONMENT_ONLY = frozenset({"role"})

# Where a setting's value comes from: the environment wins over the file, the file over the
# default.
type Source = Literal["environment", "file", "default"]

# Which service reads a setting (`docs/reference/configuration.md`, column Role): these only the
# API, these only the worker, every other both.
API_ONLY = frozenset({
    "admin_password", "admin_username", "api_forwarded_allow_ips", "api_host",
    "api_max_request_size", "api_max_text", "api_port", "embedding_query_prefix", "mcp_enabled",
    "oidc_admin_group", "oidc_auto_create", "oidc_client_id", "oidc_client_secret",
    "oidc_display_name", "oidc_groups_claim", "oidc_issuer", "oidc_scopes", "oidc_username_claim",
    "presets_enabled", "search_embed_timeout", "search_min_meaning_score",
    "search_semantic_ratio", "session_cookie_secure", "session_max_age", "ui_dir",
    "ui_shortcut_url", "webhook_max_per_user", "webhook_secret_grace",
})  # fmt: skip
WORKER_ONLY = frozenset({
    "cleanup_interval", "embedding_document_prefix", "llm_anthropic_effort", "llm_api_key",
    "llm_base_url", "llm_max_tags", "llm_max_text", "llm_model", "llm_page_images",
    "llm_response_format", "llm_seed", "llm_temperature", "llm_timeout", "llm_type",
    "mail_render_timeout", "master_data_contact_match_threshold", "meilisearch_task_timeout",
    "neighbours_count", "neighbours_min_similarity", "ocr_languages", "ocr_timeout",
    "pdf_separator_codes", "pipeline_max_attempts", "pipeline_retry_delay", "search_chunk_size",
    "search_max_chunks", "search_max_text", "search_rebuild_timeout", "search_reconcile_interval",
    "vision_anthropic_effort", "vision_api_key", "vision_timeout", "vision_type",
    "webhook_concurrency", "webhook_disable_after", "webhook_max_attempts", "webhook_retry_delay",
    "worker_concurrency", "worker_poll_interval", "worker_shutdown_timeout",
})  # fmt: skip

# Sections of two words; every other section is the first word of a name.
LONG_SECTIONS = ("master_data", "update_check")
# The settings without a section.
UNSECTIONED = frozenset({"role", "secret_key", "public_url"})
# The subsections of a section, the word after it: a variant (`db_sqlite_path`,
# `storage_s3_bucket`, `llm_anthropic_effort`) or a kind of master data (`master_data_contact_…`).
SUBSECTIONS = {
    "db": ("sqlite",),
    "storage": ("s3",),
    "llm": ("anthropic",),
    "vision": ("anthropic",),
    "master_data": ("contact",),
}

# The settings of a model that only one API uses: the setting that chooses the API and the API
# that uses them. With another API chosen they are ignored, with a warning where they are given
# (`ignored`).
ONE_API_ONLY: dict[str, tuple[str, str]] = {
    "llm_temperature": ("llm_type", "openai-compatible"),
    "llm_seed": ("llm_type", "openai-compatible"),
    "llm_response_format": ("llm_type", "openai-compatible"),
    "llm_anthropic_effort": ("llm_type", "anthropic"),
    "vision_anthropic_effort": ("vision_type", "anthropic"),
}


def role_of(name: str) -> Literal["api", "worker", "both"]:
    """Which service reads the setting `name`."""
    return "api" if name in API_ONLY else "worker" if name in WORKER_ONLY else "both"


def section_of(name: str) -> str | None:
    """The section of the setting `name`, as in the configuration file: the first word of its
    name (`master_data` and `update_check` two); None for those without one."""
    if name in UNSECTIONED:
        return None
    return next((long for long in LONG_SECTIONS if name.startswith(long + "_")), name.split("_")[0])


def key_of(name: str) -> str:
    """The name of the setting `name` as the configuration file nests it, its parts joined with
    dots: `db.host`, `storage.s3.bucket`, `master_data.contact.logo_fetch_enabled`,
    `secret_key`. The web UI names a setting so; the variable is `LEKTO_` and `name` in upper
    case."""
    section = section_of(name)
    if section is None or section == name:
        return name
    rest = name.removeprefix(section + "_")
    sub = next((sub for sub in SUBSECTIONS.get(section, ()) if rest.startswith(sub + "_")), None)
    return f"{section}.{rest}" if sub is None else f"{section}.{sub}.{rest.removeprefix(sub + '_')}"


# The settings that hold several values in one text, and what joins them; the configuration
# file may give them as a list.
LIST_SEPARATORS = {
    "api_forwarded_allow_ips": ",",
    "oidc_scopes": " ",
    "master_data_contact_free_mail_domains": ",",
    "ocr_languages": "+",
    "pdf_separator_codes": ",",
    "search_locales": "+",
}

# The secret key of the devcontainer (`.devcontainer/compose.yml`); refused with secure cookies.
DEVELOPMENT_SECRET_KEY = "ZGV2LWtleS1kZXYta2V5LWRldi1rZXktZGV2LWtleS0="

# The roles that run the API and the worker (`LEKTO_ROLE`).
API_ROLES = frozenset({"all", "api"})
WORKER_ROLES = frozenset({"all", "worker"})
# Credentials in URLs (`http://user:password@host`) must not reach logs, error messages or the
# page of the settings.
_URL_USERINFO = re.compile(r"(?<=://)[^/@\s]+@")

LogLevel = Annotated[
    Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
    BeforeValidator(lambda value: value.upper() if isinstance(value, str) else value),
]


_NUMBER = re.compile(r"\d+(\.\d+)?")


@functools.cache
def _lowercase_choices(settings_cls: type[BaseSettings]) -> frozenset[str]:
    """The fields whose value is one of a few lower-case words (`Literal[...]`); for them
    `LEKTO_ROLE=API` is accepted. Derived from the annotations."""
    names: set[str] = set()
    for name, field in settings_cls.model_fields.items():
        annotation = field.annotation
        members = (
            get_args(annotation) if get_origin(annotation) in (Union, UnionType) else (annotation,)
        )
        for member in members:
            choices = get_args(member) if get_origin(member) is Literal else ()
            if choices and all(isinstance(c, str) and c == c.lower() for c in choices):
                names.add(name)
    return frozenset(names)


def _seconds(value: Any) -> Any:
    """Durations are seconds (`30`, `1.5`); ISO 8601 (`PT1H`, `P7D`) works too."""
    if isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
        return float(value)
    return value


# A positive duration, configured in seconds.
Seconds = Annotated[timedelta, BeforeValidator(_seconds), Field(gt=timedelta(0))]

_TIME_OF_DAY = re.compile(r"(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)")


def _time_of_day(value: Any) -> Any:
    """A time of day as `HH:MM` (`07:00`, `7:30`), to the minute."""
    if isinstance(value, str):
        found = _TIME_OF_DAY.fullmatch(value.strip())
        if found is None:
            raise ValueError("a time of day as HH:MM, from 00:00 to 23:59")
        return time(int(found.group("hour")), int(found.group("minute")))
    return value


def _locale(value: str) -> str:
    language_name(value)  # a locale whose language a prompt can name
    return value


def _domains(value: str) -> str:
    """Domains, comma-separated, in lower case; ValueError names what is none."""
    value = value.lower()
    for item in filter(None, map(str.strip, value.split(","))):
        if DOMAIN.fullmatch(item) is None:
            raise ValueError(f"{item!r} is no domain such as mail.example.org")
    return value


def _line_breaks(value: str) -> str:
    """`\\n` (a backslash and an n) for a line break."""
    return value.replace("\\n", "\n")


def _unset_if_none(value: Any) -> Any:
    return None if isinstance(value, str) and value.strip().lower() == "none" else value


# The API of a model's endpoint (`llm_type`, `vision_type`), and how much Anthropic's model
# thinks and writes (`output_config.effort`).
ModelApi = Literal["openai-compatible", "anthropic"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
# `none` leaves the temperature to the endpoint.
Temperature = Annotated[Annotated[float, Field(ge=0, le=2)] | None, BeforeValidator(_unset_if_none)]


class Settings(BaseSettings):
    """All technical settings. Business data (users, spaces, rules, ...) is not configuration."""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_ignore_empty=True,
        extra="ignore",
    )

    # Which services run in this container (read by the s6 init scripts).
    role: Literal["all", "api", "worker"] = "all"

    # Where the values came from (`load_settings`).
    _config_file: Path | None = PrivateAttr(default=None)
    _sources: dict[str, Source] = PrivateAttr(default_factory=dict)
    _secret_files: dict[str, str] = PrivateAttr(default_factory=dict)
    _config_warnings: tuple[str, ...] = PrivateAttr(default=())
    _time_zone: str | None = PrivateAttr(default=None)

    log_format: Literal["console", "json"] = "json"
    log_level: LogLevel = "INFO"

    # Database: SQLite or Postgres.
    db_type: Literal["sqlite", "postgres"] = "sqlite"
    db_sqlite_path: Path = Path("data/lekto.db")
    db_host: str | None = None
    db_port: Annotated[int, Field(ge=1, le=65535)] = 5432
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
    db_ssl_mode: (
        Literal["disable", "allow", "prefer", "require", "verify-ca", "verify-full"] | None
    ) = None
    db_ssl_root_cert: Path | None = None

    # Object store: local filesystem or S3 (e.g. Garage).
    storage_type: Literal["filesystem", "s3"] = "filesystem"
    storage_path: Path = Path("data/objects")
    storage_s3_endpoint_url: AnyHttpUrl | None = None
    storage_s3_region: str = "us-east-1"
    storage_s3_bucket: str | None = None
    storage_s3_access_key_id: SecretStr | None = None
    storage_s3_secret_access_key: SecretStr | None = None
    storage_s3_path_style: bool = True

    # API (Uvicorn).
    api_host: str = "0.0.0.0"
    # 0: the operating system picks a free port; the start line `api started` names it.
    api_port: Annotated[int, Field(ge=0, le=65535)] = 8000
    api_max_upload_size: Annotated[ByteSize, Field(gt=0)] = ByteSize(100 * 1024 * 1024)
    # Every other request body (JSON).
    api_max_request_size: Annotated[ByteSize, Field(gt=0)] = ByteSize(1024 * 1024)
    # The built web UI (`web/build`), served under `/ui`; unset: no UI. The image sets it.
    ui_dir: Path | None = None
    # Addresses of reverse proxies whose X-Forwarded-For is trusted (comma-separated, `*` for
    # all); the client address counts failed sign-ins per source. Required with secure cookies.
    api_forwarded_allow_ips: str | None = None

    # Identity. The secret key (32 bytes, base64) encrypts TOTP secrets; required for the API.
    secret_key: SecretStr | None = None
    # The first admin: created at API start while there is no admin at all.
    admin_username: str | None = None
    admin_password: SecretStr | None = None
    session_idle_timeout: Seconds = timedelta(days=1)
    session_max_age: Seconds = timedelta(days=30)
    # `false` only for development over plain HTTP: the session cookie loses `Secure`.
    session_cookie_secure: bool = True
    # Where browsers and webhook consumers reach Lekto (e.g. `https://lekto.example.org`): the
    # API needs it for OIDC; the worker for the address a webhook answers a task at (a rule step
    # that asks one, a model call) and the links of webhook templates.
    public_url: AnyHttpUrl | None = None

    # OpenID Connect (optional): one provider, Authorization Code Flow with PKCE.
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_scopes: str = "openid profile email"
    oidc_display_name: str = "Single sign-on"
    # Create a local account at the first sign-in of an unknown provider account.
    oidc_auto_create: bool = False
    # The ID token claim that names a new account.
    oidc_username_claim: str = "preferred_username"
    # The ID token claim that lists the user's groups at the provider (`groups`); unset: they
    # give no roles. Set, a linked user has at each sign-in the roles named as their groups.
    oidc_groups_claim: str | None = None
    # With the claim: the group whose members are admins; unset: the role admin is set by hand.
    oidc_admin_group: str | None = None

    # Webhooks: how many a user may have; how long a renewed secret's predecessor still signs.
    webhook_max_per_user: Annotated[int, Field(ge=1, le=1000)] = 20
    webhook_secret_grace: Seconds = timedelta(hours=24)
    # Delivery (worker): time per attempt, attempts per event with a doubling delay (up to one
    # hour), failed deliveries in a row until a webhook is switched off, parallel deliveries.
    webhook_timeout: Annotated[Seconds, Field(ge=timedelta(seconds=1), le=timedelta(minutes=2))] = (
        timedelta(seconds=10)
    )
    webhook_max_attempts: Annotated[int, Field(ge=1, le=50)] = 10
    webhook_retry_delay: Seconds = timedelta(seconds=30)
    webhook_disable_after: Annotated[int, Field(ge=1, le=10_000)] = 20
    webhook_concurrency: Annotated[int, Field(ge=1, le=64)] = 4
    # Whose webhooks may reach addresses that are not public (the own network, the machine): API
    # (saving) and worker (sending).
    webhook_private_targets: Literal["all", "admins", "none"] = "admins"

    # MCP: the endpoint `/api/v1/mcp` of the API (tools for AI clients, API tokens as bearer),
    # and the most characters one `documents_text` call returns.
    mcp_enabled: bool = True
    api_max_text: Annotated[int, Field(ge=1000, le=1_000_000)] = TEXT_MAX

    # Worker: background jobs, event delivery and cleanup.
    worker_concurrency: Annotated[int, Field(ge=1, le=64)] = 2
    worker_poll_interval: Seconds = timedelta(seconds=1)
    worker_shutdown_timeout: Seconds = timedelta(seconds=30)
    pipeline_max_attempts: Annotated[int, Field(ge=1, le=20)] = 3
    pipeline_retry_delay: Seconds = timedelta(seconds=30)
    event_poll_interval: Seconds = timedelta(seconds=1)
    event_max_attempts: Annotated[int, Field(ge=1, le=100)] = 10
    cleanup_interval: Seconds = timedelta(hours=1)
    cleanup_retention: Seconds = timedelta(days=7)

    # The trash: how many days a deleted document lies there before it goes for good; 0: two
    # hours (the trash is never off).
    trash_days: Annotated[int, Field(ge=0, le=3650)] = DEFAULT_TRASH_DAYS

    # Processing: OCR (OCRmyPDF, Tesseract language codes joined by `+`); the text is read from
    # the archive's text layer as it is set (PDFium), which needs no settings.
    ocr_languages: Annotated[str, Field(pattern=r"^[a-z_]+(\+[a-z_]+)*$")] = "deu+eng"
    ocr_timeout: Seconds = timedelta(minutes=10)
    # PDFium reads the pages of a PDF (codes, the text layer before OCR, page images, the text
    # as it is set, the places of quotes) in a child process with a time limit.
    pdf_timeout: Seconds = timedelta(minutes=10)
    # Separator sheets: a page with a code whose whole text is one of these (comma-separated,
    # any case) splits a stack that comes in there; empty: stacks are never split.
    pdf_separator_codes: Annotated[str, Field(max_length=1000)] = "PATCHT"
    # A mail is set as a PDF (WeasyPrint) in a child process with a time limit.
    mail_render_timeout: Seconds = timedelta(minutes=2)
    # The address space each program Lekto starts may take (OCRmyPDF with Ghostscript, Tesseract
    # and its other tools; the mail renderer; PDFium): a document that makes them allocate more
    # fails its step, not the worker.
    worker_max_child_memory: Annotated[ByteSize, Field(gt=0)] = ByteSize(2 * 1024**3)
    # Fetching mail (IMAP): connecting to the server, and each of its answers.
    mail_timeout: Seconds = timedelta(seconds=30)

    # Search: Meilisearch holds the index of full text and vectors.
    meilisearch_url: AnyHttpUrl | None = None
    meilisearch_api_key: SecretStr | None = None
    # The active index; a rebuild fills `<name>-rebuild` and swaps it in.
    meilisearch_index: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")] = "lekto-documents"
    meilisearch_timeout: Seconds = timedelta(seconds=30)
    # How long a write waits for its task (indexing a batch of documents).
    meilisearch_task_timeout: Seconds = timedelta(minutes=2)
    # Languages of the documents (ISO 639-3 codes joined by `+`), for tokenising.
    search_locales: Annotated[str, Field(pattern=r"^[a-z]{3}(\+[a-z]{3})*$")] = "deu+eng"
    # Hybrid search: the weight of the meaning against the words (0: words only, 1: meaning
    # only) when a request does not say; the wait for the embedding of a query, after which
    # the search falls back to the words.
    search_semantic_ratio: Annotated[float, Field(ge=0, le=1)] = 0.5
    search_embed_timeout: Seconds = timedelta(seconds=5)
    # A document found by the meaning alone, not by a word, is left out below this score. It
    # depends on the model; `lekto evaluate-search` measures it ("The floor of the meaning").
    # Unset: none.
    search_min_meaning_score: Annotated[float | None, Field(ge=0, le=1)] = None
    # Indexing: characters of text per document; the text is cut into sections of about
    # `search_chunk_size` characters that get a vector each, at most `search_max_chunks`.
    search_max_text: Annotated[int, Field(ge=1000, le=10_000_000)] = 200_000
    search_chunk_size: Annotated[int, Field(ge=100, le=100_000)] = 1500
    search_max_chunks: Annotated[int, Field(ge=1, le=100)] = 8
    # The index is compared with the database this often; a rebuild may take this long.
    search_reconcile_interval: Seconds = timedelta(hours=6)
    search_rebuild_timeout: Seconds = timedelta(hours=6)

    # Language model: an OpenAI-compatible endpoint (Ollama, cloud) or Anthropic's Messages API
    # (directly or through a gateway); embeddings: an OpenAI-compatible endpoint. The base URL
    # includes the version path, e.g. `http://ollama:11434/v1`, `https://api.anthropic.com/v1`.
    llm_type: ModelApi = "openai-compatible"
    llm_base_url: AnyHttpUrl | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    # Temperature, seed and response format: OpenAI-compatible only (`ONE_API_ONLY`).
    llm_temperature: Temperature = 0.0
    llm_seed: int | None = None
    llm_timeout: Seconds = timedelta(minutes=5)
    # `json_object` for providers without JSON Schema support; the answer is checked anyway.
    llm_response_format: Literal["json_schema", "json_object"] = "json_schema"
    # How much Anthropic's model thinks and writes; None leaves it to the model.
    llm_anthropic_effort: Effort | None = None
    # Characters of document text in a prompt; longer documents are shortened.
    llm_max_text: Annotated[int, Field(ge=1000, le=1_000_000)] = 12_000
    # Tags listed in a prompt; with more, those named in the text come first.
    llm_max_tags: Annotated[int, Field(ge=1, le=10_000)] = 200
    # Images of the document's first pages that go with its text to the model; 0: none.
    llm_page_images: Annotated[int, Field(ge=0, le=10)] = 0
    embedding_base_url: AnyHttpUrl | None = None
    embedding_model: str | None = None
    embedding_api_key: SecretStr | None = None
    embedding_timeout: Seconds = timedelta(minutes=1)
    # Length of the vectors (`bge-m3`: 1024); the search index needs it to be set up.
    embedding_dimensions: Annotated[int, Field(ge=1, le=65535)] | None = None
    # Some models want a hint in front of the text (e5: `query:` and `passage:`; Qwen3-Embedding
    # an instruction, then `Query:` on a line of its own); a space separates it from the text.
    # `\n` stands for a line break.
    embedding_query_prefix: Annotated[str, AfterValidator(_line_breaks)] | None = None
    embedding_document_prefix: Annotated[str, AfterValidator(_line_breaks)] | None = None
    # A vision language model that reads a document's pages when a person asks for it (`POST
    # /documents/{id}/vision`), or by itself as `vision_read` says: an OpenAI-compatible endpoint
    # or Anthropic's Messages API, whose model takes images. The page images go there. Reading a
    # whole document has this time limit; one page at most five minutes.
    vision_type: ModelApi = "openai-compatible"
    vision_base_url: AnyHttpUrl | None = None
    vision_model: str | None = None
    vision_api_key: SecretStr | None = None
    vision_timeout: Seconds = timedelta(minutes=30)
    vision_anthropic_effort: Effort | None = None
    # When the model reads without being asked (`VisionRead`): `request` never, `fallback`
    # where Tesseract read a page poorly or found no text, `primary` wherever OCR reads; the
    # last two need the model.
    vision_read: Literal["request", "fallback", "primary"] = "request"

    # Classification: how well a name must match (`Thresholds.accept`): the model's sender names
    # an existing contact, a recipient's name a user, from this similarity on (also the lowest
    # confidence shown for a value taken); an existing contact is suggested from the second.
    master_data_contact_match_threshold: Annotated[float, Field(gt=0, le=1)] = 0.9
    master_data_contact_suggest_threshold: Annotated[float, Field(gt=0, le=1)] = 0.75
    # Domains of mail providers beside those Lekto knows (`identifiers.free_mail`), where
    # anyone can have an address: they tell no contact (comma-separated).
    master_data_contact_free_mail_domains: (
        Annotated[str, Field(max_length=10_000), AfterValidator(_domains)] | None
    ) = None
    # Share of unsure content words (noise left out, `domain.reading.is_noise`) from which a
    # value's place counts as poorly read, and the value is only suggested: the 20 content
    # words nearest to it (`domain.reading.surroundings`), else its recognised page.
    ocr_poor_reading_threshold: Annotated[float, Field(gt=0, le=1)] = 0.08
    # The currency of an amount in a document that shows none (ISO 4217).
    locale_currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] = "EUR"

    # The classifier, trained from confirmed documents (`none`: no classifier signal): the
    # confirmed documents before the first model, the confirmations since the last one before
    # another, and how sure a prediction must be to name its class, by field (calibrated with
    # `lekto calibrate`: `.knowledge/decisions/2026-12-05-calibrated-thresholds.md`).
    classifier_type: Literal["scikit-learn", "none"] = "scikit-learn"
    classifier_min_examples: Annotated[int, Field(ge=2, le=1_000_000)] = 20
    classifier_retrain_after: Annotated[int, Field(ge=1, le=1_000_000)] = 25
    classifier_contact_threshold: Annotated[float, Field(gt=0, le=1)] = 0.65
    classifier_document_type_threshold: Annotated[float, Field(gt=0, le=1)] = 0.65
    classifier_topic_threshold: Annotated[float, Field(gt=0, le=1)] = 0.65
    classifier_space_threshold: Annotated[float, Field(gt=0, le=1)] = 0.8
    classifier_tag_threshold: Annotated[float, Field(gt=0, le=1)] = 0.8
    # Similar confirmed documents that vote on a new one's contact, topic, tags and space (needs
    # the search index with embeddings); 0 turns them off. Only those at least this similar
    # vote (0: all).
    neighbours_count: Annotated[int, Field(ge=0, le=20)] = 5
    neighbours_min_similarity: Annotated[float, Field(ge=0, le=1)] = 0.85

    # Web push (notifications on the devices of people): Lekto's VAPID key (32 bytes, base64url;
    # `lekto vapid-key` makes one) and the contact the push services may write to (`mailto:` or
    # `https:`), set together or neither. Without them Lekto sends no notification.
    push_vapid_private_key: SecretStr | None = None
    push_subject: Annotated[str, Field(pattern=r"^(mailto:|https://)\S+$")] | None = None

    # The iCloud link of the shortcut "An Lekto senden" for iPhone, iPad and Mac
    # (docs/use/shortcut.md): the web UI offers to set it up. Unset: the web UI shows nothing of
    # the shortcut.
    ui_shortcut_url: Annotated[str, Field(pattern=r"^https://\S+$")] | None = None

    # Logos of contacts: fetched from the contact's own website (its domain entered among its
    # identifiers) when on. Off, Lekto never asks their websites; uploads work either way.
    master_data_contact_logo_fetch_enabled: bool = False

    # Whether a newer Lekto is out: the worker asks GitHub every hour for the releases of
    # lektohq/lekto (it sees the address and `Lekto/<version>`, nothing else). Off, it never asks.
    update_check_enabled: bool = True

    # Presets: the import dialog lists those of lektohq/lekto-presets, read from GitHub when it
    # opens (the archive of `main`, held an hour; GitHub sees the address and `Lekto/<version>`).
    # Off, Lekto never asks; pasted presets import either way.
    presets_enabled: bool = True

    # Rules: the time limit of one regular expression, the characters of document text that
    # text conditions see, the documents one retroactive application may cover, and the time
    # of day (in the time zone of `TZ`) the rules with the trigger `date` run: the worker runs
    # them then, the API names it to the rule editor.
    rule_pattern_timeout: Seconds = timedelta(milliseconds=200)
    rule_max_text: Annotated[int, Field(ge=1000, le=10_000_000)] = 200_000
    rule_max_apply_documents: Annotated[int, Field(ge=1, le=MAX_APPLY_DOCUMENTS)] = 1000
    rule_date_time: Annotated[time, BeforeValidator(_time_of_day)] = time(7, 0)
    # Templates of rules and title patterns write dates and amounts in this locale (`de`,
    # `en_US`, ...; Babel's names); the head of a mail set as a PDF speaks its language too
    # (German, else English), and the language model names a new document type in its language
    # while no type is listed (`ClassificationPolicy.naming_language`).
    locale_code: Annotated[str, AfterValidator(_locale)] = "de"

    @model_validator(mode="before")
    @classmethod
    def _normalise(cls, data: Any) -> Any:
        """Strip whitespace, treat blank values as unset, lower-case the choices."""
        if not isinstance(data, dict):
            return data
        values: dict[str, Any] = {}
        for name, value in data.items():
            if isinstance(value, str):
                if not value.strip():
                    continue
                if name in _lowercase_choices(cls):
                    value = value.strip().lower()
                elif name not in secret_fields(cls):
                    value = value.strip()
            values[name] = value
        return values

    @model_validator(mode="after")
    def _check_consistency(self) -> Settings:
        problems: list[str] = []
        if self.db_type == "postgres":
            problems += _missing(self, "db_type", "db_host", "db_name", "db_user", "db_password")
        if self.db_ssl_root_cert is not None:
            if self.db_ssl_mode not in ("verify-ca", "verify-full"):
                problems.append(
                    f"{named('db_ssl_root_cert')} needs "
                    f"{named('db_ssl_mode', 'verify-ca or verify-full')}: only those check the "
                    "server's certificate"
                )
            if not self.db_ssl_root_cert.is_file():
                problems.append(f"{named('db_ssl_root_cert')}: no file at {self.db_ssl_root_cert}")
        if self.storage_type == "s3":
            problems += _missing(
                self,
                "storage_type",
                "storage_s3_endpoint_url",
                "storage_s3_bucket",
                "storage_s3_access_key_id",
                "storage_s3_secret_access_key",
            )
        if (
            self.role in API_ROLES
            and self.session_cookie_secure
            and self.api_forwarded_allow_ips is None
        ):
            problems.append(
                f"{named('api_forwarded_allow_ips')} is required with "
                f"{named('session_cookie_secure', 'true')}: secure cookies need a TLS-terminating "
                "proxy in front of Lekto; name its address "
                "(`*` only if the proxy sets X-Forwarded-For itself, replacing what clients "
                "send). For development over plain HTTP set "
                f"{named('session_cookie_secure', 'false')}"
            )
        if (
            self.role in API_ROLES
            and self.ui_dir is not None
            and not (self.ui_dir / "index.html").is_file()
        ):
            problems.append(
                f"{named('ui_dir')}: no index.html in {self.ui_dir}; point it at the built web UI "
                "or leave it unset to serve the API only"
            )
        if self.secret_key is None:
            # The API encrypts TOTP and webhook secrets, the worker decrypts the latter to sign.
            problems.append(f"{named('secret_key')} is required")
        if self.secret_key is not None:
            try:
                key = decode_key(self.secret_key.get_secret_value())
            except ValueError as error:
                problems.append(
                    f"{named('secret_key')}: {error}; create one with `openssl rand -base64 32`"
                )
            else:
                if self.session_cookie_secure and key == decode_key(DEVELOPMENT_SECRET_KEY):
                    problems.append(
                        f"{named('secret_key')} is the development key from the repository; "
                        "create one with `openssl rand -base64 32`"
                    )
        if (self.admin_username is None) != (self.admin_password is None):
            problems.append(
                f"{named('admin_username')} and {named('admin_password')} must be set together"
            )
        if self.session_max_age < self.session_idle_timeout:
            problems.append(
                f"{named('session_max_age')} must not be shorter than "
                f"{named('session_idle_timeout')}"
            )
        problems += self._oidc_problems()
        if (self.push_vapid_private_key is None) != (self.push_subject is None):
            problems.append(
                f"{named('push_vapid_private_key')} and {named('push_subject')} must be set "
                "together"
            )
        if self.push_vapid_private_key is not None:
            try:
                vapid_key_of(self.push_vapid_private_key.get_secret_value())
            except ValueError:
                problems.append(
                    f"{named('push_vapid_private_key')}: not a VAPID private key (32 bytes, "
                    "base64url); create one with `lekto vapid-key`"
                )
        for prefix in ("llm", "embedding", "vision"):
            url, model = f"{prefix}_base_url", f"{prefix}_model"
            if (getattr(self, url) is None) != (getattr(self, model) is None):
                problems.append(f"{named(url)} and {named(model)} must be set together")
        if self.vision_read != "request" and self.vision_base_url is None:
            problems.append(
                f"{named('vision_read', self.vision_read)} needs a vision language model "
                f"({named('vision_base_url')} and {named('vision_model')})"
            )
        if (
            self.meilisearch_url is not None
            and self.embedding_base_url is not None
            and self.embedding_dimensions is None
        ):
            problems.append(
                f"{named('embedding_dimensions')} is required with {named('meilisearch_url')} "
                f"and {named('embedding_base_url')}: the search index is set up for vectors of "
                "that length (`bge-m3`: 1024)"
            )
        if self.master_data_contact_suggest_threshold > self.master_data_contact_match_threshold:
            problems.append(
                f"{named('master_data_contact_suggest_threshold')} must not be above "
                f"{named('master_data_contact_match_threshold')}"
            )
        if problems:
            # A ConfigurationError, not a ValueError: pydantic does not wrap it.
            raise ConfigurationError(_report(problems))
        return self

    def items_of(self, name: str) -> tuple[str, ...]:
        """The values of a setting that holds several in one text (`LIST_SEPARATORS`), without
        blanks around them and without empty ones."""
        separator = LIST_SEPARATORS[name]
        # Any whitespace separates where a space does.
        parts = (getattr(self, name) or "").split(None if separator == " " else separator)
        return tuple(part.strip() for part in parts if part.strip())

    @property
    def oidc_enabled(self) -> bool:
        return self.oidc_issuer is not None

    def _oidc_problems(self) -> list[str]:
        names = ("oidc_issuer", "oidc_client_id", "oidc_client_secret")
        given = [getattr(self, name) is not None for name in names]
        if not any(given):
            return []
        if not all(given):
            return [f"{', '.join(named(name) for name in names)} must be set together"]
        problems = []
        assert self.oidc_issuer is not None
        if not re.fullmatch(r"https://[^\s/?#]+(/[^\s?#]*)?", self.oidc_issuer):
            problems.append(f"{named('oidc_issuer')}: must be an https URL without query")
        if "openid" not in self.items_of("oidc_scopes"):
            problems.append(f"{named('oidc_scopes')}: must contain 'openid'")
        if self.public_url is None:
            problems.append(f"{named('public_url')} is required with OIDC (for the redirect URI)")
        if self.oidc_admin_group is not None and self.oidc_groups_claim is None:
            problems.append(
                f"{named('oidc_admin_group')} needs {named('oidc_groups_claim')}: the claim "
                "that names the groups"
            )
        return problems

    @property
    def provider_groups(self) -> ProviderGroups | None:
        """How the provider's groups give roles; None without OIDC or without the claim."""
        if not self.oidc_enabled or self.oidc_groups_claim is None:
            return None
        return ProviderGroups(self.oidc_groups_claim, self.oidc_admin_group)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            _EnvironmentSource(settings_cls),
            _SecretFileSource(settings_cls),
            _ConfigFileSource(settings_cls),
        )

    @property
    def config_file(self) -> Path | None:
        """The configuration file read (`LEKTO_CONFIG_FILE`); None without one."""
        return self._config_file

    @property
    def sources(self) -> Mapping[str, Source]:
        """Where each setting's value came from, by name; empty unless `load_settings` made
        the settings."""
        return self._sources

    @property
    def secret_files(self) -> Mapping[str, str]:
        """The file each secret read from a file came from (`LEKTO_<NAME>_FILE`, `<name>_file`),
        by name; empty unless `load_settings` made the settings."""
        return self._secret_files

    @property
    def config_warnings(self) -> tuple[str, ...]:
        """What is wrong with the configuration file without stopping Lekto."""
        return self._config_warnings

    def applies(self, name: str) -> bool:
        """Whether the API chosen for its model uses the setting `name` (`ONE_API_ONLY`); every
        other setting applies."""
        if name not in ONE_API_ONLY:
            return True
        selector, api = ONE_API_ONLY[name]
        return bool(getattr(self, selector) == api)

    @property
    def ignored(self) -> tuple[str, ...]:
        """The settings given, not left at their default, that the API chosen for their model
        does not use: with `llm_type` `anthropic` temperature, seed and response format, with
        `openai-compatible` the effort of the language or the vision language model. Lekto warns
        of them at start and sends none of them."""
        return tuple(
            name
            for name in ONE_API_ONLY
            if not self.applies(name) and self.sources.get(name, "default") != "default"
        )

    @property
    def time_zone(self) -> str | None:
        """The time zone `TZ` names; None without one (UTC). Set by `load_settings`."""
        return self._time_zone

    @property
    def zone(self) -> ZoneInfo:
        """The time zone days and times of day are counted in: `TZ`'s, else UTC."""
        return UTC_ZONE if self._time_zone is None else ZoneInfo(self._time_zone)

    def describe(self) -> dict[str, Any]:
        """The effective configuration for logging; secrets and the credentials of URLs are
        masked."""
        return {
            name: _mask_userinfo(value) if isinstance(value, str) else value
            for name, value in self.model_dump(mode="json").items()
        }


def _given(environ: Mapping[str, str]) -> dict[str, str]:
    """The variables of `environ` that are set, by their upper-case names: a blank one counts as
    not set."""
    return {key.upper(): value for key, value in environ.items() if value.strip()}


class _EnvironmentSource(EnvSettingsSource):
    """The environment's variables, those that are blank left out: they count as not set."""

    def _load_env_vars(self) -> Mapping[str, str | None]:
        return {
            name: value
            for name, value in super()._load_env_vars().items()
            if value is None or value.strip()
        }


class _SecretFileSource(PydanticBaseSettingsSource):
    """Reads secrets from the file named by `LEKTO_<NAME>_FILE`."""

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        raise NotImplementedError  # unused: __call__ handles all fields at once

    def __call__(self) -> dict[str, Any]:
        environ = _given(os.environ)
        values: dict[str, Any] = {}
        for name in secret_fields(self.settings_cls):
            variable = variable_of(name)
            file_variable = variable + FILE_SUFFIX
            path = environ.get(file_variable)
            if path is None:
                continue
            if variable in environ:
                raise ConfigurationError(
                    f"{variable} and {file_variable} are both set; use only one of them"
                )
            values[name] = _read_secret(file_variable, path)
        return values


class _ConfigFileSource(PydanticBaseSettingsSource):
    """Reads the configuration file named by `LEKTO_CONFIG_FILE`, below the environment."""

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        raise NotImplementedError  # unused: __call__ handles all fields at once

    def __call__(self) -> dict[str, Any]:
        path = config_file_path()
        return {} if path is None else dict(read_settings_file(path).values)


def config_file_path(environ: Mapping[str, str] | None = None) -> Path | None:
    """The configuration file `LEKTO_CONFIG_FILE` names; None without one."""
    value = _given(os.environ if environ is None else environ).get(CONFIG_FILE_VARIABLE, "")
    return Path(value.strip()) if value else None


@dataclass(frozen=True)
class SettingsFile:
    """The settings of a configuration file, checked against the names of the settings."""

    path: Path
    values: Mapping[str, str]
    """By name: the text of each setting given (a list joined), a secret's `_file` read."""
    secret_files: Mapping[str, str]
    """By name: the file of each secret given as `<name>_file`."""
    warnings: tuple[str, ...]


def read_settings_file(path: Path) -> SettingsFile:
    """The settings `path` gives. ConfigurationError for a file that cannot be read, a name
    that is no setting (with the likeliest meant), one renamed (with its new name), a setting
    only the environment sets (`ENVIRONMENT_ONLY`), a list for a setting of one value, a secret
    given twice or its file unreadable; a setting removed only warns."""
    file = read_config_file(path)
    secrets = set(secret_fields(Settings))
    values: dict[str, str] = {}
    secret_files: dict[str, str] = {}
    problems: list[str] = []
    warnings: list[str] = []
    for key, value in file.items():
        if value is None and _is_section(key):
            continue  # a section with no entry: nothing is set
        name = key.removesuffix("_file")
        if key != name and name in secrets:
            if file.get(name) is not None:
                problems.append(f"{name} and {key} are both set; use only one of them")
            elif isinstance(value, list):
                problems.append(f"{key}: one path, not a list")
            elif value is not None:
                try:
                    values[name] = _read_secret(key, value.strip())
                except ConfigurationError as error:
                    problems.append(str(error))
                secret_files[name] = value.strip()
        elif key in ENVIRONMENT_ONLY:
            problems.append(
                f"{key} is set in the environment as {variable_of(key)}, not in the file"
            )
        elif key in Settings.model_fields:
            if isinstance(value, list):
                if key not in LIST_SEPARATORS:
                    problems.append(f"{key}: one value, not a list")
                    continue
                value = LIST_SEPARATORS[key].join(item.strip() for item in value) or None
            if value is not None:
                values[key] = value
        elif (problem := _unknown_key(key)) is not None:
            problems.append(problem)
        else:
            warnings.append(f"{key} is no setting any more and is left alone: {_removed(key)}")
    if problems:
        raise ConfigurationError(_report(problems, f"Invalid configuration file {path}"))
    given = sorted(name for name in values if name in secrets and f"{name}_file" not in file)
    if given and _readable_by_all(path):
        warnings.append(
            f"{path} holds secrets ({', '.join(given)}) and every user of the machine can read "
            "it; let only Lekto's user read it (chmod 600) or name files of the secrets "
            "(<name>_file)"
        )
    return SettingsFile(path, values, secret_files, tuple(warnings))


def _is_section(key: str) -> bool:
    """Whether `key` begins the names of settings, as a section `llm:` does `llm_model`."""
    return any(name.startswith(key + "_") for name in Settings.model_fields)


def _key(variable: str) -> str:
    """A variable's key in the configuration file: `LEKTO_DB_HOST` is `db_host`."""
    return variable.removeprefix(ENV_PREFIX).lower()


def _unknown_key(key: str) -> str | None:
    """Why `key` (no setting) stops Lekto; None for a setting removed, which only warns. The
    likeliest name meant is named, with its variable where only the environment sets it."""
    variable = ENV_PREFIX + key.upper()
    base, suffix = (
        (variable.removesuffix(FILE_SUFFIX), "_file")
        if variable.endswith(FILE_SUFFIX)
        else (variable, "")
    )
    if base in RENAMED:
        return f"{key} was renamed to {_key(RENAMED[base])}{suffix}"
    if base in SPLIT:
        return f"{key} was split into {', '.join(_key(new) for new in SPLIT[base])}"
    if base in REMOVED:
        return None
    if variable == CONFIG_FILE_VARIABLE:
        return f"{key} is set in the environment or with `lekto --config FILE`, not in the file"
    names = list(Settings.model_fields) + [f"{name}_file" for name in secret_fields(Settings)]
    likely = difflib.get_close_matches(key, names, n=1)
    if not likely:
        return f"{key} is no setting"
    meant = likely[0]
    if meant in ENVIRONMENT_ONLY:
        return (
            f"{key} is no setting; did you mean {meant}? It is set in the environment as "
            f"{variable_of(meant)}"
        )
    return f"{key} is no setting; did you mean {meant}?"


def _removed(key: str) -> str:
    return REMOVED[(ENV_PREFIX + key.upper()).removesuffix(FILE_SUFFIX)]


def _readable_by_all(path: Path) -> bool:
    try:
        return bool(path.stat().st_mode & stat.S_IROTH)
    except OSError:
        return False


def _read_secret(variable: str, path: str) -> str:
    try:
        content = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigurationError(
            f"{variable}: cannot read '{path}': {error.strerror or error}"
        ) from error
    except UnicodeDecodeError as error:
        raise ConfigurationError(f"{variable}: '{path}' is not valid UTF-8 text") from error
    value = content.removesuffix("\n").removesuffix("\r")
    if not value.strip():
        raise ConfigurationError(f"{variable}: '{path}' is empty")
    return value


def secret_fields(settings_cls: type[BaseSettings]) -> list[str]:
    return [
        name
        for name, field in settings_cls.model_fields.items()
        if SecretStr in get_args(field.annotation)
    ]


def _mask_userinfo(text: str) -> str:
    return _URL_USERINFO.sub("***@", text)


def variable_of(field_name: str) -> str:
    """The variable of a setting: `llm_max_text` is `LEKTO_LLM_MAX_TEXT`."""
    return ENV_PREFIX + field_name.upper()


def named(field_name: str, value: object = None) -> str:
    """A setting as a message names it: its variable, with `=value` if one is given; while a
    configuration file is read (`LEKTO_CONFIG_FILE`) its key there too, as in
    `LEKTO_API_FORWARDED_ALLOW_IPS (api.forwarded_allow_ips in the file)` (`key_of`)."""
    named = variable_of(field_name) if value is None else f"{variable_of(field_name)}={value}"
    if config_file_path() is None or field_name in ENVIRONMENT_ONLY:
        return named
    return f"{named} ({key_of(field_name)} in the file)"


def reported(settings: Settings, *field_names: str) -> dict[str, object]:
    """The values of settings under the names of their variables, for a report; a setting
    without a value as empty text."""
    values = {variable_of(name): getattr(settings, name) for name in field_names}
    return {name: "" if value is None else value for name, value in values.items()}


def _missing(settings: Settings, selector: str, *names: str) -> list[str]:
    value = getattr(settings, selector)
    return [
        f"{named(name)} is required when {named(selector, value)}"
        for name in names
        if getattr(settings, name) is None
    ]


# Variables of the migration client (`migration/`), which shares the environment of the
# development instance; they are no settings of Lekto itself.
MIGRATION_PREFIX = ENV_PREFIX + "MIGRATION_"

# The version the image sets from the tag of its release (`lekto.__version__`); no setting.
VERSION_VARIABLE = ENV_PREFIX + "VERSION"


def find_unknown_variables(environ: Mapping[str, str] | None = None) -> list[str]:
    """`LEKTO_` variables that match no setting; usually typos. The migration client's
    `LEKTO_MIGRATION_*` and the image's `LEKTO_VERSION` are left alone."""
    environ = os.environ if environ is None else environ
    secrets = {variable_of(name) + FILE_SUFFIX for name in secret_fields(Settings)}
    known = {variable_of(name) for name in Settings.model_fields} | secrets
    known |= {VERSION_VARIABLE, CONFIG_FILE_VARIABLE}
    return sorted(
        key
        for key in environ
        if key.upper().startswith(ENV_PREFIX)
        and not key.upper().startswith(MIGRATION_PREFIX)
        and key.upper() not in known
    )


RENAMED: dict[str, str] = {
    "LEKTO_STEP_MAX_ATTEMPTS": "LEKTO_PIPELINE_MAX_ATTEMPTS",
    "LEKTO_STEP_RETRY_DELAY": "LEKTO_PIPELINE_RETRY_DELAY",
    # One scheme for all names (`.knowledge/decisions/2026-12-07-config-file-and-names.md`).
    "LEKTO_DB_SSLMODE": "LEKTO_DB_SSL_MODE",
    "LEKTO_DB_SSLROOTCERT": "LEKTO_DB_SSL_ROOT_CERT",
    "LEKTO_S3_ENDPOINT_URL": "LEKTO_STORAGE_S3_ENDPOINT_URL",
    "LEKTO_S3_REGION": "LEKTO_STORAGE_S3_REGION",
    "LEKTO_S3_BUCKET": "LEKTO_STORAGE_S3_BUCKET",
    "LEKTO_S3_ACCESS_KEY_ID": "LEKTO_STORAGE_S3_ACCESS_KEY_ID",
    "LEKTO_S3_SECRET_ACCESS_KEY": "LEKTO_STORAGE_S3_SECRET_ACCESS_KEY",
    "LEKTO_S3_PATH_STYLE": "LEKTO_STORAGE_S3_PATH_STYLE",
    "LEKTO_UPLOAD_MAX_SIZE": "LEKTO_API_MAX_UPLOAD_SIZE",
    "LEKTO_REQUEST_MAX_SIZE": "LEKTO_API_MAX_REQUEST_SIZE",
    "LEKTO_FORWARDED_ALLOW_IPS": "LEKTO_API_FORWARDED_ALLOW_IPS",
    "LEKTO_MCP_TEXT_MAX": "LEKTO_API_MAX_TEXT",
    "LEKTO_SHORTCUT_URL": "LEKTO_UI_SHORTCUT_URL",
    "LEKTO_COOKIE_SECURE": "LEKTO_SESSION_COOKIE_SECURE",
    "LEKTO_WEBHOOKS_PER_USER": "LEKTO_WEBHOOK_MAX_PER_USER",
    "LEKTO_CHILD_MAX_MEMORY": "LEKTO_WORKER_MAX_CHILD_MEMORY",
    "LEKTO_NODE_MAX_ATTEMPTS": "LEKTO_PIPELINE_MAX_ATTEMPTS",
    "LEKTO_NODE_RETRY_DELAY": "LEKTO_PIPELINE_RETRY_DELAY",
    "LEKTO_EVENTS_POLL_INTERVAL": "LEKTO_EVENT_POLL_INTERVAL",
    "LEKTO_EVENTS_MAX_ATTEMPTS": "LEKTO_EVENT_MAX_ATTEMPTS",
    "LEKTO_RETENTION": "LEKTO_CLEANUP_RETENTION",
    "LEKTO_POOR_READING_THRESHOLD": "LEKTO_OCR_POOR_READING_THRESHOLD",
    "LEKTO_SEPARATOR_CODES": "LEKTO_PDF_SEPARATOR_CODES",
    "LEKTO_SEARCH_MEANING_MIN_SCORE": "LEKTO_SEARCH_MIN_MEANING_SCORE",
    "LEKTO_LLM_INPUT_BUDGET": "LEKTO_LLM_MAX_TEXT",
    "LEKTO_VLM_BASE_URL": "LEKTO_VISION_BASE_URL",
    "LEKTO_VLM_MODEL": "LEKTO_VISION_MODEL",
    "LEKTO_VLM_API_KEY": "LEKTO_VISION_API_KEY",
    "LEKTO_VLM_TIMEOUT": "LEKTO_VISION_TIMEOUT",
    "LEKTO_VLM_READ": "LEKTO_VISION_READ",
    "LEKTO_CONFIDENCE_THRESHOLD": "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD",
    "LEKTO_CONTACT_SUGGEST_THRESHOLD": "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD",
    "LEKTO_CLASSIFIER": "LEKTO_CLASSIFIER_TYPE",
    "LEKTO_CLASSIFIER_THRESHOLD_CONTACT": "LEKTO_CLASSIFIER_CONTACT_THRESHOLD",
    "LEKTO_CLASSIFIER_THRESHOLD_TYPE": "LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD",
    "LEKTO_CLASSIFIER_THRESHOLD_TOPIC": "LEKTO_CLASSIFIER_TOPIC_THRESHOLD",
    "LEKTO_CLASSIFIER_THRESHOLD_SPACE": "LEKTO_CLASSIFIER_SPACE_THRESHOLD",
    "LEKTO_CLASSIFIER_THRESHOLD_TAGS": "LEKTO_CLASSIFIER_TAG_THRESHOLD",
    "LEKTO_NEIGHBOURS": "LEKTO_NEIGHBOURS_COUNT",
    "LEKTO_LOGO_FETCH": "LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED",
    "LEKTO_UPDATE_CHECK": "LEKTO_UPDATE_CHECK_ENABLED",
    "LEKTO_RULES_PATTERN_TIMEOUT": "LEKTO_RULE_PATTERN_TIMEOUT",
    "LEKTO_RULES_MAX_TEXT": "LEKTO_RULE_MAX_TEXT",
    "LEKTO_RULES_APPLY_MAX_DOCUMENTS": "LEKTO_RULE_MAX_APPLY_DOCUMENTS",
    "LEKTO_TEMPLATE_LOCALE": "LEKTO_LOCALE_CODE",
    "LEKTO_DEFAULT_CURRENCY": "LEKTO_LOCALE_CURRENCY",
}
"""Variables of earlier versions and their names now; setting an old one (or its `_FILE`
variant) is an error."""

SPLIT: dict[str, tuple[str, ...]] = {
    "LEKTO_CLASSIFIER_THRESHOLD": (
        "LEKTO_CLASSIFIER_CONTACT_THRESHOLD",
        "LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD",
        "LEKTO_CLASSIFIER_TOPIC_THRESHOLD",
        "LEKTO_CLASSIFIER_SPACE_THRESHOLD",
        "LEKTO_CLASSIFIER_TAG_THRESHOLD",
    ),
}
"""Variables of earlier versions that became several, one for each of what they set; setting
an old one is an error, as for `RENAMED`."""

REMOVED: dict[str, str] = {}
"""Variables of earlier versions that are gone, and what to do instead. In the configuration file
they are warned about and left alone (any other name that is no setting stops Lekto); in the
environment they are unknown variables, as every other."""


def load_settings() -> Settings:
    """Read and validate the configuration from the process environment and the configuration
    file it names.

    Raises ConfigurationError with a message that names the offending variables or keys.
    """
    present = _given(os.environ)
    renamed = [
        f"{old}{suffix} was renamed to {new}"
        for old, new in RENAMED.items()
        for suffix in ("", FILE_SUFFIX)
        if old + suffix in present
    ] + [
        f"{old}{suffix} was split into {', '.join(new)}"
        for old, new in SPLIT.items()
        for suffix in ("", FILE_SUFFIX)
        if old + suffix in present
    ]
    if renamed:
        raise ConfigurationError("; ".join(renamed))
    path = config_file_path()
    file = None if path is None else read_settings_file(path)
    sources = _sources(os.environ, {} if file is None else file.values)
    try:
        settings = Settings()
    except ValidationError as error:
        raise ConfigurationError(_format(error, sources, path)) from error
    settings._config_file = path
    settings._sources = sources
    settings._secret_files = _secret_files(os.environ, sources, file)
    settings._config_warnings = () if file is None else file.warnings
    settings._time_zone = time_zone(os.environ)
    return settings


def time_zone(environ: Mapping[str, str]) -> str | None:
    """The time zone `TZ` names in `environ`, an IANA name (`Europe/Berlin`); None where it is
    not set or blank (UTC). ConfigurationError for a name that is no known time zone."""
    name = environ.get(TIME_ZONE_VARIABLE, "").strip()
    if not name:
        return None
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        raise ConfigurationError(
            _report(
                [
                    f"{TIME_ZONE_VARIABLE} is {name!r}, which is no known time zone "
                    "(an IANA name such as Europe/Berlin)"
                ]
            )
        ) from None
    return name


def _secret_files(
    environ: Mapping[str, str], sources: Mapping[str, Source], file: SettingsFile | None
) -> dict[str, str]:
    """The file each secret came from, where it came from one."""
    variables = _given(environ)
    found: dict[str, str] = {}
    for name in secret_fields(Settings):
        if sources[name] == "environment" and variable_of(name) not in variables:
            found[name] = variables[variable_of(name) + FILE_SUFFIX].strip()
        elif sources[name] == "file" and file is not None and name in file.secret_files:
            found[name] = file.secret_files[name]
    return found


def _sources(environ: Mapping[str, str], file: Mapping[str, str]) -> dict[str, Source]:
    """Where each setting's value comes from, as `Settings` reads them."""
    given = _given(environ)
    secrets = set(secret_fields(Settings))
    sources: dict[str, Source] = {}
    for name in Settings.model_fields:
        variable = variable_of(name)
        if variable in given or (name in secrets and variable + FILE_SUFFIX in given):
            sources[name] = "environment"
        else:
            sources[name] = "file" if name in file else "default"
    return sources


def _report(lines: list[str], heading: str = "Invalid configuration") -> str:
    return f"{heading}:\n" + "\n".join(f"  - {line}" for line in lines)


def _format(error: ValidationError, sources: Mapping[str, Source], path: Path | None) -> str:
    """The errors by setting: under its key in the configuration file where the value came
    from there, else under its variable."""
    secrets = set(secret_fields(Settings))
    lines: list[str] = []
    for item in error.errors():
        name = str(item["loc"][0])
        where = f"{name} in {path}" if sources.get(name) == "file" else variable_of(name)
        line = f"{where}: {item['msg']}"
        if name not in secrets:
            line += f" (got {_mask_userinfo(repr(item['input']))})"
        lines.append(line)
    return _report(lines)
