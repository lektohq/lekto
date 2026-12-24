"""Planning what matched rules change: conflicts, tags, spaces, titles, fields and topics.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from lekto.core.domain.classification import field_key
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import Shift, Unit
from lekto.core.domain.documents import UNSET, Document, DocumentChanges
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldType, Money, Url, Writing
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import ContactId, FieldId, RuleId, SpaceId, TagId, new_id
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.master_data import MAX_TITLE_PATTERN
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Outcome
from lekto.core.domain.reasons import Reason, ReasonCode, because, written
from lekto.core.domain.resubmission import MAX_NOTE, RESUBMISSION, Resubmission
from lekto.core.domain.rule_conditions import Facts, matches
from lekto.core.domain.rule_planner import (
    HIDDEN,
    Effect,
    Mode,
    Note,
    NoteKind,
    Notice,
    RuleAct,
    RulePlan,
    RuleReport,
    Situation,
    given_fields,
    plan,
    reviewing_rules,
)
from lekto.core.domain.rules import (
    MAX_TEXT,
    NOTICE_TEXT,
    AddTags,
    ConditionField,
    ForceReview,
    Hide,
    Notify,
    Operator,
    Recipients,
    RemoveTags,
    Rule,
    RuleDefinition,
    RuleScope,
    SetContact,
    SetDocumentType,
    SetField,
    SetResubmission,
    SetSpace,
    SetTitle,
    SetTopic,
)
from lekto.core.domain.templates import json_value
from tests import builders
from tests.builders import NOW
from tests.conditions import ALWAYS, all_, cond
from tests.unit.domain.rules_support import (
    ACME,
    AMOUNT,
    BETA,
    COUNT,
    DEFAULT,
    DEFINITIONS,
    DUE,
    EXISTING,
    FROM_ACME,
    INTERVAL,
    INVOICE,
    LETTER,
    NAMES,
    OPEN,
    OWN,
    OWNER,
    PAID,
    PAID_FLAG,
    PORTAL,
    READ_ONLY,
    SHARED,
    SPACES,
    SPAN,
    STRANGER,
    THEIRS,
    URGENT,
    check,
    check_or_none,
    doc,
    field,
    notes,
    rule,
    run,
    situation,
    tagged,
    topics,
)

# --- combining actions ------------------------------------------------------------------------


def texts(reasons: Sequence[Reason]) -> list[str]:
    return [reason.text for reason in reasons]


def test_conditions_see_the_state_before_rules_act() -> None:
    # A adds PAID; B acts on PAID: B does not act in the same run (loop protection).
    a = rule(AddTags(frozenset({PAID})))
    b = rule(
        AddTags(frozenset({URGENT})),
        when=all_(cond(ConditionField.TAGS, Operator.CONTAINS, str(PAID))),
    )
    document = doc()

    found = matches([a, b], Facts.of(document), {})
    result = plan(found, situation(document))

    assert [item.rule for item in found] == [a]
    assert result.changes.tag_ids == frozenset({PAID})
    assert [report.rule_id for report in result.reports] == [a.id]


def test_a_rule_does_not_undo_its_own_trigger_in_the_same_run() -> None:
    # A removes OPEN when PAID is present, B adds PAID when OPEN is present: one run acts on
    # the state before, so each sees only the original tags.
    a = rule(
        RemoveTags(frozenset({OPEN})),
        when=all_(cond(ConditionField.TAGS, Operator.CONTAINS, str(PAID))),
    )
    b = rule(
        AddTags(frozenset({PAID})),
        when=all_(cond(ConditionField.TAGS, Operator.CONTAINS, str(OPEN))),
    )
    document = doc(tag_ids={OPEN})

    result = run([a, b], situation(document))

    assert result.changes.tag_ids == frozenset({OPEN, PAID})


def test_same_value_from_two_rules_is_set() -> None:
    a, b = rule(SetContact(ACME)), rule(SetContact(ACME), priority=500)

    result = run([a, b], situation(doc()))

    assert result.changes.contact_id == ACME
    assert [report.applied for report in result.reports] == [
        [Effect("contact", None, str(ACME))],
        [Effect("contact", None, str(ACME))],
    ]
    assert check(result, "contact").outcome is Outcome.OK
    assert not result.reasons


def test_different_values_conflict_whatever_the_priority() -> None:
    high, low = rule(SetContact(ACME), priority=900), rule(SetContact(BETA), priority=10)

    result = run([low, high], situation(doc()))

    assert result.changes.contact_id is UNSET
    assert notes(result) == [("contact", "conflict"), ("contact", "conflict")]
    contact = check(result, "contact")
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.suggestion == str(ACME)
    assert result.reasons
    assert result.reasons[0].text.startswith("contact: rules set different values")


# Contacts, types, topics, spaces, tags and fields by their names, a field's value as written; the
# ids stay in the suggestion and the effects.


def test_a_reason_names_the_contacts_rules_disagree_on() -> None:
    contacts = run(
        [rule(SetContact(ACME), name="Nord, Arbeit"), rule(SetContact(BETA), name="Süd")],
        situation(doc(), names=NAMES),
    )
    assert check(contacts, "contact").reason == (
        "rules set different values ('Nord, Arbeit': 'ACME GmbH', 'Süd': 'Beta AG')"
    )
    assert check(contacts, "contact").suggestion == str(ACME)


def test_a_reason_writes_the_values_rules_disagree_on() -> None:
    amounts = run(
        [
            rule(SetField(AMOUNT.id, {"amount": "12.50", "currency": "EUR"}), name="a"),
            rule(SetField(AMOUNT.id, {"amount": "13", "currency": "EUR"}), name="b"),
            rule(SetField(INTERVAL.id, "monthly"), name="c"),
            rule(SetField(INTERVAL.id, "yearly"), name="d"),
            rule(SetField(SPAN.id, {"start": "2026-09-01", "end": "2026-09-30"}), name="e"),
            rule(SetField(SPAN.id, {"start": "2026-07-01", "end": "2026-09-30"}), name="f"),
        ],
        situation(doc(), definitions=DEFINITIONS),
    )
    assert texts(amounts.reasons) == [
        "'amount': rules set different values ('a': 12.50 EUR, 'b': 13 EUR)",
        "'choice': rules set different values ('c': 'monthly', 'd': 'yearly')",
        "'period': rules set different values ('e': 2026-09, 'f': 2026-Q3)",
    ]
    # What a language writes its own way goes with its type and its value, for a client to
    # write it ("12,50 €", "September 2026"); a choice is a text as before.
    shown = [reason.params["values"] for reason in amounts.reasons]
    assert shown[0] == [
        {
            "rule": "a",
            "value": {
                "type": "amount",
                "value": {"amount": "12.50", "currency": "EUR"},
                "text": "12.50 EUR",
            },
        },
        {
            "rule": "b",
            "value": {
                "type": "amount",
                "value": {"amount": "13", "currency": "EUR"},
                "text": "13 EUR",
            },
        },
    ]
    assert shown[1] == [{"rule": "c", "value": "'monthly'"}, {"rule": "d", "value": "'yearly'"}]
    assert shown[2] == [
        {
            "rule": "e",
            "value": {
                "type": "period",
                "value": {"start": "2026-09-01", "end": "2026-09-30"},
                "text": "2026-09",
            },
        },
        {
            "rule": "f",
            "value": {
                "type": "period",
                "value": {"start": "2026-07-01", "end": "2026-09-30"},
                "text": "2026-Q3",
            },
        },
    ]


def test_a_reason_names_the_value_of_the_model() -> None:
    model = run(
        [rule(SetContact(ACME))],
        situation(doc(contact_id=BETA), names=NAMES, model_values={"contact": str(BETA)}),
    )
    assert check(model, "contact").reason == "rules: the model set another value ('Beta AG')"


def test_a_reason_names_the_tag_rules_disagree_on() -> None:
    tags = run(
        [rule(AddTags(frozenset({PAID}))), rule(RemoveTags(frozenset({PAID})))],
        situation(doc(), names={**NAMES, PAID: "Paid"}),
    )
    assert check(tags, "tags").reason == "tag 'Paid' is added and removed by rules"


def test_a_reason_names_the_space_a_rule_may_not_file_into() -> None:
    refused = run([rule(SetSpace(READ_ONLY))], situation(doc()))
    assert check(refused, "space").reason.endswith(
        f"no right to file into space '{SPACES[READ_ONLY].name}' (any more)"
    )


def test_person_decided_field_overrules_the_rule() -> None:
    result = run(
        [rule(SetContact(ACME))],
        situation(doc(contact_id=BETA), locked=frozenset({"contact"})),
    )

    assert result.changes.contact_id is UNSET
    assert notes(result) == [("contact", "overruled")]
    assert result.checks == []
    assert not result.reasons


def test_person_decided_field_is_not_yellow_even_if_rules_disagree() -> None:
    result = run(
        [rule(SetContact(ACME)), rule(SetContact(BETA))],
        situation(doc(contact_id=BETA), locked=frozenset({"contact"})),
    )

    assert notes(result) == [("contact", "conflict"), ("contact", "conflict")]
    assert not result.reasons


def test_rule_does_not_replace_an_unconfirmed_model_value() -> None:
    result = run(
        [rule(SetDocumentType(LETTER))],
        situation(doc(document_type_id=INVOICE), model_values={"document_type": str(INVOICE)}),
    )

    assert result.changes.document_type_id is UNSET
    assert notes(result) == [("document_type", "conflict")]
    document_type = check(result, "document_type")
    assert document_type.outcome is Outcome.UNCERTAIN
    assert document_type.suggestion == str(LETTER)


def test_rule_agreeing_with_the_model_changes_nothing() -> None:
    result = run(
        [rule(SetDocumentType(INVOICE))],
        situation(doc(document_type_id=INVOICE), model_values={"document_type": str(INVOICE)}),
    )

    assert result.changes == DocumentChanges()
    assert notes(result) == [] and result.checks == []


def test_action_on_deleted_master_data_is_skipped() -> None:
    gone = ContactId(new_id())

    result = run([rule(SetContact(gone), AddTags(frozenset({TagId(new_id())})))], situation(doc()))

    assert result.changes == DocumentChanges()
    assert notes(result) == [("contact", "skipped"), ("tags", "skipped")]


# --- tags -------------------------------------------------------------------------------------


def test_tags_of_several_rules_are_combined() -> None:
    result = run(
        [
            rule(AddTags(frozenset({PAID}))),
            rule(AddTags(frozenset({URGENT})), RemoveTags(frozenset({OPEN}))),
        ],
        situation(doc(tag_ids={OPEN})),
    )

    assert result.changes.tag_ids == frozenset({PAID, URGENT})
    assert not result.reasons


def test_tag_added_and_removed_is_a_conflict() -> None:
    adds, removes = rule(AddTags(frozenset({PAID, URGENT}))), rule(RemoveTags(frozenset({PAID})))

    result = run([adds, removes], situation(doc()))

    assert result.changes.tag_ids == frozenset({URGENT})
    assert notes(result) == [("tags", "conflict"), ("tags", "conflict")]
    assert check(result, "tags").outcome is Outcome.UNCERTAIN


def test_removing_a_model_tag_is_no_conflict() -> None:
    result = run(
        [rule(RemoveTags(frozenset({PAID})))],
        situation(doc(tag_ids={PAID, OPEN})),
    )

    assert result.changes.tag_ids == frozenset({OPEN})
    assert result.reports[0].applied == [Effect("tags", str(PAID), None)]
    assert not result.reasons


def test_tags_a_person_set_or_removed_are_kept() -> None:
    result = run(
        [rule(AddTags(frozenset({URGENT})), RemoveTags(frozenset({OPEN})))],
        situation(
            doc(tag_ids={OPEN}),
            person_added_tags=frozenset({OPEN}),
            person_removed_tags=frozenset({URGENT}),
        ),
    )

    assert result.changes.tag_ids is UNSET
    assert notes(result) == [("tags", "overruled"), ("tags", "overruled")]
    assert not result.reasons


def test_tags_already_as_wanted_change_nothing() -> None:
    result = run(
        [rule(AddTags(frozenset({PAID})), RemoveTags(frozenset({OPEN})))],
        situation(doc(tag_ids={PAID})),
    )

    assert result.changes.tag_ids is UNSET
    assert result.effects == []


# --- spaces and distrust ---------------------------------------------------------------------


def distrusted(document: Document) -> Facts:
    return Facts.of(document, unverified=frozenset({"contact"}))


def test_unconfirmed_contact_does_not_file_into_a_shared_space() -> None:
    document = doc(contact_id=ACME)

    result = run(
        [rule(SetSpace(SHARED), when=FROM_ACME)], situation(document), facts=distrusted(document)
    )

    assert result.space is None
    assert notes(result) == [("space", "refused")]
    assert "only with a confirmed contact" in result.reports[0].notes[0].reason.text
    contact = check(result, "contact")
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.suggestion == str(ACME)
    assert result.reasons


def test_unconfirmed_contact_may_file_into_the_owners_own_space() -> None:
    document = doc(contact_id=ACME)

    result = run(
        [rule(SetSpace(OWN), when=FROM_ACME)], situation(document), facts=distrusted(document)
    )

    assert result.space == OWN
    assert result.reports[0].applied == [Effect("space", str(DEFAULT), str(OWN))]
    assert not result.reasons


def test_confirmed_contact_files_into_a_shared_space() -> None:
    result = run([rule(SetSpace(SHARED), when=FROM_ACME)], situation(doc(contact_id=ACME)))

    assert result.space == SHARED


def test_unconfirmed_contact_on_change_is_reported_only() -> None:
    document = doc(contact_id=ACME)

    result = run(
        [rule(SetSpace(SHARED), when=FROM_ACME)],
        situation(document, Mode.CHANGE),
        facts=distrusted(document),
    )

    assert result.space is None
    assert notes(result) == [("space", "refused")]
    assert not result.reasons


def test_retroactive_filing_on_unconfirmed_values_is_a_conflict() -> None:
    """Applied to existing documents, filing into a shared space on an unconfirmed contact is
    a conflict: it acts only where the person accepted it."""
    document = doc(contact_id=ACME)
    rules = [rule(SetSpace(SHARED), when=FROM_ACME)]

    refused = run(rules, situation(document, Mode.RETROACTIVE), facts=distrusted(document))
    accepted = run(
        rules,
        situation(document, Mode.RETROACTIVE, accept_conflicts=True),
        facts=distrusted(document),
    )

    assert refused.space is None
    assert notes(refused) == [("space", "conflict")]
    assert accepted.space == SHARED


def test_no_write_access_to_the_space() -> None:
    ingest = run([rule(SetSpace(READ_ONLY))], situation(doc()))
    change = run([rule(SetSpace(READ_ONLY))], situation(doc(), Mode.CHANGE))

    assert ingest.space is None and change.space is None
    assert notes(ingest) == notes(change) == [("space", "refused")]
    assert check(ingest, "space").outcome is Outcome.UNCERTAIN
    assert not change.reasons


def test_a_rule_of_another_space_does_not_move_the_document() -> None:
    result = run([rule(SetSpace(OWN), space=SHARED)], situation(doc()))

    assert result.space is None
    assert notes(result) == [("space", "refused")]
    assert result.reports[0].notes[0].reason == because(ReasonCode.RULE_OTHER_SPACE)


def test_whoever_saved_the_rule_must_be_allowed_to_file() -> None:
    """The space is checked for the author of the rule's current version, not the rule's
    space: a rule a stranger saved does not file into OWNER's space."""
    result = run([rule(SetSpace(OWN), by=STRANGER)], situation(doc()))

    assert result.space is None
    assert notes(result) == [("space", "refused")]
    assert check(result, "space").outcome is Outcome.UNCERTAIN


