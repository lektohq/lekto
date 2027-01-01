"""Account management by admins and the first admin from configuration.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from collections.abc import Awaitable
from dataclasses import replace
from datetime import date, timedelta

import pytest

from lekto.core.domain.bulk import BulkAction, BulkKind, BulkOperation
from lekto.core.domain.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    SecondFactorRequiredError,
    ValidationError,
)
from lekto.core.domain.folder_rules import FolderRuleChanges
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.identity import ExternalIdentity, TokenScope, hash_token
from lekto.core.domain.ids import DocumentId, IntakeFolderId, MailboxId, UserId, new_id
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import IntakeFolder, IntakeFolderChanges
from lekto.core.domain.mail import Mailbox, MailboxChanges
from lekto.core.domain.mail_rules import MailRuleChanges
from lekto.core.domain.profiles import Profile
from lekto.core.domain.push import PushKind, PushPreferences
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import Notify, Recipients
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import (
    BlockingSpace,
    Role,
    SeenUser,
    Settle,
    Settlement,
    UserDeletionBlockedError,
)
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.profiles import ProfileChanges
from lekto.core.services.users import UserService
from tests import builders
from tests.builders import NOW, PASSWORD, incoming
from tests.conditions import IS_API, definition
from tests.contracts.push import a_device
from tests.contracts.rules import application, space_rule
from tests.mails import LOGIN
from tests.unit.services.rules_support import RuleWorld
from tests.unit.services.support import MeanwhileHasher, World

NEW_PASSWORD = "another long passphrase"


async def test_admins_create_users_with_password(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.users.create_user(Actor(admin.id), "alice", Role.USER, PASSWORD)
    signed_in = await world.auth.login("alice", PASSWORD)
    assert signed_in.user == user
    assert (await world.personal_space(user)).personal_of == user.id
    for weak in ("short", "alice"):
        with pytest.raises(ValidationError):
            await world.users.create_user(Actor(admin.id), "bob", Role.USER, weak)
    nobody = await world.users.create_user(Actor(admin.id), "carol", Role.USER)
    account = await world.users.account(Actor(admin.id), nobody.id)
    assert not account.has_password and not account.totp_enabled


async def test_an_api_token_creates_only_plain_users(world: World) -> None:
    """Without a session (an API token, as a migration uses) an admin creates no admin and
    gives no password."""
    admin = await world.account("root", Role.ADMIN)
    created = await world.users.create_user(
        Actor(admin.id, frozenset(TokenRight)), "alice", Role.USER
    )
    assert created.role is Role.USER
    for role, password in ((Role.ADMIN, None), (Role.USER, PASSWORD)):
        with pytest.raises(PermissionDeniedError, match="signed-in session"):
            await world.users.create_user(
                Actor(admin.id, frozenset(TokenRight)), "bob", role, password
            )


async def test_a_non_admin_is_refused_before_any_work(world: World) -> None:
    """Creating and deleting users check the admin first, before a hash or preparing a
    deletion."""
    user = await world.account("alice")
    other = await world.account("bob")
    async with world.uow() as uow:
        bobs = next(
            space for space in await uow.spaces.list_accessible(other.id) if space.personal_of
        )
        alices = next(
            space for space in await uow.spaces.list_accessible(user.id) if space.personal_of
        )

    class Watching:
        """Rules that only count how often the deletion asks them."""

        asked = 0

        async def arrival_rules(self, *args: object, **kwargs: object) -> list[object]:
            Watching.asked += 1
            return []

        async def prepare(self, *args: object, **kwargs: object) -> object:
            Watching.asked += 1
            return None

    users = UserService(world.uow, world.clock, world.hasher, rules=Watching())  # type: ignore[arg-type]
    await world.pipeline().receive(
        Actor(other.id), incoming(b"%PDF-1.7 x"), filename="x.pdf", space=bobs.id
    )
    hashed = world.hasher.hashed
    with pytest.raises(PermissionDeniedError):
        await users.create_user(Actor(user.id), "eve", Role.USER, password="short")
    with pytest.raises(PermissionDeniedError):
        await users.delete_user(
            Actor(user.id),
            other.id,
            settle={bobs.id: Settlement(Settle.MOVE_TO, move_to=alices.id)},
        )
    assert (world.hasher.hashed, Watching.asked) == (hashed, 0)


@pytest.mark.parametrize("own", [False, True], ids=["another's", "their own"])
async def test_only_admins_manage_accounts(world: World, own: bool) -> None:
    """A user who is no admin manages no account, their own neither."""
    user = await world.account("alice")
    target = user.id if own else (await world.account("bob")).id
    calls = [
        world.users.create_user(Actor(user.id), "x", Role.USER),
        world.users.update(Actor(user.id), target, role=Role.ADMIN),
        world.users.update(Actor(user.id), target, active=False),
        world.users.reset_password(Actor(user.id), target, NEW_PASSWORD),
        world.users.disable_totp(Actor(user.id), target),
        world.users.unlink_external_identities(Actor(user.id), target),
        world.users.removal(Actor(user.id), target),
        world.users.delete_user(Actor(user.id), target),
        world.users.restore(Actor(user.id), target),
        world.users.account(Actor(user.id), target),
    ]
    for call in calls:
        with pytest.raises(PermissionDeniedError):
            await call
    async with world.uow() as uow:
        kept = await uow.users.get(user.id)
    assert (kept.role, kept.active, kept.deleted) == (Role.USER, True, False)


async def test_everyone_sees_every_user_and_admins_more(world: World) -> None:
    """Deactivated and deleted users too, with their state, so that history names them; only
    admins see role and creation."""
    admin = await world.account("root", Role.ADMIN)
    alice, bob = await world.account("alice"), await world.account("Bob")
    carol = await world.account("carol")
    await world.users.update(Actor(admin.id), bob.id, active=False)
    await world.users.delete_user(Actor(admin.id), carol.id)
    seen = await world.users.list_users(Actor(alice.id))
    assert [(u.username, u.active, u.deleted_at) for u in seen] == [
        ("alice", True, None),
        ("Bob", False, None),
        ("carol", False, NOW),
        ("root", True, None),
    ]
    assert {(u.role, u.created_at) for u in seen} == {(None, None)}
    every = await world.users.list_users(Actor(admin.id))
    assert [u.role for u in every] == [Role.USER, Role.USER, Role.USER, Role.ADMIN]
    assert (await world.users.get(Actor(alice.id), admin.id)).role is None
    assert (await world.users.get(Actor(alice.id), bob.id)).active is False
    assert (await world.users.get(Actor(alice.id), carol.id)).deleted_at == NOW
    with pytest.raises(NotFoundError):
        await world.users.get(Actor(alice.id), UserId(new_id()))


async def test_the_last_active_admin_stays(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    for call in (
        world.users.update(Actor(admin.id), admin.id, role=Role.USER),
        world.users.update(Actor(admin.id), admin.id, active=False),
        world.users.delete_user(Actor(admin.id), admin.id),
    ):
        with pytest.raises(ConflictError):
            await call
    second = await world.account("second", Role.ADMIN)
    inactive = await world.account("inactive", Role.ADMIN)
    await world.users.update(Actor(admin.id), inactive.id, active=False)
    await world.users.update(Actor(second.id), admin.id, role=Role.USER)
    with pytest.raises(ConflictError):  # the inactive admin does not count
        await world.users.update(Actor(second.id), second.id, role=Role.USER)


async def test_taking_admin_rights_writes_the_remaining_admins(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    second = await world.account("second", Role.ADMIN)
    await world.users.update(Actor(admin.id), admin.id, role=Role.USER)
    async with world.uow() as uow:
        assert (await uow.users.get(second.id)).version == second.version + 1


async def test_role_changes_apply_at_once(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    await world.users.update(Actor(admin.id), user.id, role=Role.ADMIN)
    principal = await world.auth.authenticate_session(signed_in.token)
    assert principal.user.is_admin
    await world.master_data.create_tag(Actor(user.id), "now possible")


async def test_deactivation_ends_sessions_and_refuses_tokens(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    _, token = await world.auth.create_api_token(Actor(user.id), "cli", TokenScope.READ)

    await world.users.update(Actor(admin.id), user.id, active=False)

    async with world.uow() as uow:
        assert await uow.sessions.find_by_token(signed_in.session.token_hash) is None
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_token(token)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD)
    with pytest.raises(AuthenticationError):
        await world.spaces.list_spaces(Actor(user.id))

    await world.users.update(Actor(admin.id), user.id, active=True)
    await world.auth.authenticate_token(token)
    await world.auth.login("alice", PASSWORD)


async def test_an_admin_sets_no_password_that_is_too_short(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    with pytest.raises(ValidationError):
        await world.users.reset_password(Actor(admin.id), user.id, "short")
    await world.auth.login("alice", PASSWORD)


async def test_a_user_deleted_while_their_password_is_reset_gets_none(world: World) -> None:
    admin, other = await world.account("root", Role.ADMIN), await world.account("boss", Role.ADMIN)
    alice = await world.account("alice")

    async def meanwhile() -> None:
        await world.users.delete_user(Actor(other.id), alice.id)

    users = world.wired(password_hasher=MeanwhileHasher(meanwhile, during="hash")).users
    with pytest.raises(ConflictError, match="restore the user first"):
        await users.reset_password(Actor(admin.id), alice.id, NEW_PASSWORD)
    async with world.uow() as uow:
        assert await uow.credentials.find(alice.id) is None


async def test_admins_turn_totp_off(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    setup = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    await world.auth.confirm_totp(Actor(user.id), world.totp.code(setup.secret, world.clock.now()))
    with pytest.raises(SecondFactorRequiredError):
        await world.auth.login("alice", PASSWORD)
    assert (await world.users.account(Actor(admin.id), user.id)).totp_enabled
    await world.users.disable_totp(Actor(admin.id), user.id)
    await world.auth.login("alice", PASSWORD)


async def test_admins_unlink_identity_providers(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    async with world.uow() as uow:
        await uow.external_identities.add(
            ExternalIdentity.link(issuer="https://idp", subject="s", user_id=user.id, now=NOW)
        )
        await uow.commit()
    assert len((await world.users.account(Actor(admin.id), user.id)).external_identities) == 1
    assert await world.users.unlink_external_identities(Actor(admin.id), user.id) == 1
    assert (await world.users.account(Actor(admin.id), user.id)).external_identities == []


async def test_admins_change_their_own_sign_in_only_with_its_own_checks(world: World) -> None:
    """Their password, second factor and link to the identity provider: `AuthService` and
    `OidcService` ask for the password or a code first, and keep a way to sign in."""
    admin = await world.account("root", Role.ADMIN)
    await world.account("boss", Role.ADMIN)
    link = ExternalIdentity.link(issuer="https://idp", subject="s", user_id=admin.id, now=NOW)
    async with world.uow() as uow:
        await uow.external_identities.add(link)
        await uow.commit()
    calls = {
        "reset their own password here": world.users.reset_password(
            Actor(admin.id), admin.id, NEW_PASSWORD
        ),
        "turn off their own TOTP here": world.users.disable_totp(Actor(admin.id), admin.id),
        "remove their own link to the identity provider here": (
            world.users.unlink_external_identities(Actor(admin.id), admin.id)
        ),
    }
    for refusal, call in calls.items():
        with pytest.raises(PermissionDeniedError, match=refusal):
            await call
    assert (await world.users.account(Actor(admin.id), admin.id)).external_identities == [link]
    await world.auth.login("root", PASSWORD)


async def test_deleting_a_user_without_documents(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    user = await world.account("alice")
    friend = await world.account("bob")
    personal = await world.personal_space(user)
    own = await world.spaces.create(Actor(user.id), "Mine")
    await world.spaces.set_member(Actor(user.id), own.id, friend.id, SpaceRole.EDIT)
    shared = await world.spaces.create(Actor(friend.id), "Shared")
    await world.spaces.set_member(Actor(friend.id), shared.id, user.id, SpaceRole.READ)
    await world.auth.create_api_token(Actor(user.id), "cli", TokenScope.READ)
    signed_in = await world.auth.login("alice", PASSWORD)
    [device] = signed_in.devices
    number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=user.id)
    employer = builders.contact("Employer", identifiers=[number])
    rule = space_rule(friend, shared.id)
    applied = application(rule, user)
    async with world.uow() as uow:
        uploaded = builders.processed(user, shared)
        await uow.documents.add(uploaded)
        await uow.profiles.add(replace(Profile.empty(user.id), aliases=["Ali"]))
        await uow.contacts.add(employer)
        await uow.push_devices.add(a_device(user.id))
        await uow.external_identities.add(
            ExternalIdentity.link(issuer="https://idp", subject="s", user_id=user.id, now=NOW)
        )
        await uow.rules.add(rule)
        await uow.rule_applications.add(applied)
        await uow.commit()
    world.clock.advance(timedelta(hours=1))

    await world.users.delete_user(Actor(admin.id), user.id)

    async with world.uow() as uow:
        deleted = await uow.users.get(user.id)
        assert (deleted.active, deleted.deleted_at) == (False, NOW + timedelta(hours=1))
        assert deleted.username == "alice"
        assert await uow.spaces.find(personal.id) is None
        assert (await uow.spaces.get(own.id)).members == {friend.id: SpaceRole.EDIT}
        assert (await uow.spaces.get(shared.id)).members == {friend.id: SpaceRole.EDIT}
        assert (await uow.documents.get(uploaded.id)).uploaded_by == user.id  # history names her
        assert await uow.credentials.find(user.id) is None
        assert await uow.api_tokens.list_for(user.id) == []
        assert await uow.known_devices.find_by_token(hash_token(device)) is None
        assert await uow.sessions.find_by_token(hash_token(signed_in.token)) is None
        assert await uow.push_devices.list_for(user.id) == []
        assert await uow.external_identities.list_for(user.id) == []
        assert await uow.rule_applications.find(applied.id) is None
        assert await uow.profiles.find(user.id) is None
        assert (await uow.contacts.get(employer.id)).identifiers == []
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD)
    with pytest.raises(NotFoundError):
        await world.users.delete_user(Actor(admin.id), UserId(new_id()))


async def test_a_person_a_fallback_takes_everything_for_leaves_it_with_the_reason(
    world: World,
) -> None:
    """Deleting or deactivating the person a mailbox's or a folder's fallback takes everything
    for sets the fallback to nothing, the deletion is not refused, and each says why until an
    admin chooses the fallback anew."""
    admin = await world.account("root", Role.ADMIN)
    gone, leaving = await world.account("alice"), await world.account("bob")
    channels: dict[str, tuple[IntakeFolderId, MailboxId]] = {}
    for person, path in ((gone, "/inbox"), (leaving, "/scans")):
        world.folder_files.make_folder(path)
        folder = await world.intake_folders.create(
            Actor(admin.id),
            name=path,
            path=path,
            changes=IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
        )
        mailbox = await world.mailboxes.create(
            Actor(admin.id),
            name=path,
            host=LOGIN.host,
            port=LOGIN.port,
            security=LOGIN.security,
            username=LOGIN.username,
            password=LOGIN.password,
            changes=MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
        )
        channels[person.username] = (folder.id, mailbox.id)

    await world.users.delete_user(Actor(admin.id), gone.id)
    await world.users.update(Actor(admin.id), leaving.id, active=False)

    for name, (folder_id, mailbox_id) in channels.items():
        folder = await world.intake_folders.get(Actor(admin.id), folder_id)
        mailbox = await world.mailboxes.get(Actor(admin.id), mailbox_id)
        assert (folder.fallback, folder.fallback_user_id) == (Fallback.NOTHING, None)
        assert folder.fallback_reason == because(ReasonCode.FOLDER_FALLBACK_PERSON_GONE, user=name)
        assert (mailbox.fallback, mailbox.fallback_user_id) == (Fallback.NOTHING, None)
        assert mailbox.fallback_reason == because(ReasonCode.MAIL_FALLBACK_PERSON_GONE, user=name)
    folder_id, mailbox_id = channels["bob"]
    renamed = await world.intake_folders.change(
        Actor(admin.id), folder_id, IntakeFolderChanges(name="Scans")
    )
    assert renamed.fallback_reason is not None  # a change that leaves the fallback keeps why
    chosen = await world.intake_folders.change(
        Actor(admin.id), folder_id, IntakeFolderChanges(fallback=Fallback.NOTHING)
    )
    chosen_mailbox = await world.mailboxes.change(
        Actor(admin.id), mailbox_id, MailboxChanges(fallback=Fallback.NOTHING)
    )
    assert (chosen.fallback_reason, chosen_mailbox.fallback_reason) == (None, None)


async def test_deleting_a_user_removes_their_push_settings(world: World) -> None:
    """They do not come back with a restored user."""
    admin = await world.account("root", Role.ADMIN)
    alice = await world.account("alice")
    async with world.uow() as uow:
        await uow.push_preferences.save(
            PushPreferences(id=alice.id, kinds=frozenset({PushKind.JOB_FAILED}), titles=False)
        )
        await uow.commit()
    await world.users.delete_user(Actor(admin.id), alice.id)
    async with world.uow() as uow:
        assert await uow.push_preferences.find(alice.id) is None
    await world.users.restore(Actor(admin.id), alice.id)
    await world.users.update(Actor(admin.id), alice.id, active=True)
    async with world.uow() as uow:
        assert await uow.push_preferences.find(alice.id) is None


async def test_deleting_a_user_removes_their_actions_on_many_documents(world: World) -> None:
    """One still queued does not run on for a restored user."""
    admin = await world.account("root", Role.ADMIN)
    alice = await world.account("alice")
    operation = BulkOperation.create(
        user_id=alice.id,
        action=BulkAction(kind=BulkKind.DELETE),
        documents=(DocumentId(new_id()),),
        now=NOW,
    )
    async with world.uow() as uow:
        await uow.bulk_operations.add(operation)
        await uow.commit()
    await world.users.delete_user(Actor(admin.id), alice.id)
    async with world.uow() as uow:
        assert await uow.bulk_operations.find(operation.id) is None


async def test_a_birth_date_is_past_or_today_in_the_zone_of_tz(world: World) -> None:
    """At `LATE` the 7th is today, in UTC still tomorrow."""
    alice = await world.account("alice")
    world.clock.set(builders.LATE)
    today = date(2026, 10, 7)
    changed = await world.profiles.update(
        Actor(alice.id), alice.id, ProfileChanges(birth_date=today)
    )
    assert changed.profile.birth_date == today
    with pytest.raises(ValidationError) as future:
        await world.profiles.update(
            Actor(alice.id), alice.id, ProfileChanges(birth_date=today + timedelta(days=1))
        )
    assert future.value.reason.code is ReasonCode.BIRTH_DATE_IN_FUTURE


async def test_a_deleted_user_keeps_their_names_and_changes_nothing(world: World) -> None:
    """Their username and display name stay taken; role, state, password, profile and another
    deletion wait until an admin restores them (409)."""
    admin = await world.account("root", Role.ADMIN)
    alice = await world.account("alice")
    await world.profiles.update(Actor(alice.id), alice.id, ProfileChanges(display_name="Jane Doe"))
    await world.users.delete_user(Actor(admin.id), alice.id)
    as_admin = Actor(admin.id)

    for username, display_name in (("alice", None), ("jane", "Jane Doe"), ("Jane Doe", None)):
        with pytest.raises(ConflictError):
            await world.users.create_user(as_admin, username, Role.USER, display_name=display_name)
    refused = [
        world.users.update(as_admin, alice.id, active=True),
        world.users.update(as_admin, alice.id, role=Role.ADMIN),
        world.users.reset_password(as_admin, alice.id, NEW_PASSWORD),
        world.users.removal(as_admin, alice.id),
        world.users.delete_user(as_admin, alice.id),
        world.profiles.update(as_admin, alice.id, ProfileChanges(aliases=["Ali"])),
    ]
    for call in refused:
        with pytest.raises(ConflictError, match="restore the user first"):
            await call
    assert (await world.users.get(as_admin, alice.id)).label == "Jane Doe"


# The error each case ends in; {user} and {space} stand for the deleted user and their old space.
REFUSALS: dict[str, tuple[type[Exception], str]] = {
    "member": (NotFoundError, "user {user} not found"),
    "hand_over_to_the_old_space": (NotFoundError, "space {space} not found"),
    "new_editor": (NotFoundError, "user {user} not found"),
    "mailbox_fallback": (ValidationError, "fallback_user_id: no such active user"),
    "folder_fallback": (ValidationError, "fallback_user_id: no such active user"),
    "mail_rule_for": (ValidationError, "user_id: no such active user"),
    "folder_rule_for": (ValidationError, "user_id: no such active user"),
    "contact_identifier": (NotFoundError, "user {user} not found"),
    "uploaded_by": (NotFoundError, "user {user} not found"),
    "notify_recipient": (NotFoundError, "user {user} not found"),
}
CHOICES = list(REFUSALS)


@pytest.mark.parametrize("choice", CHOICES)
async def test_a_deleted_user_is_no_choice(world: World, choice: str) -> None:
    """Nothing chooses a deleted user anew: a membership, a hand-over into their old personal
    space (which is gone), the new editor of a space, a fallback, a channel rule for them, a
    contact's identifier or an upload on their behalf."""
    admin = await world.account("root", Role.ADMIN)
    gone = await world.account("gone")
    personal = await world.personal_space(gone)
    await world.users.delete_user(Actor(admin.id), gone.id)
    as_admin = Actor(admin.id)
    world.folder_files.make_folder("/inbox")

    async def mailbox(changes: MailboxChanges | None = None) -> Mailbox:
        return await world.mailboxes.create(
            as_admin,
            name="Household",
            host=LOGIN.host,
            port=LOGIN.port,
            security=LOGIN.security,
            username=LOGIN.username,
            password=LOGIN.password,
            changes=changes,
        )

    async def folder(changes: IntakeFolderChanges | None = None) -> IntakeFolder:
        return await world.intake_folders.create(
            as_admin, name="Scanner", path="/inbox", changes=changes
        )

    call: Awaitable[object]
    match choice:
        case "member":
            space = await world.spaces.create(as_admin, "Household")
            call = world.spaces.set_member(as_admin, space.id, gone.id, SpaceRole.READ)
        case "hand_over_to_the_old_space":
            document = await world.stored(admin)
            call = world.documents.move(as_admin, document.id, personal.id)
        case "new_editor":
            leaving = await world.account("leaving")
            archive = await world.spaces.create(Actor(leaving.id), "Archive")
            await world.add(builders.processed(leaving, archive))
            call = world.users.delete_user(
                as_admin,
                leaving.id,
                {archive.id: Settlement(Settle.EDITOR, editor=gone.id)},
            )
        case "mailbox_fallback":
            call = mailbox(MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=gone.id))
        case "folder_fallback":
            call = folder(
                IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=gone.id)
            )
        case "mail_rule_for":
            box = await mailbox()
            call = world.mail_rules.create(
                as_admin, box.id, MailRuleChanges(name="Strom", user_id=gone.id)
            )
        case "folder_rule_for":
            scanner = await folder()
            call = world.folder_rules.create(
                as_admin, scanner.id, gone.id, FolderRuleChanges(name="Scan")
            )
        case "contact_identifier":
            number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=gone.id)
            call = world.master_data.create_contact(as_admin, "Employer", identifiers=[number])
        case "uploaded_by":
            call = world.pipeline().receive(
                as_admin, incoming(b"%PDF-1.7 for gone"), filename="a.pdf", uploaded_by=gone.id
            )
        case "notify_recipient":
            notify = Notify("Due", recipients=Recipients.USERS, user_ids=frozenset({gone.id}))
            rules = RuleWorld(world, admin)
            call = rules.global_rule(definition("Tell", IS_API, notify))
        case _:
            raise AssertionError(choice)

    error, pattern = REFUSALS[choice]
    with pytest.raises(error, match=pattern.format(user=gone.id, space=personal.id)):
        await call


