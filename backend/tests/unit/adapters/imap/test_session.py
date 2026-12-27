"""What the IMAP session sends for a move, for the trash and for a search, against a stand-in for
`imaplib`: MOVE where the server has it, else COPY and a deletion; one mail expunged alone with
UIDPLUS, or left marked without it, never the folder's other marked mails.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import imaplib
from collections.abc import Sequence
from datetime import date

import pytest

from lekto.adapters.outbound.imap import session as session_module
from lekto.adapters.outbound.imap.session import ImapMailSession
from lekto.core.ports.mail_server import MailSearch

Sent = tuple[str, ...]


class FakeImap:
    def __init__(
        self,
        capabilities: Sequence[str] = ("IMAP4rev1", "MOVE", "UIDPLUS"),
        folders: Sequence[tuple[str, Sequence[str]]] = (("INBOX", ()), ("Trash", ("\\Trash",))),
    ) -> None:
        self.capabilities = tuple(capabilities)
        self.sent: list[Sent] = []
        self._folders = folders

    def select(self, name: str) -> tuple[str, list[bytes]]:
        self.sent.append(("SELECT", name))
        return "OK", [b"1"]

    def response(self, key: str) -> tuple[str, list[bytes | None]]:
        return key, [b"42"] if key == "UIDVALIDITY" else [None]

    def uid(self, command: str, *args: str) -> tuple[str, list[None]]:
        self.sent.append(("UID", command, *args))
        return "OK", [None]

    def expunge(self) -> tuple[str, list[None]]:
        self.sent.append(("EXPUNGE",))
        return "OK", [None]

    def list(self) -> tuple[str, list[bytes]]:
        lines = [
            b'(%s) "/" "%s"' % (" ".join(flags).encode(), name.encode())
            for name, flags in self._folders
        ]
        return "OK", lines


def _session(imap: FakeImap) -> ImapMailSession:
    return ImapMailSession(imap, lambda work, *args: work(*args))  # type: ignore[arg-type]


def _commands(imap: FakeImap) -> list[Sent]:
    return [sent for sent in imap.sent if sent[0] != "SELECT"]


async def test_a_move_with_the_move_command() -> None:
    imap = FakeImap()
    await _session(imap).move("INBOX", 7, "Archiv")
    assert _commands(imap) == [("UID", "MOVE", "7", '"Archiv"')]


async def test_a_move_without_it_copies_and_expunges_the_one_mail() -> None:
    imap = FakeImap(capabilities=("IMAP4rev1", "UIDPLUS"))
    await _session(imap).move("INBOX", 7, "Archiv")
    assert _commands(imap) == [
        ("UID", "COPY", "7", '"Archiv"'),
        ("UID", "STORE", "7", "+FLAGS", "(\\Deleted)"),
        ("UID", "EXPUNGE", "7"),
    ]


async def test_without_uidplus_the_mail_stays_marked() -> None:
    imap = FakeImap(capabilities=("IMAP4rev1",))
    await _session(imap).move("INBOX", 7, "Archiv")
    assert _commands(imap) == [
        ("UID", "COPY", "7", '"Archiv"'),
        ("UID", "STORE", "7", "+FLAGS", "(\\Deleted)"),
    ]
    assert ("EXPUNGE",) not in imap.sent


async def test_the_trash_is_the_folder_flagged_as_such() -> None:
    imap = FakeImap()
    await _session(imap).trash("INBOX", 7)
    assert _commands(imap) == [("UID", "MOVE", "7", '"Trash"')]


@pytest.mark.parametrize(
    ("capabilities", "expected"),
    [
        (
            ("IMAP4rev1", "UIDPLUS"),
            [("UID", "STORE", "7", "+FLAGS", "(\\Deleted)"), ("UID", "EXPUNGE", "7")],
        ),
        (("IMAP4rev1",), [("UID", "STORE", "7", "+FLAGS", "(\\Deleted)")]),
    ],
)
async def test_without_a_trash_folder_the_mail_is_deleted_alone(
    capabilities: Sequence[str], expected: list[Sent]
) -> None:
    imap = FakeImap(capabilities=capabilities, folders=[("INBOX", ()), ("Archiv", ())])
    await _session(imap).trash("INBOX", 7)
    assert _commands(imap) == expected
    assert ("EXPUNGE",) not in imap.sent


async def test_a_folder_is_addressed_as_the_server_lists_it() -> None:
    """A server that sends a name in UTF-8, or with a bare `&`, against the standard: Lekto
    sends it back as the server spelt it, not in its own modified UTF-7."""
    imap = FakeImap(
        folders=[("INBOX", ()), ("Entwürfe", ("\\Trash",)), ("R&D", ()), ("Archiv", ())]
    )
    session = _session(imap)
    await session.trash("INBOX", 7)
    await session.move("INBOX", 8, "R&D")
    await session.head("R&D", 9)
    assert _commands(imap) == [
        ("UID", "MOVE", "7", '"Entwürfe"'.encode()),
        ("UID", "MOVE", "8", '"R&D"'),
        ("UID", "FETCH", "9", "(BODY.PEEK[HEADER])"),
    ]
    assert ("SELECT", '"R&D"') in imap.sent


class AnsweringImap(FakeImap):
    """As `imaplib` keeps them: the SELECT's untagged answers, taken by the first `response`."""

    def select(self, name: str) -> tuple[str, list[bytes]]:
        self._answers = {"UIDVALIDITY": [b"42"]}
        return super().select(name)

    def response(self, key: str) -> tuple[str, list[bytes | None]]:
        return key, list(self._answers.pop(key, [None]))


