"""Domain errors map to HTTP statuses here, as problem details (RFC 9457); every endpoint
documents the problems it can return (`.knowledge/architecture/lekto-reasons-rest.md`)."""

import logging
import math
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from lekto.adapters.inbound.problems import (
    MAX_INPUT_ERRORS,
    PROBLEM_JSON,
    PROBLEMS,
    InputErrorOut,
    Problem,
    blocking_space_out,
    problem,
    problem_responses,
)
from lekto.adapters.inbound.rest.headers import PRIVATE_HEADERS
from lekto.adapters.inbound.rest.upload import MalformedUploadError, UploadTooLargeError
from lekto.adapters.inbound.schemas import ReasonOut
from lekto.core.domain.errors import (
    AuthenticationError,
    ClassifierError,
    ClassifierUnavailableError,
    ConflictError,
    DomainError,
    DuplicateDocumentError,
    EmbeddingsError,
    IdentityProviderError,
    ImagesRefusedError,
    InputError,
    InvalidTransitionError,
    LanguageModelError,
    LogoFetchDisabledError,
    LogoFetchError,
    MissingValueError,
    NotFoundError,
    OpenFieldsError,
    PatternTimeoutError,
    PermissionDeniedError,
    PresetsUnavailableError,
    SearchError,
    SecondFactorRequiredError,
    SpaceWriteDeniedError,
    TooManyAttemptsError,
    UnprocessableDocumentError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.users import UserDeletionBlockedError
from lekto.core.ports.folder_files import FolderFilesError
from lekto.core.ports.mail_oauth import MailOAuthError
from lekto.core.ports.mail_server import MailServerError

__all__ = [
    "NOT_FROM_REQUESTS",
    "PROBLEM_JSON",
    "STATUSES",
    "Problem",
    "http_problem",
    "install",
    "problem",
    "problem_responses",
]

log = logging.getLogger(__name__)


def install(app: FastAPI) -> None:
    """Register the handlers that turn errors into problems."""

    def status_of(error: Exception) -> int:
        for kind, status in STATUSES:
            if isinstance(error, kind):
                return status
        raise error

    async def domain_error(request: Request, error: Exception) -> JSONResponse:
        return problem(status_of(error), str(error), reason=_reason_of(error), **_more_of(error))

    async def validation_error(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, RequestValidationError)
        found = error.errors()
        errors = [_input_error(item) for item in found[:MAX_INPUT_ERRORS]]
        details = "; ".join(f"{item.field}: {item.message}" for item in errors)
        if len(found) > len(errors):
            details += f" (the first {len(errors)} of {len(found)} errors)"
        return problem(422, details, errors=errors)

    async def http_error(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, HTTPException)
        return http_problem(error)

    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        # Details stay in the server log; the client learns only that something broke. The
        # answer passes no middleware: it marks itself as `NoStore` would.
        # Which request broke, without its query.
        log.error(
            "request failed",
            exc_info=error,
            extra={"method": request.method, "path": request.url.path},
        )
        return problem(500, PROBLEMS[500][1], headers=PRIVATE_HEADERS)

    for kind, _ in STATUSES:
        app.add_exception_handler(kind, domain_error)
    app.add_exception_handler(Exception, unexpected_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)


# Most specific first.
STATUSES: list[tuple[type[Exception], int]] = [
    (AuthenticationError, 401),
    (TooManyAttemptsError, 429),
    (IdentityProviderError, 502),
    (UnsupportedMediaTypeError, 415),
    (ValidationError, 422),
    (NotFoundError, 404),
    (PermissionDeniedError, 403),
    (InvalidTransitionError, 409),
    (ConflictError, 409),
    (UploadTooLargeError, 413),
    (MalformedUploadError, 400),
    (SearchError, 503),
    (ClassifierUnavailableError, 503),
    (LogoFetchDisabledError, 503),
    (PresetsUnavailableError, 503),
]

NOT_FROM_REQUESTS: frozenset[type[DomainError]] = frozenset(
    {
        UnprocessableDocumentError,  # fails a node in the worker; the facts tab notes it
        LanguageModelError,  # a classification node's, in the worker: the node runs again
        ImagesRefusedError,  # the classification nodes ask again without the page images
        EmbeddingsError,  # the search falls back to words, the index and signals note it
        ClassifierError,  # training in the worker or the command; the signal abstains
        LogoFetchError,  # fetching in the worker: the contact keeps no logo
        PatternTimeoutError,  # the rules skip the pattern and note it
        MissingValueError,  # a template's: the rules skip the action and note it
        MailServerError,  # the mailbox test and the intake report it with its reason
        MailOAuthError,  # likewise; the callback of the sign-in takes the browser back with a code
        FolderFilesError,  # reading a folder in the worker: the folder and its log note it
    }
)
"""Domain errors no request lets through: the services catch them, or they arise in the worker
only. One that reached a route would answer 500; a test holds every other one to a status."""


def http_problem(error: HTTPException) -> JSONResponse:
    return problem(
        error.status_code, str(error.detail), reason=_reason_of(error), headers=error.headers
    )


def _reason_of(error: Exception) -> ReasonOut | None:
    """The code of an error that has one of its own (a domain error, a body too large); None
    for one raised with a text."""
    reason = getattr(error, "reason", None)
    if not isinstance(reason, Reason) or reason.code is ReasonCode.ERROR:
        return None
    return ReasonOut.of(reason)


def _wrong_input(error: InputError) -> dict[str, Any]:
    coded = _reason_of(error)
    if coded is None:
        return {}
    return {"errors": [InputErrorOut(field=error.field, message=str(error), reason=coded)]}


def _retry_after(error: TooManyAttemptsError) -> dict[str, Any]:
    seconds = max(1, math.ceil(error.retry_after.total_seconds()))
    return {"headers": {"Retry-After": str(seconds)}}


# Most specific first, as `STATUSES`.
_MORE: list[tuple[type[Exception], Callable[[Any], dict[str, Any]]]] = [
    (DuplicateDocumentError, lambda error: {"existing_document_id": error.existing}),
    (SpaceWriteDeniedError, lambda error: {"space_id": error.space_id}),
    (
        UserDeletionBlockedError,
        lambda error: {"blocking_spaces": [blocking_space_out(item) for item in error.spaces]},
    ),
    (InputError, _wrong_input),
    (OpenFieldsError, lambda error: {"open_fields": list(error.fields)}),
    (SecondFactorRequiredError, lambda error: {"second_factor_required": True}),
    (AuthenticationError, lambda error: {"headers": {"WWW-Authenticate": "Bearer"}}),
    (TooManyAttemptsError, _retry_after),
]
"""What the answer to an error says beyond its text and reason: fields, headers."""


def _more_of(error: Exception) -> dict[str, Any]:
    return next((more(error) for kind, more in _MORE if isinstance(error, kind)), {})


# Pydantic's error types (`ErrorDetails.type`) by the reason a client translates, with the
# context values the reason names.
_INPUT: dict[str, tuple[ReasonCode, dict[str, str]]] = {
    "missing": (ReasonCode.INPUT_MISSING, {}),
    "string_too_short": (ReasonCode.INPUT_TOO_SHORT, {"min": "min_length"}),
    "string_too_long": (ReasonCode.INPUT_TOO_LONG, {"max": "max_length"}),
    "too_short": (ReasonCode.INPUT_TOO_FEW, {"min": "min_length"}),
    "too_long": (ReasonCode.INPUT_TOO_MANY, {"max": "max_length"}),
    "greater_than_equal": (ReasonCode.INPUT_TOO_SMALL, {"min": "ge"}),
    "greater_than": (ReasonCode.INPUT_ABOVE, {"min": "gt"}),
    "less_than_equal": (ReasonCode.INPUT_TOO_LARGE, {"max": "le"}),
    "less_than": (ReasonCode.INPUT_BELOW, {"max": "lt"}),
    "enum": (ReasonCode.INPUT_CHOICE, {}),
    "literal_error": (ReasonCode.INPUT_CHOICE, {}),
    "uuid_parsing": (ReasonCode.INPUT_NOT_ID, {}),
    "uuid_type": (ReasonCode.INPUT_NOT_ID, {}),
    "uuid_version": (ReasonCode.INPUT_NOT_ID, {}),
    "date_parsing": (ReasonCode.INPUT_NOT_DATE, {}),
    "date_type": (ReasonCode.INPUT_NOT_DATE, {}),
    "date_from_datetime_parsing": (ReasonCode.INPUT_NOT_DATE, {}),
    "date_from_datetime_inexact": (ReasonCode.INPUT_NOT_DATE, {}),
    "datetime_parsing": (ReasonCode.INPUT_NOT_DATETIME, {}),
    "datetime_type": (ReasonCode.INPUT_NOT_DATETIME, {}),
    "datetime_from_date_parsing": (ReasonCode.INPUT_NOT_DATETIME, {}),
    "timezone_aware": (ReasonCode.INPUT_NOT_DATETIME, {}),
    "int_parsing": (ReasonCode.INPUT_NOT_INTEGER, {}),
    "int_type": (ReasonCode.INPUT_NOT_INTEGER, {}),
    "int_from_float": (ReasonCode.INPUT_NOT_INTEGER, {}),
    "float_parsing": (ReasonCode.INPUT_NOT_NUMBER, {}),
    "float_type": (ReasonCode.INPUT_NOT_NUMBER, {}),
    "decimal_parsing": (ReasonCode.INPUT_NOT_NUMBER, {}),
    "decimal_type": (ReasonCode.INPUT_NOT_NUMBER, {}),
    "bool_parsing": (ReasonCode.INPUT_NOT_BOOLEAN, {}),
    "bool_type": (ReasonCode.INPUT_NOT_BOOLEAN, {}),
    "string_type": (ReasonCode.INPUT_NOT_TEXT, {}),
    "list_type": (ReasonCode.INPUT_NOT_LIST, {}),
    "dict_type": (ReasonCode.INPUT_NOT_OBJECT, {}),
    "model_type": (ReasonCode.INPUT_NOT_OBJECT, {}),
    "model_attributes_type": (ReasonCode.INPUT_NOT_OBJECT, {}),
    "extra_forbidden": (ReasonCode.INPUT_UNKNOWN, {}),
    "string_pattern_mismatch": (ReasonCode.INPUT_PATTERN, {}),
}


def _input_error(item: Mapping[str, Any]) -> InputErrorOut:
    """One of Pydantic's errors with the reason a client translates; its message where its
    type has none (`INPUT_INVALID`)."""
    field = ".".join(str(part) for part in item["loc"][1:]) or "body"
    message = str(item["msg"])
    code, names = _INPUT.get(str(item["type"]), (ReasonCode.INPUT_INVALID, {}))
    context = item.get("ctx") or {}
    params = {name: context.get(key) for name, key in names.items()}
    if code is ReasonCode.INPUT_INVALID or any(value is None for value in params.values()):
        reason = because(ReasonCode.INPUT_INVALID, detail=message)
    else:
        reason = because(code, **params)
    return InputErrorOut(field=field, message=message, reason=ReasonOut.of(reason))
