"""OAuth 2.0 client for mailboxes: Authlib (Authorization Code Flow, PKCE) over httpx2."""

from lekto.adapters.outbound.mail_oauth.provider import AuthlibMailOAuth

__all__ = ["AuthlibMailOAuth"]
