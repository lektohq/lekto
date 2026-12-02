"""Tests of `docs_headers.py`: `python3 -m unittest discover .github/scripts`."""

import tempfile
import unittest
from pathlib import Path

from docs_headers import external, headers, inline_scripts, main, script_hash

PAGE = """\
<html><head>
<link rel="canonical" href="https://docs.lekto.dev/">
<link rel="stylesheet" href="../assets/stylesheets/lekto.css">
<script>__md_scope=new URL(".",location)</script>
</head><body>
<script id="__config" type="application/json">{"base": "."}</script>
<script src="assets/javascripts/bundle.js"></script>
<script type="module">import "./a.js"</script>
<a href="https://github.com/lektohq/lekto">GitHub</a>
</body></html>
"""


class DocsHeadersTest(unittest.TestCase):
    def test_takes_the_scripts_a_page_runs_inline(self) -> None:
        self.assertEqual(
            inline_scripts(PAGE),
            ['__md_scope=new URL(".",location)', 'import "./a.js"'],
        )

    def test_hashes_a_script_as_the_csp_does(self) -> None:
        # The SHA-256 of the empty string, as browsers name it in a CSP violation.
        self.assertEqual(script_hash(""), "'sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU='")

    def test_links_to_other_hosts_are_fine(self) -> None:
        self.assertEqual(external(PAGE), [])

    def test_finds_resources_from_other_hosts(self) -> None:
        page = (
            '<script src="https://unpkg.com/mermaid.js"></script>'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css.css">'
            "<style>body{background:url('https://example.org/a.png')}</style>"
        )
        self.assertEqual(len(external(page)), 3)

    def test_allows_each_script_once_and_nothing_else_inline(self) -> None:
        text = headers(["'sha256-b'", "'sha256-a'", "'sha256-b'"])
        policy = next(line for line in text.splitlines() if "Content-Security-Policy" in line)
        self.assertIn("script-src 'self' 'sha256-a' 'sha256-b';", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("connect-src 'self'", policy)

    def test_writes_the_headers_into_the_site(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "index.html").write_text(PAGE, encoding="utf-8")
            self.assertEqual(main(site), 0)
            written = (site / "_headers").read_text(encoding="utf-8")
        self.assertTrue(written.startswith("/*\n"))
        self.assertIn(script_hash('__md_scope=new URL(".",location)'), written)

    def test_fails_on_a_resource_from_another_host(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "index.html").write_text(PAGE, encoding="utf-8")
            (site / "extra.css").write_text("a{background:url(https://example.org/a.png)}")
            self.assertEqual(main(site), 1)
            self.assertFalse((site / "_headers").exists())


if __name__ == "__main__":
    unittest.main()
