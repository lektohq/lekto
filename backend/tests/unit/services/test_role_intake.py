"""The intake maintained through a role (`manage:intake`), by someone who is no admin: where a
folder is and whom the intake takes for another person stay with the admins
(`.knowledge/plans/roles-and-proposals.md`, decision 17)."""

import pytest

from lekto.core.domain.errors import PermissionDeniedError
from lekto.core.domain.folder_rules import FolderRuleChanges
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import IntakeFolder, IntakeFolderChanges
from lekto.core.domain.mail import Mailbox, MailboxChanges
from lekto.core.domain.mail_rules import MailRuleChanges
from lekto.core.domain.reasons import Action, ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from tests.mails import LOGIN
from tests.unit.services.support import World


def _admins_only(error: pytest.ExceptionInfo[PermissionDeniedError], action: Action) -> bool:
    reason = error.value.reason
    return reason is not None and (reason.code, reason.params.get("action")) == (
        ReasonCode.ADMINS_ONLY,
        action.value,
    )


async def _people(world: World) -> tuple[User, User, User]:
    """An admin, a clerk with the role Intake, and Jane."""
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE], [clerk.id])
    return admin, clerk, await world.user("jane")


async def _folder(world: World, admin: User, **changes: object) -> IntakeFolder:
    world.folder_files.make_folder("/scans")
    return await world.intake_folders.create(
        Actor(admin.id),
        name="Scanner",
        path="/scans",
        changes=IntakeFolderChanges(**changes) if changes else None,  # type: ignore[arg-type]
    )


async def _mailbox(world: World, actor: User, name: str = "Post", **changes: object) -> Mailbox:
    return await world.mailboxes.create(
        Actor(actor.id),
        name=name,
        host=LOGIN.host,
        port=LOGIN.port,
        security=LOGIN.security,
        username=LOGIN.username,
        password=LOGIN.password,
        changes=MailboxChanges(**changes) if changes else None,  # type: ignore[arg-type]
    )


async def test_only_an_admin_sets_where_a_folder_is_and_where_its_files_go(
    world: World,
) -> None:
    admin, clerk, _ = await _people(world)
    world.folder_files.make_folder("/elsewhere")
    with pytest.raises(PermissionDeniedError) as refused:
        await world.intake_folders.create(Actor(clerk.id), name="Mine", path="/elsewhere")
    assert _admins_only(refused, Action.SET_INTAKE_PATHS)
    folder = await _folder(world, admin)
    for changes in (
        IntakeFolderChanges(path="/elsewhere"),
        IntakeFolderChanges(move_to="/elsewhere/done"),
        IntakeFolderChanges(failed_to="/elsewhere/failed"),
    ):
        with pytest.raises(PermissionDeniedError) as refused:
            await world.intake_folders.change(Actor(clerk.id), folder.id, changes)
        assert _admins_only(refused, Action.SET_INTAKE_PATHS)
    # The rest of the folder is theirs, and its check where it is.
    renamed = await world.intake_folders.change(
        Actor(clerk.id), folder.id, IntakeFolderChanges(name="Flur", path="/scans")
    )
    assert renamed.name == "Flur"
    await world.intake_folders.check(Actor(clerk.id), path="/scans", folder_id=folder.id)
    with pytest.raises(PermissionDeniedError) as refused:
        await world.intake_folders.check(Actor(clerk.id), path="/elsewhere", folder_id=folder.id)
    assert _admins_only(refused, Action.SET_INTAKE_PATHS)
    with pytest.raises(PermissionDeniedError):
        await world.intake_folders.check(Actor(clerk.id), path="/scans")


async def test_only_an_admin_lets_a_fallback_take_for_another_person(world: World) -> None:
    admin, clerk, jane = await _people(world)
    folder = await _folder(world, admin, fallback=Fallback.EVERYTHING, fallback_user_id=jane.id)
    mailbox = await _mailbox(world, admin, fallback=Fallback.EVERYTHING, fallback_user_id=jane.id)
    mine = IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=clerk.id)
    nothing = IntakeFolderChanges(fallback=Fallback.NOTHING)
    for changes in (mine, nothing):
        with pytest.raises(PermissionDeniedError) as refused:
            await world.intake_folders.change(Actor(clerk.id), folder.id, changes)
        assert _admins_only(refused, Action.TAKE_FOR_OTHERS)
    with pytest.raises(PermissionDeniedError):
        await world.mailboxes.change(
            Actor(clerk.id),
            mailbox.id,
            MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=clerk.id),
        )
    with pytest.raises(PermissionDeniedError):
        await _mailbox(world, clerk, "Jane", fallback=Fallback.EVERYTHING, fallback_user_id=jane.id)
    # Another part of it, and a fallback for themselves.
    await world.intake_folders.change(Actor(clerk.id), folder.id, IntakeFolderChanges(name="Flur"))
    own = await _mailbox(
        world, clerk, "Mine", fallback=Fallback.EVERYTHING, fallback_user_id=clerk.id
    )
    assert own.fallback_user_id == clerk.id
    await world.mailboxes.change(Actor(clerk.id), own.id, MailboxChanges(fallback=Fallback.NOTHING))


async def test_only_an_admin_lets_a_rule_take_for_another_person(world: World) -> None:
    admin, clerk, jane = await _people(world)
    folder = await _folder(world, admin)
    mailbox = await _mailbox(world, admin)
    with pytest.raises(PermissionDeniedError) as refused:
        await world.folder_rules.create(
            Actor(clerk.id), folder.id, jane.id, FolderRuleChanges(name="Jane")
        )
    assert _admins_only(refused, Action.TAKE_FOR_OTHERS)
    with pytest.raises(PermissionDeniedError):
        await world.mail_rules.create(
            Actor(clerk.id), mailbox.id, MailRuleChanges(name="Jane", user_id=jane.id)
        )
    janes = await world.folder_rules.create(
        Actor(admin.id), folder.id, jane.id, FolderRuleChanges(name="Jane")
    )
    janes_mail = await world.mail_rules.create(
        Actor(admin.id), mailbox.id, MailRuleChanges(name="Jane", user_id=jane.id)
    )
    with pytest.raises(PermissionDeniedError):
        await world.folder_rules.change(
            Actor(clerk.id), janes.id, FolderRuleChanges(user_id=clerk.id)
        )
    with pytest.raises(PermissionDeniedError):
        await world.mail_rules.change(
            Actor(clerk.id), janes_mail.id, MailRuleChanges(user_id=clerk.id)
        )
    # Their own rules, and another part of Jane's.
    await world.folder_rules.create(
        Actor(clerk.id), folder.id, clerk.id, FolderRuleChanges(name="Mine")
    )
    await world.mail_rules.create(
        Actor(clerk.id), mailbox.id, MailRuleChanges(name="Mine", user_id=clerk.id)
    )
    renamed = await world.mail_rules.change(
        Actor(clerk.id), janes_mail.id, MailRuleChanges(name="Jane's")
    )
    assert renamed.user_id == jane.id
