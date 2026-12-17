"""Errors raised by the core. Inbound adapters map them to their protocol (e.g. HTTP status).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-domain.md`.
"""

from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from lekto.core.domain.reasons import Reason


class DomainError(Exception):
    """Base class for all errors of the core. Raised with a `Reason`
    (`.knowledge/architecture/reasons-with-codes.md`), its message is the reason's English text and
    `reason` keeps the code; raised with a text, `reason` is that text with the code `error`."""

    def __init__(self, message: str | Reason = "", *args: object) -> None:
        if isinstance(message, str):
            super().__init__(message, *args)
            self._reason: Reason | None = None
        else:
            super().__init__(message.text, *args)
            self._reason = message

    @property
    def reason(self) -> Reason:
        from lekto.core.domain.reasons import ReasonCode, because

        return self._reason or because(ReasonCode.ERROR, detail=str(self))


class NotFoundError(DomainError):
    """The entity does not exist, or the caller may not know that it exists."""

    def __init__(self, kind: str, id: UUID | str, reason: Reason | None = None) -> None:
        from lekto.core.domain.reasons import ReasonCode, because

        super().__init__(reason or because(ReasonCode.NOT_FOUND, kind=kind, id=str(id)))
        self.kind = kind
        self.id = id


class PermissionDeniedError(DomainError):
    """The caller may see the entity but not perform the action."""


class SpaceWriteDeniedError(PermissionDeniedError):
    """Filing into a space or moving a document there needs write access to it; `space_id`
    names the space."""

    def __init__(self, space_id: object, name: str) -> None:
        from lekto.core.domain.reasons import ReasonCode, because

        super().__init__(because(ReasonCode.NO_WRITE_ACCESS_TO_SPACE, space=name))
        self.space_id = space_id


class ValidationError(DomainError):
    """A value or a change breaks a rule of the domain model."""


class InputError(ValidationError):
    """One part of a request is not what it may be, as a check of its form finds it: `field`
    names the part (`cursor`)."""

    def __init__(self, field: str, reason: Reason) -> None:
        super().__init__(reason)
        self.field = field


class OpenFieldsError(ValidationError):
    """Confirming a document needs a decision on each of its open fields."""

    def __init__(self, fields: tuple[str, ...]) -> None:
        from lekto.core.domain.reasons import ReasonCode, because

        super().__init__(because(ReasonCode.OPEN_FIELDS, fields=list(fields)))
        self.fields = fields


class InvalidTransitionError(DomainError):
    """The processing state does not allow the requested node or action."""


class ConflictError(DomainError):
    """The change collides with existing data, e.g. a name that is already taken."""


class DuplicateDocumentError(ConflictError):
    """The same file lies in Lekto already: every file exists once per installation. `existing`
    names the document if the caller may read it, else None (it lies in a space they cannot
    see); `version` the number of its earlier version that has the file, None for the current
    one."""

    def __init__(self, existing: UUID | None, *, version: int | None = None) -> None:
        from lekto.core.domain.reasons import ReasonCode, because

        if existing is None:
            reason = because(ReasonCode.DUPLICATE_UNSEEN)
        elif version is None:
            reason = because(ReasonCode.DUPLICATE_OF, id=str(existing))
        else:
            reason = because(ReasonCode.DUPLICATE_OF_VERSION, id=str(existing), version=version)
        super().__init__(reason)
        self.existing = existing
        self.version = version


class ConcurrencyError(ConflictError):
    """The entity was changed by someone else since it was read (stale version)."""


class UnprocessableDocumentError(DomainError):
    """The file cannot be processed, e.g. because it is damaged or encrypted. A node that raises
    it fails at once, without a retry."""


class UnsupportedMediaTypeError(ValidationError):
    """The file type is not supported."""


class ImageError(ValidationError):
    """An image of a supported type cannot be read: it is damaged, or it would be too large
    once decoded (a decompression bomb)."""


class LogoFetchError(DomainError):
    """No logo could be fetched from a website: none it declares fits, or the site cannot be
    reached safely (an address that is not public, no HTTPS, too slow, too large)."""


class LogoFetchDisabledError(DomainError):
    """Lekto does not fetch logos (`LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` is off)."""


class PresetsUnavailableError(DomainError):
    """The presets of `lektohq/lekto-presets` cannot be read: switched off
    (`LEKTO_PRESETS_ENABLED`), or GitHub could not be reached."""


class AuthenticationError(DomainError):
    """The caller could not be authenticated: wrong or missing credentials, an expired or
    revoked session or token, a deactivated account. The message never says which."""


class SecondFactorRequiredError(AuthenticationError):
    """The password was right; the account needs a TOTP or recovery code as well."""


class TooManyAttemptsError(DomainError):
    """Too many attempts (failed sign-ins, test deliveries, open event streams); further ones
    are refused for `retry_after`."""

    def __init__(
        self,
        retry_after: timedelta,
        reason: Reason | str = "too many failed attempts; try again later",
    ) -> None:
        super().__init__(reason)
        self.retry_after = retry_after


class IdentityProviderError(DomainError):
    """The identity provider could not be reached or answered with something unusable."""


class LanguageModelError(DomainError):
    """The language model could not be reached or answered with an error (HTTP status, time
    out, unusable response). The node is retried."""


class ImagesRefusedError(LanguageModelError):
    """The endpoint refused a request because of the page images it carried: its model takes
    none (`LEKTO_LLM_PAGE_IMAGES`)."""


class EmbeddingsError(DomainError):
    """The embedding model could not be reached or answered with an error."""


class SearchError(DomainError):
    """The search index failed."""


class SearchUnavailableError(SearchError):
    """The search index is not configured, cannot be reached or does not answer in time. Index
    jobs are repeated."""


class SearchIndexError(SearchError):
    """The search index refused a request or a task failed (e.g. vectors of the wrong length)."""


class ClassifierError(DomainError):
    """The classifier cannot learn from the examples (too few, no text) or cannot read a model
    (damaged, or written in another format)."""


class ClassifierUnavailableError(DomainError):
    """No classifier is configured (`LEKTO_CLASSIFIER_TYPE=none`)."""


class PatternTimeoutError(DomainError):
    """A regular expression of a rule took longer than its time limit."""


class MissingValueError(DomainError):
    """A template writes a value the document does not have (`path`, e.g. `field.la_brutto`).
    What the template was for is left as it is; `{% if %}` or `| default` make a part
    optional."""

    def __init__(self, path: str) -> None:
        super().__init__(f"{path} has no value")
        self.path = path
