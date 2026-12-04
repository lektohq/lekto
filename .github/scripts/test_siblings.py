"""The devcontainer's `siblings.sh` clones what is missing next to Lekto, again after a failure:
`python3 -m unittest discover -s .github/scripts`.

It runs on the host before every start. A clone that failed (the private vault without access)
leaves nothing, and Compose's bind mount then creates the missing source as an empty directory;
the next start must try again instead of taking that directory for a checkout (review 0.19,
OP-01). A fake `git` stands in for the network.

Its list of the repositories beside Lekto is the one the other files that must name them agree
with: Compose's mounts, the code workspace, Claude Code's directories (OP-14).
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".devcontainer" / "siblings.sh"
_LIST = re.search(
    r"^siblings=\((?P<names>[^)]*)\)$", SCRIPT.read_text(encoding="utf-8"), re.MULTILINE
)
SIBLINGS = tuple(_LIST["names"].split()) if _LIST else ()
FAKE_GIT = """#!/usr/bin/env bash
# Records each call with GIT_TERMINAL_PROMPT; a clone of a name in $FAIL fails, else it makes
# a checkout (a directory with .git).
echo "${GIT_TERMINAL_PROMPT:-unset} $*" >> "$LOG"
if [ "$1" = clone ]; then
  target=${@: -1}
  case " $FAIL " in *" $(basename "$target") "*) exit 128 ;; esac
  mkdir -p "$target/.git"
fi
"""


class SiblingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.parent = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.parent)
        self.here = self.parent / "lekto"
        (self.here / ".devcontainer").mkdir(parents=True)
        (self.here / ".git").mkdir()
        shutil.copy(SCRIPT, self.here / ".devcontainer" / "siblings.sh")
        bin = self.parent / "bin"
        bin.mkdir()
        (bin / "git").write_text(FAKE_GIT, encoding="utf-8")
        (bin / "git").chmod(0o755)
        self.log = self.parent / "git.log"
        inherited = {k: v for k, v in os.environ.items() if k != "GIT_TERMINAL_PROMPT"}
        self.env = {**inherited, "PATH": f"{bin}:{os.environ['PATH']}", "LOG": str(self.log)}

    def start(self, fail: str = "") -> subprocess.CompletedProcess[str]:
        """One start of the container: the script on the host, then Compose's bind mounts,
        which create each missing source as an empty directory."""
        result = subprocess.run(
            ["bash", str(self.here / ".devcontainer" / "siblings.sh")],
            env={**self.env, "FAIL": fail},
            capture_output=True,
            text=True,
            check=True,
        )
        for name in SIBLINGS:
            (self.parent / name).mkdir(exist_ok=True)
        return result

    def clones(self) -> list[str]:
        calls = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [call.split()[-1].rsplit("/", 1)[-1] for call in calls if " clone " in call]

    def test_a_failed_clone_is_tried_again_at_the_next_start(self) -> None:
        first = self.start(fail="lekto-knowledge")
        self.assertIn("could not clone lektohq/lekto-knowledge", first.stderr)
        self.assertFalse((self.here / ".knowledge").is_symlink())
        self.start()
        self.assertEqual(self.clones(), [*SIBLINGS, "lekto-knowledge"])
        self.assertTrue((self.parent / "lekto-knowledge" / ".git").is_dir())
        for project in ("lekto", "pylekto", "lekto-homeassistant"):
            link = self.parent / project / ".knowledge"
            self.assertEqual(os.readlink(link), "../lekto-knowledge")

    def test_a_checkout_is_not_cloned_again(self) -> None:
        self.start()
        self.start()
        self.assertEqual(self.clones(), list(SIBLINGS))

    def test_clones_never_wait_for_a_password(self) -> None:
        self.start()
        prompts = {line.split()[0] for line in self.log.read_text(encoding="utf-8").splitlines()}
        self.assertEqual(prompts, {"0"})

    def test_something_else_in_the_way_is_left_as_it_is(self) -> None:
        mine = self.parent / "pylekto" / "notes.txt"
        mine.parent.mkdir()
        mine.write_text("mine", encoding="utf-8")
        result = self.start()
        self.assertIn("is no Git checkout and not empty", result.stderr)
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")
        self.assertNotIn("pylekto", self.clones())

    def test_the_vault_inside_lekto_moves_over_an_empty_directory(self) -> None:
        """The checkout at lekto/.knowledge (as before 03.12.2026) moves next to Lekto, also
        where an earlier start left an empty directory."""
        (self.here / ".knowledge" / ".git").mkdir(parents=True)
        (self.parent / "lekto-knowledge").mkdir()
        self.start()
        self.assertTrue((self.parent / "lekto-knowledge" / ".git").is_dir())
        self.assertEqual(os.readlink(self.here / ".knowledge"), "../lekto-knowledge")
        self.assertNotIn("lekto-knowledge", self.clones())


class SiblingListsTest(unittest.TestCase):
    """What cannot take the list from siblings.sh names the same repositories."""

    def test_siblings_sh_names_the_vault_among_them(self) -> None:
        self.assertIn("lekto-knowledge", SIBLINGS)

    def test_compose_mounts_each(self) -> None:
        compose = (ROOT / ".devcontainer" / "compose.yml").read_text(encoding="utf-8")
        mounted = re.findall(r"- \.\./\.\./([\w.-]+):/workspaces/\1:cached$", compose, re.MULTILINE)
        self.assertEqual(mounted, list(SIBLINGS))

    def test_the_code_workspace_shows_each(self) -> None:
        text = (ROOT / "lekto.code-workspace").read_text(encoding="utf-8")
        workspace = json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE))
        folders = [folder["path"] for folder in workspace["folders"]]
        self.assertEqual(folders, [".", *(f"../{name}" for name in SIBLINGS)])

    def test_claude_code_may_work_in_each(self) -> None:
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        directories = settings["permissions"]["additionalDirectories"]
        self.assertEqual(directories, [f"/workspaces/{name}" for name in SIBLINGS])


if __name__ == "__main__":
    unittest.main()
