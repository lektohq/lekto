"""Tuning of webhooks.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-webhooks.md`.
"""

from dataclasses import dataclass
from datetime import timedelta

from lekto.core.domain.webhooks import PrivateTargets

TEST_REQUESTS = 10
TEST_WINDOW = timedelta(minutes=1)
"""Test requests a user may send per window."""


@dataclass(frozen=True, kw_only=True)
class WebhookPolicy:
    """The fields without a value are configuration: the composition sets them from the
    settings, which hold their defaults. The others are constants (README)."""

    per_user: int  # webhooks a user may have
    secret_grace: timedelta  # the old secret still signs after renewing
    max_attempts: int  # attempts per delivery
    retry_delay: timedelta  # before the second attempt, then doubling
    max_retry_delay: timedelta = timedelta(hours=1)
    disable_after: int  # deliveries given up in a row until the webhook is switched off
    timeout: timedelta  # per attempt
    private_targets: PrivateTargets  # whose webhooks may reach the own network
    test_requests: int = TEST_REQUESTS
    test_window: timedelta = TEST_WINDOW

    def __post_init__(self) -> None:
        if min(self.per_user, self.max_attempts, self.disable_after, self.test_requests) < 1:
            raise ValueError("limits must be at least 1")
