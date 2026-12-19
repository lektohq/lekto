"""The intake maintained through a role (`manage:intake`), by someone who is no admin: all of
it, for anyone, but where a folder is and what becomes of its files stay with the admins
(`.knowledge/plans/roles-and-proposals.md`, decision 23)."""

import pytest

from lekto.core.domain.errors import PermissionDeniedError
from lekto.core.domain.folder_rules import FolderRuleChanges
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import AfterTaking, IntakeFolder, IntakeFolderChanges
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


async def test_only_an_admin_sets_where_a_folder_is_and_what_becomes_of_its_files(
    world: World,
) -> None:
    admin, clerk, _ = await _people(world)
    world.folder_files.make_folder("/elsewhere")
    with pytest.raises(PermissionDeniedError) as refused:
        await world.intake_folders.create(Actor(clerk.id), name="Mine", path="/elsewhere")
    assert _admins_only(refused, Action.SET_INTAKE_FILES)
    folder = await _folder(world, admin)
    for changes in (
        IntakeFolderChanges(path="/elsewhere"),
        IntakeFolderChanges(after=AfterTaking.MOVE),
        IntakeFolderChanges(move_to="/elsewhere/done"),
        IntakeFolderChanges(failed_to="/elsewhere/failed"),
    ):
        with pytest.raises(PermissionDeniedError) as refused:
            await world.intake_folders.change(Actor(clerk.id), folder.id, changes)
        assert _admins_only(refused, Action.SET_INTAKE_FILES)
    # The rest of the folder is theirs, and its check where it is.
    renamed = await world.intake_folders.change(
        Actor(clerk.id), folder.id, IntakeFolderChanges(name="Flur", path="/scans")
    )
    assert renamed.name == "Flur"
    await world.intake_folders.check(Actor(clerk.id), path="/scans", folder_id=folder.id)
    for check in (
        {"path": "/elsewhere"},
        {"path": "/scans", "after": AfterTaking.MOVE},
    ):
        with pytest.raises(PermissionDeniedError) as refused:
            await world.intake_folders.check(Actor(clerk.id), folder_id=folder.id, **check)  # type: ignore[arg-type]
        assert _admins_only(refused, Action.SET_INTAKE_FILES)
    with pytest.raises(PermissionDeniedError):
        await world.intake_folders.check(Actor(clerk.id), path="/scans")


async def test_who_manages_the_intake_lets_it_take_for_anyone(world: World) -> None:
    admin, clerk, jane = await _people(world)
    folder = await _folder(world, admin, fallback=Fallback.EVERYTHING, fallback_user_id=jane.id)
    mailbox = await _mailbox(world, admin, fallback=Fallback.EVERYTHING, fallback_user_id=jane.id)
    mine = await world.intake_folders.change(
        Actor(clerk.id),
        folder.id,
        IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=clerk.id),
    )
    assert mine.fallback_user_id == clerk.id
    changed = await world.mailboxes.change(
        Actor(clerk.id), mailbox.id, MailboxChanges(fallback=Fallback.NOTHING)
    )
    assert changed.fallback is Fallback.NOTHING
    janes = await _mailbox(
        world, clerk, "Jane", fallback=Fallback.EVERYTHING, fallback_user_id=jane.id
    )
    assert janes.fallback_user_id == jane.id
    rule = await world.folder_rules.create(
        Actor(clerk.id), folder.id, jane.id, FolderRuleChanges(name="Jane")
    )
    moved = await world.folder_rules.change(
        Actor(clerk.id), rule.id, FolderRuleChanges(user_id=clerk.id)
    )
    assert moved.user_id == clerk.id
    mail = await world.mail_rules.create(
        Actor(clerk.id), mailbox.id, MailRuleChanges(name="Jane", user_id=jane.id)
    )
    assert mail.user_id == jane.id