async def test_a_restored_user_who_is_not_active_receives_no_hand_over(world: World) -> None:
    """Restored, the user has a new personal space but is deactivated: nothing moves into it."""
    admin = await world.account("root", Role.ADMIN)
    alice = await world.account("alice")
    await world.users.delete_user(Actor(admin.id), alice.id)
    await world.users.restore(Actor(admin.id), alice.id)
    personal = await world.personal_space(alice)
    document = await world.stored(admin)

    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(admin.id), document.id, personal.id)

    await world.users.update(Actor(admin.id), alice.id, active=True)
    await world.documents.move(Actor(admin.id), document.id, personal.id)


async def test_a_deactivated_user_is_no_new_editor_of_a_space(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    erika, john = await world.account("erika"), await world.account("john")
    archive = await world.spaces.create(Actor(erika.id), "Archive")
    await world.add(builders.processed(erika, archive))
    await world.users.update(Actor(admin.id), john.id, active=False)
    settle = {archive.id: Settlement(Settle.EDITOR, editor=john.id)}

    with pytest.raises(NotFoundError):
        await world.users.delete_user(Actor(admin.id), erika.id, settle)

    async with world.uow() as uow:
        assert not (await uow.users.get(erika.id)).deleted


async def test_admins_restore_a_deleted_user(world: World) -> None:
    """Back deactivated, with a new, empty personal space and nothing else; activated and given
    a password as any deactivated user."""
    admin = await world.account("root", Role.ADMIN)
    alice = await world.account("alice")
    old = await world.personal_space(alice)
    with pytest.raises(ConflictError, match="'alice' is not deleted"):
        await world.users.restore(Actor(admin.id), alice.id)
    signed_in = await world.auth.login("alice", PASSWORD)
    await world.users.delete_user(Actor(admin.id), alice.id)

    restored = await world.users.restore(Actor(admin.id), alice.id)

    assert (restored.active, restored.deleted_at) == (False, None)
    personal = await world.personal_space(alice)
    assert personal.id != old.id
    async with world.uow() as uow:
        assert await uow.credentials.find(alice.id) is None
        assert await uow.documents.count(DocumentFilter(spaces=frozenset({personal.id})), None) == 0
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD)
    await world.users.update(Actor(admin.id), alice.id, active=True)
    with pytest.raises(AuthenticationError):  # the session of before stays ended
        await world.auth.authenticate_session(signed_in.token)
    await world.users.reset_password(Actor(admin.id), alice.id, NEW_PASSWORD)
    await world.auth.login("alice", NEW_PASSWORD)


