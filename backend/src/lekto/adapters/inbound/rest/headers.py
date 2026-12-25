"""The security headers of the answers: the API's, the web UI's and those of the page with the
API's documentation."""

NOSNIFF = {"X-Content-Type-Options": "nosniff"}
NO_REFERRER = {"Referrer-Policy": "no-referrer"}
NO_FRAMES = "frame-ancestors 'none'"
"""The directive of a `Content-Security-Policy` that lets no page frame this one."""

PRIVATE_HEADERS = {"Cache-Control": "no-store", **NOSNIFF, **NO_REFERRER}
"""What `middleware.NoStore` sets on the API's answers; the answer to an unexpected error, which
leaves the app past every middleware (Starlette's `ServerErrorMiddleware`), sets it
itself."""
UI_HEADERS = {"Content-Security-Policy": NO_FRAMES, **NOSNIFF, **NO_REFERRER}
"""What a page of the web UI cannot say in a meta tag of its own."""
UI_FILE_HEADERS = {
    **UI_HEADERS,
    "Content-Security-Policy": (
        "default-src 'none'; connect-src 'self'; img-src 'self'; "
        f"script-src 'self' 'wasm-unsafe-eval'; {NO_FRAMES}"
    ),
}
"""What comes with the other files of the web UI. A worker (PDF.js, the service worker) runs under
the policy of its own file, not under that of the page: it reaches this site only. The decoders of
PDF.js are WebAssembly; the icon of a notification is a picture of the service worker."""
