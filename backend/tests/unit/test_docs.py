"""The documentation in `docs/` against what it names: bold text is a label of the web UI, every
link to a page finds one, the navigation and the overview name each page, every redirect leads to
one, every command of `lekto`, every event of the webhooks, every step of the processing and every
action of the rules has its row, the rights, the values of templates, the channels and the file
types are those of the core, and no page says `LEKTO_SECRET_KEY` signs the sessions
(`.knowledge/process/one-home-per-knowledge.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
import re
from pathlib import Path
from typing import get_args

from lekto.composition.__main__ import HELP
from lekto.core.domain import media_types
from lekto.core.domain.documents import Channel
from lekto.core.domain.events import DOCUMENT_EVENT_TYPES
from lekto.core.domain.pipeline import Node
from lekto.core.domain.rights import ADMIN_RIGHTS, AREA_RIGHTS, ROLE_RIGHTS
from lekto.core.domain.rules import Action
from lekto.core.domain.templates import NAMES, STEPS, TRIGGER, TRIGGER_VALUES, WEBHOOK_NAMES
from tests.repository import API_HISTORY, ROOT, tracked_texts

DOCS = ROOT / "docs"
PAGES = sorted(DOCS.rglob("*.md"))
MESSAGES = ROOT / "web" / "messages" / "en.json"
REDIRECTS = ROOT / "docs-site" / "_redirects"
SITE = "https://docs.lekto.dev/"
# Between the steps of a path in the web UI, as the pages write it (System, then Classifier).
STEP = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "

FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
CODE = re.compile(r"`[^`\n]*`")
BOLD = re.compile(r"\*\*(.+?)\*\*")
# What a page names after the word "trigger", bold or in italics.
TRIGGER_NAMED = re.compile(r"\btriggers?\s+\*{1,2}([^*]+)\*{1,2}")
# A label's value, such as `{name}` in "Hand over to {name}": bold writes a name or "…" there.
PLACEHOLDER = re.compile(r"\{[^{}]+\}")
# A page named as a path of the repository (`docs/use/shortcut.md`, `../docs/...`), not inside
# another word (`mydocs/`).
PAGE_PATH = re.compile(r"(?<![\w-])docs/([\w/-]+\.md)")
SITE_URL = re.compile(re.escape(SITE) + r"([\w./-]*)")
# Files the site serves besides the pages (`.github/workflows/docs.yml` copies them in).
SERVED = {"openapi.json"}
COMMANDS = DOCS / "run" / "commands.md"
# The commands for developers: the image's services and the evaluations.
DEVELOPER_COMMANDS = {"api", "worker", "evaluate", "evaluate-search"}
WEBHOOKS = DOCS / "connect" / "webhooks.md"
PROCESSING = DOCS / "use" / "processing.md"
RULES = DOCS / "use" / "rules.md"
SPACES = DOCS / "use" / "spaces.md"
TOKENS = DOCS / "connect" / "api-tokens.md"
TEMPLATES = DOCS / "reference" / "templates.md"
ADDING = DOCS / "use" / "adding.md"
ENV_EXAMPLE = ROOT / "docker" / ".env.example"
# Something signs the sessions, in one sentence; signing in or out is something else.
SIGNS_SESSIONS = re.compile(
    r"\bsign(?:s|ed|ing)?\b(?![ -](?:in|out)\b)[^.;]*\bsession"
    r"|\bsession[^.;]*\bsign(?:s|ed|ing)?\b(?![ -](?:in|out)\b)",
    re.IGNORECASE,
)


def _prose(text: str) -> str:
    """A page without its code: what a reader reads as text."""
    return CODE.sub("", FENCE.sub("", text))


def _section(page: Path, heading: str) -> str:
    """The text below the heading `## heading`, up to the next one of its level."""
    found = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", page.read_text(), re.M | re.S)
    assert found, f"{page.relative_to(ROOT)} has no section {heading!r}"
    return found[1]


def _cells(text: str, column: int) -> list[str]:
    """The cells of a column (0 the first) of the rows of the tables in `text` that have code
    there, which leaves out their heads."""
    rows = [line.split(" | ") for line in text.splitlines() if line.startswith("| ")]
    cells = [row[column].strip("| ") for row in rows if len(row) > column]
    return [cell for cell in cells if "`" in cell]


def _codes(cells: list[str]) -> set[str]:
    return {code for cell in cells for code in re.findall(r"`([^`]+)`", cell)}


def _agree(page: Path, what: str, named: set[str], expected: set[str]) -> None:
    where = f"{page.relative_to(ROOT)}, {what}"
    assert named, f"{where}: nothing read"
    assert named == expected, (
        f"{where}: lacks {sorted(expected - named)}, names unknown {sorted(named - expected)}"
    )


def _labels() -> set[str]:
    return {value for value in json.loads(MESSAGES.read_text()).values() if isinstance(value, str)}


def _patterns(labels: set[str]) -> list[re.Pattern[str]]:
    """The labels with a value, each as a pattern; one with little text of its own besides the
    value (`{name}?`) is left out."""
    patterns = []
    for label in labels:
        parts = PLACEHOLDER.split(label)
        if len(parts) > 1 and sum(map(str.isalpha, "".join(parts))) >= 4:
            patterns.append(re.compile(".+".join(map(re.escape, parts))))
    return patterns


def _page_of(address: str) -> Path | None:
    """The page an address of the site serves (`reference/templates/`), if there is one."""
    path = address.strip("/")
    for candidate in (DOCS / f"{path}.md", DOCS / path / "index.md"):
        if candidate.is_file():
            return candidate
    return None


def _redirects() -> dict[str, str]:
    moved = {}
    for line in REDIRECTS.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            source, target, status = line.split()
            assert status == "301", line
            moved[source] = target
    return moved


def test_bold_is_a_label_of_the_web_ui() -> None:
    """Bold stands for what the web UI shows, as `web/messages/en.json` writes it, alone or as a
    path of them (`STEP`), with a name or "…" for a value; another program's labels stand in
    quotes, a lead-in is a heading. A label renamed in the web UI fails here until the page
    follows."""
    labels = _labels()
    patterns = _patterns(labels)

    def is_label(part: str) -> bool:
        return part in labels or any(pattern.fullmatch(part) for pattern in patterns)

    wrong = [
        f"{page.relative_to(ROOT)}: **{text}**"
        for page in PAGES
        for text in BOLD.findall(_prose(page.read_text()))
        if not all(is_label(part) for part in text.split(STEP))
    ]
    assert not wrong, "bold names no label of web/messages/en.json:\n" + "\n".join(wrong)


def test_a_trigger_has_its_name_in_the_rule_editor() -> None:
    """A label of another page (*Date reached* of the configuration) names no trigger: who builds
    the rule after the page would look for a switch that is not there."""
    messages: dict[str, str] = json.loads(MESSAGES.read_text())
    triggers = {text for key, text in messages.items() if key.startswith("rule_trigger_")}
    named = [
        (str(page.relative_to(ROOT)), " ".join(text.split()))
        for page in PAGES
        for text in TRIGGER_NAMED.findall(_prose(page.read_text()))
    ]
    assert named, "no page names a trigger any more: take this test out"
    assert [(page, text) for page, text in named if text not in triggers] == []


def test_every_link_to_a_page_finds_one() -> None:
    """A page named as `docs/….md` or linked on docs.lekto.dev, anywhere in the repository,
    exists (or its old address redirects): a page that moves fails here until its links follow."""
    moved = _redirects()
    dead = []
    for name, text in tracked_texts(without=(API_HISTORY,)):
        dead += [
            f"{name}: docs/{page}"
            for page in PAGE_PATH.findall(text)
            if not (DOCS / page).is_file()
        ]
        dead += [
            f"{name}: {SITE}{address}"
            for address in (found.rstrip(".") for found in SITE_URL.findall(text))
            if address not in SERVED and _page_of(address) is None and f"/{address}" not in moved
        ]
    assert not dead, "links to no page:\n" + "\n".join(sorted(set(dead)))


def test_the_navigation_and_the_overview_name_every_page() -> None:
    """`docs/index.md` is the table of contents on GitHub, where there is no navigation."""
    navigation = re.findall(r'= "([\w/-]+\.md)"', (ROOT / "zensical.toml").read_text("utf-8"))
    pages = [page.relative_to(DOCS).as_posix() for page in PAGES]
    assert sorted(navigation) == pages
    linked = re.findall(r"\]\(([\w/-]+\.md)\)", (DOCS / "index.md").read_text("utf-8"))
    assert sorted({"index.md", *linked}) == pages


def test_every_redirect_leads_to_a_page_and_hides_none() -> None:
    moved = _redirects()
    assert moved
    for source, target in moved.items():
        assert _page_of(target) is not None, f"{source} leads to {target}, which is no page"
        assert _page_of(source) is None, f"{source} is a page, the redirect would hide it"


def test_every_command_has_its_row() -> None:
    """Every command of `lekto` for operators has a row of its own on `docs/run/commands.md`, and
    the page names no command that is gone."""
    rows = set(re.findall(r"^\| `([\w-]+)` \|", COMMANDS.read_text(), re.MULTILINE))
    assert rows == HELP.keys() - DEVELOPER_COMMANDS


def test_every_event_of_the_webhooks_has_its_row() -> None:
    """Every event a webhook subscribes to has a row of its own on `docs/connect/webhooks.md`,
    and the page names no event that is gone."""
    rows = set(re.findall(r"^\| `(document\.[a-z_]+)` \|", WEBHOOKS.read_text(), re.MULTILINE))
    assert rows == DOCUMENT_EVENT_TYPES.keys()


def test_every_step_of_the_processing_has_its_row() -> None:
    """Every step a document goes through has a row on `docs/use/processing.md`, with its name in
    the web UI and its key, and the page names no step that is gone."""
    rows = set(
        re.findall(r"^\| \*\*[^*]+\*\* \| `([a-z_]+)` \|", PROCESSING.read_text(), re.MULTILINE)
    )
    assert rows == {node.value for node in Node}


def test_every_action_of_the_rules_has_its_row() -> None:
    """Every action a rule's step can take has a row on `docs/use/rules.md`, with its name in the
    web UI and its key, and the page names no action that is gone."""
    rows = set(re.findall(r"^\| \*\*[^*]+\*\* \| `([a-z_]+)` \|", RULES.read_text(), re.MULTILINE))
    assert rows == {
        kind.__dataclass_fields__["type"].default for kind in get_args(Action.__value__)
    }


def test_the_rights_of_the_areas_are_the_core_s() -> None:
    """The table of the areas on `docs/connect/api-tokens.md` has a row per area, and names every
    right of an area beside reading and changing, and none that does not exist."""
    section = _section(TOKENS, "Rights of the areas")
    _agree(
        TOKENS,
        "areas",
        _codes(_cells(section, 0)),
        {right.value.split(":")[0] for right in AREA_RIGHTS},
    )
    rights = {right.value for right in AREA_RIGHTS}
    named = set(re.findall(r"`([a-z_]+:[a-z_]+)`", "\n".join(_cells(section, 1))))
    _agree(
        TOKENS,
        "rights in the table of the areas",
        named,
        named & rights | {name for name in rights if not name.endswith((":read", ":write"))},
    )


def test_every_right_of_a_role_is_named() -> None:
    """The table of the roles on `docs/use/spaces.md` has a row per right of a role, and the list
    on `docs/connect/api-tokens.md` names each."""
    expected = {right.value for right in ROLE_RIGHTS}
    _agree(SPACES, "table of the roles", _codes(_cells(_section(SPACES, "Roles"), 1)), expected)
    listed = re.findall(r"^- .*", _section(TOKENS, "Rights of roles"), re.M)
    _agree(TOKENS, "list of the rights of roles", _codes(listed), expected)


def test_every_admin_right_has_its_row() -> None:
    _agree(
        TOKENS,
        "admin rights",
        _codes(_cells(_section(TOKENS, "Admin rights"), 0)),
        {right.value for right in ADMIN_RIGHTS},
    )


def _roots(cells: list[str]) -> set[str]:
    """The names of the values the cells write, without their parts (`trigger.date`: `trigger`)."""
    return {code.split(".")[0] for code in _codes(cells)}


def test_the_values_of_templates_are_the_core_s() -> None:
    """`docs/reference/templates.md` has a row for every value a template sees, those of a
    webhook's body and the parts of `trigger` among them, and none that does not exist."""
    values = _cells(_section(TEMPLATES, "Values"), 0)
    facts = _cells(_section(TEMPLATES, "Facts"), 0)
    _agree(TEMPLATES, "values", _roots(values + facts), {*NAMES, TRIGGER, STEPS})
    parts = {code for code in _codes(values) if code.startswith(f"{TRIGGER}.")}
    _agree(TEMPLATES, "parts of trigger", parts, {f"{TRIGGER}.{part}" for part in TRIGGER_VALUES})
    _agree(
        TEMPLATES,
        "values of a webhook's body",
        _roots(_cells(_section(TEMPLATES, "Webhook bodies"), 0)),
        set(WEBHOOK_NAMES) - set(NAMES),
    )


