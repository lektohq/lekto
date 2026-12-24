"""An intake folder's settings: checked as a whole, its targets inside or outside it."""

from datetime import timedelta

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.intake import MAX_INTERVAL, MIN_INTERVAL, Fallback
from lekto.core.domain.intake_folders import (
    AfterTaking,
    IntakeFolder,
    IntakeFolderChanges,
    overlapping,
)
from tests.builders import HOUR, NOW


def _folder(**parts: object) -> IntakeFolder:
    parts = {"name": "  Scanner ", "path": " /inbox/scanner/ ", **parts}
    return IntakeFolder.create(now=NOW, **parts)  # type: ignore[arg-type]


def test_create_trims_and_keeps_the_defaults() -> None:
    folder = _folder()
    assert (folder.name, folder.path) == ("Scanner", "/inbox/scanner")
    assert folder.recursive
    assert folder.interval == timedelta(minutes=1)
    assert (folder.fallback, folder.after) == (Fallback.NOTHING, AfterTaking.DELETE)
    assert (folder.move_to, folder.failed_to) == ("done", "failed")
    assert folder.left_out == ("done", "failed")


@pytest.mark.parametrize(
    "path", ["inbox", "/", "//", "/inbox/../etc", "/inbox/./scanner", "/" + "a" * 1000]
)
def test_the_path_is_an_absolute_one_without_dots(path: str) -> None:
    with pytest.raises(ValidationError, match="path"):
        _folder(path=path)


def test_targets_are_relative_to_the_folder_or_absolute() -> None:
    folder = _folder(move_to=" archiv/2026/ ", failed_to="/fehler/scanner")
    assert folder.move_to == "archiv/2026"
    assert str(folder.target(folder.move_to)) == "/inbox/scanner/archiv/2026"
    assert str(folder.target(folder.failed_to)) == "/fehler/scanner"
    assert folder.left_out == ("archiv/2026",)


def test_an_absolute_target_in_the_folder_is_left_out_too() -> None:
    folder = _folder(move_to="/inbox/scanner/erledigt")
    assert folder.left_out == ("erledigt", "failed")


@pytest.mark.parametrize(
    ("label", "to"),
    [
        ("move_to", "/inbox/scanner"),
        ("move_to", "/inbox"),
        ("failed_to", "/"),
        ("failed_to", "  "),
        ("move_to", "../done"),
    ],
)
def test_a_target_is_not_the_folder_or_above_it(label: str, to: str) -> None:
    with pytest.raises(ValidationError, match=label):
        _folder(**{label: to})


def test_the_interval_is_from_a_minute_to_a_day() -> None:
    with pytest.raises(ValidationError, match="interval"):
        _folder(interval=MIN_INTERVAL - timedelta(seconds=1))
    with pytest.raises(ValidationError, match="interval"):
        _folder(interval=MAX_INTERVAL + timedelta(seconds=1))


def test_everything_needs_a_person_and_nothing_clears_one() -> None:
    with pytest.raises(ValidationError, match="fallback_user_id"):
        _folder(fallback=Fallback.EVERYTHING)
    person = UserId(new_id())
    folder = _folder(fallback=Fallback.EVERYTHING, fallback_user_id=person)
    folder.change(IntakeFolderChanges(fallback=Fallback.NOTHING), now=NOW + HOUR)
    assert folder.fallback_user_id is None
    assert folder.updated_at == NOW + HOUR


def test_a_failed_change_leaves_the_folder_as_it_was() -> None:
    folder = _folder()
    with pytest.raises(ValidationError):
        folder.change(IntakeFolderChanges(name="Neu", path="relative"), now=NOW + HOUR)
    assert (folder.name, folder.path, folder.updated_at) == ("Scanner", "/inbox/scanner", NOW)


@pytest.mark.parametrize(
    ("one", "two", "overlaps"),
    [
        ("/inbox", "/inbox/scanner", True),
        ("/inbox/scanner", "/inbox", True),
        ("/inbox/scanner", "/inbox/scanner", True),
        ("/inbox/scanner", "/inbox/scanner2", False),
        ("/inbox/a", "/inbox/b", False),
    ],
)
def test_two_folders_overlap_when_one_holds_the_other(one: str, two: str, overlaps: bool) -> None:
    assert overlapping(one, two) is overlaps