def test_applied_to_existing_documents_a_rule_files_only_where_the_applier_may() -> None:
    """Whoever saved the rule, the person applying it moves nothing where they could not move
    it by hand; handing over stays open to them."""
    rules = [rule(SetSpace(OWN))]
    refused = run(rules, situation(doc(), Mode.RETROACTIVE, applier=STRANGER))
    assert refused.space is None
    assert notes(refused) == [("space", "refused")]
    handed = run([rule(SetSpace(THEIRS))], situation(doc(), Mode.RETROACTIVE, applier=OWNER))
    assert handed.space == THEIRS


def test_a_rule_hands_a_document_over_into_another_users_personal_space() -> None:
    """Handing over needs no membership; it shows the document to someone new, so only with
    confirmed values."""
    trusted = run([rule(SetSpace(THEIRS))], situation(doc()))
    assert trusted.space == THEIRS
    document = doc(contact_id=ACME)
    distrusting = run(
        [rule(SetSpace(THEIRS), when=FROM_ACME)], situation(document), facts=distrusted(document)
    )
    assert distrusting.space is None
    assert notes(distrusting) == [("space", "refused")]


def test_deleted_space_is_skipped() -> None:
    result = run([rule(SetSpace(SpaceId(new_id())))], situation(doc()))

    assert result.space is None
    assert notes(result) == [("space", "skipped")]
    assert not result.reasons