async def test_a_restored_user_starts_without_the_profile_of_before(world: World) -> None:
    """Deleted, restored and activated, a user's new profile has none of the old aliases
    and identifiers, and an old alias may be given again."""
    admin, erika = await world.user(role=Role.ADMIN), await world.user()
    profiles, users = world.profiles, world.users
    iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
    await profiles.update(
        Actor(admin.id),
        erika.id,
        ProfileChanges(aliases=["Erika M."], identifiers=[iban]),
    )
    async with world.uow() as uow:
        profile = await uow.profiles.get(erika.id)
        profile.declined = [Identifier(IdentifierKind.IBAN, "DE02120300000000202051")]
        await uow.profiles.update(profile)
        await uow.commit()
    await users.delete_user(Actor(admin.id), erika.id)
    await users.restore(Actor(admin.id), erika.id)
    await users.update(Actor(admin.id), erika.id, active=True)
    await profiles.update(Actor(admin.id), erika.id, ProfileChanges(birth_date=date(1980, 6, 15)))
    shown = (await profiles.get(Actor(admin.id), erika.id)).profile
    assert (shown.aliases, shown.identifiers, shown.declined) == ([], [], [])
    await profiles.update(Actor(admin.id), erika.id, ProfileChanges(aliases=["Erika M."]))
    assert (await profiles.get(Actor(admin.id), erika.id)).profile.aliases == ["Erika M."]


