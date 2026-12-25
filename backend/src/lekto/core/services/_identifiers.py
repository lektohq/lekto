"""Who sees a contact's identifiers and whose they are, for the services of master data and of
profiles (`identifiers.seen_by`): admins see all of them; anyone else what is
everyone's, their own numbers and what was learned in their spaces. A conflict names another
contact, or tells that a value is a person's, only to whoever sees that; others learn that the
value is taken, not whose. What gives way to a new identifier, and what is a conflict
(`give_way`). And who knows a value, to learn it from its reference (`knows`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-identifiers.md`.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace

from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.errors import ConflictError
from lekto.core.domain.identifiers import (
    IdentifierKind,
    IdentifierSource,
    of_person,
    related_keys,
    seen_by,
)
from lekto.core.domain.ids import SpaceId, UserId
from lekto.core.domain.master_data import Contact
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.users import User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork


async def person_identifiers(uow: UnitOfWork) -> set[tuple[IdentifierKind, str]]:
    """The identifiers of every user's profile (with their e-mail addresses): never a
    contact's."""
    return {item.key for profile in await uow.profiles.list_all() for item in profile.evidence()}


async def member_spaces(uow: UnitOfWork, user: User) -> frozenset[SpaceId]:
    """The spaces `user` is a member of, in any role (an admin's own memberships alone)."""
    return frozenset(space.id for space in await uow.spaces.list_accessible(user.id))


async def knows(uow: UnitOfWork, user: User, kind: IdentifierKind, value: str) -> bool:
    """Whether `user` may learn `value` (normalised) of `kind` from its reference: admins
    always; anyone else only a value they find elsewhere, a fact of a document within their
    reach (as the `fact` filter finds it: none a person rejected), an identifier of a contact as
    they see it (`as_seen`) or one of their profile. A reference from someone else's address
    tells them nothing (`.knowledge/closed/identifier-refs-open-to-all.md`). A person's
    kinds are the caller's to refuse first (`check_fact_filter`)."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return True
    found = DocumentFilter(facts=(FactCriterion(kind, value),))
    if await uow.documents.count(found, user.id) > 0:
        return True
    key = (kind, value)
    profile = await uow.profiles.find(user.id)
    if profile is not None and key in {item.key for item in profile.evidence()}:
        return True
    contact = await uow.contacts.find_by_identifier(kind, value)  # not every contact
    if contact is None:
        return False
    shown = await seen(uow, user, contact)
    return any(item.key == key for item in shown.identifiers)


async def seen(uow: UnitOfWork, user: User, contact: Contact) -> Contact:
    """`contact` as `user` sees it (`as_seen`), with their spaces read from `uow`."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return contact
    return as_seen(contact, user, await member_spaces(uow, user))


async def all_seen(uow: UnitOfWork, user: User) -> list[Contact]:
    """Every contact as `user` sees it (`as_seen`)."""
    contacts = await uow.contacts.list_all()
    if user.may(TokenRight.ADMIN_MANAGE):
        return contacts
    spaces = await member_spaces(uow, user)
    return [as_seen(contact, user, spaces) for contact in contacts]


def as_seen(contact: Contact, user: User, spaces: frozenset[SpaceId]) -> Contact:
    """`contact` as `user` sees it (`spaces`: those they are a member of): everything for an
    admin, else only the identifiers `seen_by` them."""
    if user.may(TokenRight.ADMIN_MANAGE):
        return contact
    shown = [item for item in contact.identifiers if seen_by(item, user.id, spaces)]
    if len(shown) == len(contact.identifiers):
        return contact
    return replace(contact, identifiers=shown)


async def viewer_limit(
    uow: UnitOfWork, viewer: User | None
) -> tuple[UserId, frozenset[SpaceId]] | None:
    """What bounds the identifiers `viewer` sees: their id and spaces (`seen_by`); None, they
    see all (an admin, and no viewer)."""
    if viewer is None or viewer.may(TokenRight.ADMIN_MANAGE):
        return None
    return viewer.id, await member_spaces(uow, viewer)


def give_way(
    contacts: Iterable[Contact],
    matches: Callable[[tuple[IdentifierKind, str]], bool],
    limit: tuple[UserId, frozenset[SpaceId]] | None,
    *,
    code: ReasonCode,
) -> list[Contact]:
    """Each of `contacts` gives up its identifiers that `matches`: a learned or rejected one is
    dropped; one entered by hand is a ConflictError, `code` with its name where the viewer
    (`viewer_limit`) sees it, else `identifier_taken`. The contacts that gave one up, changed
    in place, for the caller to store: none where one of them conflicts."""
    gave = []
    for contact in contacts:
        changed = False
        for theirs in [item for item in contact.identifiers if matches(item.key)]:
            if theirs.source is IdentifierSource.MANUAL:
                if limit is not None and not seen_by(theirs, *limit):
                    raise ConflictError(because(ReasonCode.IDENTIFIER_TAKEN, value=theirs.value))
                raise ConflictError(because(code, value=theirs.value, contact=contact.name))
            changed |= contact.drop_identifier(theirs.key)
        if changed:
            gave.append(contact)
    return gave


async def claim_identifiers(
    uow: UnitOfWork, contacts: Sequence[Contact], viewer: User | None = None
) -> None:
    """The identifiers of `contacts`, changed together, are theirs: none is a person's (a
    user's profile, `of_person`) and none one another contact entered by hand (ConflictError);
    another contact's learned or rejected one gives way, in `uow`. Those of `contacts` that give
    way to one another are changed in place, for the caller to store; the others are updated
    here. A conflict names the other contact, or the person's value, only where `viewer` sees
    it (None: an admin, who sees everything)."""
    limit = await viewer_limit(uow, viewer)
    persons = await person_identifiers(uow)
    own: set[tuple[IdentifierKind, str]] = set()
    if viewer is not None and (profile := await uow.profiles.find(viewer.id)) is not None:
        own = {item.key for item in profile.evidence()}

    changing = {contact.id: contact for contact in contacts}
    others = [changing.get(other.id, other) for other in await uow.contacts.list_all()]
    dropped: list[Contact] = []
    for contact in contacts:
        mine = {item.key for item in contact.identifiers}
        same = {related for key in mine for related in related_keys(key)}
        personal = sorted(key for key in mine if of_person(key, persons))
        if personal:
            _, value = personal[0]
            if limit is not None and not of_person(personal[0], own):
                raise ConflictError(because(ReasonCode.IDENTIFIER_TAKEN, value=value))
            raise ConflictError(because(ReasonCode.IDENTIFIER_OF_PERSON, value=value))
        for other in give_way(
            (other for other in others if other.id != contact.id),
            same.__contains__,
            limit,
            code=ReasonCode.IDENTIFIER_OF_CONTACT,
        ):
            if other.id not in changing and other not in dropped:
                dropped.append(other)
    for other in dropped:
        await uow.contacts.update(other)