def test_rules_filing_into_different_spaces_conflict() -> None:
    result = run([rule(SetSpace(OWN)), rule(SetSpace(SHARED))], situation(doc()))

    assert result.space is None
    assert check(result, "space").outcome is Outcome.UNCERTAIN


# --- global rules -----------------------------------------------------------------------------


def test_a_global_rule_may_set_every_value_and_the_space() -> None:
    """No limits for global rules; filing into a space follows the same
    checks as any rule (the admin who saved it may file anywhere)."""
    result = run(
        [
            rule(
                SetSpace(OWN),
                SetContact(ACME),
                SetDocumentType(INVOICE),
                SetTitle("{{ contact }}"),
                AddTags(frozenset({PAID})),
                scope=RuleScope.GLOBAL,
            )
        ],
        situation(doc(), names=NAMES),
    )

    assert result.space == OWN
    assert result.changes.contact_id == ACME
    assert result.changes.document_type_id == INVOICE
    assert result.changes.title == "ACME GmbH"
    assert result.changes.tag_ids == frozenset({PAID})
    assert notes(result) == []


def test_global_rule_tags_sets_fields_and_forces_reviews() -> None:
    result = run(
        [
            rule(
                AddTags(frozenset({PAID})),
                SetField(PAID_FLAG.id, True),
                ForceReview("check"),
                scope=RuleScope.GLOBAL,
                name="Paid",
            )
        ],
        situation(doc(), definitions=DEFINITIONS),
    )

    assert result.changes.tag_ids == frozenset({PAID})
    assert result.changes.fields == {PAID_FLAG.id: True}
    assert texts(result.reviews) == ["rule 'Paid': check"]


# --- order ------------------------------------------------------------------------------------


def test_reports_in_rule_order() -> None:
    low = rule(ForceReview("x"), priority=50)
    user_older = rule(ForceReview("x"))
    user_newer = rule(ForceReview("x"))
    global_newest = rule(ForceReview("x"), scope=RuleScope.GLOBAL)
    high = rule(ForceReview("x"), priority=900)

    result = run([low, user_newer, global_newest, high, user_older], situation(doc()))

    assert [report.rule_id for report in result.reports] == [
        item.id for item in (high, global_newest, user_older, user_newer, low)
    ]


