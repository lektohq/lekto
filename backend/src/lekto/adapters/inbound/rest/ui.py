"""The web UI: the built single-page app (`web/build`), served below `/ui` next to the API.

Files of the build are served as they are; every other page path gets `index.html`, and the app
routes in the browser. Hashed files below `_app/immutable/` never change and may be cached for
good; everything else is revalidated (`ETag`, `Last-Modified`, 304). The content security policy
comes from the page itself (a meta tag with the hashes of its start script); the headers add
what a meta tag cannot carry, and give the other files a policy of their own, under which the
workers run. No page sends a `Referer`.
"""

import os
from email.utils import parsedate_to_datetime
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, RedirectResponse, Response
from starlette.routing import BaseRoute, Route

from lekto.adapters.inbound.rest.headers import UI_FILE_HEADERS, UI_HEADERS
from lekto.adapters.inbound.rest.problems import problem

UI_PREFIX = "/ui"
IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
# Files the build writes with a content hash in their name.
_IMMUTABLE_DIRECTORY = "_app/immutable/"
SHARE_PATH = f"{UI_PREFIX}/share"
"""Where a phone sends the files shared with the installed app (`share_target` of the manifest)."""
# The app's own files; a missing one is an error, not a page.
_APP_DIRECTORY = "_app/"


def ui_routes(directory: Path) -> list[BaseRoute]:
    """`/` and `/ui` lead to `/ui/`; below it the files of `directory` or its `index.html`."""
    root = directory.resolve()
    index = root / "index.html"

    async def start(request: Request) -> Response:
        return RedirectResponse(f"{UI_PREFIX}/", status_code=302)

    async def without_slash(request: Request) -> Response:
        return RedirectResponse(f"{UI_PREFIX}/", status_code=308)

    async def missed(request: Request) -> Response:
        """Files shared while the app has no service worker on the device, which takes them there:
        the page says so. They are not read."""
        return RedirectResponse(f"{SHARE_PATH}?missed", status_code=303)

    async def serve(request: Request) -> Response:
        # Without empty segments: `//_app/x` is `_app/x`.
        path = "/".join(part for part in request.path_params["path"].split("/") if part)
        found = await run_in_threadpool(_find, root, path)
        headers = UI_HEADERS
        if found is not None and found != index:
            cache = IMMUTABLE if path.startswith(_IMMUTABLE_DIRECTORY) else REVALIDATE
            response = await _file(request, found, cache)
            headers = UI_FILE_HEADERS
        elif found == index or _is_page(path):
            response = await _file(request, index, REVALIDATE)
        else:
            response = problem(404, "There is no such file of the web UI.")
        response.headers.update(headers)
        return response

    return [
        Route("/", start, methods=["GET"], include_in_schema=False),
        Route(UI_PREFIX, without_slash, methods=["GET"], include_in_schema=False),
        Route(SHARE_PATH, missed, methods=["POST"], include_in_schema=False),
        Route(f"{UI_PREFIX}/{{path:path}}", serve, methods=["GET"], include_in_schema=False),
    ]


def _find(root: Path, path: str) -> Path | None:
    """The file for `path` (already URL-decoded) inside `root`, or None. Hidden names, dot
    segments and links out of `root` count as missing."""
    parts = [part for part in path.split("/") if part]
    if not parts or any(part.startswith(".") or "\\" in part or "\0" in part for part in parts):
        return None
    candidate = root.joinpath(*parts).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _is_page(path: str) -> bool:
    """A path of the app's pages: not below `_app/`, no file extension, nothing hidden."""
    parts = [part for part in path.split("/") if part]
    if path.startswith(_APP_DIRECTORY) or any(part.startswith(".") for part in parts):
        return False
    return not parts or "." not in parts[-1]


async def _file(request: Request, file: Path, cache: str) -> Response:
    stat = await run_in_threadpool(os.stat, file)
    headers = {"Cache-Control": cache}
    response = FileResponse(file, stat_result=stat, headers=headers)
    if _not_modified(request, response):
        kept = {
            name: value
            for name, value in response.headers.items()
            if name in ("etag", "last-modified", "cache-control")
        }
        return Response(status_code=304, headers=kept)
    return response


def _not_modified(request: Request, response: Response) -> bool:
    """Whether the browser's copy is current (RFC 9110 13.1: `If-None-Match` wins)."""
    etag = response.headers.get("etag")
    if_none_match = request.headers.get("if-none-match")
    if if_none_match is not None:
        tags = {tag.strip().removeprefix("W/") for tag in if_none_match.split(",")}
        return "*" in tags or (etag is not None and etag.removeprefix("W/") in tags)
    since = request.headers.get("if-modified-since")
    modified = response.headers.get("last-modified")
    if since is None or modified is None:
        return False
    try:
        return parsedate_to_datetime(modified) <= parsedate_to_datetime(since)
    except TypeError, ValueError:
        return False
