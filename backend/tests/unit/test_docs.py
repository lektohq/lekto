"""The documentation in `docs/` against what it names: bold text is a label of the web UI, every
link to a page finds one, every redirect leads to one, every command of `lekto`, every event of
the webhooks, every step of the processing and every action of the rules has its row
(`.knowledge/process/one-home-per-knowledge.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
import re
import subprocess
from pathlib import Path
from typing import get_args

from lekto.composition.__main__ import HELP
from lekto.core.domain.events import DOCUMENT_EVENT_TYPES
from lekto.core.domain.pipeline import Node
from lekto.core.domain.rules import Action

ROOT = Path(__file__).resolve().parents[3]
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
# A label's value, such as `{name}` in "Hand over to {name}": bold writes a name or "…" there.
PLACEHOLDER = re.compile(r"\{[^{}]+\}")
# A page named as a path of the repository (`docs/use/shortcut.md`, `../docs/...`), not inside
# another word (`mydocs/`).
PAGE_PATH = re.compile(r"(?<![\w-])docs/([\w/-]+\.md)")
SITE_URL = re.compile(re.escape(SITE) + r"([\w./-]*)")
# Files the site serves besides the pages (`.github/workflows/docs.yml` copies them in).
SERVED = {"openapi.json"}
# Released APIs keep the links they had.
HISTORY = ("web/api-history/",)
COMMANDS = DOCS / "run" / "commands.md"
# The commands for developers: the image's services and the evaluations.
DEVELOPER_COMMANDS = {"api", "worker", "evaluate", "evaluate-search"}
WEBHOOKS = DOCS / "connect" / "webhooks.md"
PROCESSING = DOCS / "use" / "processing.md"
RULES = DOCS / "use" / "rules.md"


def _prose(text: str) -> str:
    """A page without its code: what a reader reads as text."""
    return CODE.sub("", FENCE.sub("", text))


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


def _tracked() -> list[Path]:
    """The text files the repository tracks, the history of the API left out."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True
    ).stdout.decode()
    files = []
    for name in listed.split("\0"):
        path = ROOT / name
        if name and not name.startswith(HISTORY) and path.is_file():
            files.append(path)
    return files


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


def test_every_link_to_a_page_finds_one() -> None:
    """A page named as `docs/….md` or linked on docs.lekto.dev, anywhere in the repository,
    exists (or its old address redirects): a page that moves fails here until its links follow."""
    moved = _redirects()
    dead = []
    for path in _tracked():
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        name = path.relative_to(ROOT)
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