async def test_a_restored_admin_comes_back_as_a_user(world: World) -> None:
    admin, other = await world.account("root", Role.ADMIN), await world.account("boss", Role.ADMIN)
    alice = await world.account("alice")
    for user in (other, alice):
        await world.users.delete_user(Actor(admin.id), user.id)
        restored = await world.users.restore(Actor(admin.id), user.id)
        assert (restored.role, restored.active) == (Role.USER, False)
        assert (await world.users.get(Actor(admin.id), user.id)).role is Role.USER


async def test_spaces_that_stop_deleting_a_user_need_a_decision(world: World) -> None:
    """The personal space with documents and each space the user alone
    edits stop it until the deletion settles them; an empty personal space goes along."""
    admin = await world.account("root", Role.ADMIN)
    alice, bob = await world.account("alice"), await world.account("bob")
    household = await world.spaces.create(Actor(alice.id), "Household")
    await world.spaces.set_member(Actor(alice.id), household.id, bob.id, SpaceRole.READ)
    bobs = await world.personal_space(bob)
    await world.stored(alice, space=bobs)

    assert await world.users.removal(Actor(admin.id), bob.id) == [
        BlockingSpace(bobs.id, bobs.name, True, 1, (Settle.MOVE_TO,))
    ]
    assert await world.users.removal(Actor(admin.id), alice.id) == [
        BlockingSpace(household.id, "Household", False, 0, (Settle.REMOVE, Settle.EDITOR))
    ]
    with pytest.raises(UserDeletionBlockedError) as blocked:
        await world.users.delete_user(Actor(admin.id), bob.id)
    assert [space.id for space in blocked.value.spaces] == [bobs.id]
    with pytest.raises(UserDeletionBlockedError, match="'Household'"):
        await world.users.delete_user(Actor(admin.id), alice.id)
    with pytest.raises(PermissionDeniedError):
        await world.users.removal(Actor(alice.id), bob.id)


