"""The rules of the intake channels, held once for both: a mail rule and a folder rule are
fit for a person and a space alike, read their conditions from JSON with the same refusals,
ask in one order, pause and read back alike.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

import pytest

from lekto.core.domain.condition_tree import MAX_DEPTH, Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_intake import FileType, FolderFacts
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRule,
    FolderRuleChanges,
)
from lekto.core.domain.folder_rules import conditions_from_json as folder_conditions_from_json
from lekto.core.domain.folder_rules import conditions_to_json as folder_conditions_to_json
from lekto.core.domain.folder_rules import first_match as folder_first_match
from lekto.core.domain.folder_rules import unfit as folder_unfit
from lekto.core.domain.ids import IntakeFolderId, MailboxId, SpaceId, UserId, new_id
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.mail import MailAction, MailStep
from lekto.core.domain.mail_rules import (
    MailCondition,
    MailFacts,
    MailField,
    MailOperator,
    MailRule,
    MailRuleChanges,
)
from lekto.core.domain.mail_rules import conditions_from_json as mail_conditions_from_json
from lekto.core.domain.mail_rules import conditions_to_json as mail_conditions_to_json
from lekto.core.domain.mail_rules import first_match as mail_first_match
from lekto.core.domain.mail_rules import unfit as mail_unfit
from lekto.core.domain.mail_traits import FlagColor, Importance, MailMarks
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from tests import builders
from tests.builders import HOUR, NOW

MAIL_FACTS = MailFacts(
    senders=("rechnung@stadtwerke.example",),
    recipients=("erika@example.test",),
    to=("erika@example.test",),
    cc=(),
    subject="Ihre Rechnung Oktober",
    folder="INBOX",
    attachments=True,
    importance=Importance.LOW,
    marks=MailMarks(keywords=(), flag=FlagColor.ORANGE),
)
FOLDER_FACTS = FolderFacts(
    subfolder="kunden/meier/post", filename="Rechnung_12.pdf", file_type=FileType.PDF
)
FOLDER = IntakeFolderId(new_id())
MAILBOX = MailboxId(new_id())


class Rule(Protocol):
    """What the rules of both channels have alike."""

    id: Any
    name: str
    priority: int
    enabled: bool
    disabled_reason: Reason | None
    updated_at: datetime
    conditions: Any
    user_id: Any
    space_id: SpaceId | None

    @property
    def unreadable(self) -> bool: ...

    def pause(self, reason: Reason, *, now: datetime) -> None: ...

    def change(self, changes: Any, *, now: datetime) -> None: ...

    def matches(self, facts: Any) -> bool: ...

    def decision(self) -> Any: ...


@dataclass(frozen=True)
class Channel:
    """One channel, as far as the shared cases go."""

    name: str
    make: Callable[..., Rule]  # (name, **parts) for a person
    changes: Callable[..., Any]  # the channel's change of a rule, parts as keywords
    first_match: Callable[[list[Any]], Rule | None]  # on facts every rule here matches
    unfit: Callable[[Any, User | None, Space | None], ReasonCode | None]
    person_gone: ReasonCode
    space_unreachable: ReasonCode
    unreadable: ReasonCode
    hit: Any  # a condition that holds on the facts
    miss: Any  # one that does not
    tree: Callable[..., Group[Any]]  # a group of conditions
    to_json: Callable[[Any], Any]
    from_json: Callable[[JsonValue], Any]
    field: str  # a field every condition may name
    text_op: str  # an operator that takes a text
    no_op: tuple[str, str, str]  # a field and an operator that does not apply, and a value
    repair: dict[str, Any]  # what an unreadable rule needs beside its conditions, anew
    no_value: str  # what a text condition without a value is refused with


def _mail_rule(name: str = "Strom", **parts: Any) -> MailRule:
    values: dict[str, Any] = {"name": name}
    values.update(parts)
    return MailRule.create(mailbox_id=MAILBOX, changes=MailRuleChanges(**values), now=NOW)


def _folder_rule(name: str = "Strom", **parts: Any) -> FolderRule:
    user_id = parts.pop("user_id")
    return FolderRule.create(
        folder_id=FOLDER,
        user_id=user_id,
        changes=FolderRuleChanges(name=name, **parts),
        now=NOW,
    )


MAIL = Channel(
    name="mail",
    make=_mail_rule,
    changes=lambda **parts: MailRuleChanges(**parts),
    first_match=lambda rules: mail_first_match(rules, MAIL_FACTS),
    unfit=lambda rule, person, space: mail_unfit(rule, person, space, None),
    person_gone=ReasonCode.MAIL_RULE_PERSON_GONE,
    space_unreachable=ReasonCode.MAIL_RULE_SPACE_UNREACHABLE,
    unreadable=ReasonCode.MAIL_RULE_UNREADABLE,
    hit=MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Rechnung"),
    miss=MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Newsletter"),
    tree=lambda mode, *items, negate=False: Group(mode=mode, items=items, negate=negate),
    to_json=mail_conditions_to_json,
    from_json=mail_conditions_from_json,
    field="subject",
    text_op="contains",
    no_op=("subject", "present", "x"),
    repair={"after": (MailStep(MailAction.READ),)},
    no_value=r"^conditions\.all\[0\]: subject: a value of 1 to 500 characters",
)
FOLDER_CHANNEL = Channel(
    name="folder",
    make=_folder_rule,
    changes=lambda **parts: FolderRuleChanges(**parts),
    first_match=lambda rules: folder_first_match(rules, FOLDER_FACTS),
    unfit=folder_unfit,
    person_gone=ReasonCode.FOLDER_RULE_PERSON_GONE,
    space_unreachable=ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE,
    unreadable=ReasonCode.FOLDER_RULE_UNREADABLE,
    hit=FolderCondition(FolderField.FILENAME, FolderOperator.CONTAINS, "Rechnung"),
    miss=FolderCondition(FolderField.FILENAME, FolderOperator.CONTAINS, "Newsletter"),
    tree=lambda mode, *items, negate=False: Group(mode=mode, items=items, negate=negate),
    to_json=folder_conditions_to_json,
    from_json=folder_conditions_from_json,
    field="filename",
    text_op="contains",
    no_op=("file_type", "contains", "pdf"),
    repair={},
    no_value=r"^conditions\.all\[0\]\.value: expected a text",
)
CHANNELS = pytest.mark.parametrize("channel", [MAIL, FOLDER_CHANNEL], ids=lambda c: c.name)


def _rule(
    channel: Channel, name: str = "Strom", *, person: User | None = None, **parts: Any
) -> Rule:
    user_id: UserId = person.id if person is not None else UserId(new_id())
    return channel.make(name, user_id=user_id, **parts)


@CHANNELS
@pytest.mark.parametrize(
    ("person_is", "space_is", "unfit_for"),
    [
        ("present", "none", None),
        ("present", "own", None),
        ("present", "editor", None),
        ("absent", "none", "person"),
        ("absent", "own", "person"),
        ("inactive", "none", "person"),
        ("inactive", "own", "person"),
        ("present", "missing", "space"),
        ("present", "reader", "space"),
        ("present", "foreign", "space"),
    ],
)
def test_a_rule_is_unfit_for_a_person_gone_or_a_space_out_of_reach(
    channel: Channel, person_is: str, space_is: str, unfit_for: str | None
) -> None:
    """One check for saving a rule and for taking with it: the person must be there and active,
    the space one they file into (edit), not one they only read or are no member of."""
    person, other = builders.user(), builders.user()
    spaces: dict[str, Space | None] = {
        "none": None,
        "missing": None,
        "own": builders.space(person),
        "editor": builders.space(other, editors=[person]),
        "reader": builders.space(other, readers=[person]),
        "foreign": builders.space(other),
    }
    space = spaces[space_is]
    space_id = None if space_is == "none" else space.id if space else SpaceId(new_id())
    rule = _rule(channel, person=person, space_id=space_id)
    asked: User | None = {
        "present": person,
        "absent": None,
        "inactive": replace(person, active=False),
    }[person_is]
    expected = {
        None: None,
        "person": channel.person_gone,
        "space": channel.space_unreachable,
    }[unfit_for]
    assert channel.unfit(rule, asked, space) is expected


@CHANNELS
def test_a_rule_without_a_space_files_into_the_personal_one(channel: Channel) -> None:
    person = builders.user()
    rule = _rule(channel, person=person)
    assert rule.space_id is None
    assert channel.unfit(rule, person, None) is None


@CHANNELS
def test_a_rule_decides_for_its_person_and_space(channel: Channel) -> None:
    person, space_id = builders.user(), SpaceId(new_id())
    rule = _rule(channel, person=person, space_id=space_id)
    decision = rule.decision()
    assert (decision.user_id, decision.space_id) == (person.id, space_id)
    assert (decision.rule, decision.rule_id) == ("Strom", rule.id)


@CHANNELS
def test_the_tree_of_every_rule(channel: Channel) -> None:
    hit, miss, tree = channel.hit, channel.miss, channel.tree
    facts = MAIL_FACTS if channel is MAIL else FOLDER_FACTS
    assert not _rule(channel, conditions=tree("all", hit, miss)).matches(facts)
    assert _rule(channel, conditions=tree("any", hit, miss)).matches(facts)
    assert _rule(channel, conditions=tree("all", miss, negate=True)).matches(facts)
    inner = tree("any", miss, tree("all", hit, negate=True))
    assert not _rule(channel, conditions=tree("all", hit, inner)).matches(facts)
    assert _rule(channel).matches(facts)  # no condition: everything


@CHANNELS
def test_the_tree_has_the_limits_of_every_rule(channel: Channel) -> None:
    deep = channel.tree("all", channel.hit)
    for _ in range(MAX_DEPTH):
        deep = channel.tree("all", deep)
    with pytest.raises(ValidationError, match="deep"):
        _rule(channel, conditions=deep)
    ok = channel.tree("all", channel.hit)
    for _ in range(MAX_DEPTH - 1):
        ok = channel.tree("all", ok)
    _rule(channel, conditions=ok)


@CHANNELS
def test_the_tree_in_json(channel: Channel) -> None:
    tree = channel.tree("any", channel.hit, channel.tree("all", channel.miss, negate=True))
    data = channel.to_json(tree)
    assert isinstance(data, dict) and list(data) == ["any"]
    assert '"not": true' in json.dumps(data)
    assert channel.from_json(data) == tree
    assert channel.to_json(None) is None and channel.from_json(None) is None


@CHANNELS
def test_every_refusal_of_conditions_in_json_names_where_it_is(channel: Channel) -> None:
    """In Lekto's words, not Python's."""
    field, text_op = channel.field, channel.text_op
    bad_field, bad_op, bad_key = "nope", "has", "y"
    no_field, no_op, no_value = channel.no_op
    cases: list[tuple[JsonValue, str]] = [
        (
            {"all": [{"field": field, "op": text_op, "value": "x", bad_key: 1}]},
            rf"^conditions\.all\[0\]: unknown key '{bad_key}'",
        ),
        (
            {"all": [{"field": bad_field, "op": text_op, "value": "x"}]},
            rf"^conditions\.all\[0\]\.field: no field '{bad_field}'",
        ),
        (
            {"all": [{"field": field, "op": bad_op, "value": "x"}]},
            rf"^conditions\.all\[0\]\.op: no operator '{bad_op}'",
        ),
        (
            {"all": [{"field": no_field, "op": no_op, "value": no_value}]},
            rf"^conditions\.all\[0\]: operator '{no_op}' does not apply",
        ),
        (
            {"all": [{"field": field, "op": text_op, "value": 1}]},
            r"^conditions\.all\[0\]\.value: expected a text",
        ),
        (
            {"all": [{"field": field, "op": text_op}]},
            channel.no_value,
        ),
        (
            {"all": [{"all": [{"field": bad_field, "op": text_op, "value": "x"}]}]},
            r"^conditions\.all\[0\]\.all\[0\]\.field: no field",
        ),
        ({"all": [], "any": []}, r"^conditions: a group has exactly one of"),
        ({"all": []}, r"^conditions: a group needs at least one condition"),
    ]
    for bad, message in cases:
        with pytest.raises(ValidationError, match=message):
            channel.from_json(bad)


@CHANNELS
def test_the_first_by_priority_then_name_decides(channel: Channel) -> None:
    late = _rule(channel, "B", priority=5)
    early = _rule(channel, "a", priority=5)
    urgent = _rule(channel, "Z", priority=9)
    assert channel.first_match([late, early]) is early
    assert channel.first_match([late, early, urgent]) is urgent
    assert channel.first_match([]) is None


@CHANNELS
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Ärzte", "Bank"),
        ("ärzte", "Bank"),
        ("Ärzte", "bank"),
        ("ärzte", "bank"),
        ("Öl", "Post"),
        ("Strom", "Übersicht"),
        ("a", "B"),
    ],
)
def test_an_umlaut_sorts_as_its_letter_whatever_its_case(
    channel: Channel, first: str, second: str
) -> None:
    """As every list shows names (DIN 5007)."""
    one, other = _rule(channel, first, priority=5), _rule(channel, second, priority=5)
    assert channel.first_match([other, one]) is one
    assert channel.first_match([one, other]) is one


@CHANNELS
def test_a_paused_rule_is_not_asked(channel: Channel) -> None:
    paused = _rule(channel, "A", priority=9)
    paused.pause(because(channel.person_gone), now=NOW)
    other = _rule(channel, "B", priority=1)
    assert channel.first_match([paused, other]) is other
    assert channel.first_match([paused]) is None


@CHANNELS
def test_a_paused_rule_is_switched_on_again(channel: Channel) -> None:
    paused = _rule(channel)
    paused.pause(because(channel.person_gone), now=NOW + HOUR)
    assert (paused.enabled, paused.updated_at) == (False, NOW + HOUR)
    assert paused.disabled_reason is not None
    assert paused.disabled_reason.code is channel.person_gone
    paused.change(channel.changes(enabled=True), now=NOW + 2 * HOUR)
    assert paused.enabled
    assert paused.disabled_reason is None
    assert paused.updated_at == NOW + 2 * HOUR


@CHANNELS
def test_a_rule_read_without_its_conditions_takes_a_change_only_with_them_anew(
    channel: Channel,
) -> None:
    unreadable = _rule(channel, conditions=channel.tree("all", channel.hit))
    unreadable.pause(because(channel.unreadable, detail="x"), now=NOW)
    unreadable.conditions = None
    assert unreadable.unreadable
    with pytest.raises(ValidationError, match="anew"):
        unreadable.change(channel.changes(name="Gas"), now=NOW + HOUR)
    with pytest.raises(ValidationError, match="anew"):
        unreadable.change(channel.changes(enabled=True), now=NOW + HOUR)
    assert (unreadable.name, unreadable.updated_at) == ("Strom", NOW)
    assert unreadable.unreadable
    unreadable.change(channel.changes(conditions=None, **channel.repair), now=NOW + HOUR)
    assert (unreadable.enabled, unreadable.disabled_reason) == (False, None)
    assert not unreadable.unreadable
    unreadable.change(channel.changes(enabled=True), now=NOW + 2 * HOUR)
    assert unreadable.enabled


@CHANNELS
def test_a_condition_with_two_faults_names_its_field_first(channel: Channel) -> None:
    """One message whichever channel reads it: the field before the value."""
    bad: JsonValue = {"all": [{"field": "nope", "op": channel.text_op, "value": 1}]}
    with pytest.raises(ValidationError, match=r"^conditions\.all\[0\]\.field: no field 'nope'"):
        channel.from_json(bad)


@CHANNELS
def test_a_rule_needs_a_name(channel: Channel) -> None:
    with pytest.raises(ValidationError, match="rule name"):
        _rule(channel, " ")
    rule = _rule(channel, "Strom")
    with pytest.raises(ValidationError, match="rule name"):
        rule.change(channel.changes(name=""), now=NOW)
    assert rule.name == "Strom"
