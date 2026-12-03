"""Every base image of the Dockerfiles is pinned to its digest beside its tag:
`python3 -m unittest discover -s .github/scripts`.

A tag can be moved to another image after the fact, a digest cannot (M13 3.8). Renovate reads the
tag to update both (`pinDigests` for the manager `dockerfile`)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILES = (ROOT / "Dockerfile", ROOT / "migration" / "Dockerfile")
FROM = re.compile(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", re.MULTILINE)
PINNED = re.compile(r"[^:@\s]+(?:/[^:@\s]+)*:[\w.-]+@sha256:[0-9a-f]{64}")


def images() -> list[tuple[str, str]]:
    """Every image a `FROM` names that is no stage of the same file, nor `scratch`."""
    found = []
    for dockerfile in DOCKERFILES:
        text = dockerfile.read_text(encoding="utf-8")
        stages = set(re.findall(r"\sAS\s+(\S+)", text, flags=re.IGNORECASE))
        for image in FROM.findall(text):
            if image != "scratch" and image not in stages and "$" not in image:
                found.append((str(dockerfile.relative_to(ROOT)), image))
    return found


class PinnedImagesTest(unittest.TestCase):
    def test_finds_the_images(self) -> None:
        self.assertGreaterEqual(len(images()), 6)

    def test_every_image_is_pinned_to_its_digest_with_its_tag(self) -> None:
        unpinned = [f"{where}: {image}" for where, image in images() if not PINNED.fullmatch(image)]
        self.assertEqual(unpinned, [])


if __name__ == "__main__":
    unittest.main()
