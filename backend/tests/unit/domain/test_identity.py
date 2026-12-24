"""Sign-in: passwords, recovery codes, TOTP, sessions, CSRF tokens, throttles, redirects.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import timedelta

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identity import (
    ACCOUNT_THROTTLE,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    SOURCE_THROTTLE,
    Credential,
    LoginMethod,
    Session,
    TotpSetting,
    check_new_password,
    csrf_matches,
    csrf_token,
    hash_token,
    new_recovery_codes,
    normalize_recovery_code,
    safe_redirect,
    source_key,
)
from lekto.core.domain.ids import UserId, new_id
from tests.builders import NOW


def test_password_policy() -> None:
    least = PASSWORD_MIN_LENGTH
    assert check_new_password("x" * least, "alice") == "x" * least
    fullwidth = "\uff21" * least  # NFKC: as many times "A"
    assert check_new_password(fullwidth, "alice") == "A" * least
    for weak in ("x" * (least - 1), "x" * (PASSWORD_MAX_LENGTH + 1)):
        with pytest.raises(ValidationError):
            check_new_password(weak, "alice")
    with pytest.raises(ValidationError):
        check_new_password("Alice-Wonder", "alice-wonder")


def test_recovery_codes() -> None:
    codes = new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(code) == 19 and code.count("-") == 3 for code in codes)
    credential = Credential(
        user_id=UserId(new_id()),
        password_hash=None,
        recovery_codes={hash_token(normalize_recovery_code(code)) for code in codes},
    )
    assert credential.use_recovery_code(codes[0].lower().replace("-", " "))
    assert not credential.use_recovery_code(codes[0])
    assert not credential.use_recovery_code("")
    assert len(credential.recovery_codes) == 9


def test_totp_steps_are_used_once_and_in_order() -> None:
    credential = Credential(
        user_id=UserId(new_id()),
        password_hash=None,
        totp=TotpSetting(secret=b"x", confirmed=True, last_step=10),
    )
    assert not credential.accept_totp_step(10)
    assert not credential.accept_totp_step(9)
    assert credential.accept_totp_step(11)
    assert not credential.accept_totp_step(11)


def test_sessions() -> None:
    session, token = Session.start(
        user_id=UserId(new_id()),
        method=LoginMethod.PASSWORD,
        now=NOW,
        max_age=timedelta(days=30),
    )
    assert session.token_hash == hash_token(token) and token not in session.token_hash
    idle = timedelta(days=1)
    assert session.is_valid(NOW, idle)
    assert not session.is_valid(NOW + idle, idle)
    session.last_seen_at = NOW + timedelta(days=29, hours=23)
    assert not session.is_valid(NOW + timedelta(days=30), idle)


def test_csrf_tokens_belong_to_their_session() -> None:
    assert csrf_matches("session-a", csrf_token("session-a"))
    assert not csrf_matches("session-b", csrf_token("session-a"))
    assert not csrf_matches("session-a", "")
    assert not csrf_matches("session-a", "ä")  # not ASCII: no TypeError
    assert not csrf_matches("session-a", "\udce4")  # a lone surrogate either


def test_account_throttle_doubles_up_to_fifteen_minutes() -> None:
    blocks = [ACCOUNT_THROTTLE.block(failures) for failures in range(1, 19)]
    assert blocks[:5] == [None] * 5
    assert blocks[5:9] == [timedelta(seconds=s) for s in (1, 2, 4, 8)]
    assert blocks[-1] == timedelta(minutes=15)


def test_source_throttle_blocks_after_thirty_failures() -> None:
    assert SOURCE_THROTTLE.block(29) is None
    assert SOURCE_THROTTLE.block(30) == SOURCE_THROTTLE.block(99) == timedelta(minutes=15)


def test_sources_are_ipv4_addresses_and_ipv6_networks() -> None:
    """An IPv4 source is its address, an IPv6 source its /64 network."""
    assert source_key("192.0.2.7") == "source:192.0.2.7"
    assert source_key("2001:db8:1:2:aaaa::1") == "source:2001:db8:1:2::/64"
    assert source_key("2001:db8:1:2:ffff::9") == source_key("2001:db8:1:2:aaaa::1")
    assert source_key("2001:db8:1:3::1") != source_key("2001:db8:1:2::1")
    assert source_key("::ffff:192.0.2.7") == "source:192.0.2.7"
    assert source_key("not an address") == "source:not an address"


def test_only_paths_here_are_redirect_targets() -> None:
    for good in ("/", "/inbox", "/documents/1?x=y#z"):
        assert safe_redirect(good) == good
    for bad in (
        None,
        "",
        "https://evil.example",
        "//evil.example/x",
        "/\\evil.example",
        "javascript:alert(1)",
        "/in box",
        "/x\r\nLocation: https://evil.example",
        "/" + "a" * 2001,
    ):
        assert safe_redirect(bad) == "/"