async def test_every_search_of_a_folder_knows_its_uidvalidity() -> None:
    """The folder stays selected; a second search reads no SELECT answer of its own."""
    session = _session(AnsweringImap())
    first = await session.search("INBOX", MailSearch())
    again = await session.search("INBOX", MailSearch())
    assert (first.uidvalidity, again.uidvalidity) == (42, 42)


@pytest.mark.parametrize(
    ("day", "written"), [(date(2026, 12, 1), "1-Dec-2026"), (date.min, "1-Jan-0001")]
)
async def test_the_day_of_a_search_has_a_year_of_four_digits(day: date, written: str) -> None:
    imap = FakeImap()
    await _session(imap).search("INBOX", MailSearch(since=day))
    assert _commands(imap) == [("UID", "SEARCH", f"SINCE {written}")]


class LargeImap(FakeImap):
    """A folder of `mails` with the UIDs from 101 on, searched by their numbers."""

    def __init__(self, mails: int) -> None:
        super().__init__()
        self._mails = mails

    def select(self, name: str) -> tuple[str, list[bytes]]:
        return super().select(name)[0], [b"%d" % self._mails]

    def uid(self, command: str, *args: str) -> tuple[str, list[bytes]]:  # type: ignore[override]
        super().uid(command, *args)
        numbers = args[0] if ":" in args[0] else "1:*"
        first, last = numbers.split(":")
        end = self._mails if last == "*" else int(last)
        return "OK", [b" ".join(b"%d" % (100 + n) for n in range(int(first), end + 1))]


async def test_a_large_folder_is_searched_in_pieces(monkeypatch: pytest.MonkeyPatch) -> None:
    """A search answers with one line, and `imaplib` refuses one beyond its limit."""
    monkeypatch.setattr(session_module, "_SEARCHED", 4)
    for mails, search, expected in (
        (4, MailSearch(), [("ALL",)]),
        (8, MailSearch(), [("1:4",), ("5:*",)]),
        (9, MailSearch(unseen=True), [("1:4", "UNSEEN"), ("5:8", "UNSEEN"), ("9:*", "UNSEEN")]),
    ):
        imap = LargeImap(mails)
        found = await _session(imap).search("INBOX", search)
        assert [sent[2:] for sent in _commands(imap)] == expected
        assert found.uids == tuple(range(101, 101 + mails))


def test_the_answer_of_a_search_fits_the_line_imaplib_reads() -> None:
    longest = len("4294967295 ") * session_module._SEARCHED + len("* SEARCH\r\n")
    assert longest <= imaplib._MAXLINE  # type: ignore[attr-defined]
