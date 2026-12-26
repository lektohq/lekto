"""The IMAP adapter of `MailServer`: signs in, in a thread, and leaves again: for a list of the
folders, or around a session of a fetch.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-services.md`.
"""

import asyncio
import imaplib
import ssl
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager, suppress
from datetime import timedelta
from functools import partial

from lekto.adapters.outbound.imap.names import listed
from lekto.adapters.outbound.imap.session import ImapMailSession, folder_keywords
from lekto.core.domain.mail import DEFAULT_FOLDER, MailLogin, MailSecurity, folder_order
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.ports.mail_server import MailAccount, MailServer, MailServerError

MAX_DETAIL = 200


# What a test of a mailbox says when no IMAP server answers at the host and port.
NO_IMAP = "no IMAP server answered"


class ImapMailServer(MailServer):
    """`timeout` holds for connecting and for every answer. `ssl_context` checks the server's
    certificate (the system's trusted ones unless given)."""

    def __init__(
        self,
        *,
        timeout: timedelta,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self._timeout = timeout.total_seconds()
        self._ssl_context = ssl_context or ssl.create_default_context()

    async def account(self, login: MailLogin) -> MailAccount:
        return await asyncio.to_thread(self._run, login, _account)

    @asynccontextmanager
    async def session(self, login: MailLogin) -> AsyncIterator[ImapMailSession]:
        imap = await asyncio.to_thread(self._connect, login)
        try:
            await asyncio.to_thread(self._sign_in, imap, login)
            yield ImapMailSession(imap, partial(_guarded, login.host))
        finally:
            await asyncio.to_thread(_leave, imap)

    def _run[T](self, login: MailLogin, work: Callable[[imaplib.IMAP4], T]) -> T:
        with self._session(login) as imap:
            return _guarded(login.host, work, imap)

    @contextmanager
    def _session(self, login: MailLogin) -> Iterator[imaplib.IMAP4]:
        imap = self._connect(login)
        try:
            self._sign_in(imap, login)
            yield imap
        finally:  # also after a refused login
            _leave(imap)

    def _connect(self, login: MailLogin) -> imaplib.IMAP4:
        try:
            if login.security is MailSecurity.TLS:
                return imaplib.IMAP4_SSL(
                    login.host, login.port, ssl_context=self._ssl_context, timeout=self._timeout
                )
            imap = imaplib.IMAP4(login.host, login.port, timeout=self._timeout)
        except ssl.SSLError as error:
            raise MailServerError(_tls_failed(login)) from error
        except imaplib.IMAP4.abort as error:
            # No IMAP greeting (`unexpected response`), or none at all: `NO_IMAP`, not the
            # words of what answered.
            raise MailServerError(because(ReasonCode.MAIL_SERVER_ERROR, detail=NO_IMAP)) from error
        except imaplib.IMAP4.error as error:  # an IMAP server's refusal in its greeting (BYE)
            raise MailServerError(_server_error(error)) from error
        except (OSError, EOFError) as error:
            raise MailServerError(because(ReasonCode.MAIL_UNREACHABLE, host=login.host)) from error
        if login.security is MailSecurity.STARTTLS:
            try:
                imap.starttls(self._ssl_context)
            except (ssl.SSLError, imaplib.IMAP4.error, OSError) as error:
                _close(imap)
                raise MailServerError(_tls_failed(login)) from error
        return imap

    @staticmethod
    def _sign_in(imap: imaplib.IMAP4, login: MailLogin) -> None:
        try:
            if login.access_token is not None:
                _sign_in_with_token(imap, login.username, login.access_token)
            elif login.username.isascii() and login.password.isascii():
                imap.login(login.username, login.password)
            elif "AUTH=PLAIN" in imap.capabilities:
                secret = f"\0{login.username}\0{login.password}".encode()
                imap.authenticate("PLAIN", lambda _: secret)
            else:
                _login_with_literal(imap, login)
        except imaplib.IMAP4.abort as error:
            raise MailServerError(_server_error(error)) from error
        except imaplib.IMAP4.error as error:
            raise MailServerError(because(ReasonCode.MAIL_LOGIN_FAILED)) from error
        except OSError as error:
            raise MailServerError(because(ReasonCode.MAIL_UNREACHABLE, host=login.host)) from error
        _learn_capabilities(imap)


def _sign_in_with_token(imap: imaplib.IMAP4, username: str, access_token: str) -> None:
    """SASL XOAUTH2. A server that refuses the token says why in a challenge of its own, which
    wants an empty answer before the refusal. MailServerError for a refusal, which names a
    server that never offered XOAUTH2."""
    offered = "AUTH=XOAUTH2" in imap.capabilities
    answers = iter([f"user={username}\1auth=Bearer {access_token}\1\1".encode()])
    try:
        imap.authenticate("XOAUTH2", lambda _: next(answers, b""))
    except imaplib.IMAP4.abort:
        raise
    except imaplib.IMAP4.error as error:
        code = ReasonCode.MAIL_OAUTH_LOGIN_FAILED if offered else ReasonCode.MAIL_OAUTH_UNSUPPORTED
        raise MailServerError(because(code)) from error


def _learn_capabilities(imap: imaplib.IMAP4) -> None:
    """Ask the server for its capabilities once signed in, in place of those of the greeting
    that `imaplib` keeps. Without an answer the greeting's stay."""
    try:
        status, answer = imap.capability()
    except imaplib.IMAP4.error, OSError:
        return
    line = answer[-1] if status == "OK" and answer else None
    if isinstance(line, bytes) and line.strip():
        imap.capabilities = tuple(line.decode("ascii", "replace").upper().split())


def _login_with_literal(imap: imaplib.IMAP4, login: MailLogin) -> None:
    """LOGIN with the password as a literal in UTF-8, for a server without AUTH=PLAIN."""
    if not login.username.isascii():
        raise imaplib.IMAP4.error("a user name beyond ASCII needs AUTH=PLAIN")
    user = '"' + login.username.replace("\\", "\\\\").replace('"', '\\"') + '"'
    imap.literal = login.password.encode()  # type: ignore[assignment]
    status, answer = imap.xatom("LOGIN", user)
    if status != "OK":
        raise imaplib.IMAP4.error(_text(answer))
    imap.state = "AUTH"


def _leave(imap: imaplib.IMAP4) -> None:
    try:
        imap.logout()
    except imaplib.IMAP4.error, OSError:
        _close(imap)


def _guarded[T](host: str, work: Callable[..., T], *args: object) -> T:
    """`work` in a session with the server at `host`: an error the server answers with is a
    MailServerError in its words; a lost connection, or no answer within the timeout, says the
    server cannot be reached."""
    try:
        return work(*args)
    except (imaplib.IMAP4.abort, OSError) as error:  # `abort` before the `error` it extends
        raise MailServerError(because(ReasonCode.MAIL_UNREACHABLE, host=host)) from error
    except imaplib.IMAP4.error as error:
        raise MailServerError(_server_error(error)) from error


def _account(imap: imaplib.IMAP4) -> MailAccount:
    """The folders, and the keywords of the inbox, read only (EXAMINE: nothing changes)."""
    folders = _folders(imap)
    keywords: tuple[str, ...] = ()
    own = False
    status, _ = imap.select(DEFAULT_FOLDER, readonly=True)
    if status == "OK":
        keywords, own = folder_keywords(imap)
    return MailAccount(folders=folders, keywords=keywords, own_keywords=own)


def _folders(imap: imaplib.IMAP4) -> tuple[str, ...]:
    status, entries = imap.list()
    if status != "OK":
        raise imaplib.IMAP4.error(_text(entries))
    answer: list[bytes | tuple[bytes, bytes] | None] = list(entries)
    names = {item.name for item in listed(answer) if "\\noselect" not in item.flags}
    # The inbox is one folder however the server writes it (RFC 9051, 5.1).
    return folder_order(
        {DEFAULT_FOLDER if name.upper() == DEFAULT_FOLDER else name for name in names}
    )


def _close(imap: imaplib.IMAP4) -> None:
    with suppress(OSError):
        imap.shutdown()


def _tls_failed(login: MailLogin) -> Reason:
    return because(ReasonCode.MAIL_TLS_FAILED, host=login.host)


def _server_error(error: Exception) -> Reason:
    return because(ReasonCode.MAIL_SERVER_ERROR, detail=_text(error.args) or type(error).__name__)


def _text(parts: object) -> str:
    """What the server said, short and as text."""
    items = parts if isinstance(parts, list | tuple) else [parts]
    # A refusal carries the server's lines as a list (`NO [b'...']`): its words, not the list.
    items = [
        inner for item in items for inner in (item if isinstance(item, list | tuple) else [item])
    ]
    words = [
        item.decode(errors="replace") if isinstance(item, bytes) else str(item)
        for item in items
        if item is not None
    ]
    return " ".join(words).strip()[:MAX_DETAIL]
