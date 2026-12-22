"""The services around Lekto run on one tag everywhere:
`python3 -m unittest discover -s .github/scripts`.

An image the devcontainer names (`.devcontainer/compose.yml`, the Dockerfiles below
`.devcontainer/`) and an example under `docker/` names too (a Compose file, the `values.yaml` of
the chart) has the same tag in all of them: the integration tests run on what the examples ship.
Renovate raises them together (`renovate.json`), also the base of a `dockerfile_inline`.
"""

import json
import re
import unittest
from fnmatch import fnmatch
from pathlib import Path

from test_pinned_images import dockerfiles, images_of

ROOT = Path(__file__).resolve().parents[2]
IMAGE = re.compile(r"""^\s*image:[ \t]+["']?([^\s"'#]+)""", re.MULTILINE)
# The keys of an image of the chart: `image:`, then its own lines, indented further.
CHART_IMAGE = re.compile(r"^( *)image:[ \t]*\n((?:\1 +.*\n|[ \t]*\n)+)", re.MULTILINE)
CHART_KEY = re.compile(r"""^ *(registry|repository|tag):[ \t]*["']?([^\s"'#]+)""", re.MULTILINE)


def compose_images(text: str) -> list[str]:
    """The images a Compose file names: its `image:` values and what a `dockerfile_inline`
    builds on."""
    inline = "\n".join(line.strip() for line in text.splitlines())
    return IMAGE.findall(text) + images_of(inline)


def chart_images(text: str) -> list[str]:
    found = []
    for _, block in CHART_IMAGE.findall(text):
        keys = dict(CHART_KEY.findall(block))
        if "repository" in keys:
            registry = f"{keys['registry']}/" if "registry" in keys else ""
            found.append(f"{registry}{keys['repository']}:{keys.get('tag', '')}")
    return found


def name_and_tag(image: str) -> tuple[str, str]:
    """`docker.io/library/alpine:3@sha256:…` is `alpine` with the tag `3`."""
    reference = image.split("@")[0].removeprefix("docker.io/").removeprefix("library/")
    name, colon, tag = reference.rpartition(":")
    return (name, tag) if colon and "/" not in tag else (reference, "")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def devcontainer() -> list[tuple[str, str]]:
    """Each image of the devcontainer with the file that names it."""
    compose = ROOT / ".devcontainer" / "compose.yml"
    found = [(compose, image) for image in compose_images(read(compose))]
    found += [
        (dockerfile, image)
        for dockerfile in dockerfiles()
        if dockerfile.is_relative_to(compose.parent)
        for image in images_of(read(dockerfile))
    ]
    return [(path.relative_to(ROOT).as_posix(), image) for path, image in found]


def examples() -> list[tuple[str, str]]:
    """Each image of the Compose examples and the chart with the file that names it."""
    docker = ROOT / "docker"
    found = [
        (path, image)
        for path in sorted(docker.glob("compose*.yml"))
        for image in compose_images(read(path))
    ]
    found += [
        (path, image)
        for path in sorted(docker.glob("helm/*/values.yaml"))
        for image in chart_images(read(path))
    ]
    return [(path.relative_to(ROOT).as_posix(), image) for path, image in found]


def shared() -> dict[str, list[tuple[str, str]]]:
    """The images both sides name: for each, every file that names it, with the tag there."""
    dev, shipped = devcontainer(), examples()
    both = {name_and_tag(i)[0] for _, i in dev} & {name_and_tag(i)[0] for _, i in shipped}
    found: dict[str, list[tuple[str, str]]] = {name: [] for name in sorted(both)}
    for where, image in dev + shipped:
        name, tag = name_and_tag(image)
        if name in found:
            found[name].append((where, tag))
    return found


def renovate() -> dict[str, list[dict[str, list[str] | str]]]:
    config: dict[str, list[dict[str, list[str] | str]]] = json.loads(read(ROOT / "renovate.json"))
    return config