# --- modes ------------------------------------------------------------------------------------


def test_forced_review_on_arrival() -> None:
    result = run([rule(ForceReview("check the IBAN"), name="Bank")], situation(doc()))

    assert texts(result.reviews) == ["rule 'Bank': check the IBAN"]
    assert result.reasons
    assert texts(result.reasons) == [
        "review: rule 'Bank': check the IBAN",
        "rule 'Bank': check the IBAN",
    ]


def test_forced_review_after_a_person_confirmed_it() -> None:
    confirmed, other = rule(ForceReview("check")), rule(ForceReview("new"))

    result = run([confirmed, other], situation(doc(), reviewed=frozenset({confirmed.id})))

    assert texts(result.reviews) == [f"rule '{other.definition.name}': new"]
    assert notes(result) == [("review", "overruled"), ("review", "review")]
    assert result.reasons


@pytest.mark.parametrize("mode", [Mode.CHANGE, Mode.RETROACTIVE])
def test_a_forced_review_outside_processing_is_asked_of_the_document(mode: Mode) -> None:
    forcing = rule(ForceReview("check"))

    result = run([forcing], situation(doc(), mode))

    assert texts(result.reviews) == []
    assert notes(result) == [("review", "review")]
    assert not result.reasons
    assert [(asked.rule_id, asked.reason.text) for asked in result.asked] == [
        (forcing.id, f"rule '{forcing.definition.name}': check")
    ]


def test_change_turns_nothing_yellow() -> None:
    document = doc(document_type_id=INVOICE)

    result = run(
        [
            rule(SetContact(ACME)),
            rule(SetContact(BETA)),
            rule(SetDocumentType(LETTER)),
            rule(AddTags(frozenset({PAID}))),
            rule(RemoveTags(frozenset({PAID}))),
            rule(SetTitle("{{ contact | default: '' }} letter")),
        ],
        situation(document, Mode.CHANGE, model_values={"document_type": str(INVOICE)}),
    )

    assert result.changes.contact_id is UNSET
    assert result.changes.document_type_id is UNSET
    assert result.changes.tag_ids is UNSET
    assert result.changes.title == "letter"
    assert ("contact", "conflict") in notes(result)
    assert ("document_type", "conflict") in notes(result)
    assert ("tags", "conflict") in notes(result)
    assert result.checks == []
    assert not result.reasons


def test_retroactive_conflict_with_an_existing_value() -> None:
    accepted = run(
        [rule(SetContact(ACME))],
        situation(doc(contact_id=BETA), Mode.RETROACTIVE, accept_conflicts=True),
    )
    refused = run([rule(SetContact(ACME))], situation(doc(contact_id=BETA), Mode.RETROACTIVE))
    empty = run([rule(SetContact(ACME))], situation(doc(), Mode.RETROACTIVE))

    assert accepted.changes.contact_id == ACME
    assert refused.changes.contact_id is UNSET
    assert notes(refused) == [("contact", "conflict")]
    assert "not accepted" in refused.reports[0].notes[0].reason.text
    assert empty.changes.contact_id == ACME
    assert not refused.reasons and refused.checks == []


def test_retroactive_personal_space_and_file_name_title_count_as_empty() -> None:
    actions = (SetSpace(OWN), SetTitle("{{ contact }} invoice"))
    fresh = run([rule(*actions)], situation(doc(contact_id=ACME), Mode.RETROACTIVE))
    filed = run(
        [rule(*actions, space=SHARED)],
        situation(
            doc(contact_id=ACME, space_id=SHARED, title="Mine"),
            Mode.RETROACTIVE,
            in_personal_space=False,
        ),
    )

    assert fresh.space == OWN
    assert fresh.changes.title == "ACME GmbH invoice"
    assert filed.space is None and filed.changes.title is UNSET
    assert notes(filed) == [("space", "conflict"), ("title", "conflict")]


def test_retroactive_the_machines_title_counts_as_empty() -> None:
    titled = doc(contact_id=ACME, title="Stromrechnung März 2026")
    rules = [rule(SetTitle("{{ contact }} invoice"))]
    replaced = run(rules, situation(titled, Mode.RETROACTIVE, machine_title=titled.title))
    kept = run(rules, situation(titled, Mode.RETROACTIVE, machine_title="Another"))
    assert replaced.changes.title == "ACME GmbH invoice"
    assert kept.changes.title is UNSET


# --- titles -----------------------------------------------------------------------------------


def test_title_template() -> None:
    template = (
        "{{ contact }} {{ document_type }} {{ document_date | date: '%Y-%m' }} ({{ filename }})"
    )
    result = run(
        [rule(SetDocumentType(INVOICE)), rule(SetTitle(template))],
        situation(doc(contact_id=ACME, document_date=date(2026, 3, 31))),
    )

    assert result.changes.title == "ACME GmbH Invoice 2026-03 (Rechnung 2026)"
    assert check(result, "title").outcome is Outcome.OK


def test_title_uses_the_contact_a_rule_sets() -> None:
    result = run([rule(SetContact(BETA), SetTitle("Letter {{ contact }}"))], situation(doc()))

    assert result.changes.title == "Letter Beta AG"


def test_a_missing_value_leaves_the_title() -> None:
    """Written without a test or default, a missing value is no title: the one there stays."""
    result = run([rule(SetTitle("Invoice {{ contact }}"))], situation(doc()))

    assert result.changes.title is UNSET
    assert result.reports[0].notes == [
        Note("title", NoteKind.SKIPPED, because(ReasonCode.TEMPLATE_MISSING_VALUE, path="contact"))
    ]
    assert check_or_none(result, "title") is None  # nothing to decide: not yellow


def test_optional_parts_and_whitespace() -> None:
    template = (
        "{{ contact | default: '' }}  Invoice   "
        "{% if document_date %}{{ document_date }}{% endif %}"
    )
    result = run([rule(SetTitle(template))], situation(doc()))

    assert result.changes.title == "Invoice"


def test_empty_title_is_skipped() -> None:
    result = run([rule(SetTitle("{% if contact %}{{ contact }}{% endif %}"))], situation(doc()))

    assert result.changes.title is UNSET
    assert notes(result) == [("title", "skipped")]


def test_the_title_sees_fields_tags_space_and_uploader() -> None:
    template = "{{ field.amount }} {{ tags | join: '+' }} {{ space }} {{ uploaded_by }}"
    document = doc(fields={AMOUNT.id: Money(Decimal("99.90"), "EUR")}, tag_ids={PAID})
    names = {**NAMES, PAID: "paid", URGENT: "urgent", DEFAULT: "Inbox"}
    result = run(
        [rule(AddTags(frozenset({URGENT})), SetTitle(template))],
        situation(document, definitions=DEFINITIONS, names=names, uploader_name="john"),
    )

    assert result.changes.title == "99,90 EUR paid+urgent Inbox john"