async def test_deleting_a_user_settles_their_spaces(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    erika, john = await world.account("erika"), await world.account("john")
    erikas, johns = await world.personal_space(erika), await world.personal_space(john)
    household = await world.spaces.create(Actor(erika.id), "Household")
    await world.spaces.set_member(Actor(erika.id), household.id, john.id, SpaceRole.READ)
    empty = await world.spaces.create(Actor(erika.id), "Empty")
    archive = await world.spaces.create(Actor(erika.id), "Archive")
    target = await world.spaces.create(Actor(admin.id), "Target")
    letters = [await world.stored(erika) for _ in range(2)]
    bill, kept = [await world.stored(erika, space=space) for space in (household, archive)]

    await world.users.delete_user(
        Actor(admin.id),
        erika.id,
        {
            erikas.id: Settlement(Settle.MOVE_TO, move_to=johns.id),
            household.id: Settlement(Settle.MOVE_TO, move_to=target.id),
            empty.id: Settlement(Settle.REMOVE),
            archive.id: Settlement(Settle.EDITOR, editor=john.id),
        },
    )

    async with world.uow() as uow:
        assert (await uow.users.get(erika.id)).deleted
        for gone in (erikas, household, empty):
            assert await uow.spaces.find(gone.id) is None
        assert (await uow.spaces.get(archive.id)).members == {john.id: SpaceRole.EDIT}
        for letter in letters:
            moved = await uow.documents.get(letter.id)
            assert moved.space_id == johns.id and moved.uploaded_by == erika.id
            assert moved.new_at is not None  # new for john, who could not read it before
        assert (await uow.documents.get(bill.id)).space_id == target.id
        assert (await uow.documents.get(kept.id)).space_id == archive.id


async def test_a_deletion_that_cannot_settle_changes_nothing(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    erika, john = await world.account("erika"), await world.account("john")
    erikas = await world.personal_space(erika)
    full = await world.spaces.create(Actor(erika.id), "Full")
    for space in (erikas, full):
        await world.stored(erika, space=space)
    elsewhere = await world.spaces.create(Actor(john.id), "Elsewhere")
    settle = {erikas.id: Settlement(Settle.MOVE_TO, move_to=full.id)}
    # Into a space that goes as well, or: removing a space that holds documents.
    with pytest.raises(NotFoundError):
        await world.users.delete_user(
            Actor(admin.id),
            erika.id,
            {**settle, full.id: Settlement(Settle.MOVE_TO, move_to=erikas.id)},
        )
    with pytest.raises(ValidationError, match="cannot be settled by remove"):
        await world.users.delete_user(
            Actor(admin.id),
            erika.id,
            {
                erikas.id: Settlement(Settle.MOVE_TO, move_to=elsewhere.id),
                full.id: Settlement(Settle.REMOVE),
            },
        )
    with pytest.raises(ValidationError, match="does not stop deleting the user"):
        await world.users.delete_user(
            Actor(admin.id),
            erika.id,
            {
                erikas.id: Settlement(Settle.MOVE_TO, move_to=elsewhere.id),
                full.id: Settlement(Settle.EDITOR, editor=john.id),
                elsewhere.id: Settlement(Settle.REMOVE),
            },
        )
    with pytest.raises(NotFoundError):
        await world.users.delete_user(
            Actor(admin.id),
            erika.id,
            {
                erikas.id: Settlement(Settle.MOVE_TO, move_to=elsewhere.id),
                full.id: Settlement(Settle.EDITOR, editor=erika.id),
            },
        )
    async with world.uow() as uow:
        assert await uow.users.find(erika.id) is not None
        assert {space.id for space in await uow.spaces.list_accessible(erika.id)} >= {
            erikas.id,
            full.id,
        }
        assert await uow.documents.exists(space=erikas.id)


# --- first admin --------------------------------------------------------------------------------


async def test_the_first_admin_is_created_once(world: World) -> None:
    created = await world.users.bootstrap_admin("root", PASSWORD)
    assert created is not None and created.is_admin
    await world.auth.login("root", PASSWORD)
    assert (await world.personal_space(created)).personal_of == created.id
    # Later starts change nothing, also not the password.
    assert await world.users.bootstrap_admin("root", NEW_PASSWORD) is None
    assert await world.users.bootstrap_admin("other", NEW_PASSWORD) is None
    with pytest.raises(AuthenticationError):
        await world.auth.login("root", NEW_PASSWORD)


async def test_the_first_admin_is_created_while_all_admins_are_inactive(world: World) -> None:
    """While every admin is inactive, the configuration creates the first admin."""
    locked = await world.account("root", Role.ADMIN)
    assert await world.users.bootstrap_admin("rescue", NEW_PASSWORD) is None
    await world.set_active(locked, False)
    with pytest.raises(ConflictError):
        await world.users.bootstrap_admin("root", NEW_PASSWORD)  # never changes an account
    rescue = await world.users.bootstrap_admin("rescue", NEW_PASSWORD)
    assert rescue is not None and rescue.is_active_admin


async def test_the_first_admin_does_not_take_over_a_user(world: World) -> None:
    await world.account("alice")
    with pytest.raises(ConflictError):
        await world.users.bootstrap_admin("Alice", NEW_PASSWORD)
    with pytest.raises(ValidationError):
        await world.users.bootstrap_admin("root", "short")
    await world.auth.login("alice", PASSWORD)


async def test_admins_do_not_reset_their_own_sign_in_here(world: World) -> None:
    """The own password and TOTP are changed through AuthService, which needs the current
    password or a code."""
    admin = await world.account("root", Role.ADMIN)
    with pytest.raises(PermissionDeniedError):
        await world.users.reset_password(Actor(admin.id), admin.id, NEW_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        await world.users.disable_totp(Actor(admin.id), admin.id)
    await world.auth.login("root", PASSWORD)


async def test_a_token_changes_no_role_and_no_admins_state(world: World) -> None:
    """Without a session an admin makes no account an admin and deactivates no admin."""
    admin, other, second = (
        await world.user(role=Role.ADMIN),
        await world.user(),
        await world.user(role=Role.ADMIN),
    )
    with pytest.raises(PermissionDeniedError, match="session"):
        await world.users.update(Actor(admin.id, frozenset(TokenRight)), other.id, role=Role.ADMIN)
    with pytest.raises(PermissionDeniedError, match="session"):
        await world.users.update(Actor(admin.id, frozenset(TokenRight)), second.id, active=False)
    assert (await world.users.get(Actor(admin.id), other.id)).role is Role.USER
    assert (await world.users.get(Actor(admin.id), second.id)).active
    # What a migration does: deactivating and reactivating users, and no-ops.
    assert not (
        await world.users.update(Actor(admin.id, frozenset(TokenRight)), other.id, active=False)
    ).active
    assert (
        await world.users.update(Actor(admin.id, frozenset(TokenRight)), other.id, active=True)
    ).active
    await world.users.update(Actor(admin.id, frozenset(TokenRight)), other.id, role=Role.USER)
    await world.users.update(Actor(admin.id, frozenset(TokenRight)), second.id, active=True)


async def test_role_and_state_change_together(world: World) -> None:
    admin = await world.account("root", Role.ADMIN)
    other = await world.account("second", Role.ADMIN)
    await world.auth.login("second", PASSWORD)
    changed = await world.users.update(Actor(admin.id), other.id, role=Role.USER, active=False)
    assert (changed.role, changed.active) == (Role.USER, False)
    async with world.uow() as uow:
        assert await uow.sessions.remove_for_user(other.id) == 0  # ended with the change
    with pytest.raises(ConflictError):  # nothing changes when one part is refused
        await world.users.update(Actor(admin.id), admin.id, role=Role.ADMIN, active=False)
    assert (await world.users.get(Actor(admin.id), admin.id)).active is True
    unchanged = await world.users.update(Actor(admin.id), admin.id)
    assert SeenUser.of(unchanged, by_admin=True) == await world.users.get(Actor(admin.id), admin.id)
