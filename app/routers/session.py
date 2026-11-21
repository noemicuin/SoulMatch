"""Session routes: create a couple session and join it by code."""
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from sqlmodel import Session as DBSession

from app.models import Session, User
from app.services import session as session_service
from app.services.auth import get_db, issue_cookie
from app.services.profile import ProfileValidationError, validate_profile

router = APIRouter()


def serialize_own_profile(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "display_name": user.display_name,
        "age": user.age,
        "gender": user.gender,
        "looking_for": user.looking_for,
        "bio": user.bio,
        "interests": list(user.interests or []),
        "avatar": user.avatar,
        "role": user.role,
    }


def _session_payload(session: Session, user: User) -> dict[str, Any]:
    return {
        "join_code": session.join_code,
        "status": session.status,
        "user": serialize_own_profile(user),
    }


def _clean_profile(profile: dict) -> dict:
    try:
        return validate_profile(profile)
    except ProfileValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/sessions", status_code=201)
def create_session(
    response: Response,
    profile: dict = Body(...),
    db: DBSession = Depends(get_db),
):
    clean = _clean_profile(profile)
    try:
        session, user = session_service.create_session(clean, db=db)
    except session_service.SessionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    issue_cookie(response, user.id)
    return _session_payload(session, user)


@router.post("/sessions/join")
def join_session(
    response: Response,
    body: dict = Body(...),
    db: DBSession = Depends(get_db),
):
    code = body.get("join_code")
    if not isinstance(code, str) or not code.strip():
        raise HTTPException(status_code=422, detail="join_code is required.")
    profile = body.get("profile")
    if not isinstance(profile, dict):
        raise HTTPException(status_code=422, detail="profile is required.")
    clean = _clean_profile(profile)
    try:
        session, user = session_service.join_session(code, clean, db=db)
    except session_service.JoinCodeNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except session_service.SessionFull as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except session_service.SessionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    issue_cookie(response, user.id)
    return _session_payload(session, user)