def test_a_text_field_from_a_template() -> None:
    number = builders.field("Reference", FieldType.TEXT)
    result = run(
        [rule(SetContact(ACME), SetField(number.id, "{{ contact | upcase }}-{{ filename }}"))],
        situation(doc(), definitions={number.id: number}),
    )

    assert result.changes.fields == {number.id: "ACME GMBH-Rechnung 2026"}


def test_every_field_type_from_a_template() -> None:
    """What a template renders is read as the field's type has it: the forms templates write
    themselves first (`1.234` is a number with three decimals, `2026-Q3` a quarter), else as a
    person writes it."""
    document = doc(
        fields={COUNT.id: Decimal("1.234"), SPAN.id: Period.quarter(2026, 3)},
        document_date=date(2026, 9, 30),
    )
    result = run(
        [
            rule(
                SetField(AMOUNT.id, "{{ field.number }} USD"),
                SetField(DUE.id, "{{ document_date | date: '%d.%m.%Y' }}"),
                SetField(INTERVAL.id, "{% if field.period %}monthly{% endif %}"),
                SetField(COUNT.id, "{{ field.number | times: 2 }}"),
                SetField(PAID_FLAG.id, "{% if field.number > 1 %}ja{% else %}nein{% endif %}"),
                SetField(PORTAL.id, "https://portal.example/{{ filename | url_encode }}"),
                SetField(SPAN.id, "{{ field.period }}"),
            )
        ],
        situation(document, definitions=DEFINITIONS),
    )

    assert result.changes.fields == {
        AMOUNT.id: Money(Decimal("1.234"), "USD"),
        DUE.id: date(2026, 9, 30),
        INTERVAL.id: "monthly",
        COUNT.id: Decimal("2.468"),
        PAID_FLAG.id: True,
        PORTAL.id: Url("https://portal.example/Rechnung+2026"),
    }
    assert notes(result) == []  # the period stays as it is


def test_a_template_reads_as_a_person_writes() -> None:
    """German amounts as the template locale writes them; an ambiguous number as its language
    means it; an amount without a currency in the default currency."""
    document = doc(fields={AMOUNT.id: Money(Decimal("3650.00"), "EUR")})
    actions = (
        SetField(COUNT.id, "1.234,5"),
        SetField(AMOUNT.id, "{{ field.amount }}"),
        SetField(DUE.id, "15. März 2026"),
        SetField(SPAN.id, "KW 38/2026"),
    )
    result = run([rule(*actions)], situation(document, definitions=DEFINITIONS))
    assert result.changes.fields == {
        COUNT.id: Decimal("1234.5"),
        DUE.id: date(2026, 3, 15),
        SPAN.id: Period.week(2026, 38),
    }  # the amount writes itself as `3.650,00 EUR`: no change

    english = situation(doc(), definitions=DEFINITIONS, writing=Writing("en", "GBP"))
    read = run([rule(SetField(COUNT.id, "1,234"), SetField(AMOUNT.id, "12.50"))], english)
    assert read.changes.fields == {
        COUNT.id: Decimal(1234),
        AMOUNT.id: Money(Decimal("12.50"), "GBP"),
    }


def test_a_template_that_cannot_be_read_sets_nothing() -> None:
    """Noted, without a check: the document does not wait for it, as with a missing value."""
    result = run(
        [
            rule(
                SetField(COUNT.id, "{{ 'n/a' }}"),
                SetField(INTERVAL.id, "{{ 'quarterly' }}"),
                SetField(SPAN.id, "{{ 'September' }}"),  # no year: a rule does not guess one
                SetField(DUE.id, "{{ 'later' }}"),
            )
        ],
        situation(doc(), definitions=DEFINITIONS),
    )

    assert result.changes.fields == {}
    assert result.checks == []
    reasons = [note.reason for report in result.reports for note in report.notes]
    assert [(note.field, note.kind) for report in result.reports for note in report.notes] == [
        (field_key(item.id), NoteKind.SKIPPED) for item in (COUNT, INTERVAL, SPAN, DUE)
    ]
    assert reasons[0] == because(ReasonCode.TEMPLATE_UNREADABLE, value="n/a", type="number")
    assert texts(reasons) == [
        "'n/a' cannot be read as a number",
        "'quarterly' cannot be read as one of the choices",
        "'September' cannot be read as a period",
        "'later' cannot be read as a date",
    ]


def test_a_field_from_what_a_step_brought() -> None:
    """An amount from the answer of a step that asked: a JSON number is a decimal number."""
    asks = rule(SetField(AMOUNT.id, "{{ steps.erp.total }} {{ steps.erp.currency }}"))
    result = run(
        [asks],
        situation(
            doc(),
            definitions=DEFINITIONS,
            steps={asks.id: {"erp": json_value({"total": 84.2, "currency": "EUR"})}},
        ),
    )

    assert result.changes.fields == {AMOUNT.id: Money(Decimal("84.2"), "EUR")}


def test_rules_that_disagree_keep_their_order_with_templates() -> None:
    """The first rule's value is the suggestion and stands first in the reason, a template's as
    a fixed one's."""
    result = run(
        [
            rule(SetField(COUNT.id, "{{ 7 }}"), name="a", priority=200),
            rule(SetField(COUNT.id, "9"), name="b", priority=100),
        ],
        situation(doc(), definitions=DEFINITIONS),
    )
    item = check(result, field_key(COUNT.id))
    assert item.suggestion == "7"
    assert texts(item.reasons)[0].startswith("rules set different values ('a': 7, 'b': 9)")


def test_values_are_compared_by_what_they_are() -> None:
    """An amount of 84.2 from a step's answer is the 84.20 another rule sets and the document
    holds: no disagreement, no change."""
    asks = rule(SetField(AMOUNT.id, "{{ steps.erp.total }} EUR"), name="a")
    fixed = rule(SetField(AMOUNT.id, {"amount": "84.20", "currency": "EUR"}), name="b")
    where = situation(
        doc(fields={AMOUNT.id: Money(Decimal("84.20"), "EUR")}),
        definitions=DEFINITIONS,
        steps={asks.id: {"erp": json_value({"total": 84.2})}},
    )
    result = run([asks, fixed], where)
    assert (result.checks, result.changes.fields, result.effects) == ([], {}, [])


