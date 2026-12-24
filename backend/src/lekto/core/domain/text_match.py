"""How a condition compares a text with what it wants, in every kind of rule.

The operators of a text: `is`, `starts_with`, `ends_with`, `contains` and `matches`, each
regardless of case. `matches` takes a pattern of a path as in `.gitignore`: `*` stands for any
characters within one level, `**` for any number of levels, `?` for one character; a pattern
ending in `/**` matches the folder itself too (`post/**`: `post` and all below it). Which
fields offer which operators is each kind of rule's own table.

A pattern runs as a regular expression (`path_regex`) through the pattern matcher, with its
time limit, before the conditions are asked; they look its result up (`PathMatches`). At most
`MAX_STARS` `*` in one level keep the ways a name can match few.
"""

import glob
from collections.abc import Mapping
from enum import StrEnum
from pathlib import PurePosixPath

from lekto.core.domain.errors import ValidationError


class TextOp(StrEnum):
    """The operators of a text, whichever kind of rule or filter asks: each has them under the
    same values in its own operators."""

    CONTAINS = "contains"
    IS = "is"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    MATCHES = "matches"


PATH_OPERATORS: frozenset[str] = frozenset(TextOp)
"""The operators of a path or a file name."""
TEXT_OPERATORS = PATH_OPERATORS - {TextOp.MATCHES}
"""The operators of every text."""
MAX_PATH_TEXT = 500
"""The longest text a condition on a subfolder or a file name compares, in every kind of rule."""
MAX_STARS = 4
"""The most `*` in one level of a pattern, `*` beside `*` once and a level `**` not at all:
each more multiplies the ways a long name can be tried."""

type PathMatches = Mapping[tuple[str, str], bool]
"""Whether a path matches a pattern, by the path's field and the pattern as written: computed
beforehand through the pattern matcher, with its time limit. A missing one does not match (no
path, out of time)."""

_ANY = "[^/]*"
"""What a `*` of a level becomes in a regular expression (`glob.translate`)."""


def text_holds(op: str, text: str, wanted: str) -> bool:
    """Whether `text` `is`, `starts_with`, `ends_with` or `contains` `wanted`, regardless of
    case. ValueError for another `op`: a mistake, not a `contains`; `matches` is looked up
    (`PathMatches`)."""
    text, wanted = text.casefold(), wanted.casefold()
    match op:
        case TextOp.IS:
            return text == wanted
        case TextOp.STARTS_WITH:
            return text.startswith(wanted)
        case TextOp.ENDS_WITH:
            return text.endswith(wanted)
        case TextOp.CONTAINS:
            return wanted in text
    raise ValueError(f"no operator of a text: {op!r}")


def path_subject(path: str) -> str | None:
    """What a pattern runs against for the path `path` (levels joined by `/`): without slashes
    at either end or doubled; None for no level, which no pattern matches."""
    path = path.strip("/")
    return _normal(path) if path else None


def path_regex(pattern: str) -> str:
    """The regular expression of `pattern`, to run regardless of case against a `path_subject`:
    the whole path, and for a pattern ending in `/**` the folder itself too."""
    pattern = pattern.strip("/")
    variants = [pattern]
    folder = pattern.removesuffix("/**")
    if folder != pattern:
        variants.append(folder)
    return r"\A(?:" + "|".join(_translate(variant) for variant in variants) + ")"


def _normal(path: str) -> str:
    """The path as `PurePosixPath` writes it: no doubled slashes, none at the end."""
    parsed = PurePosixPath(path)
    return str(parsed) if parsed.parts else ""


def _translate(pattern: str) -> str:
    return glob.translate(_normal(pattern), recursive=True, include_hidden=True, seps="/")


def check_pattern(pattern: str, *, label: str) -> None:
    """A pattern `matches` can use: some level besides the slashes, no `.` or `..` level, at
    most `MAX_STARS` `*` in a level (`*` beside `*` counts once). ValidationError otherwise;
    `label` names it in the message."""
    levels = [level for level in pattern.strip().strip("/").split("/") if level]
    if not levels:
        raise ValidationError(f"{label}: a pattern such as **/post")
    if any(level in (".", "..") for level in levels):
        raise ValidationError(f"{label}: no . or .. in a pattern")
    if any(level != "**" and _translate(level).count(_ANY) > MAX_STARS for level in levels):
        raise ValidationError(f"{label}: at most {MAX_STARS} * in one level of a pattern")
