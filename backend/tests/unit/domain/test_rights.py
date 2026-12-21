"""The rights a caller acts with (`.knowledge/plans/token-rights.md`): an admin right counts only
for an active admin, a right of a role only while a role gives it (or for an admin),
`documents:read` includes the numbers, maintaining a kind of master data includes creating it,
no rights given means every right."""

from dataclasses import replace

from lekto.core.domain.rights import (
    ADMIN_RIGHTS,
    AREA_RIGHTS,
    READ_RIGHTS,
    ROLE_RIGHTS,
    Actor,
    TokenRight,
    holds,
)
from lekto.core.domain.users import Role
from tests import builders


def test_reading_the_documents_includes_counting_them() -> None:
    assert holds(frozenset({TokenRight.DOCUMENTS_READ}), TokenRight.DOCUMENTS_COUNT)
    assert not holds(frozenset({TokenRight.DOCUMENTS_COUNT}), TokenRight.DOCUMENTS_READ)
    assert not holds(frozenset(), TokenRight.DOCUMENTS_COUNT)
    assert holds(None, TokenRight.ADMIN_MANAGE)


def test_only_an_actor_without_rights_is_in_a_session() -> None:
    user = builders.user()
    assert Actor(user.id).in_session
    assert not Actor(user.id, frozenset()).in_session
    assert not Actor(user.id, frozenset(TokenRight)).in_session


def test_maintaining_a_kind_of_master_data_includes_creating_it() -> None:
    contacts = frozenset({TokenRight.MANAGE_CONTACTS})
    assert holds(contacts, TokenRight.MANAGE_CONTACTS_CREATE)
    assert not holds(frozenset({TokenRight.MANAGE_CONTACTS_CREATE}), TokenRight.MANAGE_CONTACTS)
    assert not holds(contacts, TokenRight.MANAGE_TAGS_CREATE)


def test_the_rights_split_into_areas_rights_of_roles_and_admin_rights() -> None:
    assert frozenset(TokenRight) == ADMIN_RIGHTS | ROLE_RIGHTS | AREA_RIGHTS
    assert not ADMIN_RIGHTS & AREA_RIGHTS
    assert not ROLE_RIGHTS & (ADMIN_RIGHTS | AREA_RIGHTS)
    assert all(right.value.startswith("admin:") for right in ADMIN_RIGHTS)
    assert all(right.value.startswith("manage:") and right.for_roles for right in ROLE_RIGHTS)
    assert READ_RIGHTS <= AREA_RIGHTS
    assert TokenRight.DOCUMENTS_COUNT in READ_RIGHTS
    assert TokenRight.DOCUMENTS_UPLOAD not in READ_RIGHTS


def test_an_admin_right_counts_only_for_an_active_admin() -> None:
    every = frozenset(TokenRight)
    admin = builders.admin()
    user = builders.user()
    assert admin.may(TokenRight.ADMIN_MANAGE)  # no rights given: every right of the role
    assert not user.may(TokenRight.ADMIN_MANAGE)
    assert user.may(TokenRight.DOCUMENTS_WRITE)

    admin.rights = frozenset({TokenRight.ADMIN_COUNT_ALL})
    assert admin.may(TokenRight.ADMIN_COUNT_ALL)
    assert not admin.may(TokenRight.ADMIN_DOCUMENTS_ALL)
    assert not admin.may(TokenRight.DOCUMENTS_READ)

    user.rights = every  # a token cannot make a user an admin
    assert not user.may(TokenRight.ADMIN_COUNT_ALL)
    assert user.may(TokenRight.DOCUMENTS_READ)

    admin.rights, admin.active = every, False  # a deactivated user may nothing
    assert not admin.may(TokenRight.ADMIN_MANAGE)
    assert not admin.may(TokenRight.DOCUMENTS_READ)
    assert admin.role is Role.ADMIN


def test_a_right_of_a_role_counts_while_a_role_gives_it() -> None:
    admin, user = builders.admin(), builders.user()
    assert admin.may(TokenRight.MANAGE_INTAKE)  # an admin holds every right of a role
    assert not user.may(TokenRight.MANAGE_INTAKE)
    user.granted = frozenset({TokenRight.MANAGE_INTAKE, TokenRight.MANAGE_TAGS})
    assert user.may(TokenRight.MANAGE_INTAKE)
    assert user.may(TokenRight.MANAGE_TAGS_CREATE)
    assert not user.may(TokenRight.MANAGE_CONTACTS)
    assert not user.may(TokenRight.ADMIN_MANAGE)  # a role gives no admin right

    user.rights = frozenset({TokenRight.MANAGE_TAGS})  # a token as far as both reach
    assert user.may(TokenRight.MANAGE_TAGS)
    assert not user.may(TokenRight.MANAGE_INTAKE)
    user.rights = frozenset(TokenRight)
    user.granted = frozenset()  # the role is taken: the token loses it at once
    assert not user.may(TokenRight.MANAGE_TAGS)


def test_the_rights_are_not_part_of_the_stored_user() -> None:
    admin = builders.admin()
    acting = replace(admin, rights=frozenset(), granted=frozenset({TokenRight.MANAGE_TAGS}))
    assert acting == admin
    assert "rights" not in repr(acting) and "granted" not in repr(acting)