def test_a_choice_that_holds_markup_is_a_fixed_value() -> None:
    braces = field(FieldType.CHOICE, "Projekt {{A}}", "B")
    result = run(
        [rule(SetField(braces.id, "Projekt {{A}}"))],
        situation(doc(), definitions={braces.id: braces}),
    )
    assert result.changes.fields == {braces.id: "Projekt {{A}}"}


def test_fixed_values_stay_as_they_were() -> None:
    """Rules saved before every type took a template: an amount, a period and yes or no as JSON,
    the other types as text in their JSON form, which writes itself."""
    result = run(
        [
            rule(
                SetField(AMOUNT.id, {"amount": "12.50", "currency": "EUR"}),
                SetField(DUE.id, "2026-03-31"),
                SetField(INTERVAL.id, "yearly"),
                SetField(COUNT.id, "1.234"),
                SetField(PAID_FLAG.id, False),
                SetField(PORTAL.id, "https://portal.example/a"),
                SetField(SPAN.id, {"start": "2026-09-01", "end": "2026-09-30"}),
            )
        ],
        situation(doc(), definitions=DEFINITIONS),
    )

    assert result.changes.fields == {
        AMOUNT.id: Money(Decimal("12.50"), "EUR"),
        DUE.id: date(2026, 3, 31),
        INTERVAL.id: "yearly",
        COUNT.id: Decimal("1.234"),
        PAID_FLAG.id: False,
        PORTAL.id: Url("https://portal.example/a"),
        SPAN.id: Period.month(2026, 9),
    }


def test_a_review_holds_where_its_reason_cannot_be_rendered() -> None:
    result = run(
        [
            rule(ForceReview("check {{ contact }}"), name="a"),
            rule(ForceReview("from {{ filename }}"), name="b"),
        ],
        situation(doc()),
    )

    assert texts(result.reviews) == [
        "rule 'a': check {{ contact }}",
        "rule 'b': from Rechnung 2026",
    ]


def title_pattern(template: str) -> Rule:
    """The rule of the title pattern of INVOICE."""
    return Rule.create(
        scope=RuleScope.GLOBAL,
        space_id=None,
        definition=RuleDefinition(name="Invoice", conditions=ALWAYS, actions=(SetTitle(template),)),
        by=OWNER,
        now=NOW,
        managed_by=INVOICE,
    )


def test_a_type_s_title_pattern_sets_the_title_as_a_global_rule() -> None:
    result = run(
        [title_pattern("{{ document_type }} {{ filename }}")],
        situation(doc(document_type_id=INVOICE)),
    )

    assert result.changes.title == "Invoice Rechnung 2026"


def test_the_pattern_gives_way_to_another_rule_and_to_a_person() -> None:
    rules = [title_pattern("{{ document_type }}"), rule(SetTitle("Mine"))]
    result = run(rules, situation(doc(document_type_id=INVOICE)))

    assert result.changes.title == "Mine"
    assert ("title", "yielded") in notes(result)
    assert check(result, "title").outcome is Outcome.OK  # no conflict

    person = run(rules[:1], situation(doc(document_type_id=INVOICE), locked=frozenset({"title"})))
    assert person.changes.title is UNSET
    assert notes(person) == [("title", "overruled")]


def test_a_title_pattern_rule_is_global() -> None:
    with pytest.raises(ValidationError, match="global"):
        Rule.create(
            scope=RuleScope.SPACE,
            space_id=DEFAULT,
            definition=RuleDefinition(name="x", conditions=ALWAYS, actions=(SetTitle("x"),)),
            by=OWNER,
            now=NOW,
            managed_by=INVOICE,
        )


def test_titles_of_two_rules_conflict() -> None:
    result = run([rule(SetTitle("A")), rule(SetTitle("B"))], situation(doc()))

    assert result.changes.title is UNSET
    assert check(result, "title").outcome is Outcome.UNCERTAIN


# --- fields -------------------------------------------------------------------------------


def test_set_field() -> None:
    value: JsonValue = {"amount": "99.90", "currency": "EUR"}

    result = run([rule(SetField(AMOUNT.id, value))], situation(doc(), definitions=DEFINITIONS))

    assert result.changes.fields == {AMOUNT.id: Money(Decimal("99.90"), "EUR")}
    assert result.reports[0].applied == [Effect(f"field:{AMOUNT.id}", None, value)]


def test_field_for_another_document_type_is_skipped() -> None:
    bound = builders.field("invoice number", FieldType.TEXT, document_type_ids=[INVOICE])
    definitions = {bound.id: bound}

    letter = run(
        [rule(SetField(bound.id, "R-1"))],
        situation(doc(document_type_id=LETTER), definitions=definitions),
    )
    becomes_invoice = run(
        [rule(SetDocumentType(INVOICE), SetField(bound.id, "R-1"))],
        situation(doc(document_type_id=LETTER), definitions=definitions),
    )

    assert letter.changes.fields == {}
    assert notes(letter) == [(f"field:{bound.id}", "skipped")]
    assert becomes_invoice.changes.fields == {bound.id: "R-1"}


def test_field_value_that_no_longer_fits_is_skipped() -> None:
    result = run(
        [rule(SetField(INTERVAL.id, "daily")), rule(SetField(FieldId(new_id()), "x"))],
        situation(doc(), definitions=DEFINITIONS),
    )

    assert result.changes.fields == {}
    assert [kind for _, kind in notes(result)] == ["skipped", "skipped"]


# --- helpers ----------------------------------------------------------------------------------


def test_changed_fields() -> None:
    attr = FieldId(new_id())

    changes = DocumentChanges(title="x", contact_id=None, fields={attr: None})

    assert given_fields(changes) == {"title", "contact", f"field:{attr}"}
    assert given_fields(DocumentChanges()) == frozenset()


def test_plan_to_json() -> None:
    contact_rule = rule(SetContact(ACME), name="ACME")

    data = run([contact_rule], situation(doc())).to_json()

    assert data["rules"] == [
        {
            "rule_id": str(contact_rule.id),
            "version": 1,
            "scope": "space",
            "applied": [{"field": "contact", "old": None, "new": str(ACME)}],
            "notes": [],
            "name": "ACME",
        }
    ]
    assert data["reviews"] == []
    assert isinstance(data["fields"], list) and len(data["fields"]) == 1


# --- tags in trees and groups -------------------------------------------------------------


