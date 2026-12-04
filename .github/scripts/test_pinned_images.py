"""Every image the Dockerfiles build on is pinned to its digest beside its tag:
`python3 -m unittest discover -s .github/scripts`.

A tag can be moved to another image after the fact, a digest cannot (M13 3.8). Renovate reads the
tag to update both (`pinDigests` for the manager `dockerfile`, which reads every Dockerfile, the
devcontainer's too). Checked are the Dockerfiles git knows, each image a `FROM` or a
`COPY --from=` names (review 0.19, OP-08).
"""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FROM = re.compile(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", re.MULTILINE | re.IGNORECASE)
COPY_FROM = re.compile(r"^COPY\s+(?:--\S+\s+)*?--from=(\S+)", re.MULTILINE | re.IGNORECASE)
PINNED = re.compile(r"[^:@\s]+(?:/[^:@\s]+)*:[\w.-]+@sha256:[0-9a-f]{64}")


def dockerfiles() -> list[Path]:
    """Every Dockerfile of the repository, wherever it lies."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", ":(glob)**/Dockerfile"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [ROOT / name for name in listed.stdout.split("\0") if name]


def images_of(text: str) -> list[str]:
    """The images a Dockerfile names in `FROM` and `COPY --from=`: no stage of its own (by
    name or number), not `scratch`, none built from an argument."""
    stages = set(re.findall(r"\sAS\s+(\S+)", text, flags=re.IGNORECASE))
    named = FROM.findall(text) + COPY_FROM.findall(text)
    return [
        image
        for image in named
        if image != "scratch" and image not in stages and not image.isdigit() and "$" not in image
    ]


def images() -> list[tuple[str, str]]:
    return [
        (str(dockerfile.relative_to(ROOT)), image)
        for dockerfile in dockerfiles()
        for image in images_of(dockerfile.read_text(encoding="utf-8"))
    ]


class PinnedImagesTest(unittest.TestCase):
    def test_finds_the_dockerfiles_and_their_images(self) -> None:
        found = {where for where, _ in images()}
        self.assertLessEqual(
            {"Dockerfile", "migration/Dockerfile", ".devcontainer/garage-init/Dockerfile"}, found
        )
        self.assertGreaterEqual(len(images()), 7)

    def test_reads_from_and_copy_from_but_not_stages(self) -> None:
        text = (
            "FROM python:3 AS base\n"
            "FROM base AS app\n"
            "COPY --from=base /a /a\n"
            "COPY --from=0 /a /a\n"
            "COPY --link --chown=1:1 --from=busybox:1.37 /bin/sh /bin/sh\n"
            "copy --from=alpine:3 / /\n"
            "FROM scratch\n"
        )
        self.assertEqual(images_of(text), ["python:3", "busybox:1.37", "alpine:3"])

    def test_every_image_is_pinned_to_its_digest_with_its_tag(self) -> None:
        unpinned = [f"{where}: {image}" for where, image in images() if not PINNED.fullmatch(image)]
        self.assertEqual(unpinned, [])


if __name__ == "__main__":
    unittest.main()
