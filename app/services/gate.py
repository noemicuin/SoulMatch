"""Site-wide password gate, for hosting the app on the public web.

When ``SITE_PASSWORD`` is set, every page, static file, photo and WebSocket needs a valid
gate cookie. The cookie is signed with the cookie secret and the password, so changing the
password logs everyone out. Only the login page and ``/healthz`` stay open.
"""

import hmac
import time
from urllib.parse import quote

from itsdangerous import BadSignature, URLSafeTimedSerializer
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings

GATE_COOKIE = "soulmatch_gate"
GATE_MAX_AGE = 60 * 60 * 24 * 30
OPEN_PATHS = {"/gate-login", "/healthz"}
MAX_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60

_failures: dict[str, list[float]] = {}


def _serializer() -> URLSafeTimedSerializer:
    s = get_settings()
    return URLSafeTimedSerializer(f"{s.cookie_secret}:{s.site_password}", salt="soulmatch-gate")


def make_token() -> str:
    return _serializer().dumps("ok")


def token_valid(token: str | None) -> bool:
    if not token:
        return False
    try:
        return _serializer().loads(token, max_age=GATE_MAX_AGE) == "ok"
    except BadSignature:  # includes SignatureExpired
        return False


def password_ok(candidate: str) -> bool:
    expected = get_settings().site_password or ""
    return bool(expected) and hmac.compare_digest(candidate.encode(), expected.encode())


def is_locked(ip: str) -> bool:
    now = time.monotonic()
    recent = [t for t in _failures.get(ip, []) if now - t < LOCKOUT_SECONDS]
    if recent:
        _failures[ip] = recent
    else:
        _failures.pop(ip, None)
    return len(recent) >= MAX_FAILURES


def record_failure(ip: str) -> None:
    _failures.setdefault(ip, []).append(time.monotonic())


def clear_failures(ip: str) -> None:
    _failures.pop(ip, None)


def safe_next(target: str | None) -> str:
    """Only allow a same-site path, so the login form cannot redirect to another site."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


class SiteGate:
    """Pure ASGI middleware, so it covers WebSockets as well as HTTP."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] not in ("http", "websocket")
            or not get_settings().site_password
            or scope.get("path") in OPEN_PATHS
        ):
            await self.app(scope, receive, send)
            return
        conn = HTTPConnection(scope)
        if token_valid(conn.cookies.get(GATE_COOKIE)):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401})
            return
        if scope["method"] in ("GET", "HEAD"):
            query = scope.get("query_string", b"").decode()
            target = scope["path"] + (f"?{query}" if query else "")
            response = RedirectResponse(f"/gate-login?next={quote(target, safe='')}", status_code=303)
        else:
            response = PlainTextResponse("Password required.", status_code=401)
        await response(scope, receive, send)