def test_every_channel_is_named() -> None:
    """The row of `channel` on `docs/reference/templates.md` names every channel a document comes
    by, and none that does not exist."""
    rows = [
        line.split(" | ")[1]
        for line in _section(TEMPLATES, "Values").splitlines()
        if line.startswith("| `channel` | ")
    ]
    _agree(TEMPLATES, "row of channel", _codes(rows), {channel.value for channel in Channel})


def test_the_file_types_stand_on_one_page() -> None:
    """The table of the file types on `docs/use/adding.md` names those an upload takes; the other
    pages link to it instead of listing them."""
    table = _section(ADDING, "File types")
    _agree(ADDING, "file types", _codes(_cells(table, 1)), set(media_types.SUPPORTED))
    elsewhere = [
        str(page.relative_to(ROOT))
        for page in PAGES
        if page != ADDING
        and re.search(r"\bJPEG\b[^.|]*\bTIFF\b", " ".join(page.read_text().split()))
    ]
    assert not elsewhere, f"list the file types instead of linking to them: {elsewhere}"


def test_the_secret_key_signs_no_sessions() -> None:
    """No paragraph or row of a table in `docs/` or `docker/.env.example` that names
    `LEKTO_SECRET_KEY` says it signs the sessions: they do not depend on it."""
    read, wrong = set(), []
    for page in [*PAGES, ENV_EXAMPLE]:
        for block in re.split(r"\n\s*\n|\n(?=\|)", page.read_text()):
            if "LEKTO_SECRET_KEY" not in block and "secret key" not in block.lower():
                continue
            read.add(page)
            if SIGNS_SESSIONS.search(" ".join(block.split())):
                wrong.append(f"{page.relative_to(ROOT)}: {' '.join(block.split())}")
    assert {DOCS / "start" / "install.md", DOCS / "reference" / "configuration.md"} <= read
    assert ENV_EXAMPLE in read
    assert not wrong, "sessions do not depend on LEKTO_SECRET_KEY:\n" + "\n".join(wrong)