def test_rules_add_document_tags_only_and_leave_the_parent_of_a_child() -> None:
    tags, taxonomy = tagged()
    insurance, health, dental = (tags[name].id for name in ("insurance", "health", "dental"))
    existing = EXISTING | {tag.id for tag in tags.values()}
    names: dict[object, str] = {**NAMES, **{tag.id: tag.name for tag in tags.values()}}
    where = situation(doc(tag_ids={health}), existing=existing, names=names, taxonomy=taxonomy)
    parent = rule(AddTags(frozenset({insurance})))
    group = rule(AddTags(frozenset({tags["insurer"].id})))
    result = run([parent, group], where)
    assert result.changes.tag_ids is UNSET  # the document keeps Health: Insurance says less
    assert ("tags", "skipped") in notes(result)
    assert not result.effects
    # A child set by a rule replaces its parent.
    child = rule(AddTags(frozenset({dental, PAID})))
    result = run([child], where)
    assert result.changes.tag_ids == frozenset({dental, PAID})


def test_templates_see_the_groups_of_contact_and_type() -> None:
    tags, taxonomy = tagged()
    names: dict[object, str] = {**NAMES, **{tag.id: tag.name for tag in tags.values()}}
    where = situation(doc(document_type_id=INVOICE), names=names, taxonomy=taxonomy)
    title = SetTitle("{{ contact_groups | join: ', ' }} / {{ document_type_groups | join }}")
    result = run([rule(SetContact(ACME), title)], where)
    assert result.changes.title == "Health insurer / Bills"


# --- topics -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Topics:
    """The topics Health and Work, which ACME enables, and Insurance, which it does not; BETA
    enables Work alone."""

    health: TagId
    work: TagId
    insurance: TagId
    fields: dict[str, Any]

    def where(self, document: Document, **fields: Any) -> Situation:
        return situation(document, **self.fields, **fields)


@pytest.fixture
def known_topics() -> Topics:
    tags, taxonomy = topics()
    names: dict[object, str] = {tag.id: tag.name for tag in tags.values()}
    fields: dict[str, Any] = {
        "existing": EXISTING | {tag.id for tag in tags.values()},
        "names": NAMES | names,
        "taxonomy": taxonomy,
    }
    return Topics(tags["health"].id, tags["work"].id, tags["insurance"].id, fields)


def test_a_rule_sets_a_topic_the_contact_enables(known_topics: Topics) -> None:
    health = known_topics.health
    where = known_topics.where(doc(contact_id=ACME))
    result = run([rule(SetTopic(health), SetTitle("{{ topic }}"))], where)
    assert (result.changes.topic_id, result.changes.title) == (health, "Health")
    assert check(result, "topic").value == str(health)


def test_a_topic_the_contact_does_not_enable_is_skipped_also_without_one(
    known_topics: Topics,
) -> None:
    sets = rule(SetTopic(known_topics.insurance))
    for document in (doc(contact_id=ACME), doc()):
        result = run([sets], known_topics.where(document))
        assert result.changes.topic_id is UNSET
        assert notes(result) == [("topic", "skipped")]
    skipped = run([sets], known_topics.where(doc(contact_id=ACME)))
    assert skipped.reports[0].notes[0].reason.text == (
        "its contact does not enable the topic 'Insurance'"
    )


def test_a_global_rule_sets_a_topic(known_topics: Topics) -> None:
    work = known_topics.work
    where = known_topics.where(doc(contact_id=ACME))
    result = run([rule(SetTopic(work), scope=RuleScope.GLOBAL)], where)
    assert result.changes.topic_id == work


def test_the_contact_a_rule_sets_decides_on_the_topic(known_topics: Topics) -> None:
    work = known_topics.work
    where = known_topics.where(doc(contact_id=ACME))
    result = run([rule(SetContact(BETA), SetTopic(work))], where)
    assert (result.changes.contact_id, result.changes.topic_id) == (BETA, work)


def test_rules_with_different_topics_conflict(known_topics: Topics) -> None:
    result = run(
        [
            rule(SetTopic(known_topics.work), name="a"),
            rule(SetTopic(known_topics.health), name="b"),
        ],
        known_topics.where(doc(contact_id=ACME)),
    )
    assert result.changes.topic_id is UNSET
    assert check(result, "topic").outcome is Outcome.UNCERTAIN
    assert (
        check(result, "topic").reason == "rules set different values ('a': 'Work', 'b': 'Health')"
    )


def test_a_person_s_topic_wins(known_topics: Topics) -> None:
    where = known_topics.where(doc(contact_id=ACME), locked=frozenset({"topic"}))
    result = run([rule(SetTopic(known_topics.work))], where)
    assert (result.changes.topic_id, notes(result)) == (UNSET, [("topic", "overruled")])


def test_the_model_s_topic_is_not_replaced_silently(known_topics: Topics) -> None:
    health = known_topics.health
    document = doc(contact_id=ACME, topic_id=health)
    where = known_topics.where(document, model_values={"topic": str(health)})
    result = run([rule(SetTopic(known_topics.work))], where)
    assert result.changes.topic_id is UNSET
    assert check(result, "topic").outcome is Outcome.UNCERTAIN


def test_a_contact_a_rule_sets_clears_a_topic_it_does_not_enable() -> None:
    tags, taxonomy = topics()
    health, work = tags["health"].id, tags["work"].id
    where = situation(
        doc(contact_id=ACME, topic_id=health),
        existing=EXISTING | {health, work},
        taxonomy=taxonomy,
    )
    result = run([rule(SetContact(BETA))], where)
    assert (result.changes.contact_id, result.changes.topic_id) == (BETA, None)
    assert Effect("topic", str(health), None) in result.effects
    kept = situation(doc(contact_id=ACME, topic_id=work), existing=EXISTING, taxonomy=taxonomy)
    result = run([rule(SetContact(BETA))], kept)
    assert (result.changes.contact_id, result.changes.topic_id) == (BETA, UNSET)


def test_changed_fields_name_the_topic() -> None:
    assert given_fields(DocumentChanges(topic_id=None)) == {"topic"}


def test_the_rules_that_forced_a_review_read_back_from_the_log() -> None:
    reviewing, quiet = RuleId(new_id()), RuleId(new_id())
    reports = [
        RuleReport(
            reviewing,
            1,
            "Check",
            RuleScope.SPACE,
            notes=[Note("review", NoteKind.REVIEW, written("look at it"))],
        ),
        RuleReport(
            quiet, 1, "Tag", RuleScope.SPACE, notes=[Note("tags", NoteKind.SKIPPED, written("x"))]
        ),
    ]
    stored = RulePlan(DocumentChanges(), None, reports, [], []).to_json()
    assert reviewing_rules(stored) == {reviewing}
    assert reviewing_rules(None) == set()


