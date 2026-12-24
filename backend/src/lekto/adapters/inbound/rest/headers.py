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
