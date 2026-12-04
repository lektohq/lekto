"""The headers of docs.lekto.dev (`.github/workflows/docs.yml`): writes `_headers` into the site.

    python3 .github/scripts/docs_headers.py site

Cloudflare serves the built site (`zensical build`) as static assets and sends the headers of
`_headers`. The Content Security Policy allows only the site's own resources, and the GitHub API
for the repository's release, stars and forks, which the theme's script asks for beside the search
(Tobi's choice; `repo_url` in zensical.toml). Zensical writes a
few small scripts into every page (the scope of its storage, the colour scheme); the policy allows
exactly those by their hash, nothing else inline. Inline styles are allowed, as on lekto.dev: the
theme's script sets some. Exits 1, before anything is written, when a page or a stylesheet loads
something from another host, when a page has an inline event handler, when the policy grows
past the length Cloudflare reads (it drops a longer line with only a warning), or when the site
has no page at all (a wrong directory). HTML is read without regard to case, as browsers read it.
"""

import base64
import hashlib
import re
import sys
from pathlib import Path

_SCRIPT = re.compile(
    r"<script\b(?P<attrs>[^>]*)>(?P<body>.*?)</script\s*>", re.DOTALL | re.IGNORECASE
)
_SRC = re.compile(r"(?<![\w-])src\s*=", re.IGNORECASE)
_TYPE = re.compile(r"""(?<![\w-])type\s*=\s*["']?(?P<type>[^"' >]+)""", re.IGNORECASE)
# Script types a browser runs, and those the CSP's script-src gates besides.
_EXECUTABLE = {
    "text/javascript",
    "application/javascript",
    "text/ecmascript",
    "application/ecmascript",
    "module",
    "importmap",
    "speculationrules",
}

# What loads from another host: an absolute URL (`https://`, `http://` or `//`) in src, in any
# candidate of a srcset, in <object data> and <video poster>, in CSS url() (spaces allowed inside)
# and @import (with or without url()), and every <link> to one but those that only name a page
# (canonical, alternate, prev, next). A preconnect counts: it opens a connection the CSP does not
# stop.
_ABSOLUTE = r"(?:https?:)?//"
_EXTERNAL = re.compile(
    rf"""(?<![\w-])(?:src|data|poster)\s*=\s*["']?{_ABSOLUTE}"""
    rf"""|url\(\s*["']?\s*{_ABSOLUTE}"""
    rf"""|@import\s+["']\s*{_ABSOLUTE}""",
    re.IGNORECASE,
)
_SRCSET = re.compile(
    r"""(?<![\w-])(?:image)?srcset\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE,
)
_CANDIDATE = re.compile(rf"(?:^|,)\s*(?P<url>{_ABSOLUTE}[^\s,]*)", re.IGNORECASE)
_LINK = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_LINK_HREF = re.compile(rf"""\bhref\s*=\s*["']?{_ABSOLUTE}""", re.IGNORECASE)
_LINK_REL = re.compile(r"""\brel\s*=\s*["']?(?P<rel>[^"'>]+)""", re.IGNORECASE)
_PAGE_RELS = {"canonical", "alternate", "prev", "next"}
# An inline event handler (onclick=…) needs 'unsafe-inline' or 'unsafe-hashes'; a slash parts
# attributes as a space does (`<img/onerror=…>`).
_HANDLER = re.compile(r"<[a-z][^>]*[\s/]on[a-z]+\s*=", re.DOTALL | re.IGNORECASE)

# Cloudflare's limit for a line of `_headers`.
MAX_LINE = 2000

_POLICY = (
    "default-src 'none'",
    "script-src 'self' {hashes}",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self' https://api.github.com",
    "worker-src 'self'",
    "manifest-src 'self'",
    "base-uri 'self'",
    "form-action 'none'",
    "frame-ancestors 'none'",
)


def inline_scripts(html: str) -> list[str]:
    """The bodies of the scripts a page runs inline (not those with `src`, not JSON data)."""
    found = []
    for script in _SCRIPT.finditer(html):
        attrs = script["attrs"]
        if _SRC.search(attrs):
            continue
        kind = _TYPE.search(attrs)
        if kind is not None and kind["type"].lower() not in _EXECUTABLE:
            continue
        found.append(script["body"])
    return found


def script_hash(body: str) -> str:
    """A script's source for the CSP: `'sha256-…'`."""
    digest = hashlib.sha256(body.encode()).digest()
    return f"'sha256-{base64.b64encode(digest).decode()}'"


def external(text: str) -> list[str]:
    """What a page or stylesheet loads from another host."""
    found = [match.group(0) for match in _EXTERNAL.finditer(text)]
    for srcset in _SRCSET.finditer(text):
        value = srcset["dq"] or srcset["sq"] or srcset["bare"] or ""
        found += [candidate["url"] for candidate in _CANDIDATE.finditer(value)]
    for link in _LINK.findall(text):
        rel = _LINK_REL.search(link)
        rels = set(rel["rel"].lower().split()) if rel else set()
        if _LINK_HREF.search(link) and not (rels and rels <= _PAGE_RELS):
            found.append(link)
    return found


def handlers(html: str) -> list[str]:
    """The tags of a page with an inline event handler."""
    return [match.group(0) for match in _HANDLER.finditer(html)]


# Kept for a year: the fonts (a changed font gets a new file name, as on lekto.dev) and the theme's
# scripts and stylesheets, whose names carry their hash. lekto.css has none and is checked again.
_IMMUTABLE = (
    "/assets/fonts/*",
    "/assets/javascripts/*",
    "/assets/stylesheets/modern/*",
    "/assets/stylesheets/classic/*",
)


def headers(hashes: list[str]) -> str:
    """The `_headers` file: the policy and more for every path, the cache for the fixed assets."""
    policy = "; ".join(_POLICY).format(hashes=" ".join(sorted(set(hashes))))
    cache = "".join(
        f"\n{path}\n  Cache-Control: public, max-age=31536000, immutable\n" for path in _IMMUTABLE
    )
    return (
        "/*\n"
        f"  Content-Security-Policy: {policy}\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
        "  Cross-Origin-Opener-Policy: same-origin\n"
        f"{cache}"
    )


def main(site: Path) -> int:
    hashes: list[str] = []
    problems: list[str] = []
    pages = sorted(site.rglob("*.html"))
    if not pages:
        problems.append(f"{site} holds no HTML page: not a built site")
    for path in pages:
        html = path.read_text(encoding="utf-8")
        name = path.relative_to(site)
        hashes += [script_hash(body) for body in inline_scripts(html)]
        problems += [f"{name}: external resource {found}" for found in external(html)]
        problems += [f"{name}: inline event handler {found}" for found in handlers(html)]
    for path in sorted(site.rglob("*.css")):
        css = path.read_text(encoding="utf-8")
        name = path.relative_to(site)
        problems += [f"{name}: external resource {found}" for found in external(css)]
    text = headers(hashes)
    if any(len(line) > MAX_LINE for line in text.splitlines()):
        problems.append(f"a line of _headers is longer than {MAX_LINE} characters")
    if problems:
        for problem in problems:
            print(f"::error::{problem}")
        return 1
    (site / "_headers").write_text(text, encoding="utf-8")
    print(f"_headers written, {len(set(hashes))} inline scripts allowed by hash")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