def test_a_type_s_title_pattern_fits_into_its_rule() -> None:
    """`title_rule` writes the pattern into a rule's `set_title`: the type takes no longer one than
    a rule."""
    assert MAX_TITLE_PATTERN <= MAX_TEXT


# --- notifications ----------------------------------------------------------------------------


def test_a_notification_is_written_with_the_document_s_values() -> None:
    notify = rule(
        Notify("Invoice from {{ contact }}", "Due\n  {{ document_date | date: '%d.%m.%Y' }}"),
        name="Tell",
    )
    named = rule(Notify("Look", recipients=Recipients.USERS, user_ids=frozenset({STRANGER, OWNER})))
    result = run([notify, named], situation(doc(contact_id=ACME, document_date=date(2026, 3, 31))))

    assert result.notices == [
        Notice(
            notify.id, 1, "Tell", Recipients.EDITORS, (), "Invoice from ACME GmbH", "Due 31.03.2026"
        ),
        Notice(named.id, 1, named.definition.name, Recipients.USERS, (OWNER, STRANGER), "Look", ""),
    ]
    assert notes(result) == []
    assert Notice.from_json(result.notices[1].to_json()) == result.notices[1]


def test_a_notification_s_text_is_shortened() -> None:
    result = run([rule(Notify("Long", "x" * (NOTICE_TEXT + 50)))], situation(doc()))

    assert len(result.notices[0].text) == NOTICE_TEXT
    assert result.notices[0].text.endswith("…")


def test_a_missing_value_sends_no_notification() -> None:
    """Without a value its template needs, the rule notifies no one, and says why."""
    result = run([rule(Notify("Invoice from {{ contact }}"))], situation(doc()))

    assert result.notices == []
    assert result.reports[0].notes == [
        Note("notify", NoteKind.SKIPPED, because(ReasonCode.TEMPLATE_MISSING_VALUE, path="contact"))
    ]


# --- hiding and the trash ---------------------------------------------------------------------


def test_a_rule_hides_a_document_that_is_not_hidden_and_the_first_rule_is_named() -> None:
    first, second = rule(Hide(), name="Erste"), rule(Hide(), name="Zweite")
    result = run([first, second], situation(doc()))

    assert result.hides == RuleAct(first.id, 1, "Erste")
    assert [report.applied for report in result.reports] == [
        [Effect(HIDDEN, False, True)],
        [Effect(HIDDEN, False, True)],
    ]


def test_a_rule_does_not_hide_a_document_that_is_hidden_already() -> None:
    document = doc(hidden=Hidden(at=NOW, by=OWNER))
    result = run([rule(Hide())], situation(document))

    assert result.hides is None
    assert [report.applied for report in result.reports] == [[]]


# --- the resubmission ---------------------------------------------------------------------------

TODAY = date(2026, 10, 6)


def in_days(days: int, base: DateBase = DateBase.RUN_DAY) -> DateTrigger:
    return DateTrigger(base=base, shift=Shift(days, Unit.DAYS))


def resubmission_of(*rules: Rule, document: Document | None = None) -> RulePlan:
    return run(list(rules), situation(document or doc(), today=TODAY))


def test_rules_that_set_the_same_day_with_other_notes_disagree() -> None:
    result = resubmission_of(
        rule(SetResubmission(in_days(7), "erste")), rule(SetResubmission(in_days(7), "zweite"))
    )

    assert result.resubmission is None
    assert notes(result) == [(RESUBMISSION, NoteKind.CONFLICT)] * 2


def test_rules_that_set_the_same_day_and_note_set_it_once() -> None:
    result = resubmission_of(
        rule(SetResubmission(in_days(7), "gleich")), rule(SetResubmission(in_days(7), "gleich"))
    )

    assert result.resubmission is not None
    assert (result.resubmission.day, result.resubmission.note) == (date(2026, 10, 13), "gleich")
    assert notes(result) == []


def test_a_resubmission_a_rule_set_already_is_not_set_again() -> None:
    earlier = Resubmission(day=date(2026, 10, 13), note="gleich", at=NOW, rule_id=RuleId(new_id()))
    same = resubmission_of(
        rule(SetResubmission(in_days(7), "gleich")), document=doc(resubmission=earlier)
    )
    assert same.resubmission is None
    assert [report.applied for report in same.reports] == [[]]

    other_note = resubmission_of(
        rule(SetResubmission(in_days(7), "anders")), document=doc(resubmission=earlier)
    )
    assert other_note.resubmission is not None and other_note.resubmission.note == "anders"
    other_day = resubmission_of(
        rule(SetResubmission(in_days(8), "gleich")), document=doc(resubmission=earlier)
    )
    assert other_day.resubmission is not None
    assert other_day.reports[0].applied == [Effect(RESUBMISSION, "2026-10-13", "2026-10-14")]


def test_the_note_of_a_resubmission_is_cut_to_its_longest() -> None:
    result = resubmission_of(
        rule(SetResubmission(in_days(1), "{{ title }}")), document=doc(title="wort " * 200)
    )

    assert result.resubmission is not None
    assert len(result.resubmission.note) == MAX_NOTE
    assert result.resubmission.note.endswith("…")


def test_a_rule_counts_from_the_resubmission_that_stands() -> None:
    earlier = Resubmission(day=date(2026, 10, 20), at=NOW, rule_id=RuleId(new_id()))
    result = resubmission_of(
        rule(SetResubmission(in_days(3, DateBase.RESUBMISSION))),
        document=doc(resubmission=earlier),
    )

    assert result.resubmission is not None and result.resubmission.day == date(2026, 10, 23)
    nothing = resubmission_of(rule(SetResubmission(in_days(3, DateBase.RESUBMISSION))))
    assert nothing.resubmission is None
    assert notes(nothing) == [(RESUBMISSION, NoteKind.SKIPPED)]


def test_a_rule_counts_from_a_field_another_rule_sets_in_the_same_run() -> None:
    setting = rule(SetField(DUE.id, "2026-11-30"), name="Fällig")
    counting = rule(
        SetResubmission(
            DateTrigger(base=DateBase.FIELD, field_id=DUE.id, shift=Shift(-7, Unit.DAYS))
        ),
        name="Nachfassen",
    )
    result = run([setting, counting], situation(doc(), today=TODAY, definitions=DEFINITIONS))

    assert result.resubmission is not None and result.resubmission.day == date(2026, 11, 23)
