"""Matches routes: only the owner's matches are returned."""
from fastapi import APIRouter, Depends
from sqlmodel import Session as DBSession

from app.models import User
from app.serializers import serialize_match
from app.services import matchmaking
from app.services.auth import current_user, get_db

router = APIRouter()


@router.get("/matches")
def list_matches(user: User = Depends(current_user), db: DBSession = Depends(get_db)):
    matches = matchmaking.get_matches(user, db=db)
    return {"matches": [serialize_match(m, db.get(User, m.bot_id)) for m in matches]}
