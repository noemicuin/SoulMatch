"""Profile routes: read and update the signed-in user's own profile."""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlmodel import Session as DBSession

from app.models import User
from app.routers.session import serialize_own_profile
from app.services import profile as profile_service
from app.services.auth import current_user, get_db

router = APIRouter()


@router.get("/profile")
def read_profile(user: User = Depends(current_user)):
    return serialize_own_profile(profile_service.get_profile(user))


@router.put("/profile")
def update_profile(
    changes: dict = Body(...),
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    try:
        updated = profile_service.update_profile(user, changes, db=db)
    except profile_service.ProfileValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return serialize_own_profile(updated)
