"""What is a user's own goes when they are deleted: every table that names a user is one the core
empties (`users._remove_belongings`) or one that keeps the name, with why.

The user's row stays, inactive, so no foreign key removes what refers to it."""

from collections.abc import Callable
from typing import Any, cast

import pytest

from lekto.adapters.outbound.sql import tables
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.users import Role, User
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services import users
from tests import builders

REMOVED = {
    "api_tokens": "api_tokens",
    "bulk_operations": "bulk_operations",
    "contact_identifiers": "contacts",
    "credentials": "credentials",
    "external_identities": "external_identities",
    "inbox_seen": "inbox",
    "known_devices": "known_devices",
    "lenses": "lenses",
    "push_devices": "push_devices",
    "push_preferences": "push_preferences",
    "rule_applications": "rules",
    "sessions": "sessions",
    "user_aliases": "profiles",
    "user_declined_identifiers": "profiles",
    "user_identifiers": "profiles",
    "user_profiles": "profiles",
    "webhooks": "webhooks",
}
"""Each table with what is the user's own, by the repository that removes it."""

KEPT = {
    "document_relations": "history names who decided",
    "document_versions": "history names who made it",
    "documents": "history names who uploaded it",
    "intake_folders": "the fallback for the person goes (`references.drop_fallbacks_of_person`)",
    "mailboxes": "the fallback for the person goes (`references.drop_fallbacks_of_person`)",
    "proposal_documents": "history names who proposed",
    "proposals": "history names who decided",
    "space_members": "the user leaves every space (`users._remove_spaces`)",
    "spaces": "the personal space goes (`users._remove_spaces`)",
    "user_roles": "the user's row loses them (`User.delete`)",
}


class Recorder:
    """Stands for a repository, or a unit of work of them: notes which of them removes
    something; whatever is asked finds something."""

    def __init__(self) -> None:
        self.removing: set[str] = set()

    def __getattr__(self, repository: str) -> Any:
        recorder = self

        class Repository:
            def __getattr__(self, method: str) -> Callable[..., Any]:
                async def called(*_: object) -> list[object]:
                    if method.startswith("remove"):
                        recorder.removing.add(repository)
                    return []

                return called

        return Repository()


def test_every_table_that_names_a_user_says_what_becomes_of_it() -> None:
    naming = {
        table.name
        for table in tables.metadata.sorted_tables
        for key in table.foreign_keys
        if key.column.table is tables.users
    }
    assert naming == set(REMOVED) | set(KEPT)
    assert not set(REMOVED) & set(KEPT)


async def test_deleting_a_user_removes_what_is_theirs(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = Recorder()

    async def webhooks(uow: Any, found: object, now: object) -> None:
        await uow.webhooks.remove(found)

    monkeypatch.setattr(users, "remove_webhooks", webhooks)
    user = User(id=UserId(new_id()), username="jane", role=Role.USER, created_at=builders.NOW)
    await users._remove_belongings(cast(UnitOfWork, recorder), user, builders.NOW)
    assert recorder.removing == set(REMOVED.values())
