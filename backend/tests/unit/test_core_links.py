"""The core hands out links without knowing the prefixes: no literal of
the API's or the web UI's prefix stands in it, and every page of the web UI it links to exists,
with the tab the link names."""

import re
from pathlib import Path

from lekto.core.domain import links
from tests.repository import ROOT
from tests.source_files import CORE, CORE_FILES, python_files

WEB_SRC = ROOT / "web" / "src"
ROUTES = WEB_SRC / "routes" / "(app)"
LIB_IMPORT = re.compile(r"""import\s[^;]*?from\s+'#lib/([\w-]+)\.ts'""")
TAB_LIST = re.compile(r"export const (\w+_TABS) = \[(.*?)\] as const", re.S)
PREFIX_LITERAL = re.compile(r"""["'](?:/api/v1|/ui)(?:/|["'?])""")
NO_PAGES = {
    "TASKS": "the API's path of the external tasks, the start of the two below",
    "TASK_RESULT": "the API's path a task's answer goes to",
    "TASK_FILE": "the API's path of a task's file",
}
"""The path constants of `links` that are no page of the web UI, each with what it is."""


def test_the_core_names_no_prefix() -> None:
    found = [
        f"{path.relative_to(CORE)}:{number}"
        for path in python_files(CORE, at_least=CORE_FILES)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if PREFIX_LITERAL.search(line)
    ]
    assert found == []


def test_every_page_the_core_links_to_is_a_route_of_the_web_ui() -> None:
    assert ROUTES.is_dir(), ROUTES
    assert len(links.UI_PAGES) >= 10
    for path in links.UI_PAGES:
        route = re.sub(r"\{(\w+)\}", r"[\1]", path.split("?")[0]).strip("/")
        assert (ROUTES / route / "+page.svelte").is_file(), path


def tabs_of(page: Path) -> dict[str, list[str]]:
    """The tab lists (`NAME_TABS`) of the modules in `lib/` that the page imports."""
    lists: dict[str, list[str]] = {}
    for module in LIB_IMPORT.findall(page.read_text(encoding="utf-8")):
        for name, body in TAB_LIST.findall((WEB_SRC / "lib" / f"{module}.ts").read_text("utf-8")):
            lists[name] = re.findall(r"'([\w-]+)'", body)
    return lists


def test_every_tab_the_core_links_to_is_a_tab_of_its_page() -> None:
    """A `?tab=` of a link is in the tab list of the page's module; an unknown one would land
    on the first tab."""
    tabbed = [path for path in links.UI_PAGES if "?tab=" in path]
    assert len(tabbed) >= 3
    for path in tabbed:
        page, tab = path.split("?tab=")
        lists = tabs_of(ROUTES / page.strip("/") / "+page.svelte")
        assert len(lists) == 1, (path, sorted(lists))
        ((name, tabs),) = lists.items()
        assert len(tabs) >= 2, name
        assert tab in tabs, (path, name, tabs)


def test_every_path_of_links_is_a_page_or_said_to_be_none() -> None:
    paths = {
        name: value
        for name, value in vars(links).items()
        if name.isupper() and isinstance(value, str)
    }
    assert len(paths) >= len(links.UI_PAGES) + len(NO_PAGES)
    assert {name for name, value in paths.items() if value not in links.UI_PAGES} == NO_PAGES.keys()
    assert all(paths[name].startswith(links.TASKS) for name in NO_PAGES)


def test_links_put_the_prefixes_and_the_public_url_in_front() -> None:
    made = links.Links(public="https://lekto.example/", api_prefix="/api", ui_prefix="/app")
    assert (
        made.api(links.TASK_RESULT.format(id="t"))
        == "https://lekto.example/api/external/tasks/t/result"
    )
    assert made.ui(links.INBOX) == "/app/inbox"
    assert (
        made.ui_absolute(links.DOCUMENT.format(id="d")) == "https://lekto.example/app/documents/d"
    )
    nowhere = links.Links(public=None, api_prefix="/api", ui_prefix="/app")
    assert (nowhere.api(links.TASKS), nowhere.ui_absolute(links.HOME)) == (None, None)
