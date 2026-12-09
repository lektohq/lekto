"""How a condition compares a text with what it wants, in every kind of rule.

The operators of a text: `is`, `starts_with`, `ends_with`, `contains` and `matches`, each
regardless of case. `matches` takes a pattern of a path as in `.gitignore`: `*` stands for any
characters within one level, `**` for any number of levels, `?` for one character; a pattern
ending in `/**` matches the folder itself too (`post/**`: `post` and all below it). Which
fields offer which operators is each kind of rule's own table.
"""

from pathlib import PurePosixPath

from lekto.core.domain.errors import ValidationError

TEXT_OPERATORS = frozenset({"contains", "is", "starts_with", "ends_with"})
"""The operators of every text."""
MATCHES = "matches"
"""The operator of a path or a file name, beside `TEXT_OPERATORS`."""
PATH_OPERATORS = TEXT_OPERATORS | {MATCHES}


def text_holds(op: str, text: str, wanted: str) -> bool:
    """Whether `text` `is`, `starts_with`, `ends_with`, `contains` or `matches` `wanted`,
    regardless of case. ValueError for another `op`: a mistake, not a `contains`."""
    if op == MATCHES:
        return pattern_holds(text, wanted)
    text, wanted = text.casefold(), wanted.casefold()
    match op:
        case "is":
            return text == wanted
        case "starts_with":
            return text.startswith(wanted)
        case "ends_with":
            return text.endswith(wanted)
        case "contains":
            return wanted in text
    raise ValueError(f"no operator of a text: {op!r}")


def pattern_holds(path: str, pattern: str) -> bool:
    """Whether the path `path` (levels joined by `/`; empty: none) matches `pattern`, regardless
    of case. Slashes at either end count for nothing."""
    path, pattern = path.strip("/"), pattern.strip("/")
    if not path or not pattern:
        return False
    candidate = PurePosixPath(path)
    if candidate.full_match(pattern, case_sensitive=False):
        return True
    folder = pattern.removesuffix("/**")
    return folder != pattern and candidate.full_match(folder, case_sensitive=False)


def check_pattern(pattern: str, *, label: str) -> None:
    """A pattern `matches` can use: some level besides the slashes, no `.` or `..` level.
    ValidationError otherwise; `label` names it in the message."""
    levels = [level for level in pattern.strip().strip("/").split("/") if level]
    if not levels:
        raise ValidationError(f"{label}: a pattern such as **/post")
    if any(level in (".", "..") for level in levels):
        raise ValidationError(f"{label}: no . or .. in a pattern")
