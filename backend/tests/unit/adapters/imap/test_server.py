"""Signing in, against a stand-in for `imaplib`: the capabilities the session goes by are the
server's after the login, not those of its greeting.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import imaplib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from types import MethodType

import pytest

from lekto.adapters.outbound.imap.server import (
    NO_IMAP,
    ImapMailServer,
    _folders,
    _guarded,
    _leave,
)
from lekto.core.domain.mail import MailLogin, MailSecurity
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.mail_server import MailServerError
from tests.builders import DEFAULT_SETTINGS


class SigningIn:
    def __init__(self, answer: tuple[str, Sequence[bytes | None]] | Exception) -> None:
        self.capabilities: tuple[str, ...] = ("IMAP4REV1", "AUTH=PLAIN")
        self.state = "NONAUTH"
        self._answer = answer

    def login(self, user: str, password: str) -> tuple[str, list[bytes]]:
        self.state = "AUTH"
        return "OK", [b"signed in"]

    def capability(self) -> tuple[str, Sequence[bytes | None]]:
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def _sign_in(imap: SigningIn) -> None:
    login = MailLogin(
        host="mail.example.org",
        port=993,
        security=MailSecurity.TLS,
        username="someone",
        password="secret",
    )
    ImapMailServer._sign_in(imap, login)  # type: ignore[arg-type]


def test_the_capabilities_after_the_login_count() -> None:
    imap = SigningIn(("OK", [b"IMAP4rev1 UIDPLUS move IDLE"]))
    _sign_in(imap)
    assert imap.capabilities == ("IMAP4REV1", "UIDPLUS", "MOVE", "IDLE")


@pytest.mark.parametrize(
    "answer",
    [("NO", [b"not now"]), ("OK", []), ("OK", [None]), OSError("gone")],
    ids=["refused", "empty", "nothing", "broken"],
)
def test_without_an_answer_the_greetings_capabilities_stay(
    answer: tuple[str, Sequence[bytes | None]] | Exception,
) -> None:
    imap = SigningIn(answer)
    _sign_in(imap)
    assert imap.capabilities == ("IMAP4REV1", "AUTH=PLAIN")


class TokenSignIn(SigningIn):
    """A server that takes one access token, as Google and Microsoft do: a refusal says why in a
    challenge, which the client answers with nothing before the server says NO."""

    def __init__(self, *, offered: bool = True, lost: bool = False) -> None:
        super().__init__(("OK", [b"IMAP4rev1 MOVE"]))
        self.capabilities = ("IMAP4REV1", *(("AUTH=XOAUTH2",) if offered else ()))
        self.answers: list[bytes] = []
        self._lost = lost

    def authenticate(self, mechanism: str, answer: Callable[[bytes], bytes]) -> None:
        assert mechanism == "XOAUTH2"
        if self._lost:
            raise imaplib.IMAP4.abort("socket error: EOF")
        self.answers.append(answer(b""))
        if self.answers[0] != b"user=someone\1auth=Bearer good\1\1":
            self.answers.append(answer(b'{"status":"400"}'))
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        self.state = "AUTH"


TOKEN_LOGIN = MailLogin(
    host="mail.example.org",
    port=993,
    security=MailSecurity.TLS,
    username="someone",
    access_token="good",
)


def test_an_access_token_signs_in_with_xoauth2() -> None:
    imap = TokenSignIn()
    ImapMailServer._sign_in(imap, TOKEN_LOGIN)  # type: ignore[arg-type]
    assert (imap.state, len(imap.answers)) == ("AUTH", 1)
    assert "MOVE" in imap.capabilities  # those after the sign-in


@pytest.mark.parametrize(
    ("offered", "code"),
    [(True, ReasonCode.MAIL_OAUTH_LOGIN_FAILED), (False, ReasonCode.MAIL_OAUTH_UNSUPPORTED)],
)
def test_a_refused_access_token_says_so(offered: bool, code: ReasonCode) -> None:
    imap = TokenSignIn(offered=offered)
    with pytest.raises(MailServerError) as refused:
        ImapMailServer._sign_in(imap, replace(TOKEN_LOGIN, access_token="old"))  # type: ignore[arg-type]
    assert refused.value.reason == because(code)
    assert imap.answers[1:] == [b""]


def test_a_connection_lost_while_signing_in_is_no_refusal() -> None:
    """Else Lekto would ask the provider for a new token."""
    with pytest.raises(MailServerError) as lost:
        ImapMailServer._sign_in(TokenSignIn(lost=True), TOKEN_LOGIN)  # type: ignore[arg-type]
    assert lost.value.reason.code is ReasonCode.MAIL_SERVER_ERROR


class Listing:
    def __init__(self, *names: bytes) -> None:
        self._names = names

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", [b'(\\HasNoChildren) "/" "' + name + b'"' for name in self._names]


def test_the_folders_of_an_account_keep_names_sent_against_the_standard() -> None:
    """A name the server sends in UTF-8 or with a bare `&` keeps the whole list."""
    listing = Listing(b"INBOX", b"R&D", "Entwürfe".encode(), b"Best&AOQ-tigungen")
    assert _folders(listing) == ("INBOX", "Bestätigungen", "Entwürfe", "R&D")  # type: ignore[arg-type]


LOGIN = MailLogin(
    host="mail.example.org",
    port=993,
    security=MailSecurity.TLS,
    username="someone",
    password="secret",
)


@pytest.mark.parametrize(
    "error",
    [TimeoutError("timed out"), OSError("reset"), imaplib.IMAP4.abort("socket error: EOF")],
)
def test_a_silent_or_lost_server_cannot_be_reached(error: Exception) -> None:
    """Also in `account`: no raw TimeoutError, no "answered with an error"."""

    def work(*_: object) -> None:
        raise error

    with pytest.raises(MailServerError) as caught:
        _guarded(LOGIN.host, work)
    assert caught.value.reason == because(ReasonCode.MAIL_UNREACHABLE, host=LOGIN.host)

    @contextmanager
    def session(self: ImapMailServer, login: MailLogin) -> Iterator[object]:
        yield object()

    server = ImapMailServer(timeout=DEFAULT_SETTINGS.mail_timeout)
    server._session = MethodType(session, server)  # type: ignore[method-assign]
    with pytest.raises(MailServerError) as caught:
        server._run(LOGIN, work)
    assert caught.value.reason == because(ReasonCode.MAIL_UNREACHABLE, host=LOGIN.host)


def test_a_refusal_names_the_server_s_words() -> None:
    def refused() -> None:
        raise imaplib.IMAP4.error([b"[CANNOT] Invalid flags"])

    with pytest.raises(MailServerError) as caught:
        _guarded(LOGIN.host, refused)
    assert caught.value.reason == because(
        ReasonCode.MAIL_SERVER_ERROR, detail="[CANNOT] Invalid flags"
    )


class Leaving:
    def __init__(self) -> None:
        self.closed = False

    def logout(self) -> None:
        raise imaplib.IMAP4.abort("socket error: EOF")

    def shutdown(self) -> None:
        self.closed = True


def test_a_failed_logout_still_closes_the_connection() -> None:
    """The socket is shut also when LOGOUT fails."""
    imap = Leaving()
    _leave(imap)  # type: ignore[arg-type]
    assert imap.closed


def test_a_service_that_is_no_imap_server_is_not_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test of a mailbox may name any host and port: what answers there is not shown."""

    class NotImap(imaplib.IMAP4_SSL):
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise imaplib.IMAP4.abort("unexpected response: b'HTTP/1.1 400 Bad Request'")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", NotImap)
    server = ImapMailServer(timeout=DEFAULT_SETTINGS.mail_timeout)
    with pytest.raises(MailServerError) as caught:
        server._connect(LOGIN)
    assert caught.value.reason == because(ReasonCode.MAIL_SERVER_ERROR, detail=NO_IMAP)
    assert "HTTP" not in str(caught.value)
