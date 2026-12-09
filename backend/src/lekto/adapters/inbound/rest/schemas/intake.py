"""What the intake channels share: a mailbox's and a folder's rules named in their logs."""

from uuid import UUID

from pydantic import BaseModel

from lekto.core.domain.intake import ChannelRule


class IntakeRuleRefOut(BaseModel):
    """A rule of an intake channel (a mail rule, a folder rule) as a log names it."""

    id: UUID
    name: str
    enabled: bool

    @classmethod
    def of(cls, rule: ChannelRule) -> IntakeRuleRefOut:
        return cls(id=rule.id, name=rule.name, enabled=rule.enabled)
