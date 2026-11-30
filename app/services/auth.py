"""Signed-cookie identity (no password). Cookie value is a signed real-user id."""
from typing import Iterator, Optional

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from sqlmodel import Session as DBSession

from app.config import get_settings
from app.models import User, get_engine

COOKIE_NAME = "soulmatch_uid"
COOKIE_MAX_AGE = 60 * 60 * 24 * 30


def _serializer() -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().cookie_secret, salt="soulmatch-user")


def sign_user_id(user_id: int) -> str:
    return _serializer().dumps(int(user_id))


def read_user_id(token: Optional[str]) -> Optional[int]:
    """Return the user id from a signed token, or None if missing/tampered."""
    if not token:
        return None
    try:
        value = _serializer().loads(token)
    except BadSignature:
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def issue_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        COOKIE_NAME, sign_user_id(user_id), max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax",
        secure=get_settings().cookie_secure,
    )


def get_db() -> Iterator[DBSession]:
    with DBSession(get_engine()) as db:
        yield db


def current_user(request: Request, db: DBSession = Depends(get_db)) -> User:
    """FastAPI dependency: the real user identified by the signed cookie, else 401."""
    user_id = read_user_id(request.cookies.get(COOKIE_NAME))
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or user.kind != "real":
        raise HTTPException(status_code=401, detail="Not signed in.")
    return user
