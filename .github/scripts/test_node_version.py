"""The web UI is checked with the Node its image builds it with:
`python3 -m unittest discover -s .github/scripts`.

`web/.node-version` names the Node of CI, the Dockerfile the image it builds with; Renovate raises
each by itself, in one pull request."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# `FROM node:26.15.0-trixie-slim…`, with or without `--platform=…`.
FROM_NODE = re.compile(r"^FROM (?:--platform=\S+ )?node:([\d.]+)", re.MULTILINE)


class NodeVersionTest(unittest.TestCase):
    def test_the_image_builds_with_the_node_of_the_checks(self) -> None:
        version = (ROOT / "web/.node-version").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(set(FROM_NODE.findall(dockerfile)), {version})

    def test_the_workflows_take_it_from_the_file(self) -> None:
        github = ROOT / ".github"
        for workflow in [*github.glob("workflows/*.yml"), *github.glob("actions/*/*.yml")]:
            text = workflow.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?m)^\s*node-version:", workflow.name)


if __name__ == "__main__":
    unittest.main()
