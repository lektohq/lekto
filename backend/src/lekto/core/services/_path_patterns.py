"""The patterns of paths of rules (`text_match`), run before the conditions are asked: each as
a regular expression through the pattern matcher, with its time limit, never in the event loop.
A pattern that runs out of time or cannot run does not match, and is logged.
"""

import logging
from collections.abc import Iterable, Mapping
from dataclasses import replace

from lekto.core.domain.errors import PatternTimeoutError, ValidationError
from lekto.core.domain.folder_intake import FolderFacts
from lekto.core.domain.folder_rules import FolderRule, path_patterns, paths_of
from lekto.core.domain.text_match import path_regex, path_subject
from lekto.core.ports.patterns import PatternMatcher

log = logging.getLogger(__name__)


async def path_matches(
    matcher: PatternMatcher, wanted: Iterable[tuple[str, str]], paths: Mapping[str, str]
) -> dict[tuple[str, str], bool]:
    """Whether each path matches each pattern, by field and pattern (`PathMatches`): `wanted`
    the patterns by field, `paths` the paths by field. A field without a path is left out."""
    found: dict[tuple[str, str], bool] = {}
    for key in sorted(wanted):
        field, pattern = key
        subject = path_subject(paths.get(field, ""))
        if subject is None:
            continue
        try:
            found[key] = await matcher.search(path_regex(pattern), subject, case_sensitive=False)
        except (PatternTimeoutError, ValidationError) as error:
            log.warning("path pattern skipped", extra={"pattern": pattern, "error": str(error)})
    return found


async def folder_facts(
    matcher: PatternMatcher, rules: Iterable[FolderRule], facts: FolderFacts
) -> FolderFacts:
    """`facts` of a file with the results of the patterns of the folder's `rules`."""
    wanted = path_patterns(rules)
    if not wanted:
        return facts
    return replace(facts, matches=await path_matches(matcher, wanted, paths_of(facts)))
