"""Rules whose references go away.

Deleting a contact, type, field or space is not blocked by rules that refer to it: the
affected rules are disabled, with the reason, in the same unit of work. Enabling such a rule
checks its references again.

The rules of the intake channels go the same way: deleting a document type, a space or a
person, or deactivating a person, pauses the mail and folder rules that name them, with the
reason, in the same unit of work (`pause_mail_rules`, `pause_folder_rules`). Intake still pauses
a rule that cannot take an item when one comes (a person who lost the right to a space). A
mailbox or folder whose fallback takes everything for a person deleted or deactivated takes
nothing without a rule from then on, and says why (`drop_fallbacks_of_person`).

Tags are the exception: a tag in use, by a rule too, is not deleted.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

from collections.abc import Callable, Mapping
from datetime import datetime

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, Writing
from lekto.core.domain.folder_rules import FolderRule
from lekto.core.domain.ids import DocumentTypeId, FieldId, SpaceId, UserId
from lekto.core.domain.mail_rules import MailRule
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rules import References, Rule, check_fields
from lekto.core.domain.users import User
from lekto.core.ports.unit_of_work import UnitOfWork


async def disable_rules(
    uow: UnitOfWork, now: datetime, reason: Reason, affected: Callable[[Rule], bool]
) -> int:
    """Disable every enabled rule (global or of any space) for which `affected` holds; returns
    how many."""
    count = 0
    for rule in await uow.rules.list_for(spaces=None, include_global=True):
        if rule.enabled and affected(rule):
            rule.disable(now, reason)
            await uow.rules.update(rule)
            count += 1
    return count


async def pause_mail_rules(
    uow: UnitOfWork, now: datetime, reason: Reason, affected: Callable[[MailRule], bool]
) -> int:
    """Pause every enabled mail rule for which `affected` holds; returns how many."""
    count = 0
    for rule in await uow.mail_rules.list_all():
        if rule.enabled and affected(rule):
            rule.pause(reason, now=now)
            await uow.mail_rules.update(rule)
            count += 1
    return count


async def pause_folder_rules(
    uow: UnitOfWork, now: datetime, reason: Reason, affected: Callable[[FolderRule], bool]
) -> int:
    """Pause every enabled folder rule for which `affected` holds; returns how many."""
    count = 0
    for rule in await uow.folder_rules.list_all():
        if rule.enabled and affected(rule):
            rule.pause(reason, now=now)
            await uow.folder_rules.update(rule)
            count += 1
    return count


async def pause_intake_rules_of_person(uow: UnitOfWork, now: datetime, person: UserId) -> int:
    """The mail and folder rules that take items for a person who is deleted or deactivated."""
    mail = await pause_mail_rules(
        uow, now, because(ReasonCode.MAIL_RULE_PERSON_GONE), lambda rule: rule.user_id == person
    )
    folder = await pause_folder_rules(
        uow, now, because(ReasonCode.FOLDER_RULE_PERSON_GONE), lambda rule: rule.user_id == person
    )
    return mail + folder


async def drop_fallbacks_of_person(uow: UnitOfWork, now: datetime, person: User) -> int:
    """The mailboxes and folders whose fallback takes everything for a person who is deleted
    or deactivated take nothing without a rule from now on, with the reason; returns how
    many."""
    count = 0
    for mailbox in await uow.mailboxes.list_all():
        if mailbox.fallback_user_id == person.id:
            mailbox.drop_fallback(
                because(ReasonCode.MAIL_FALLBACK_PERSON_GONE, user=person.username), now=now
            )
            await uow.mailboxes.update(mailbox)
            count += 1
    for folder in await uow.intake_folders.list_all():
        if folder.fallback_user_id == person.id:
            folder.drop_fallback(
                because(ReasonCode.FOLDER_FALLBACK_PERSON_GONE, user=person.username), now=now
            )
            await uow.intake_folders.update(folder)
            count += 1
    return count


async def pause_intake_rules_into(uow: UnitOfWork, now: datetime, space: SpaceId) -> int:
    """The mail and folder rules that file into a space that is deleted."""
    mail = await pause_mail_rules(
        uow,
        now,
        because(ReasonCode.MAIL_RULE_SPACE_UNREACHABLE),
        lambda rule: rule.space_id == space,
    )
    folder = await pause_folder_rules(
        uow,
        now,
        because(ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE),
        lambda rule: rule.space_id == space,
    )
    return mail + folder


async def pause_mail_rules_typing(uow: UnitOfWork, now: datetime, type_id: DocumentTypeId) -> int:
    """The mail rules that give a mail's text a document type that is deleted."""
    return await pause_mail_rules(
        uow,
        now,
        because(ReasonCode.MAIL_RULE_TYPE_GONE),
        lambda rule: rule.text_type_id == type_id,
    )


def refers_to(
    select: Callable[[References], frozenset[object]], id: object
) -> Callable[[Rule], bool]:
    """`affected` for `disable_rules`: the rule refers to `id` among the selected references."""

    def affected(rule: Rule) -> bool:
        return id in select(rule.definition.references())

    return affected


def misfits(
    changed: FieldId, definitions: Mapping[FieldId, FieldDefinition], writing: Writing
) -> Callable[[Rule], bool]:
    """`affected` for `disable_rules`: the rule refers to the `changed` field and its
    field conditions or values no longer fit `definitions` (all field definitions), e.g.
    because a choice it uses was removed."""

    def affected(rule: Rule) -> bool:
        if changed not in rule.definition.references().fields:
            return False
        try:
            check_fields(rule.definition, definitions, writing)
        except ValidationError:
            return True
        return False

    return affected
