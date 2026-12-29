"""Studio's access guard - Gleitzeit's single token.

Studio is single-user until Gleitzeit's own authentication exists (Planspiel inherits it then). Like the
Gleitzeit UI:

- the token is Gleitzeit's (found as Gleitzeit finds it: GLEITZEIT_API_TOKEN, auth.token in
  gleitzeit.yaml, the token file); without one Studio does not start;
- a browser logs in once with it; the cookie never holds the token - a random session id signed with it
  (HttpOnly, SameSite=Strict); a new token invalidates every session;
- every page needs a session; every request that changes something (any method but GET/HEAD/OPTIONS)
  must come from Studio's own pages (Origin, else Referer, matching Host) and carry the session's CSRF
  token (X-CSRF-Token - HTMX sends it with every request) - so another web page in the same browser can
  neither write nor start anything.
"""
import hashlib
import hmac
import secrets
from typing import Optional, Tuple
from urllib.parse import urlparse

SESSION_COOKIE = "planspiel_studio_session"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class NoToken(RuntimeError):
    pass


def gleitzeit_token() -> Tuple[Optional[str], str]:
    """(token, where it came from) - Gleitzeit's own lookup, by its public name (Gleitzeit 0.6.0)."""
    from gleitzeit.client import find_token
    return find_token()


class Access:
    def __init__(self, token: str):
        if not token:
            raise NoToken("no token")
        self._key = token.encode()

    def _sign(self, purpose: bytes, value: str) -> str:
        return hmac.new(self._key, purpose + b":" + value.encode(), hashlib.sha256).hexdigest()

    def token_ok(self, given: str) -> bool:
        return hmac.compare_digest(given.strip().encode(), self._key)

    def new_session(self) -> str:
        sid = secrets.token_urlsafe(24)
        return f"{sid}.{self._sign(b'session', sid)}"

    def session(self, cookie: Optional[str]) -> Optional[str]:
        """The session id of a valid cookie, else None."""
        if not cookie or "." not in cookie:
            return None
        sid, sig = cookie.rsplit(".", 1)
        return sid if hmac.compare_digest(sig, self._sign(b"session", sid)) else None

    def csrf(self, sid: str) -> str:
        return self._sign(b"csrf", sid)

    def csrf_ok(self, sid: str, given: Optional[str]) -> bool:
        return bool(given) and hmac.compare_digest(given, self.csrf(sid))


def same_origin(headers) -> bool:
    """The request says it comes from this Studio: Origin (else Referer) names the Host it was sent to."""
    host = headers.get("host", "")
    source = headers.get("origin") or headers.get("referer")
    return bool(source and host) and urlparse(source).netloc == host
