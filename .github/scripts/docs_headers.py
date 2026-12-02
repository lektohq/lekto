"""The headers of docs.lekto.dev (`.github/workflows/docs.yml`): writes `_headers` into the site.

    python3 .github/scripts/docs_headers.py site

Cloudflare serves the built site (`zensical build`) as static assets and sends the headers of
`_headers`. The Content Security Policy allows only the site's own resources. Zensical writes a
few small scripts into every page (the scope of its storage, the colour scheme); the policy allows
exactly those by their hash, nothing else inline. Inline styles are allowed, as on lekto.dev: the
theme's script sets some. Exits 1, before anything is written, when a page or a stylesheet loads
something from another host (the same check as lekto.dev's deploy).
"""

import base64
import hashlib
import re
import sys
from pathlib import Path

_SCRIPT = re.compile(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.DOTALL)
_TYPE = re.compile(r"""\btype=["']?(?P<type>[^"' >]+)""")
_EXECUTABLE = {"text/javascript", "application/javascript", "module"}

# Resources from another host: src/srcset, stylesheets, scripts and fonts by <link>, CSS url().
# Plain links (<a href>, rel="canonical", rel="next") are fine.
_EXTERNAL = re.compile(
    r"""(?:src|srcset)=["']?https?://"""
    r"""|<link[^>]+href=["']?https?://[^ >]*\.(?:css|js|woff2?)"""
    r"""|url\(["']?https?://"""
)

_POLICY = (
    "default-src 'none'",
    "script-src 'self' {hashes}",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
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
        if re.search(r"\bsrc=", attrs):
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
    return [match.group(0) for match in _EXTERNAL.finditer(text)]


def headers(hashes: list[str]) -> str:
    """The `_headers` file for every path of the site."""
    policy = "; ".join(_POLICY).format(hashes=" ".join(sorted(set(hashes))))
    return (
        "/*\n"
        f"  Content-Security-Policy: {policy}\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
        "  Cross-Origin-Opener-Policy: same-origin\n"
    )


def main(site: Path) -> int:
    hashes: list[str] = []
    problems: list[str] = []
    for path in sorted(site.rglob("*.html")):
        html = path.read_text(encoding="utf-8")
        hashes += [script_hash(body) for body in inline_scripts(html)]
        problems += [f"{path.relative_to(site)}: {found}" for found in external(html)]
    for path in sorted(site.rglob("*.css")):
        css = path.read_text(encoding="utf-8")
        problems += [f"{path.relative_to(site)}: {found}" for found in external(css)]
    if problems:
        for problem in problems:
            print(f"::error::External resource: {problem}")
        return 1
    (site / "_headers").write_text(headers(hashes), encoding="utf-8")
    print(f"_headers written, {len(set(hashes))} inline scripts allowed by hash")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
