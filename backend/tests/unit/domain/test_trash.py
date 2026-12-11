"""What a document in the trash went into, as its reason's detail names it (`Trash.into`)."""

from lekto.core.domain.ids import new_id
from lekto.core.domain.trash import Trash, TrashReason
from tests import builders


def test_the_trash_names_what_a_document_went_into() -> None:
    target, part = new_id(), new_id()
    merged = Trash(
        at=builders.NOW,
        by=None,
        reason=TrashReason.MERGED,
        detail={"document": str(target), "title": "Vertrag"},
    )
    assert merged.into() == (target,)
    split = Trash(
        at=builders.NOW,
        by=None,
        reason=TrashReason.SPLIT,
        detail={"documents": [{"id": str(part), "title": "Teil 1"}, "nonsense", {"title": "x"}]},
    )
    assert split.into() == (part,)
    assert Trash(at=builders.NOW, by=None, reason=TrashReason.DELETED).into() == ()
