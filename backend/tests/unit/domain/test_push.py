"""The notifications of rules kept for a person until they go."""

from lekto.core.domain.ids import DocumentId, RuleId, UserId, new_id
from lekto.core.domain.push import NOTICES_LIMIT, PendingNotice, PushPreferences


def test_kept_notifications_beyond_the_limit_are_cut_for_each_rule_when_loaded() -> None:
    rule, other = RuleId(new_id()), RuleId(new_id())
    documents = [DocumentId(new_id()) for _ in range(NOTICES_LIMIT + 3)]
    many = tuple(PendingNotice(rule, "Bills", document, "t", "") for document in documents)
    one = PendingNotice(other, "Bank", documents[0], "t", "")

    preferences = PushPreferences(id=UserId(new_id()), notices=(*many, one))

    assert preferences.take_notices(other) == (one,)
    kept = preferences.take_notices(rule)
    assert [notice.document_id for notice in kept] == documents[3:]
    assert [notice.more for notice in kept] == [3] + [0] * (NOTICES_LIMIT - 1)


def test_a_notification_about_the_same_document_gives_way_and_keeps_what_it_counted() -> None:
    rule = RuleId(new_id())
    document, other = DocumentId(new_id()), DocumentId(new_id())
    preferences = PushPreferences(id=UserId(new_id()))

    preferences.note_notice(PendingNotice(rule, "Bills", document, "one", "", more=2))
    preferences.note_notice(PendingNotice(rule, "Bills", other, "other", ""))
    preferences.note_notice(PendingNotice(rule, "Bills", document, "again", ""))

    assert [(n.document_id, n.title, n.more) for n in preferences.notices] == [
        (other, "other", 0),
        (document, "again", 2),
    ]
