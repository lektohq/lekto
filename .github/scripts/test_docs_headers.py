"""Tests of `docs_headers.py`: `python3 -m unittest discover .github/scripts`."""

import tempfile
import unittest
from pathlib import Path

from docs_headers import MAX_LINE, external, handlers, headers, inline_scripts, main, script_hash

PAGE = """\
<html><head>
<link rel="canonical" href="https://docs.lekto.dev/">
<link rel="next" href="https://docs.lekto.dev/templates/">
<link rel="stylesheet" href="../assets/stylesheets/lekto.css">
<script>__md_scope=new URL(".",location)</script>
</head><body>
<script id="__config" type="application/json">{"base": "."}</script>
<script src="assets/javascripts/bundle.js"></script>
<script data-src="lazy" type="application/ld+json">{}</script>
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
            '<img src="//example.org/a.png">'
            "<style>body{background:url('https://example.org/a.png')}</style>"
        )
        self.assertEqual(len(external(page)), 3)

    def test_finds_them_in_any_case(self) -> None:
        page = (
            '<IMG SRC="https://example.org/a.png">'
            "<SCRIPT Src=//example.org/a.js></SCRIPT>"
            '<LINK REL="stylesheet" HREF="https://example.org/a.css">'
            "<style>body{background:URL(https://example.org/a.png)}</style>"
        )
        self.assertEqual(len(external(page)), 4)

    def test_finds_every_srcset_candidate_from_another_host(self) -> None:
        self.assertEqual(
            external('<img srcset="a.png 1x, https://example.org/b.png 2x,//example.org/c.png">'),
            ["https://example.org/b.png", "//example.org/c.png"],
        )
        self.assertEqual(len(external("<img SRCSET='//example.org/a.png 2x'>")), 1)
        self.assertEqual(external('<img srcset="a.png 1x, b.png 2x">'), [])

    def test_finds_object_data_and_video_poster_from_another_host(self) -> None:
        page = (
            '<object data="https://example.org/a.svg"></object>'
            "<video poster = '//example.org/a.png'></video>"
        )
        self.assertEqual(len(external(page)), 2)
        self.assertEqual(external('<object data="a.svg"></object><video poster="a.png">'), [])

    def test_finds_stylesheet_imports_and_urls_with_spaces(self) -> None:
        css = (
            '@import "https://example.org/a.css";'
            "@import '//example.org/b.css' screen;"
            "@import url( https://example.org/c.css);"
            'a{background:url( "https://example.org/a.png" )}'
        )
        self.assertEqual(len(external(css)), 4)
        self.assertEqual(external('@import "a.css"; a{background:url( "a.png" )}'), [])

    def test_finds_google_fonts_as_the_theme_writes_them(self) -> None:
        # What Zensical writes without `font = false`: a preconnect and a stylesheet without .css.
        page = (
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css?family=Inter:300,400">'
        )
        self.assertEqual(len(external(page)), 2)

    def test_finds_inline_event_handlers(self) -> None:
        self.assertEqual(len(handlers('<button type="button" onclick="go()">Go</button>')), 1)
        self.assertEqual(len(handlers('<BUTTON ONCLICK = "go()">Go</BUTTON>')), 1)
        self.assertEqual(len(handlers("<img/onerror=go() src=a.png>")), 1)
        self.assertEqual(handlers(PAGE), [])

    def test_takes_inline_scripts_in_any_case(self) -> None:
        self.assertEqual(
            inline_scripts('<SCRIPT>a()</SCRIPT><script TYPE="Module">b()</script >'),
            ["a()", "b()"],
        )
        self.assertEqual(inline_scripts('<SCRIPT SRC="a.js"></SCRIPT>'), [])

    def test_allows_each_script_once_and_nothing_else_inline(self) -> None:
        text = headers(["'sha256-b'", "'sha256-a'", "'sha256-b'"])
        policy = next(line for line in text.splitlines() if "Content-Security-Policy" in line)
        self.assertIn("script-src 'self' 'sha256-a' 'sha256-b';", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("connect-src 'self' https://api.github.com;", policy)

    def test_keeps_the_fonts_and_the_hashed_assets_for_a_year(self) -> None:
        text = headers([])
        self.assertIn("/assets/fonts/*\n  Cache-Control: public, max-age=31536000, immutable", text)
        self.assertNotIn("/assets/stylesheets/*\n", text)

    def test_writes_the_headers_into_the_site(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "index.html").write_text(PAGE, encoding="utf-8")
            self.assertEqual(main(site), 0)
            written = (site / "_headers").read_text(encoding="utf-8")
        self.assertTrue(written.startswith("/*\n"))
        self.assertIn(script_hash('__md_scope=new URL(".",location)'), written)

    def test_fails_when_the_policy_is_too_long_for_cloudflare(self) -> None:
        scripts = "".join(f"<script>var a{n} = {n}</script>" for n in range(MAX_LINE // 50))
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "index.html").write_text(scripts, encoding="utf-8")
            self.assertEqual(main(site), 1)
            self.assertFalse((site / "_headers").exists())

    def test_fails_on_a_site_without_pages(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "extra.css").write_text("a{color:red}")
            self.assertEqual(main(site), 1)
            self.assertEqual(main(site / "missing"), 1)
            self.assertFalse((site / "_headers").exists())

    def test_fails_on_a_resource_from_another_host(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site / "index.html").write_text(PAGE, encoding="utf-8")
            (site / "extra.css").write_text("a{background:url(https://example.org/a.png)}")
            self.assertEqual(main(site), 1)
            self.assertFalse((site / "_headers").exists())


if __name__ == "__main__":
    unittest.main()
