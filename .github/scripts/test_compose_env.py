"""The two base examples set Lekto up alike: `python3 -m unittest discover -s .github/scripts`.

`docker/compose.yml` (SQLite, one container) and `docker/compose.postgres.yml` (PostgreSQL, API
and worker) each spell out the settings of `lekto`; a setting the examples show belongs in both
(review 0.12.2, O-14). Compared is what Compose makes of them (`docker compose config`): the
same variables with the same values, but for the role and the database. Behind a proxy example,
every Lekto service (API and worker) knows where browsers and webhook consumers reach it
(`LEKTO_PUBLIC_URL`, review 0.19, OP-17). Skipped without docker.
"""

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

DOCKER = Path(__file__).resolve().parents[2] / "docker"
REQUIRED = re.compile(r"\$\{([A-Z0-9_]+):\?")
OWN = re.compile(r"^LEKTO_(ROLE|DB_[A-Z0-9_]+)$")


PROXIES = ("compose.caddy.yml", "compose.traefik.yml", "compose.nginx.yml")


def services(*files: str, **values: str) -> dict[str, dict[str, object]]:
    """The services as Compose resolves them, with a placeholder for every variable the files
    require and `values` as further variables (as from `.env`)."""
    required = {
        name
        for file in files
        for name in REQUIRED.findall((DOCKER / file).read_text(encoding="utf-8"))
    }
    env = {"PATH": os.environ.get("PATH", ""), **{name: "ci" for name in required}, **values}
    args = [arg for file in files for arg in ("-f", file)]
    result = subprocess.run(
        ["docker", "compose", *args, "config", "--format", "json"],
        cwd=DOCKER,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    found: dict[str, dict[str, object]] = json.loads(result.stdout)["services"]
    return found


def environment(*files: str) -> dict[str, str]:
    """The environment of the service `lekto` as Compose resolves it."""
    found = services(*files)["lekto"]["environment"]
    assert isinstance(found, dict)
    return {key: str(value) for key, value in found.items() if not OWN.match(key)}


def public_urls(*files: str, **values: str) -> dict[str, str]:
    """`LEKTO_PUBLIC_URL` of every Lekto service (one with `LEKTO_ROLE`), by service."""
    urls = {}
    for name, service in services(*files, **values).items():
        env = service.get("environment") or {}
        assert isinstance(env, dict)
        if "LEKTO_ROLE" in env:
            urls[name] = str(env.get("LEKTO_PUBLIC_URL", ""))
    return urls


@unittest.skipIf(shutil.which("docker") is None, "needs docker compose")
class ComposeEnvironmentTest(unittest.TestCase):
    def test_both_examples_set_lekto_up_alike(self) -> None:
        single = environment("compose.yml")
        postgres = environment("compose.postgres.yml")
        self.assertGreater(len(single), 10)
        self.assertEqual(single, postgres)

    def test_behind_a_proxy_lekto_knows_its_public_url(self) -> None:
        url = "https://lekto.example.com"
        for proxy in PROXIES:
            with self.subTest(proxy=proxy):
                # One container: the proxy's DOMAIN is enough.
                self.assertEqual(
                    public_urls("compose.yml", proxy, DOMAIN="lekto.example.com"), {"lekto": url}
                )
                # API and worker: the worker, out of the extension's reach, takes it from .env.
                self.assertEqual(
                    public_urls(
                        "compose.postgres.yml",
                        proxy,
                        DOMAIN="lekto.example.com",
                        LEKTO_PUBLIC_URL=url,
                    ),
                    {"lekto": url, "lekto-worker": url},
                )

    def test_without_a_proxy_the_public_url_is_what_env_names(self) -> None:
        url = "https://lekto.example.com"
        self.assertEqual(public_urls("compose.yml", LEKTO_PUBLIC_URL=url), {"lekto": url})
        self.assertEqual(
            public_urls("compose.postgres.yml", LEKTO_PUBLIC_URL=url),
            {"lekto": url, "lekto-worker": url},
        )
        # Empty: Lekto ignores an empty variable, as if it were not set.
        self.assertEqual(public_urls("compose.postgres.yml"), {"lekto": "", "lekto-worker": ""})


if __name__ == "__main__":
    unittest.main()
