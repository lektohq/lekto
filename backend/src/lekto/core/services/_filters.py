"""Checks of a document filter that need the repository, and its conditions made ready to ask.

A filter's conditions (`filters`) come as a person writes them; before an adapter sees them,
the core prepares them into `DocumentFilter.checks`: a lens becomes its filter (`Within`), a
field condition takes its field's definition, and a condition that compares texts as the rules
do takes the documents it holds for (`compares_text`, `Check.holders`, compared in a worker
thread): no query language compares alike (regardless of case in every script, whole words, each
address of a mail). The rest the adapters ask in one query.
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from zoneinfo import ZoneInfo

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldValue, holds_dates
from lekto.core.domain.filters import (
    MAX_LENS_DEPTH,
    FilterCondition,
    LensCondition,
    check_fields,
    count_conditions,
    lens_ids,
)
from lekto.core.domain.ids import DocumentId, FieldId, LensId, SpaceId
from lekto.core.domain.lenses import Lens
from lekto.core.domain.mail_traits import MailMarks, keyword_holds, texts_hold
from lekto.core.domain.periods import Period
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.rule_conditions import FolderOf, field_holds, folder_holds
from lekto.core.domain.rules import FOLDER_FIELDS, Condition, ConditionField, mail_trait
from lekto.core.domain.users import User
from lekto.core.ports.repository import (
    Check,
    DocumentFilter,
    Expiry,
    InboxCriterion,
    Resubmitted,
    Within,
    compares_text,
)
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import check_fact_filter, edited_spaces, field_definitions


async def check_filter(
    uow: UnitOfWork, user: User, filter: DocumentFilter, today: date, *, zone: ZoneInfo
) -> DocumentFilter:
    """Whether `user` may find documents by `filter`, and it fits the fields, before it lists,
    searches, counts or streams them: only admins find documents by a person's facts
    (`_access.check_fact_filter`, PermissionDeniedError), and a period of field values compares
    a field with dates or periods (`_check_field_values`, ValidationError). The filter with its
    conditions prepared (`prepared`), as of `today` in `zone` (`TZ`)."""
    check_fact_filter(user, filter)
    await _check_field_values(uow, filter)
    return await prepared(uow, user, filter, today, zone=zone)


async def _check_field_values(uow: UnitOfWork, filter: DocumentFilter) -> None:
    """ValidationError if `filter` compares the values of a field that is missing or holds no
    dates or periods (`DocumentFilter.field_values`)."""
    if filter.field is None or filter.field_values is None:
        return
    if not holds_dates(await uow.fields.find(filter.field)):
        raise ValidationError(because(ReasonCode.FIELD_FILTER_NOT_DATED))


def lens_filter(lens: Lens, today: date) -> DocumentFilter:
    """The filter of the documents list that `lens` holds, as of `today` (the web UI reckons a
    relative period in the viewer's time zone), its conditions as written, its inbox the
    owner's; its words are `lens.query`."""
    chosen = lens.filter
    period = Period.between(chosen.date_from, chosen.date_to)
    if chosen.relative_period is not None:
        period = chosen.relative_period.period(today)
    return replace(
        DocumentFilter.chosen(
            contacts=chosen.contact_ids,
            document_types=chosen.document_type_ids,
            tags=chosen.tag_ids,
            contact_groups=chosen.contact_group_ids,
            document_type_groups=chosen.document_type_group_ids,
            topics=chosen.topic_ids,
            spaces=chosen.space_ids,
            field=chosen.field_id,
            field_values=Period.between(chosen.field_from, chosen.field_to),
            document_dates=period,
            facts=chosen.facts,
        ),
        not_contacts=frozenset(chosen.not_contact_ids),
        not_document_types=frozenset(chosen.not_document_type_ids),
        not_contact_groups=frozenset(chosen.not_contact_group_ids),
        not_document_type_groups=frozenset(chosen.not_document_type_group_ids),
        not_topics=frozenset(chosen.not_topic_ids),
        not_tags=frozenset(chosen.not_tag_ids),
        not_spaces=frozenset(chosen.not_space_ids),
        without=frozenset(chosen.without),
        inbox=None
        if chosen.in_inbox is None
        else InboxCriterion(lens.owner_id, everyone=False, open=chosen.in_inbox),
        hidden=chosen.hidden,
        expired=chosen.expired,
        resubmitted=chosen.resubmitted,
        conditions=chosen.conditions,
    )


async def check_conditions(
    uow: UnitOfWork,
    user: User,
    conditions: Group[FilterCondition],
    today: date,
    *,
    zone: ZoneInfo,
    lens: Lens | None = None,
) -> None:
    """Whether `user` may filter by `conditions` (a reference made, a lens saved): a person's
    facts only admins (PermissionDeniedError); the fields exist and their conditions fit
    (`filters.check_fields`); every lens is the user's own (NotFoundError); and they prepare
    (`prepared`, ValidationError). `lens`: the lens they belong to, saved now: no condition
    may lead back to it, and every lens that contains it, however deep, still prepares with it
    as it did before (`lens_condition_breaks`, naming that lens)."""
    check_fact_filter(user, DocumentFilter(conditions=conditions))
    definitions = await field_definitions(uow)
    check_fields(conditions, definitions)
    lenses = {item.id: item for item in await uow.lenses.list_for_owner(user.id)}
    for id in lens_ids(conditions):
        if id not in lenses and (lens is None or id != lens.id):
            raise NotFoundError("lens", id)
    before = _Preparing(
        uow=uow,
        user=user,
        today=today,
        zone=zone,
        definitions=definitions,
        lenses=lenses,
        compare=False,
    )
    if lens is None:
        await before.prepare(conditions)
        return
    after = replace(before, lenses={**lenses, lens.id: lens})
    await replace(after, root=lens.id).prepare(conditions)
    for other, its in _containing(lenses, lens.id):
        try:
            await replace(after, root=other.id).prepare(its)
        except ValidationError as error:
            try:
                await replace(before, root=other.id).prepare(its)
            except ValidationError:
                continue  # it did not prepare before either: its own save says why
            breaks = because(
                ReasonCode.LENS_CONDITION_BREAKS, name=other.name, problem=error.reason.to_json()
            )
            raise ValidationError(breaks) from error


def _containing(
    lenses: Mapping[LensId, Lens], id: LensId
) -> list[tuple[Lens, Group[FilterCondition]]]:
    """The lenses whose conditions name the lens `id`, or a lens that does, however deep, each
    with its conditions."""
    named = {
        other.id: (other, conditions)
        for other in lenses.values()
        if other.id != id and (conditions := other.filter.conditions) is not None
    }
    reached = {id}
    while more := {
        other
        for other, (_, conditions) in named.items()
        if other not in reached and not reached.isdisjoint(lens_ids(conditions))
    }:
        reached |= more
    return [item for other, item in named.items() if other in reached]


async def prepared(
    uow: UnitOfWork, user: User, filter: DocumentFilter, today: date, *, zone: ZoneInfo
) -> DocumentFilter:
    """`filter` with its conditions ready to ask (`DocumentFilter.checks`), the lenses they
    name being `user`'s own. ValidationError for a lens that leads back to itself, for lenses
    nested more than `MAX_LENS_DEPTH` deep, a lens that searches for words, and for more than
    `MAX_CONDITIONS` conditions together. A lens that is gone holds no document. Its states
    too (`states`)."""
    filter = await states(uow, user, filter, today)
    if filter.conditions is None:
        return filter
    preparing = _Preparing(
        uow=uow,
        user=user,
        today=today,
        zone=zone,
        definitions=await field_definitions(uow),
        lenses={item.id: item for item in await uow.lenses.list_for_owner(user.id)},
    )
    return replace(filter, conditions=None, checks=await preparing.prepare(filter.conditions))


async def states(
    uow: UnitOfWork, user: User, filter: DocumentFilter, today: date
) -> DocumentFilter:
    """`filter` with `expired` and `resubmitted` as the adapters ask them: the retention date
    on `today` or before (`Expiry`), and a resubmission only where `user` edits, an admin
    everywhere (`Resubmitted`): its readers do not see it."""
    if filter.expired is not None:
        filter = replace(filter, expired=None, expiry=Expiry(today, filter.expired))
    if filter.resubmitted is not None:
        spaces = await resubmission_spaces(uow, user)
        filter = replace(
            filter, resubmitted=None, resubmission=Resubmitted(filter.resubmitted, spaces)
        )
    return filter


async def resubmission_spaces(uow: UnitOfWork, user: User) -> frozenset[SpaceId] | None:
    """The spaces whose resubmissions `user` sees: those they edit, every one for an admin
    (None)."""
    if user.may(TokenRight.ADMIN_DOCUMENTS_ALL):
        return None
    return frozenset(await edited_spaces(uow, user.id))


@dataclass(kw_only=True)
class _Preparing:
    """What the preparing of one filter loads once: the fields, the caller's lenses, and the
    texts the conditions compare. `root`: the lens whose conditions it prepares, if they are a
    lens's; `compare`: whether to compare the texts, or only check (`check_conditions`)."""

    uow: UnitOfWork
    user: User
    today: date
    zone: ZoneInfo
    definitions: Mapping[FieldId, FieldDefinition]
    lenses: Mapping[LensId, Lens]
    root: LensId | None = None
    compare: bool = True
    counted: int = 0
    _texts: dict[str, dict[DocumentId, tuple[str, ...]]] = field(default_factory=dict)
    _marks: dict[DocumentId, MailMarks] | None = None
    _folders: dict[DocumentId, FolderOf] | None = None
    _values: dict[FieldId, dict[DocumentId, FieldValue]] = field(default_factory=dict)

    async def prepare(self, conditions: Group[FilterCondition]) -> Group[Check | Within]:
        """`conditions` ready to ask; their lenses count from the first that they name, as the
        filter of a list counts them (`MAX_LENS_DEPTH`), the lens they are (`root`) none."""
        self.counted = 0
        checks = await self.group(conditions, ())
        count_conditions(self.counted)
        return checks

    async def group(
        self, group: Group[FilterCondition], path: tuple[LensId, ...]
    ) -> Group[Check | Within]:
        items: list[Check | Within | Group[Check | Within]] = []
        for item in group.items:
            if isinstance(item, Group):
                items.append(await self.group(item, path))
            elif isinstance(item, LensCondition):
                items.append(await self.within(item, path))
            else:
                items.append(await self.check(item))
        return Group(mode=group.mode, items=tuple(items), negate=group.negate)

    async def within(self, condition: LensCondition, path: tuple[LensId, ...]) -> Within:
        self.counted += 1
        if condition.lens_id in path or condition.lens_id == self.root:
            raise ValidationError(because(ReasonCode.LENS_CONDITION_CYCLE))
        if len(path) >= MAX_LENS_DEPTH:
            raise ValidationError(because(ReasonCode.LENS_CONDITION_DEPTH, max=MAX_LENS_DEPTH))
        lens = self.lenses.get(condition.lens_id)
        if lens is None:
            return Within(filter=None, inside=condition.inside)
        if lens.query:
            raise ValidationError(because(ReasonCode.LENS_CONDITION_WORDS, name=lens.name))
        filter = await states(self.uow, self.user, lens_filter(lens, self.today), self.today)
        check_fact_filter(self.user, filter)
        if filter.conditions is not None:
            checks = await self.group(filter.conditions, (*path, lens.id))
            filter = replace(filter, conditions=None, checks=checks)
        return Within(filter=filter, inside=condition.inside)

    async def check(self, condition: Condition) -> Check:
        self.counted += 1
        definition = (
            None if condition.field_id is None else self.definitions.get(condition.field_id)
        )
        if condition.field is ConditionField.RESUBMISSION:
            return Check(condition=condition, spaces=await resubmission_spaces(self.uow, self.user))
        if condition.field is ConditionField.RELATION:
            return Check(condition=condition, zone=self.zone)
        if not (self.compare and compares_text(condition, definition)):
            return Check(condition=condition, field=definition)
        return Check(
            condition=condition, field=definition, holders=await self.holders(condition, definition)
        )

    async def holders(
        self, condition: Condition, definition: FieldDefinition | None
    ) -> frozenset[DocumentId]:
        """The documents `condition` holds for, as the rules compare (`rule_conditions`): the
        texts of every document compared in a worker thread, not in the event loop."""
        if definition is not None:
            values = self._values.get(definition.id)
            if values is None:
                values = await self.uow.documents.field_values(definition.id)
                self._values[definition.id] = values
            return await asyncio.to_thread(_field_holders, condition, definition, values)
        if condition.field in FOLDER_FIELDS:
            if self._folders is None:
                origins = await self.uow.folder_origins.list_all()
                self._folders = {
                    origin.document_id: folder
                    for origin in origins
                    if (folder := FolderOf.of(origin)) is not None
                }
            return await asyncio.to_thread(_folder_holders, condition, self._folders)
        return await self.mail_holders(condition)

    async def mail_holders(self, condition: Condition) -> frozenset[DocumentId]:
        """As `rule_conditions.mail_holds`, from the one part of the mails the condition reads:
        a document without a mail holds none."""
        op, value = condition.op.value, None if condition.value is None else str(condition.value)
        if condition.field is ConditionField.MAIL_KEYWORD:
            if self._marks is None:
                self._marks = await self.uow.mail_origins.marks()
            return await asyncio.to_thread(_keyword_holders, self._marks, op, value)
        trait = mail_trait(condition.field)
        texts = self._texts.get(trait)
        if texts is None:
            texts = await self.uow.mail_origins.texts(trait)
            self._texts[trait] = texts
        return await asyncio.to_thread(_text_holders, texts, op, str(value))


def _field_holders(
    condition: Condition, definition: FieldDefinition, values: Mapping[DocumentId, FieldValue]
) -> frozenset[DocumentId]:
    return frozenset(
        id for id, value in values.items() if field_holds(condition, definition, value)
    )


def _folder_holders(
    condition: Condition, folders: Mapping[DocumentId, FolderOf]
) -> frozenset[DocumentId]:
    return frozenset(id for id, folder in folders.items() if folder_holds(condition, folder))


def _keyword_holders(
    marks: Mapping[DocumentId, MailMarks], op: str, value: str | None
) -> frozenset[DocumentId]:
    return frozenset(id for id, item in marks.items() if keyword_holds(item, op, value))


def _text_holders(
    texts: Mapping[DocumentId, tuple[str, ...]], op: str, value: str
) -> frozenset[DocumentId]:
    return frozenset(id for id, items in texts.items() if texts_hold(items, op, value))