def pull_request(where: str, name: str, update: str) -> tuple[str, ...]:
    """What tells the pull request of an image's update from others after the `packageRules`, a
    later rule over an earlier one: the prefix of its branch, its group (without one its name) and
    its labels. Rules by manager or kind of dependency set none of them for an image."""
    settings: dict[str, list[str] | str] = {}
    for rule in renovate()["packageRules"]:
        if (
            not {"matchManagers", "matchDepTypes"} & set(rule)
            and any(fnmatch(name, one) for one in rule.get("matchPackageNames", ["*"]))
            and any(fnmatch(where, one) for one in rule.get("matchFileNames", ["*"]))
            and update in rule.get("matchUpdateTypes", [update])
        ):
            settings |= rule
    prefix, group = settings.get("additionalBranchPrefix", ""), settings.get("groupSlug", name)
    return (str(prefix), str(group), *settings.get("labels", []))


class ServiceImagesTest(unittest.TestCase):
    def test_finds_the_images_both_sides_name(self) -> None:
        found = shared()
        self.assertGreaterEqual(len(found), 4, sorted(found))
        # Fewer: a file was not read, or an image goes by another name in one of them.
        places = [(where, name) for name, named in found.items() for where, _ in named]
        self.assertGreaterEqual(len(places), 10, places)

    def test_reads_compose_files_and_charts(self) -> None:
        compose = (
            'services:\n  a:\n    image: "postgres:18" # the database\n'
            "  b:\n    build:\n      dockerfile_inline: |\n        FROM alpine:3\n"
        )
        self.assertEqual(compose_images(compose), ["postgres:18", "alpine:3"])
        chart = (
            "a:\n  image:\n    # The registry.\n    registry: docker.io\n\n"
            "    repository: x/y\n    tag: v1\n    pullPolicy: Always\n  url: z\n"
        )
        self.assertEqual(chart_images(chart), ["docker.io/x/y:v1"])
        self.assertEqual(name_and_tag("docker.io/x/y:v1"), ("x/y", "v1"))
        self.assertEqual(name_and_tag("alpine:3@sha256:ab"), ("alpine", "3"))
        self.assertEqual(name_and_tag("registry:5000/x"), ("registry:5000/x", ""))

    def test_every_file_names_the_same_tag(self) -> None:
        for name, named in shared().items():
            with self.subTest(image=name):
                self.assertEqual(len({tag for _, tag in named}), 1, named)

    def test_renovate_raises_a_service_in_one_pull_request(self) -> None:
        together: set[tuple[str, ...]] = set()
        majors: dict[str, set[tuple[str, ...]]] = {}
        for where, image in devcontainer() + examples():
            # As the file writes it: Renovate keeps `docker.io/` in the name.
            written = image.split("@")[0].rsplit(":", 1)[0]
            service = name_and_tag(image)[0]
            if service in shared():
                together.add(pull_request(where, written, "minor"))
                majors.setdefault(service, set()).add(pull_request(where, written, "major"))
        self.assertEqual(together, {("", "services", "dependencies")})
        self.assertEqual({name: len(found) for name, found in majors.items() if len(found) > 1}, {})
        # One by one: no two services share the pull request of a major.
        self.assertEqual(len(set.union(*majors.values())), len(majors), majors)

    def test_renovate_reads_the_base_of_a_dockerfile_inline(self) -> None:
        patterns = [
            re.compile(match.replace("(?<", "(?P<"))
            for manager in renovate()["customManagers"]
            if any("docker/compose" in file for file in manager["managerFilePatterns"])
            for match in manager["matchStrings"]
        ]
        unread = []
        inline = 0
        for path in sorted((ROOT / "docker").glob("compose*.yml")):
            text = read(path)
            bases = images_of("\n".join(line.strip() for line in text.splitlines()))
            read_by_renovate = {
                f"{found['depName']}:{found['currentValue']}"
                for pattern in patterns
                for found in pattern.finditer(text)
            }
            inline += len(bases)
            unread += [f"{path.name}: {base}" for base in bases if base not in read_by_renovate]
        self.assertGreaterEqual(inline, 1)
        self.assertEqual(unread, [])


if __name__ == "__main__":
    unittest.main()
